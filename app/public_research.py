"""Bounded public discussion searches, with cache and provider throttles honored."""

import html
import json
import time
import urllib.parse
from datetime import UTC, datetime

import httpx2

SITES = {
    "3dprinting": ("3dprinting", "3dprinting.stackexchange.com"),
    "photography": ("photo", "photo.stackexchange.com"),
    "superuser": ("superuser", "superuser.com"),
}


def get_json(url):
    with httpx2.Client(timeout=12, trust_env=False, follow_redirects=False) as client:
        with client.stream("GET", url, headers={"User-Agent": "JarvisBusiness/0.4 research"}) as r:
            r.raise_for_status()
            chunks, size = [], 0
            for chunk in r.iter_bytes():
                size += len(chunk)
                if size > 1024 * 1024:
                    raise ValueError("Public source response too large")
                chunks.append(chunk)
            return json.loads(b"".join(chunks))


class PublicResearch:
    def __init__(self, *, fetch=get_json, clock=time.time):
        self.fetch = fetch
        self.clock = clock
        self.stack_resume_at = 0

    def stackexchange(self, query, site):
        if site not in SITES:
            raise ValueError("Unapproved Stack Exchange site")
        if self.clock() < self.stack_resume_at:
            return {"status": "backoff", "resume_at": self.stack_resume_at, "sources": []}
        url = "https://api.stackexchange.com/2.3/search/advanced?" + urllib.parse.urlencode(
            {
                "site": SITES[site][0],
                "q": query,
                "pagesize": 3,
                "sort": "relevance",
                "order": "desc",
            }
        )
        data = self.fetch(url)
        self.stack_resume_at = self.clock() + max(1, int(data.get("backoff", 1)))
        if data.get("quota_remaining") == 0:
            self.stack_resume_at = self.clock() + 86400
        if data.get("error_id"):
            return {"status": "provider_error", "sources": []}
        sources = []
        for item in data.get("items", [])[:3]:
            link = item.get("link", "")
            if not link.startswith("https://" + SITES[site][1] + "/questions/"):
                continue
            author = item.get("owner", {}).get("display_name", "unknown")
            title = html.unescape(str(item.get("title", "")))[:512]
            sources.append(
                {
                    "url": link,
                    "title": title,
                    "excerpt": title,
                    "evidence_type": "public_discussion",
                    "provider": "Stack Exchange " + site,
                    "author": author,
                    "license": item.get("content_license", "Check source license"),
                    "published_at": item.get("creation_date"),
                    "retrieved_at": datetime.now(UTC).isoformat(),
                    "search_url": url,
                    "limitations": "Question title only; relevance needs review; no sales evidence",
                }
            )
        return {"status": "ok", "sources": sources, "quota_remaining": data.get("quota_remaining")}

    def hn(self, query):
        url = "https://hn.algolia.com/api/v1/search?" + urllib.parse.urlencode(
            {"query": query, "tags": "story", "hitsPerPage": 3}
        )
        data = self.fetch(url)
        return {
            "status": "ok",
            "sources": [
                {
                    "url": "https://news.ycombinator.com/item?id=" + str(item["objectID"]),
                    "title": html.unescape(str(item.get("title") or "Untitled"))[:512],
                    "excerpt": html.unescape(str(item.get("title") or "Untitled"))[:512],
                    "evidence_type": "public_discussion",
                    "provider": "Hacker News via Algolia",
                    "published_at": item.get("created_at"),
                    "retrieved_at": datetime.now(UTC).isoformat(),
                    "search_url": url,
                    "limitations": "Discussion title only; not verified purchases or demand",
                }
                for item in data.get("hits", [])[:3]
                if str(item.get("objectID", "")).isdigit()
            ],
        }
