"""Bounded public discussion searches, with cache and provider throttles honored."""

import html
import json
import re
import time
import urllib.parse
from datetime import UTC, datetime

import httpx2

SITES = {
    "3dprinting": ("3dprinting", "3dprinting.stackexchange.com"),
    "photography": ("photo", "photo.stackexchange.com"),
    "superuser": ("superuser", "superuser.com"),
    "diy": ("diy", "diy.stackexchange.com"),
    "woodworking": ("woodworking", "woodworking.stackexchange.com"),
    "lifehacks": ("lifehacks", "lifehacks.stackexchange.com"),
}


COMMONS_FILES = ("https://thumb.wikimedia.org/", "https://upload.wikimedia.org/")


def get_json(url):
    return json.loads(get_bytes(url))


def get_bytes(url, timeout=12, agent="public-research-client/1.0"):
    with httpx2.Client(timeout=timeout, trust_env=False, follow_redirects=False) as client:
        with client.stream("GET", url, headers={"User-Agent": agent}) as r:
            r.raise_for_status()
            chunks, size = [], 0
            for chunk in r.iter_bytes():
                size += len(chunk)
                if size > 1024 * 1024:
                    raise ValueError("Public source response too large")
                chunks.append(chunk)
            return b"".join(chunks)


def names(title, words):
    """The search also reads long descriptions; only a title says what a picture shows."""
    words = words.lower().split()
    there = [word for word in words if re.search(rf"\b{word}s?\b", title.lower())]
    return 2 * len(there) >= len(words) > 0


