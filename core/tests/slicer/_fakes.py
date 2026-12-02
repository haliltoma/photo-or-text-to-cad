"""Tiny helpers to lay out synthetic profile libraries and fake release lists."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def write_profiles(root: Path, files: dict[str, dict[str, Any]]) -> Path:
    """``files``: {"Vendor/machine/Name.json": {...}} written under ``root``."""
    for rel, body in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(body), encoding="utf-8")
    return root


def asset(
    name: str, size: int = 10, digest: str | None = "sha256:" + "ab" * 32, url: str | None = None
) -> dict[str, Any]:
    a: dict[str, Any] = {
        "name": name,
        "size": size,
        "browser_download_url": url or f"https://example.invalid/{name}",
    }
    if digest:
        a["digest"] = digest
    return a


def release(
    tag: str, assets: list[dict[str, Any]], *, prerelease: bool = False, draft: bool = False
) -> dict[str, Any]:
    return {
        "tag_name": tag,
        "prerelease": prerelease,
        "draft": draft,
        "published_at": "2026-11-28T00:00:00Z",
        "assets": assets,
    }
