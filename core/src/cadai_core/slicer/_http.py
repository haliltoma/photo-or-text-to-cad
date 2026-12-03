"""Disk-cached JSON GETs (GitHub API, ETag aware) and resumable downloads. Standard library only.

Requests carry a generic User-Agent and nothing about the user or the project.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

USER_AGENT = "slicer-manager"
OFFLINE_ENV = "CADAI_SLICER_OFFLINE"


class NetworkUnavailable(RuntimeError):
    """No network (or offline mode) and nothing usable cached."""


class DownloadError(RuntimeError):
    pass


class Http:
    def __init__(self, cache_dir: Path, *, offline: bool | None = None, timeout_s: float = 60.0):
        self.cache_dir = Path(cache_dir)
        self._offline = offline
        self.timeout_s = timeout_s

    @property
    def offline(self) -> bool:
        if self._offline is not None:
            return self._offline
        return os.environ.get(OFFLINE_ENV) == "1"

    # ------------------------------------------------------------------ cached GET
    def _entry(self, url: str) -> tuple[Path, Path]:
        key = hashlib.sha256(url.encode()).hexdigest()[:24]
        d = self.cache_dir / "http"
        d.mkdir(parents=True, exist_ok=True)
        return d / f"{key}.body", d / f"{key}.meta"

    def get_bytes(self, url: str, max_age_s: float = 3600.0) -> bytes:
        """Fresh cache is used as is; stale cache is revalidated with If-None-Match; when the
        network fails (rate limit, offline) any cached copy beats an error."""
        body_p, meta_p = self._entry(url)
        meta: dict[str, Any] | None = None
        if body_p.exists() and meta_p.exists():
            try:
                meta = json.loads(meta_p.read_text(encoding="utf-8"))
            except ValueError:
                meta = None
        if meta and (self.offline or time.time() - meta["fetched_at"] < max_age_s):
            return body_p.read_bytes()
        if self.offline:
            raise NetworkUnavailable(f"çevrimdışı ve önbellekte yok: {url}")
        headers = {"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json, */*"}
        # Shared CI runners hit GitHub's anonymous rate limit (HTTP 403): an optional token,
        # sent to api.github.com only (never to a download host or redirect target).
        token = os.environ.get("GITHUB_TOKEN")
        if token and urllib.parse.urlsplit(url).hostname == "api.github.com":
            headers["Authorization"] = f"Bearer {token}"
        if meta and meta.get("etag"):
            headers["If-None-Match"] = meta["etag"]
        try:
            with urllib.request.urlopen(
                urllib.request.Request(url, headers=headers), timeout=self.timeout_s
            ) as r:
                data = r.read()
                etag = r.headers.get("ETag")
        except urllib.error.HTTPError as e:
            if e.code == 304 and meta:
                meta["fetched_at"] = time.time()
                meta_p.write_text(json.dumps(meta))
                return body_p.read_bytes()
            if meta:
                return body_p.read_bytes()
            raise NetworkUnavailable(f"HTTP {e.code}: {url}") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if meta:
                return body_p.read_bytes()
            raise NetworkUnavailable(f"{url}: {e}") from e
        tmp = body_p.with_suffix(".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, body_p)
        meta_p.write_text(json.dumps({"fetched_at": time.time(), "etag": etag, "url": url}))
        return data

    def get_json(self, url: str, max_age_s: float = 3600.0) -> Any:
        return json.loads(self.get_bytes(url, max_age_s))

    # ------------------------------------------------------------------ download
    def download(
        self,
        url: str,
        dest: Path,
        *,
        expected_size: int | None = None,
        on_progress: Callable[[int, int | None], None] | None = None,
    ) -> Path:
        """Fetch ``url`` into ``dest`` through ``dest.part``; an existing ``.part`` is resumed
        with a Range request. The caller verifies size and hash: this only moves bytes."""
        if self.offline:
            raise NetworkUnavailable(f"çevrimdışı: {dest.name} indirilemez")
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        have = part.stat().st_size if part.exists() else 0
        if expected_size is not None and have > expected_size:
            part.unlink()
            have = 0
        if expected_size is not None and have == expected_size:
            os.replace(part, dest)
            return dest
        headers = {"User-Agent": USER_AGENT}
        if have:
            headers["Range"] = f"bytes={have}-"
        try:
            with urllib.request.urlopen(
                urllib.request.Request(url, headers=headers), timeout=self.timeout_s
            ) as r:
                status = getattr(r, "status", 200)
                mode = "ab" if (have and status == 206) else "wb"
                total = r.headers.get("Content-Length")
                done = have if mode == "ab" else 0
                received = 0
                with open(part, mode) as f:
                    while chunk := r.read(1 << 20):
                        f.write(chunk)
                        done += len(chunk)
                        received += len(chunk)
                        if on_progress:
                            on_progress(
                                done, expected_size or (int(total) + have if total else None)
                            )
                if total is not None and received < int(total):
                    # a dropped connection looks like a clean end of file: keep the .part so
                    # the next call resumes from it
                    raise DownloadError(f"bağlantı koptu: {received}/{total} bayt alındı")
        except urllib.error.HTTPError as e:
            if e.code == 416:  # our .part is longer than/unrelated to the file: start over
                part.unlink(missing_ok=True)
            raise DownloadError(f"indirme başarısız (HTTP {e.code}): {url}") from e
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as e:
            # keep the .part: the next call resumes from it
            raise DownloadError(f"indirme başarısız: {e}") from e
        os.replace(part, dest)
        return dest


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
