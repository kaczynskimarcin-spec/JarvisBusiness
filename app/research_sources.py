"""Host-owned, free source adapters. No model-selected URLs, shell or credentials."""

import hashlib
import re
import uuid
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Protocol
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx2
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert

from app.capabilities import load_config
from app.errors import DomainError
from app.models import ResearchSourceState, SourceObservation
from app.public_research import PublicResearch
from app.research import normalize


def canonical_url(value):
    parts = urlsplit(value)
    if (
        parts.scheme not in {"http", "https", "owner"}
        or not parts.netloc
        or parts.username
        or parts.password
    ):
        raise ValueError("Unsupported source URL")
    query = [(k, v) for k, v in parse_qsl(parts.query) if not k.startswith("utm_")]
    path = parts.path.rstrip("/")
    if parts.hostname in {
        "3dprinting.stackexchange.com",
        "photo.stackexchange.com",
        "superuser.com",
        "diy.stackexchange.com",
        "woodworking.stackexchange.com",
        "lifehacks.stackexchange.com",
    }:
        match = re.match(r"^/questions/(\d+)(?:/|$)", path)
        if match:
            path = "/questions/" + match.group(1)
    return urlunsplit((parts.scheme, parts.netloc.lower(), path, urlencode(sorted(query)), ""))


class SourceAdapter(Protocol):
    def search(self, query: str, client: PublicResearch) -> dict: ...


class DiscussionAdapter:
    def __init__(self, site=None):
        self.site = site

    def search(self, query, client):
        return client.stackexchange(query, self.site) if self.site else client.hn(query)


class PublicAPIAdapter:
    def __init__(self, method, **options):
        self.method, self.options = method, options

    def search(self, query, client):
        return getattr(client, self.method)(query, **self.options)


# Extension is by reviewed host code plus configuration, never a request import path.
ADAPTERS: dict[str, SourceAdapter] = {
    "hn": DiscussionAdapter(),
    "hn.comments": PublicAPIAdapter("hn", comments=True),
    "hn.trend.current": PublicAPIAdapter("hn_trend"),
    "hn.trend.previous": PublicAPIAdapter("hn_trend", previous=True),
    "github.issues": PublicAPIAdapter("github"),
    "github.repositories": PublicAPIAdapter("github", repositories=True),
    "stackexchange.3dprinting": DiscussionAdapter("3dprinting"),
    "stackexchange.photography": DiscussionAdapter("photography"),
    "stackexchange.superuser": DiscussionAdapter("superuser"),
    "stackexchange.diy": DiscussionAdapter("diy"),
    "stackexchange.woodworking": DiscussionAdapter("woodworking"),
    "stackexchange.lifehacks": DiscussionAdapter("lifehacks"),
}


def describe_sources():
    config = load_config("research_engine.json")
    return {
        "version": config["version"],
        "adapters": [
            {
                "id": key,
                **spec,
                "available": spec["enabled"] and (key in ADAPTERS or key == "owner_import"),
                "cost": "free_public_get" if key != "owner_import" else "local_authorized_imports",
                "sales_connector": False,
            }
            for key, spec in config["adapters"].items()
        ],
        "limitations": config["limitations"],
    }


