"""Manager behaviour without the real slicer: downloads, integrity, locks, activation rules.

Releases come from fixtures and files from a local server. The 'win-x64' platform is used for
installs because a zip can be unpacked on any OS; no real Windows binary is involved."""

from __future__ import annotations

import hashlib
import io
import threading
import zipfile
from pathlib import Path

import pytest

from cadai_core.slicer._http import Http
from cadai_core.slicer.layout import SlicerInstall
from cadai_core.slicer.manager import (
    ChecksumMismatch,
    InstallBusy,
    InstallError,
    KnownBadVersion,
    SlicerManager,
)
from cadai_core.slicer.smoke import SetResult, SmokeResult

from ._fakes import asset, release
from ._server import FileServer


def make_zip(version: str, payload: bytes = b"") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(
            f"OrcaSlicer_{version}/orca-slicer.exe", b"fake binary " + version.encode() + payload
        )
        z.writestr(f"OrcaSlicer_{version}/resources/readme.txt", "x")
    return buf.getvalue()


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class Env:
    """A server holding one zip per version plus a manager whose release list points at it."""

    def __init__(self, tmp: Path, srv: FileServer, versions: list[str], *, digest: bool = True):
        self.srv = srv
        self.zips = {v: make_zip(v) for v in versions}
        raw = []
        for v in versions:
            name = f"OrcaSlicer_Windows_V{v}_x64_portable.zip"
            srv.files[f"/{name}"] = self.zips[v]
            a = asset(
                name,
                size=len(self.zips[v]),
                url=f"{srv.base}/{name}",
                digest=f"sha256:{sha(self.zips[v])}" if digest else None,
            )
            raw.append(release(f"v{v}", [a]))
        self.raw = raw
        self.smoke_results: dict[str, bool] = {}
        self.smoke_calls: list[str] = []

        def runner(inst: SlicerInstall, previous: SmokeResult | None) -> SmokeResult:
            self.smoke_calls.append(inst.version)
            ok = self.smoke_results.get(inst.version, True)
            return SmokeResult(
                slicer_version=inst.version,
                profile_tag=f"v{inst.version}",
                ok=ok,
                at="2026-12-02T00:00:00+00:00",
                sets=[SetResult(label="s", ok=ok, error=None if ok else "nozzle 200 yerine 220")],
            )

        self.manager = SlicerManager(
            tmp / "home",
            http=Http(tmp / "cache", offline=False),
            platform="win-x64",
            releases_json=lambda: self.raw,
            smoke_runner=runner,
        )


@pytest.fixture
def srv():
    with FileServer() as s:
        yield s


@pytest.fixture
def env(tmp_path, srv):
    return Env(tmp_path, srv, ["2.5.3", "2.5.2", "2.5.1"])


def test_check_latest_reports_newest_stable_and_the_tested_platform_state(env):
    c = env.manager.check_latest()
    assert c.latest and c.latest.version == "2.5.3" and c.latest.digest == "published"
    assert c.update_available and [x.version for x in c.candidates] == ["2.5.3", "2.5.2", "2.5.1"]
    assert c.platform == "win-x64" and c.platform_tested is True  # run for real in CI
    assert not any("denenmedi" in n for n in c.notes)
    env.manager.platform = "win-arm64"  # not run anywhere: the user is told
    again = env.manager.check_latest()
    assert again.platform_tested is False and any("denenmedi" in n for n in again.notes)


def test_install_downloads_verifies_and_unpacks(env):
    r = env.manager.install("2.5.3")
    assert (
        r.verification == "published"
        and r.sha256 == sha(env.zips["2.5.3"])
        and not r.already_installed
    )
    d = env.manager.layout.version_dir("2.5.3")
    assert (d / "install.json").exists()
    inst = env.manager.resolve_install("2.5.3")
    assert inst.binary.name == "orca-slicer.exe" and inst.binary.read_bytes().startswith(
        b"fake binary"
    )
    assert env.manager.install("2.5.3").already_installed  # idempotent, no second download
    assert len([q for q in env.srv.requests if q["path"].endswith("2.5.3_x64_portable.zip")]) == 1
    assert env.manager.status().installed[0].verification == "published"


