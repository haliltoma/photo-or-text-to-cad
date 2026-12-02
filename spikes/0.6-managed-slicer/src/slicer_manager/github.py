"""Release discovery: newest stable OrcaSlicer and the asset for this platform."""

from __future__ import annotations

import platform
import re
from dataclasses import dataclass

from .httpcache import get_json

REPO = "OrcaSlicer/OrcaSlicer"
RELEASES_URL = f"https://api.github.com/repos/{REPO}/releases?per_page=30"
STABLE_TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")


@dataclass(frozen=True)
class Asset:
    name: str
    url: str
    size: int
    sha256: str | None  # from the release API "digest" field, None when not published


@dataclass(frozen=True)
class Release:
    tag: str
    version: str
    published_at: str
    asset: Asset | None


def version_key(version: str) -> tuple[int, ...]:
    return tuple(int(x) for x in version.lstrip("v").split("."))


def platform_key(system: str | None = None, machine: str | None = None) -> str:
    system = (system or platform.system()).lower()
    machine = (machine or platform.machine()).lower()
    arm = machine in ("arm64", "aarch64")
    if system == "darwin":
        return "mac-universal"
    if system == "windows":
        return "win-arm64" if arm else "win-x64"
    if system == "linux":
        return "linux-aarch64" if arm else "linux-x64"
    raise RuntimeError(f"unsupported platform {system}/{machine}")


# Asset name patterns observed on v2.5.3 (see REPORT.md). Order matters: first match wins.
ASSET_PATTERNS = {
    "mac-universal": r"^OrcaSlicer_Mac_universal_V[\d.]+\.dmg$",
    "win-x64": r"^OrcaSlicer_Windows_V[\d.]+_x64_portable\.zip$",
    "win-arm64": r"^OrcaSlicer_Windows_V[\d.]+_arm64_portable\.zip$",
    "linux-x64": r"^OrcaSlicer_Linux_AppImage_Ubuntu2404_V[\d.]+\.AppImage$",
    "linux-aarch64": r"^OrcaSlicer_Linux_AppImage_Ubuntu2404_aarch64_V[\d.]+\.AppImage$",
}


def pick_asset(raw_assets: list[dict], plat: str) -> Asset | None:
    rx = re.compile(ASSET_PATTERNS[plat])
    for a in raw_assets:
        if rx.match(a["name"]):
            digest = a.get("digest") or ""
            sha = digest.split(":", 1)[1].lower() if digest.startswith("sha256:") else None
            return Asset(a["name"], a["browser_download_url"], a.get("size", 0), sha)
    return None


def parse_releases(raw: list[dict], plat: str) -> list[Release]:
    """Stable releases only: not draft, not prerelease, tag exactly vX.Y.Z
    (this also drops the rolling `nightly-builds` entry that GitHub marks as prerelease)."""
    out = []
    for r in raw:
        if r.get("draft") or r.get("prerelease") or not STABLE_TAG.match(r["tag_name"]):
            continue
        out.append(
            Release(r["tag_name"], r["tag_name"].lstrip("v"), r["published_at"],
                    pick_asset(r.get("assets", []), plat))
        )
    out.sort(key=lambda x: version_key(x.version), reverse=True)
    return out


def list_stable(plat: str | None = None) -> list[Release]:
    return parse_releases(get_json(RELEASES_URL), plat or platform_key())


def latest_stable(plat: str | None = None) -> Release:
    rels = [r for r in list_stable(plat) if r.asset]
    if not rels:
        raise RuntimeError("no stable release with an asset for this platform")
    return rels[0]


def find_release(version: str, plat: str | None = None) -> Release:
    if version == "latest":
        return latest_stable(plat)
    v = version.lstrip("v")
    for r in list_stable(plat):
        if r.version == v:
            if not r.asset:
                raise RuntimeError(f"release {v} has no asset for this platform")
            return r
    raise RuntimeError(f"stable release {v} not found in the latest 30 releases")