def reference_photos(queries, contact):
    """One freely licensed photograph per query from Wikimedia Commons; never holds a campaign.

    Wikimedia serves only automated clients that name a contact; the owner supplies it.
    """
    agent, found, pauses = f"public-research-client/1.0 ({contact})", [], 3
    for query in queries[:2]:
        words = " ".join(re.findall(r"[A-Za-z0-9]+", query))[:60]
        try:
            url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(
                {
                    "action": "query",
                    "format": "json",
                    "generator": "search",
                    "gsrnamespace": 6,
                    "gsrlimit": 10,
                    "gsrsearch": words + " filetype:bitmap",
                    "prop": "imageinfo",
                    "iiprop": "url|extmetadata",
                    "iiurlwidth": 500,
                }
            )
            answer = json.loads(get_bytes(url, 6, agent))
            while "error" in answer and pauses:  # The shared search is often briefly too busy.
                pauses -= 1
                time.sleep(5)
                answer = json.loads(get_bytes(url, 6, agent))
            pages = answer.get("query", {}).get("pages", {}).values()
            for page in sorted(pages, key=lambda item: item["index"]):
                info = page["imageinfo"][0]
                known = [item["url"] for item in found]
                if (
                    not info["thumburl"].startswith(COMMONS_FILES)
                    or info["descriptionurl"] in known
                    or not names(page["title"], words)
                ):
                    continue
                terms = info.get("extmetadata", {}).get("LicenseShortName", {})
                photo = {
                    "name": page["title"][:200],
                    "url": info["descriptionurl"],
                    "license": str(terms.get("value", "unknown"))[:80],
                    "content": get_bytes(info["thumburl"], 6, agent),
                }
                found.append(photo)
                break
        except Exception:  # A missing example is no fault of the campaign.
            continue
    return found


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
                "pagesize": 6,
                "filter": "withbody",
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
        for item in data.get("items", [])[:6]:
            link = item.get("link", "")
            if not link.startswith("https://" + SITES[site][1] + "/questions/"):
                continue
            author = item.get("owner", {}).get("display_name", "unknown")
            title = html.unescape(str(item.get("title", "")))[:512]
            sources.append(
                {
                    "url": link,
                    "title": title,
                    "excerpt": html.unescape(re.sub(r"<[^>]+>", " ", str(item.get("body", ""))))[
                        :2000
                    ]
                    or title,
                    "evidence_type": "public_discussion",
                    "provider": "Stack Exchange " + site,
                    "author": author,
                    "author_key": "stackexchange:"
                    + str(item.get("owner", {}).get("user_id", "unknown")),
                    "source_family": "stackexchange",
                    "license": item.get("content_license", "Check source license"),
                    "published_at": item.get("creation_date"),
                    "retrieved_at": datetime.now(UTC).isoformat(),
                    "search_url": url,
                    "limitations": (
                        "Public question, not a verified purchase; "
                        "preserve attribution and source license"
                    ),
                }
            )
        return {"status": "ok", "sources": sources, "quota_remaining": data.get("quota_remaining")}

    def hn(self, query, *, comments=False):
        url = "https://hn.algolia.com/api/v1/search?" + urllib.parse.urlencode(
            {"query": query, "tags": "comment" if comments else "story", "hitsPerPage": 6}
        )
        data = self.fetch(url)
        return {
            "status": "ok",
            "sources": [
                {
                    "url": "https://news.ycombinator.com/item?id=" + str(item["objectID"]),
                    "title": html.unescape(
                        str(item.get("title") or item.get("story_title") or "Public discussion")
                    )[:512],
                    "excerpt": html.unescape(
                        re.sub(
                            r"<[^>]+>",
                            " ",
                            str(
                                item.get("comment_text")
                                or item.get("story_text")
                                or item.get("title")
                                or ""
                            ),
                        )
                    )[:2000],
                    "evidence_type": "public_discussion",
                    "provider": "Hacker News via Algolia",
                    "author_key": "hn:" + str(item.get("author", "unknown")),
                    "source_family": "hn",
                    "origin_url": item.get("url") if not comments else None,
                    "published_at": item.get("created_at"),
                    "retrieved_at": datetime.now(UTC).isoformat(),
                    "search_url": url,
                    "limitations": "Discussion title only; not verified purchases or demand",
                }
                for item in data.get("hits", [])[:6]
                if str(item.get("objectID", "")).isdigit()
            ],
        }

    def github(self, query, *, repositories=False):
        # Only plain keywords enter the fixed, public unauthenticated search scope.
        keywords = " ".join(re.findall(r"[\w-]+", query, re.UNICODE))[:128]
        qualifier = (
            "in:name,description,readme fork:false" if repositories else "is:issue in:title,body"
        )
        endpoint = "repositories" if repositories else "issues"
        url = (
            "https://api.github.com/search/"
            + endpoint
            + "?"
            + urllib.parse.urlencode(
                {"q": keywords + " " + qualifier, "per_page": 6}  # Best match first.
            )
        )
        data = self.fetch(url)
        sources = []
        for item in data.get("items", [])[:6]:
            link = str(item.get("html_url", ""))
            if not link.startswith("https://github.com/"):
                continue
            sources.append(
                {
                    "url": link,
                    "title": str(item.get("full_name") if repositories else item.get("title", ""))[
                        :512
                    ],
                    "excerpt": str(
                        (item.get("description") if repositories else item.get("body")) or ""
                    )[:2000],
                    "evidence_type": "public_discussion",
                    "provider": "GitHub public REST",
                    "source_family": "github",
                    "author_key": "github:"
                    + str(
                        ((item.get("owner") if repositories else item.get("user")) or {}).get(
                            "login", "unknown"
                        )
                    ),
                    "published_at": item.get("updated_at")
                    if repositories
                    else item.get("created_at"),
                    "updated_at": item.get("updated_at"),
                    "repository": item.get("full_name")
                    if repositories
                    else str(item.get("repository_url", "")).removeprefix(
                        "https://api.github.com/repos/"
                    ),
                    "competitor_entity": item.get("full_name") if repositories else None,
                    "search_url": url,
                    "sample_incomplete": bool(data.get("incomplete_results")),
                    "license": "Source-specific; metadata/reference only, no project copying",
                    "limitations": (
                        "OSS alternative or issue, not verified buyer demand, "
                        "free commercial price, or sales"
                    ),
                }
            )
        return {"status": "ok", "sources": sources, "retry_seconds": 65}

    def hn_trend(self, query, *, previous=False):
        # Two complete adjacent 28-day periods, aligned to UTC day; no rolling overlap.
        end = int(self.clock()) // 86400 * 86400 - (28 * 86400 if previous else 0)
        start = end - 28 * 86400
        url = "https://hn.algolia.com/api/v1/search?" + urllib.parse.urlencode(
            {
                "query": query,
                "tags": "story",
                "hitsPerPage": 0,
                "numericFilters": f"created_at_i>={start},created_at_i<{end}",
            }
        )
        data = self.fetch(url)
        count = data.get("nbHits")
        if data.get("exhaustiveNbHits") is False:
            return {"status": "incomplete_measurement", "sources": []}
        if not isinstance(count, int) or isinstance(count, bool) or count < 0:
            raise ValueError("Missing comparable count")
        return {
            "status": "ok",
            "sources": [
                {
                    "url": url,
                    "title": "HN discussion frequency: " + query,
                    "excerpt": (
                        f"{count} matching stories in a complete 28-day window; "
                        "attention, not sales"
                    ),
                    "provider": "Hacker News via Algolia",
                    "source_family": "hn",
                    "published_at": datetime.fromtimestamp(end, UTC).isoformat(),
                    "market_signals": [
                        {
                            "kind": "trend",
                            "quote": str(count),
                            "metric": "matching_stories",
                            "value": count,
                            "unit": "stories",
                            "scope": "hn:" + query,
                            "period_start": datetime.fromtimestamp(start, UTC).isoformat(),
                            "period_end": datetime.fromtimestamp(end, UTC).isoformat(),
                        }
                    ],
                    "limitations": (
                        "Search index frequency only; not market size, growth, purchases or revenue"
                    ),
                }
            ],
        }