def test_corrupted_download_is_rejected_and_deleted(env):
    name = "/OrcaSlicer_Windows_V2.5.3_x64_portable.zip"
    good = env.srv.files[name]
    env.srv.files[name] = good[:-1] + bytes([good[-1] ^ 0xFF])  # same size, one flipped byte
    with pytest.raises(ChecksumMismatch, match="sha256"):
        env.manager.install("2.5.3")
    assert not (env.manager.layout.downloads / name[1:]).exists()
    assert not env.manager.layout.version_dir("2.5.3").exists()
    # a clean server afterwards works: nothing poisoned is left behind
    env.srv.files[name] = good
    assert env.manager.install("2.5.3").verification == "published"


def test_wrong_size_is_rejected(env):
    name = "/OrcaSlicer_Windows_V2.5.3_x64_portable.zip"
    env.srv.files[name] = env.srv.files[name] + b"extra"
    with pytest.raises(InstallError):
        env.manager.install("2.5.3")
    assert not env.manager.layout.version_dir("2.5.3").exists()


def test_interrupted_download_resumes_with_a_range_request(env):
    name = "/OrcaSlicer_Windows_V2.5.3_x64_portable.zip"
    env.srv.cut_once[name] = 60
    with pytest.raises(InstallError):
        env.manager.install("2.5.3")
    part = env.manager.layout.downloads / (name[1:] + ".part")
    assert part.exists() and 0 < part.stat().st_size < len(env.zips["2.5.3"])
    kept = part.stat().st_size
    r = env.manager.install("2.5.3")
    assert r.verification == "published" and r.sha256 == sha(env.zips["2.5.3"])
    assert [q["range"] for q in env.srv.requests if q["range"]] == [f"bytes={kept}-"]


def test_missing_digest_uses_trust_on_first_use_and_says_so(tmp_path, srv):
    e = Env(tmp_path, srv, ["2.5.3"], digest=False)
    r = e.manager.install("2.5.3")
    assert r.verification == "tofu-first" and any("güvenme-ilk-kullanım" in w for w in r.warnings)
    st = e.manager.status()
    assert st.installed[0].verification == "tofu-first" and any(
        "ilk-kullanım" in w for w in st.warnings
    )
    assert (e.manager.layout.slicers / "checksums.json").exists()
    # same bytes again (version dir and download removed): matches the recorded hash
    import shutil

    shutil.rmtree(e.manager.layout.version_dir("2.5.3"))
    (e.manager.layout.downloads / "OrcaSlicer_Windows_V2.5.3_x64_portable.zip").unlink()
    assert e.manager.install("2.5.3").verification == "tofu-match"
    # different bytes under the same name: refused
    shutil.rmtree(e.manager.layout.version_dir("2.5.3"))
    (e.manager.layout.downloads / "OrcaSlicer_Windows_V2.5.3_x64_portable.zip").unlink()
    tampered = make_zip("2.5.3", b"evil")
    srv.files["/OrcaSlicer_Windows_V2.5.3_x64_portable.zip"] = tampered
    e.raw[0]["assets"][0]["size"] = len(tampered)
    with pytest.raises(ChecksumMismatch, match="ilk görülen"):
        e.manager.install("2.5.3")


def test_zip_slip_is_refused(tmp_path, srv):
    evil = io.BytesIO()
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("../escape.txt", "x")
    name = "OrcaSlicer_Windows_V2.5.3_x64_portable.zip"
    srv.files["/" + name] = evil.getvalue()
    m = SlicerManager(
        tmp_path / "h",
        http=Http(tmp_path / "c", offline=False),
        platform="win-x64",
        releases_json=lambda: [
            release(
                "v2.5.3",
                [
                    asset(
                        name,
                        len(evil.getvalue()),
                        f"sha256:{sha(evil.getvalue())}",
                        f"{srv.base}/{name}",
                    )
                ],
            )
        ],
    )
    with pytest.raises(InstallError, match="güvensiz"):
        m.install("2.5.3")
    assert not (tmp_path / "escape.txt").exists()
    assert not m.layout.version_dir("2.5.3").exists()


def test_concurrent_installs_are_refused_by_the_lock(env):
    env.srv.delay_s = 0.6
    results: dict[str, object] = {}

    def first():
        results["first"] = env.manager.install("2.5.3")

    t = threading.Thread(target=first)
    t.start()
    import time

    time.sleep(0.25)  # first is now inside its download
    with pytest.raises(InstallBusy):
        env.manager.install("2.5.2")
    with pytest.raises(InstallBusy):
        env.manager.activate("2.5.3")
    t.join(10)
    assert results["first"].version == "2.5.3"
    env.srv.delay_s = 0
    assert env.manager.install("2.5.2").version == "2.5.2"  # lock released afterwards


