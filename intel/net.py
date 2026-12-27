# -*- coding: utf-8 -*-
"""
Nivesa intel — polite fetching.

One session per run, a browser-like agent, a pause between requests to the same host, a few retries
on network errors and 5xx answers. A 403 or a challenge page is not retried: a site that refuses us is
not worked around (``Blocked`` is raised and the source is marked failed for the run).
"""

from __future__ import annotations

import time
from urllib.parse import urlparse

import requests

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36 "
      "NivesaIntel/1")
_PAUSE = 0.4          # seconds between two requests to one host
_TIMEOUT = 40


class Blocked(RuntimeError):
    """The site refused the request (403, 401, or a bot-challenge page)."""


class TooSlow(RuntimeError):
    """The source has used up its time (``Fetcher.until``): what it gave is kept and the run moves on."""


class Fetcher:
    def __init__(self, pause: float = _PAUSE):
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept-Language": "en-IN,en;q=0.9"})
        self.pause = pause
        self._last: "dict[str, float]" = {}
        self.count = 0
        self.until: "float | None" = None     # time.time() after which no request is started
        self.late = False

    def get(self, url: str, *, tries: int = 3, method: str = "GET", **kw) -> requests.Response:
        host = urlparse(url).netloc
        for attempt in range(tries):
            if self.until is not None and time.time() > self.until:
                self.late = True
                raise TooSlow(f"{host} was too slow: stopped to leave time for the other sources")
            wait = self.pause - (time.time() - self._last.get(host, 0))
            if wait > 0:
                time.sleep(wait)
            self._last[host] = time.time()
            try:
                r = self.s.request(method, url, timeout=_TIMEOUT, **kw)
            except requests.RequestException:
                if attempt == tries - 1:
                    raise
                time.sleep(2 * (attempt + 1))
                continue
            self.count += 1
            if r.status_code in (401, 403) or "Attention Required! | Cloudflare" in r.text[:3000]:
                raise Blocked(f"{host} refused the request ({r.status_code})")
            if r.status_code >= 500 and attempt < tries - 1:
                time.sleep(2 * (attempt + 1))
                continue
            return r
        raise RuntimeError("unreachable")

    def json(self, url: str, **kw):
        r = self.get(url, **kw)
        r.raise_for_status()
        return r.json()

    def post_json(self, url: str, body: dict, **kw):
        r = self.get(url, method="POST", json=body, **kw)
        r.raise_for_status()
        return r.json()

    def text(self, url: str, **kw) -> str:
        r = self.get(url, **kw)
        r.raise_for_status()
        return r.text

    def content(self, url: str, **kw) -> bytes:
        r = self.get(url, **kw)
        r.raise_for_status()
        return r.content
