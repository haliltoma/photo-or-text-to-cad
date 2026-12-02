"""Tiny disk-cached HTTP GET (ETag aware). Unauthenticated GitHub allows 60 requests/hour."""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from .paths import cache_dir

USER_AGENT = "slicer-manager-spike"  # generic on purpose; no personal data


class NetworkUnavailable(RuntimeError):
    pass


def offline() -> bool:
    return os.environ.get("SLICER_MANAGER_OFFLINE") == "1"


def _entry(url: str) -> tuple[Path, Path]:
    key = hashlib.sha256(url.encode()).hexdigest()[:24]
    d = cache_dir() / "http"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{key}.body", d / f"{key}.meta"


def get_bytes(url: str, max_age: float = 3600.0) -> bytes:
    """GET with a disk cache. Fresh cache is used as is; stale cache is revalidated with
    If-None-Match; if the network fails (or we are offline) any cached copy is used."""
    body_p, meta_p = _entry(url)
    meta = json.loads(meta_p.read_text()) if meta_p.exists() and body_p.exists() else None
    if meta and (offline() or time.time() - meta["fetched_at"] < max_age):
        return body_p.read_bytes()
    if offline():
        raise NetworkUnavailable(f"offline and nothing cached for {url}")
    headers = {"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json, */*"}
    if meta and meta.get("etag"):
        headers["If-None-Match"] = meta["etag"]
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read()
            etag = r.headers.get("ETag")
    except urllib.error.HTTPError as e:
        if e.code == 304 and meta:
            meta["fetched_at"] = time.time()
            meta_p.write_text(json.dumps(meta))
            return body_p.read_bytes()
        if meta:  # e.g. 403 rate limit: stale cache beats failure
            return body_p.read_bytes()
        raise NetworkUnavailable(f"HTTP {e.code} for {url}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        if meta:
            return body_p.read_bytes()
        raise NetworkUnavailable(f"{url}: {e}") from e
    tmp = body_p.with_suffix(".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, body_p)
    meta_p.write_text(json.dumps({"fetched_at": time.time(), "etag": etag, "url": url}))
    return data


def get_json(url: str, max_age: float = 3600.0):
    return json.loads(get_bytes(url, max_age))