def test_known_bad_version_is_never_installed_or_activated(env):
    env.raw.append(
        release(
            "v2.4.2",
            [asset("OrcaSlicer_Windows_V2.4.2_x64_portable.zip", 1, url=f"{env.srv.base}/none")],
        )
    )
    with pytest.raises(KnownBadVersion, match="2.4.2"):
        env.manager.install("2.4.2")
    c = env.manager.check_latest()
    assert "2.4.2" not in [x.version for x in c.candidates]
    st = env.manager.status()
    assert "2.4.2" in st.known_bad and "220" in st.known_bad["2.4.2"]


def test_activation_requires_a_passing_smoke_test(env):
    m = env.manager
    m.install("2.5.2")
    r = m.activate("2.5.2")
    assert r.ok and r.active == "2.5.2" and env.smoke_calls == ["2.5.2"]
    st = m.status()
    assert st.active == "2.5.2" and st.last_smoke and st.last_smoke.ok
    assert m.activate("2.5.2").ok and env.smoke_calls == ["2.5.2"]  # already active: no re-run


def test_failed_activation_keeps_previous_version_and_records_why(env):
    m = env.manager
    m.install("2.5.2")
    m.install("2.5.3")
    assert m.activate("2.5.2").ok
    env.smoke_results["2.5.3"] = False
    r = m.activate("2.5.3")
    assert not r.ok and r.active == "2.5.2" and "duman testi" in (r.reason or "")
    st = m.status()
    assert st.active == "2.5.2"  # the pointer did not move
    assert st.last_activation_error and st.last_activation_error["version"] == "2.5.3"
    assert "2.5.3" in st.known_bad  # quarantined: not tried again
    bad = next(i for i in st.installed if i.version == "2.5.3")
    assert bad.smoke_ok is False and bad.known_bad
    with pytest.raises(KnownBadVersion):
        m.install("2.5.3", force=False)


def test_rollback_returns_to_the_previous_active_version(env):
    m = env.manager
    for v in ("2.5.1", "2.5.2"):
        m.install(v)
        assert m.activate(v).ok
    assert m.status().active == "2.5.2" and m.status().previous == "2.5.1"
    r = m.rollback()
    assert r.ok and r.active == "2.5.1" and r.previous == "2.5.2"
    r = m.rollback()  # and forward again
    assert r.active == "2.5.2"


def test_rollback_without_history_or_to_a_bad_version_fails_cleanly(env):
    m = env.manager
    r = m.rollback()
    assert not r.ok and "önceki" in (r.reason or "")
    m.install("2.5.2")
    m.activate("2.5.2")
    assert not m.rollback().ok  # nothing before it


def test_atomic_pointer_survives_corrupt_state_file(env):
    m = env.manager
    m.install("2.5.2")
    m.activate("2.5.2")
    m.layout.state_file.write_text("{ not json")
    st = m.status()  # unreadable state is treated as empty, never a crash
    assert st.active is None
    assert m.activate("2.5.2").ok  # and can be rebuilt


def test_update_rule_newest_passing_wins_and_failures_are_quarantined(env):
    env.smoke_results["2.5.3"] = False  # newest fails, next passes
    r = env.manager.update()
    assert r.ok and r.active == "2.5.2"
    assert [a["version"] for a in r.attempts] == ["2.5.3", "2.5.2"]
    assert r.attempts[0]["ok"] is False and r.attempts[1]["ok"] is True
    env.smoke_calls.clear()
    r2 = env.manager.update()  # 2.5.3 is quarantined now: not retried; nothing newer remains
    assert r2.ok and r2.active == "2.5.2" and env.smoke_calls == []
    c = env.manager.check_latest()
    assert c.latest.version == "2.5.2" and not c.update_available


def test_update_with_everything_failing_changes_nothing(env):
    env.manager.install("2.5.1")
    env.manager.activate("2.5.1")
    env.smoke_results.update({"2.5.3": False, "2.5.2": False})
    r = env.manager.update()
    assert not r.ok and r.active == "2.5.1"


def test_offline_update_reports_instead_of_raising(tmp_path):
    def boom():
        from cadai_core.slicer._http import NetworkUnavailable

        raise NetworkUnavailable("no network")

    m = SlicerManager(tmp_path, platform="win-x64", releases_json=boom)
    r = m.update()
    assert not r.ok and "no network" in (r.error or "")


def test_backend_needs_an_active_version(tmp_path):
    from cadai_core.slicer.manager import NoActiveSlicer

    with pytest.raises(NoActiveSlicer):
        SlicerManager(tmp_path).backend()
