"""Local owner API client for explicit operator commands. Never forwards credentials."""

import json
import urllib.request
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class LocalAPI:
    def __init__(self):
        self.values = dotenv_values(ROOT / ".env")
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def request(self, method, path, body=None):
        if not path or path.startswith("/") or ".." in path:
            raise ValueError("Invalid local API path")
        request = urllib.request.Request(
            "http://127.0.0.1:8100/v1/" + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers={
                "Authorization": "Bearer " + self.values["JARVIS_API_TOKEN"],
                "X-Owner-Token": self.values["JARVIS_OWNER_TOKEN"],
                "Content-Type": "application/json",
            },
            method=method,
        )
        with self.opener.open(request, timeout=30) as response:
            return json.load(response)
