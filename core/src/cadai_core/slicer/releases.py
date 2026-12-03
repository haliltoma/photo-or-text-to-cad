"""Release discovery: the newest stable OrcaSlicer and the right file for this platform."""

from __future__ import annotations

import platform
import re
from dataclasses import dataclass

from ._http import Http

REPO = "OrcaSlicer/OrcaSlicer"
RELEASES_URL = f"https://api.github.com/repos/{REPO}/releases?per_page=30"
STABLE_TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")


@dataclass(frozen=True)
class AssetRule:
    """One way a platform's release file is named, in preference order."""

    kind: str  # "dmg" | "zip" | "appimage" | "exe" | "flatpak"
    pattern: str
    #: False: listed so the user can be told about it, but the manager cannot unpack it
    #: unattended (an installer needs a privileged run; flatpak needs the flatpak tool).
    installable: bool = True


# Platform -> asset naming, observed on v2.5.3. Data, not logic: a renamed asset is a one-line
# change. The platforms in PLATFORMS_TESTED were exercised on real machines; the rest are matched in
# unit tests against release-list fixtures; see PLATFORMS_TESTED for the ones run for real.
ASSET_RULES: dict[str, tuple[AssetRule, ...]] = {
    "mac-universal": (AssetRule("dmg", r"^OrcaSlicer_Mac_universal_V[\d.]+\.dmg$"),),
    "win-x64": (
        AssetRule("zip", r"^OrcaSlicer_Windows_V[\d.]+_x64_portable\.zip$"),
        AssetRule("exe", r"^OrcaSlicer_Windows_Installer_V[\d.]+_x64\.exe$", installable=False),
    ),
    "win-arm64": (
        AssetRule("zip", r"^OrcaSlicer_Windows_V[\d.]+_arm64_portable\.zip$"),
        AssetRule("exe", r"^OrcaSlicer_Windows_Installer_V[\d.]+_arm64\.exe$", installable=False),
    ),
    "linux-x64": (
        AssetRule("appimage", r"^OrcaSlicer_Linux_AppImage_Ubuntu2404_V[\d.]+\.AppImage$"),
        AssetRule(
            "flatpak", r"^OrcaSlicer-Linux-flatpak_V[\d.]+_x86_64\.flatpak$", installable=False
        ),
    ),
    "linux-aarch64": (
        AssetRule("appimage", r"^OrcaSlicer_Linux_AppImage_Ubuntu2404_aarch64_V[\d.]+\.AppImage$"),
        AssetRule(
            "flatpak", r"^OrcaSlicer-Linux-flatpak_V[\d.]+_aarch64\.flatpak$", installable=False
        ),
    ),
}
#: Platforms on which install + smoke have been run for real.
#: mac: developer machine; win-x64 (portable zip) and linux-x64 (AppImage, needs glibc 2.38+)
#: on GitHub Actions runners (CI slicer layer: install, smoke test with three vendors, slicing).
PLATFORMS_TESTED = frozenset({"mac-universal", "win-x64", "linux-x64"})


@dataclass(frozen=True)
class Asset:
    name: str
    url: str
    size: int
    sha256: str | None  # GitHub's ``digest`` field; None when not published
    kind: str
    installable: bool


@dataclass(frozen=True)
class Release:
    tag: str
    version: str
    published_at: str
    asset: Asset | None
    #: Other files for this platform that were found but cannot be installed unattended.
    alternatives: tuple[Asset, ...] = ()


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
    raise RuntimeError(f"desteklenmeyen platform: {system}/{machine}")


def _asset(raw: dict, rule: AssetRule) -> Asset:
    digest = raw.get("digest") or ""
    sha = digest.split(":", 1)[1].lower() if digest.startswith("sha256:") else None
    return Asset(
        raw["name"],
        raw["browser_download_url"],
        int(raw.get("size", 0)),
        sha,
        rule.kind,
        rule.installable,
    )


def pick_assets(raw_assets: list[dict], plat: str) -> tuple[Asset | None, tuple[Asset, ...]]:
    """(the installable file for ``plat``, other matching files that are not installable)."""
    chosen: Asset | None = None
    others: list[Asset] = []
    for rule in ASSET_RULES[plat]:
        rx = re.compile(rule.pattern)
        for a in raw_assets:
            if rx.match(a["name"]):
                asset = _asset(a, rule)
                if rule.installable and chosen is None:
                    chosen = asset
                elif not rule.installable:
                    others.append(asset)
                break
    return chosen, tuple(others)


def parse_releases(raw: list[dict], plat: str) -> list[Release]:
    """Stable releases only: not draft, not prerelease, tag exactly ``vX.Y.Z`` (this also drops
    the rolling ``nightly-builds`` entry and ``-rc`` tags), newest first."""
    out = []
    for r in raw:
        if r.get("draft") or r.get("prerelease") or not STABLE_TAG.match(r.get("tag_name", "")):
            continue
        asset, others = pick_assets(r.get("assets", []), plat)
        out.append(
            Release(
                r["tag_name"], r["tag_name"].lstrip("v"), r.get("published_at", ""), asset, others
            )
        )
    out.sort(key=lambda x: version_key(x.version), reverse=True)
    return out


def list_stable(http: Http, plat: str | None = None) -> list[Release]:
    return parse_releases(http.get_json(RELEASES_URL), plat or platform_key())
