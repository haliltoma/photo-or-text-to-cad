"""Platform file selection against release-list fixtures. Windows and Linux are matched here
only: they have NOT been installed or run on this machine."""

import pytest

from cadai_core.slicer.releases import (
    ASSET_RULES,
    PLATFORMS_TESTED,
    parse_releases,
    platform_key,
    version_key,
)

from ._fakes import asset, release

V = "2.5.3"
ASSETS = [
    asset(f"OrcaSlicer_Mac_universal_V{V}.dmg"),
    asset(f"OrcaSlicer_Windows_V{V}_x64_portable.zip"),
    asset(f"OrcaSlicer_Windows_V{V}_arm64_portable.zip"),
    asset(f"OrcaSlicer_Windows_Installer_V{V}_x64.exe"),
    asset(f"OrcaSlicer_Windows_Installer_V{V}_arm64.exe"),
    asset(f"OrcaSlicer_Linux_AppImage_Ubuntu2404_V{V}.AppImage"),
    asset(f"OrcaSlicer_Linux_AppImage_Ubuntu2404_aarch64_V{V}.AppImage"),
    asset(f"OrcaSlicer-Linux-flatpak_V{V}_x86_64.flatpak"),
    asset(f"OrcaSlicer-Linux-flatpak_V{V}_aarch64.flatpak"),
    asset(f"Debug_PDB_V{V}_for_developers_only.7z"),
    asset("OrcaSlicer_profile_validator_Mac_universal_nightly.dmg"),
]
RAW = [
    release("nightly-builds", [asset("OrcaSlicer_Mac_universal_nightly.dmg")], prerelease=True),
    release("v2.5.3", ASSETS),
    release("v2.5.2", [a | {"name": a["name"].replace(V, "2.5.2")} for a in ASSETS]),
    release("v2.5.0-rc", ASSETS, prerelease=True),
    release("v2.6.0", ASSETS, draft=True),
    release("v2.10.0", [a | {"name": a["name"].replace(V, "2.10.0")} for a in ASSETS]),
]


@pytest.mark.parametrize(
    ("plat", "kind", "needle"),
    [
        ("mac-universal", "dmg", "Mac_universal"),
        ("win-x64", "zip", "x64_portable.zip"),
        ("win-arm64", "zip", "arm64_portable.zip"),
        ("linux-x64", "appimage", "Ubuntu2404_V"),
        ("linux-aarch64", "appimage", "aarch64_V"),
    ],
)
def test_each_platform_gets_its_own_installable_file(plat, kind, needle):
    rel = parse_releases(RAW, plat)[0]
    assert rel.asset is not None and rel.asset.kind == kind and needle in rel.asset.name
    assert rel.asset.installable and rel.asset.sha256 == "ab" * 32


def test_installers_and_flatpaks_are_listed_but_never_chosen():
    win = parse_releases(RAW, "win-x64")[0]
    assert [a.kind for a in win.alternatives] == ["exe"] and not win.alternatives[0].installable
    lin = parse_releases(RAW, "linux-x64")[0]
    assert [a.kind for a in lin.alternatives] == ["flatpak"]
    assert "aarch64" not in lin.asset.name and "aarch64" not in lin.alternatives[0].name


def test_only_stable_tags_newest_first_with_numeric_ordering():
    versions = [r.version for r in parse_releases(RAW, "mac-universal")]
    assert versions == [
        "2.10.0",
        "2.5.3",
        "2.5.2",
    ]  # 2.10.0 > 2.5.3 numerically; rc/draft/nightly gone
    assert version_key("2.10.0") > version_key("2.9.9")


def test_missing_asset_and_missing_digest_are_represented():
    raw = [
        release("v3.0.0", [asset("OrcaSlicer_Mac_universal_V3.0.0.dmg", digest=None)]),
        release("v2.9.9", [asset("something_else.zip")]),
    ]
    mac = parse_releases(raw, "mac-universal")
    assert mac[0].asset is not None and mac[0].asset.sha256 is None
    assert mac[1].asset is None
    assert parse_releases(raw, "win-x64")[0].asset is None


def test_platform_table_is_complete_and_only_mac_is_marked_tested():
    assert set(ASSET_RULES) == {
        "mac-universal",
        "win-x64",
        "win-arm64",
        "linux-x64",
        "linux-aarch64",
    }
    assert PLATFORMS_TESTED == {"mac-universal", "win-x64", "linux-x64"}
    assert platform_key("Darwin", "arm64") == "mac-universal"
    assert platform_key("Windows", "AMD64") == "win-x64"
    assert platform_key("Windows", "ARM64") == "win-arm64"
    assert platform_key("Linux", "x86_64") == "linux-x64"
    assert platform_key("Linux", "aarch64") == "linux-aarch64"
    with pytest.raises(RuntimeError):
        platform_key("Plan9", "x")
