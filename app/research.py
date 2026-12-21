import hashlib
import json
import unicodedata
import urllib.parse
import urllib.request
import uuid
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.errors import DomainError
from app.models import SourceObservation


def normalize(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def collect_hn(session, niche, *, fetch=None):
    """Public HN search: opinions/discussion signals only, never sales or market size."""
    niche = normalize(niche)
    now = session.scalar(select(func.now()))
    cached = session.scalars(
        select(SourceObservation).where(
            SourceObservation.niche == niche,
            SourceObservation.evidence_type == "public_discussion",
            SourceObservation.expires_at > now,
        )
    ).all()
    if cached:
        return cached
    url = "https://hn.algolia.com/api/v1/search?" + urllib.parse.urlencode(
        {"query": niche, "tags": "story", "hitsPerPage": 8}
    )
    if fetch is None:
        request = urllib.request.Request(
            url, headers={"User-Agent": "JarvisBusiness/0.3 (local research)"}
        )
        with urllib.request.urlopen(request, timeout=8) as response:
            raw = response.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise DomainError("source_response_too_large")
        data = json.loads(raw)
    else:
        data = fetch(url)
    ids = []
    for hit in data.get("hits", [])[:8]:
        object_id = str(hit.get("objectID", ""))
        if not object_id.isdigit():
            continue
        canonical = "https://news.ycombinator.com/item?id=" + object_id
        fingerprint = hashlib.sha256((niche + canonical).encode()).hexdigest()
        row_id = session.execute(
            insert(SourceObservation)
            .values(
                id=uuid.uuid4(),
                fingerprint=fingerprint,
                niche=niche,
                url=canonical,
                title=str(hit.get("title") or "Untitled")[:512],
                excerpt=str(hit.get("story_text") or hit.get("title") or "")[:2000],
                evidence_type="public_discussion",
                reliability="low",
                provenance={
                    "search_url": url,
                    "published_at": hit.get("created_at"),
                    "source": "Hacker News via Algolia",
                    "limitations": "Discussion only; no verified sales or representative sample",
                },
                expires_at=now + timedelta(hours=24),
            )
            .on_conflict_do_update(
                index_elements=[SourceObservation.fingerprint],
                set_={"retrieved_at": now, "expires_at": now + timedelta(hours=24)},
            )
            .returning(SourceObservation.id)
        ).scalar_one()
        ids.append(row_id)
    return session.scalars(select(SourceObservation).where(SourceObservation.id.in_(ids))).all()


def source_view(source):
    return {
        "id": str(source.id),
        "niche": source.niche,
        "url": source.url,
        "title": source.title,
        "excerpt": source.excerpt,
        "evidence_type": source.evidence_type,
        "reliability": source.reliability,
        "provenance": source.provenance,
        "retrieved_at": source.retrieved_at.isoformat(),
    }