def locked_state(session, key, provider):
    session.execute(
        insert(ResearchSourceState)
        .values(key=key, provider=provider, state={})
        .on_conflict_do_nothing(index_elements=[ResearchSourceState.key])
    )
    return session.scalar(
        select(ResearchSourceState)
        .where(ResearchSourceState.key == key)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def collect_sources(session, adapter_id, query, *, client=None):
    """One bounded read, cached including empty searches; provider cooldown survives workers."""
    config = load_config("research_engine.json")
    spec = config["adapters"].get(adapter_id)
    query = normalize(query)[:128]
    if (
        not spec
        or not spec["enabled"]
        or (adapter_id not in ADAPTERS and adapter_id != "owner_import")
    ):
        raise DomainError("research_adapter_unavailable", 422)
    if not query:
        raise DomainError("empty_niche", 422)
    now = session.scalar(select(func.clock_timestamp()))
    if adapter_id == "owner_import":
        rows = session.scalars(
            select(SourceObservation)
            .where(
                func.lower(SourceObservation.niche) == query,
                or_(
                    SourceObservation.provenance["owner_import"].as_boolean().is_(True),
                    SourceObservation.provenance["learning_outcome"]["schema"].astext == "v1",
                ),
                SourceObservation.expires_at > now,
            )
            .order_by(SourceObservation.retrieved_at.desc())
            .limit(30)
        ).all()
        return {"status": "ok", "sources": rows, "network_request": False}

    # All callers take provider then query locks, never in the opposite order.
    session.execute(select(func.pg_advisory_xact_lock(7349910026)))
    provider = locked_state(session, "provider:" + spec["provider"], spec["provider"])
    cache_key = "query:" + adapter_id + ":" + hashlib.sha256(query.encode()).hexdigest()
    cache = locked_state(session, cache_key, spec["provider"])
    if cache.state.get("expires_at") and datetime.fromisoformat(cache.state["expires_at"]) > now:
        ids = [uuid.UUID(value) for value in cache.state.get("source_ids", [])]
        rows = session.scalars(
            select(SourceObservation)
            .where(SourceObservation.id.in_(ids), SourceObservation.expires_at > now)
            .order_by(SourceObservation.id)
        ).all()
        return {"status": "cached", "sources": rows, "network_request": False}
    resume_at = provider.state.get("resume_at")
    if resume_at and datetime.fromisoformat(resume_at) > now:
        return {
            "status": "backoff",
            "sources": [],
            "network_request": False,
            "resume_at": resume_at,
        }
    client = client or PublicResearch()
    try:
        result = ADAPTERS[adapter_id].search(query, client)
    except httpx2.HTTPStatusError as exc:
        retry = exc.response.headers.get("Retry-After", "")
        try:
            delay = (
                int(retry)
                if retry.isdigit()
                else (parsedate_to_datetime(retry) - now).total_seconds()
            )
        except (ValueError, TypeError, OverflowError):
            delay = 900
        reset = exc.response.headers.get("X-RateLimit-Reset", "")
        if reset.isdigit():
            delay = max(delay, int(reset) - now.timestamp())
        result = {"status": "source_error", "sources": [], "retry_seconds": max(900, delay)}
    except (httpx2.HTTPError, ValueError, TypeError, KeyError):
        # No raw response, URL, exception text or secrets in audit/memory.
        result = {"status": "source_error", "sources": [], "retry_seconds": 60}
    now = session.scalar(select(func.clock_timestamp()))
    cooldown = (
        max(1, client.stack_resume_at - client.clock())
        if spec["provider"] == "stackexchange"
        else 1
    )
    cooldown = max(cooldown, spec.get("min_interval_seconds", 1))
    # An unusable measurement says nothing about the provider: only a real refusal cools it down.
    unusable = result["status"] == "incomplete_measurement"
    if result["status"] != "ok" and not unusable:
        cooldown = max(cooldown, result.get("retry_seconds", 900))
    provider.state = {"resume_at": (now + timedelta(seconds=cooldown)).isoformat()}
    provider.updated_at = now
    if unusable:
        # Remember the empty answer, so the same measurement is not requested again today.
        cache.state = {
            "source_ids": [],
            "expires_at": (now + timedelta(hours=config["cache_hours"])).isoformat(),
        }
        cache.updated_at = now
    if result["status"] != "ok":
        return {
            "status": result["status"],
            "sources": [],
            "network_request": True,
            "resume_at": provider.state["resume_at"],
        }
    ids = []
    expiry = now + timedelta(hours=config["cache_hours"])
    for source in result.get("sources", [])[:8]:
        canonical = canonical_url(source["url"])
        title, excerpt = str(source["title"])[:512], str(source["excerpt"])[:2000]
        digest = hashlib.sha256(
            (canonical + "\n" + normalize(title + " " + excerpt)).encode()
        ).hexdigest()
        row_id = session.execute(
            insert(SourceObservation)
            .values(
                id=uuid.uuid4(),
                fingerprint=digest,
                niche=query,
                url=canonical,
                title=title,
                excerpt=excerpt,
                evidence_type="public_discussion",
                reliability="low",
                provenance={
                    **{
                        k: v
                        for k, v in source.items()
                        if k not in {"url", "title", "excerpt", "evidence_type"}
                    },
                    "adapter": adapter_id,
                    "collection_schema": "public-api-v2",
                    "source_family": spec["provider"],
                    "first_observed_at": now.isoformat(),
                    "content_hash": digest,
                    "verification": "public_statement_unverified",
                    "query": query,
                },
                expires_at=expiry,
            )
            .on_conflict_do_update(
                index_elements=[SourceObservation.fingerprint],
                set_={"retrieved_at": now, "expires_at": expiry},
            )
            .returning(SourceObservation.id)
        ).scalar_one()
        ids.append(row_id)
    cache.state = {"source_ids": [str(value) for value in ids], "expires_at": expiry.isoformat()}
    cache.updated_at = now
    session.flush()
    rows = session.scalars(
        select(SourceObservation)
        .where(SourceObservation.id.in_(ids))
        .order_by(SourceObservation.id)
    ).all()
    return {"status": "ok", "sources": rows, "network_request": True}
