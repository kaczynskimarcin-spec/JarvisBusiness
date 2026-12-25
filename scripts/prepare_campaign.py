"""Collect real public sources and prepare a capped campaign. Never generates with an LLM."""

import argparse
import json
import time
from datetime import UTC, datetime
from html import escape

import httpx2
import openai

from app.campaign import (
    ROOT,
    digest,
    load_campaign,
    quote_campaign,
    review_sources,
    route_matches_catalog,
)
from app.local_client import LocalAPI
from app.public_research import PublicResearch

OUT = ROOT / "artifacts/pilot-001"


def model_access(key, models):
    if not key:
        return {model: "requires_local_api_key" for model in models}
    result = {}
    with openai.OpenAI(
        api_key=key,
        base_url="https://api.openai.com/v1",
        max_retries=0,
        timeout=10,
        http_client=httpx2.Client(trust_env=False),
    ) as client:
        for model in models:
            try:
                client.models.retrieve(model)
                result[model] = "metadata_access_confirmed_generation_not_tested"
            except openai.APIStatusError as error:
                result[model] = "http_" + str(error.status_code)
            except (openai.APIConnectionError, openai.APITimeoutError):
                result[model] = "network_unavailable"
    return result


def main():
    global OUT
    parser = argparse.ArgumentParser()
    parser.add_argument("--collect", action="store_true", help="Free real public API searches")
    parser.add_argument("--config", default="config/campaigns/api-pilot-v1.json")
    parser.add_argument("--output", default="artifacts/api-pilot-v1")
    args = parser.parse_args()
    OUT = (ROOT / args.output).resolve()
    OUT.relative_to(ROOT)
    OUT.mkdir(parents=True, exist_ok=True)
    api = LocalAPI()
    campaign, candidates = load_campaign(ROOT / args.config)
    catalog = json.loads((ROOT / "config/models.json").read_text())
    routes = api.request("GET", "routes")
    team = json.loads((ROOT / "config/team.json").read_text())
    routing = []
    for spec in team:
        for complexity in (1, 2, 3):
            route = next(r for r in routes if r["id"] == f"{spec['id']}.openai.{complexity}")
            tier = (
                "economy"
                if spec["role"] == "market_research" and complexity == 1
                else spec["model"]
            )
            expected = catalog["models"][tier]
            valid = route_matches_catalog(route, expected)
            routing.append(
                {
                    "agent_id": spec["id"],
                    "complexity": complexity,
                    "model": route["model"],
                    "configuration_valid": valid,
                    "enabled": route["enabled"],
                }
            )
    cache_path = OUT / "search-cache.json"
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    provider = PublicResearch()
    observations = []
    if args.collect:
        for index, candidate in enumerate(candidates, 1):
            for name in ("stackexchange", "hn"):
                cache_key = [name, candidate["site"], candidate["query"]]
                if name == "stackexchange" and candidate["site"] != "3dprinting":
                    cache_key.append("canonical-host-v2")
                key = digest(cache_key)
                entry = cache.get(key)
                if not entry or time.time() - entry["at"] > 86400:
                    try:
                        if name == "stackexchange":
                            # Honor backoff exactly; large provider delays defer this source.
                            delay = max(0, provider.stack_resume_at - time.time())
                            if delay <= 5:
                                time.sleep(delay)
                            result = provider.stackexchange(candidate["query"], candidate["site"])
                        else:
                            result = provider.hn(candidate["query"])
                        entry = {"at": time.time(), "result": result}
                    except (httpx2.HTTPError, ValueError, KeyError):
                        entry = {
                            "at": time.time(),
                            "result": {"status": "unavailable", "sources": []},
                        }
                    cache[key] = entry
                    cache_path.write_text(json.dumps(cache, indent=2), encoding="utf-8")
                    time.sleep(0.35)
                for source in entry["result"]["sources"]:
                    note = json.dumps(
                        {k: v for k, v in source.items() if k not in ("title", "excerpt")}
                    )
                    row = api.request(
                        "POST",
                        "research/import",
                        {
                            "niche": candidate["niche"],
                            "url": source["url"],
                            "title": source["title"],
                            "excerpt": source["excerpt"],
                            "evidence_type": "public_discussion",
                            "provenance_note": note[:1000],
                        },
                    )
                    observations.append(row)
            if index % 10 == 0:
                print(
                    f"Real research: {index}/100 hypotheses; {len(observations)} observations",
                    flush=True,
                )
        platforms = json.loads((ROOT / "config/campaigns/platform-sources.json").read_text())
        observations += [api.request("POST", "research/import", source) for source in platforms]
        (OUT / "sources.json").write_text(json.dumps(observations, indent=2), encoding="utf-8")
    elif (OUT / "sources.json").exists():
        observations = json.loads((OUT / "sources.json").read_text())
    access = model_access(api.values.get("JARVIS_OPENAI_API_KEY"), {r["model"] for r in routing})
    eligible, excluded = review_sources(candidates, observations)
    quote = quote_campaign(campaign, catalog)
    plan = {
        "campaign": campaign,
        "candidates": candidates,
        "quote": quote,
        "source_ids": [row["id"] for row in eligible],
        "excluded_sources": excluded,
        "sources_sha256": digest(observations),
        "catalog_sha256": digest(catalog),
        "routing_sha256": digest(json.loads((ROOT / "config/routing_policy.json").read_text())),
        "agents": [
            {
                "id": a["id"],
                "active_prompt_id": a["active_prompt_id"],
                "policy_revision": a["policy_revision"],
            }
            for a in api.request("GET", "agents")
        ],
    }
    report = {
        "prepared_at": datetime.now(UTC).isoformat(),
        "status": "requires_key_and_owner_approval"
        if not api.values.get("JARVIS_OPENAI_API_KEY")
        else "model_access_or_routing_not_confirmed"
        if any(
            value != "metadata_access_confirmed_generation_not_tested" for value in access.values()
        )
        or not all(row["configuration_valid"] for row in routing)
        else "awaiting_owner_approval",
        "plan_sha256": digest(plan),
        "candidates": len(candidates),
        "utility_3d_hypotheses": sum(c["family"] == "utility_3d_models" for c in candidates),
        "observations": len(observations),
        "unique_source_urls": len({r["url"] for r in observations}),
        "eligible_observations_after_title_screen": len(eligible),
        "excluded_observations": len(excluded),
        "hypotheses_with_eligible_observations": len(
            {r["niche"] for r in eligible if r["evidence_type"] == "public_discussion"}
        ),
        "niches_with_public_observations": len(
            {r["niche"] for r in observations if r["evidence_type"] == "public_discussion"}
        ),
        "routing": routing,
        "model_access": access,
        "quote": quote,
        "generation_requests": 0,
        "actual_api_cost_usd": "0",
        "sales_verified": False,
        "limits": "Titles/discussions need relevance review. No marketplace account or paid tools.",
        "provider_statuses": {
            status: sum(entry["result"]["status"] == status for entry in cache.values())
            for status in {entry["result"]["status"] for entry in cache.values()}
        },
    }
    (OUT / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    (OUT / "readiness.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    rows = []
    for c in candidates:
        sources = [r for r in eligible if r["niche"] == c["niche"]]
        links = "<br>".join(
            f'<a href="{escape(s["url"], quote=True)}">{escape(s["title"])}</a>' for s in sources
        )
        rows.append(
            f"<tr><td>{escape(c['niche'])}</td><td>{escape(c['family'])}</td>"
            f"<td>{links or 'No observations'}</td></tr>"
        )
    html = (
        "<!doctype html><meta charset=utf-8><title>JARVIS pilot: real source register</title>"
        "<style>body{font:16px system-ui;margin:32px;line-height:1.6}"
        "td,th{padding:12px;border:1px solid #ccc;vertical-align:top}"
        "table{border-collapse:collapse;width:100%}</style>"
        f"<h1>{len(candidates)} hypotheses: public sources</h1>"
        "<p>Real queries; relevance unreviewed. "
        "Conservative title/context filtering excludes obvious noise; "
        "it does not validate demand. "
        "Raw observations remain in sources.json and the dashboard. "
        "No LLM generation, verified sales, shortlist or validated products yet.</p><table>"
        "<tr><th>Hypothesis</th><th>Family</th><th>Sources</th></tr>" + "".join(rows) + "</table>"
    )
    (OUT / "sources.html").write_text(html, encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k not in ("routing", "quote")}, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        raise SystemExit(1) from None
