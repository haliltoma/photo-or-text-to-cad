"""Managed slicer: the app downloads, tests and activates OrcaSlicer itself.

Rule: the active version is the NEWEST STABLE release that PASSED the smoke test on this
machine. Everything else (a newer release that fails, a version known to be broken, the user's
own install) is installed or listed but never becomes active. A failed activation leaves the
previous active version in place and records why.
"""

from __future__ import annotations

import os
import plistlib
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ._http import DownloadError, Http, NetworkUnavailable, sha256_file
from ._util import LockBusy, atomic_write_json, file_lock, now_iso, read_json
from .layout import ENGINE, Layout, SlicerInstall, default_home
from .orca import OrcaSlicerBackend
from .profile_source import ProfileSourceError, ensure_profiles
from .profiles import ProfileLibrary
from .releases import (
    PLATFORMS_TESTED,
    RELEASES_URL,
    Release,
    parse_releases,
    platform_key,
    version_key,
)
from .smoke import SmokeResult, run_smoke

#: Versions that must never be activated, with the reason. 2.4.2: the CLI resolves ``inherits``
#: wrongly and silently (exit code 0; nozzle 200 C instead of 220 C, volumetric limit 2 instead
#: of 12 mm3/s). Verified by the smoke test on this project (see slicer/README.md).
KNOWN_BAD: dict[str, str] = {
    "2.4.2": "CLI sessizce yanlış kalıtım çözüyor (çıkış kodu 0; 220 °C yerine 200 °C, "
    "12 yerine 2 mm³/s)",
}
HISTORY_LIMIT = 200
EXTERNAL_PREFIX = "ext-"


class SlicerManagerError(RuntimeError):
    pass


class KnownBadVersion(SlicerManagerError):
    pass


class InstallError(SlicerManagerError):
    pass


class ChecksumMismatch(InstallError):
    pass


class InstallBusy(SlicerManagerError):
    """Another install/activation is running."""


class NoActiveSlicer(SlicerManagerError):
    pass


# ---------------------------------------------------------------------- persisted state
class _M(BaseModel):
    model_config = ConfigDict(extra="ignore")


class SmokeRecord(_M):
    version: str
    at: str
    ok: bool
    result: SmokeResult


class Rejection(_M):
    at: str
    profile_tag: str
    reasons: list[str]


class ExternalRecord(_M):
    path: str
    version: str


class State(_M):
    active: str | None = None
    previous: str | None = None
    smoke: dict[str, SmokeRecord] = Field(default_factory=dict)
    #: Versions that failed the smoke test here (in addition to the static KNOWN_BAD).
    rejected: dict[str, Rejection] = Field(default_factory=dict)
    externals: dict[str, ExternalRecord] = Field(default_factory=dict)
    last_activation_error: dict[str, Any] | None = None
    history: list[dict[str, Any]] = Field(default_factory=list)


# ---------------------------------------------------------------------- public result types
class ReleaseInfo(_M):
    version: str
    tag: str
    published_at: str
    asset: str | None
    size: int = 0
    #: "published" (GitHub digest) or "none" (trust-on-first-use will apply).
    digest: str
    installed: bool = False
    known_bad: str | None = None


class UpdateCheck(_M):
    platform: str
    #: False on every platform except the one this was exercised on.
    platform_tested: bool
    active: str | None
    latest: ReleaseInfo | None
    update_available: bool
    candidates: list[ReleaseInfo] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class InstallResult(_M):
    version: str
    path: str
    already_installed: bool = False
    #: "published" | "tofu-first" | "tofu-match": how the download's integrity was established.
    verification: str
    sha256: str
    warnings: list[str] = Field(default_factory=list)


class ActivationResult(_M):
    ok: bool
    active: str | None
    previous: str | None = None
    reason: str | None = None
    golden_warnings: list[str] = Field(default_factory=list)


class InstalledInfo(_M):
    version: str
    kind: str
    path: str
    verification: str | None = None
    sha256: str | None = None
    smoke_ok: bool | None = None
    smoke_at: str | None = None
    known_bad: str | None = None


class SlicerStatus(_M):
    engine: str = ENGINE
    platform: str
    platform_tested: bool
    active: str | None
    previous: str | None
    installed: list[InstalledInfo]
    last_smoke: SmokeRecord | None = None
    known_bad: dict[str, str]
    last_activation_error: dict[str, Any] | None = None
    warnings: list[str] = Field(default_factory=list)


class UpdateResult(_M):
    ok: bool
    active: str | None
    attempts: list[dict[str, Any]] = Field(default_factory=list)
    error: str | None = None


SmokeRunner = Callable[[SlicerInstall, SmokeResult | None], SmokeResult]


class SlicerManager:
    def __init__(
        self,
        home: Path | None = None,
        *,
        http: Http | None = None,
        platform: str | None = None,
        releases_json: Callable[[], list[dict[str, Any]]] | None = None,
        smoke_runner: SmokeRunner | None = None,
        profile_tag_for: Callable[[str], str] | None = None,
    ):
        self.layout = Layout(Path(home) if home else default_home())
        self.http = http or Http(self.layout.cache)
        self.platform = platform or platform_key()
        self._releases_json = releases_json or (lambda: self.http.get_json(RELEASES_URL))
        self._smoke_runner = smoke_runner or self._default_smoke
        self._tag_for = profile_tag_for or (lambda v: f"v{v}")
        self._libraries: dict[str, ProfileLibrary] = {}

    # ================================================================== state
    def _read_state(self) -> State:
        try:
            return State.model_validate(read_json(self.layout.state_file))
        except (OSError, ValueError):
            return State()

    def _update_state(self, mutate: Callable[[State], Any]) -> Any:
        with file_lock(self.layout.slicers / ".state.lock", wait_s=30):
            st = self._read_state()
            out = mutate(st)
            st.history = st.history[-HISTORY_LIMIT:]
            atomic_write_json(self.layout.state_file, st.model_dump(mode="json"))
            return out

    @staticmethod
    def _event(st: State, event: str, version: str | None, **detail: Any) -> None:
        st.history.append({"at": now_iso(), "event": event, "version": version, **detail})

    def known_bad(self) -> dict[str, str]:
        """Static list plus versions that failed the smoke test on this machine."""
        bad = dict(KNOWN_BAD)
        for v, r in self._read_state().rejected.items():
            bad.setdefault(v, "duman testinde kaldı: " + "; ".join(r.reasons[:2]))
        return bad

    # ================================================================== releases
    def releases(self) -> list[Release]:
        return parse_releases(self._releases_json(), self.platform)

    def _info(self, r: Release, bad: dict[str, str]) -> ReleaseInfo:
        return ReleaseInfo(
            version=r.version,
            tag=r.tag,
            published_at=r.published_at,
            asset=r.asset.name if r.asset else None,
            size=r.asset.size if r.asset else 0,
            digest="published" if r.asset and r.asset.sha256 else "none",
            installed=(self.layout.version_dir(r.version) / "install.json").exists(),
            known_bad=bad.get(r.version),
        )

    def check_latest(self) -> UpdateCheck:
        """Newest stable release that has a file for this platform and is not known bad."""
        bad = self.known_bad()
        st = self._read_state()
        rels = [r for r in self.releases() if r.asset]
        usable = [r for r in rels if r.version not in bad]
        notes = []
        if self.platform not in PLATFORMS_TESTED:
            notes.append(f"{self.platform} üzerinde kurulum ve duman testi denenmedi")
        if rels and rels[0].version in bad:
            notes.append(f"en yeni sürüm {rels[0].version} bilinen kötü: {bad[rels[0].version]}")
        newer = [
            r
            for r in usable
            if st.active is None
            or version_key(r.version) > version_key(st.active)
            or not _is_version(st.active)
        ]
        latest = usable[0] if usable else None
        return UpdateCheck(
            platform=self.platform,
            platform_tested=self.platform in PLATFORMS_TESTED,
            active=st.active,
            latest=self._info(latest, bad) if latest else None,
            update_available=bool(newer),
            candidates=[self._info(r, bad) for r in newer],
            notes=notes,
        )

    # ================================================================== install
    def install(self, version: str = "latest", *, force: bool = False) -> InstallResult:
        """Download (resumable), verify size and sha256, unpack. One install at a time."""
        try:
            with file_lock(self.layout.lock_file, wait_s=0):
                return self._install_locked(version, force)
        except LockBusy as e:
            raise InstallBusy("başka bir kurulum veya etkinleştirme sürüyor") from e

    def _find_release(self, version: str) -> Release:
        rels = [r for r in self.releases() if r.asset]
        bad = self.known_bad()
        if version == "latest":
            for r in rels:
                if r.version not in bad:
                    return r
            raise InstallError("bu platform için kurulabilir kararlı sürüm yok")
        v = version.lstrip("v")
        for r in rels:
            if r.version == v:
                return r
        raise InstallError(
            f"kararlı sürüm {v} son 30 yayın içinde yok (veya bu platform için dosyası yok)"
        )

    def _install_locked(self, version: str, force: bool) -> InstallResult:
        rel = self._find_release(version)
        bad = self.known_bad()
        if rel.version in bad and not force:
            raise KnownBadVersion(f"{rel.version} bilinen kötü sürüm: {bad[rel.version]}")
        assert rel.asset is not None
        final = self.layout.version_dir(rel.version)
        meta_p = final / "install.json"
        if meta_p.exists():
            meta = read_json(meta_p)
            return InstallResult(
                version=rel.version,
                path=str(final),
                already_installed=True,
                verification=meta.get("verification", "?"),
                sha256=meta.get("sha256", ""),
                warnings=list(meta.get("warnings", [])),
            )
        file, sha, mode, warnings = self._fetch_asset(rel)
        self.layout.engine_dir.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix=f".tmp-{rel.version}-", dir=self.layout.engine_dir))
        try:
            extra = _extract(rel.asset.kind, file, tmp)
            binary = find_binary(tmp)
            if binary is None:
                raise InstallError(
                    f"{file.name} içinde OrcaSlicer çalıştırılabilir dosyası bulunamadı"
                )
            meta = {
                "version": rel.version,
                "tag": rel.tag,
                "asset": rel.asset.name,
                "url": rel.asset.url,
                "size": rel.asset.size,
                "sha256": sha,
                "verification": mode,
                "installed_at": now_iso(),
                "platform": self.platform,
                "binary": str(binary.relative_to(tmp)),
                "profile_tag": self._tag_for(rel.version),
                "warnings": warnings,
                **extra,
            }
            atomic_write_json(tmp / "install.json", meta)
            if final.exists():
                shutil.rmtree(final)
            os.replace(tmp, final)  # a version directory is either complete or absent
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
        self._update_state(lambda st: self._event(st, "installed", rel.version, verification=mode))
        return InstallResult(
            version=rel.version, path=str(final), verification=mode, sha256=sha, warnings=warnings
        )

    def _fetch_asset(self, rel: Release) -> tuple[Path, str, str, list[str]]:
        asset = rel.asset
        assert asset is not None
        dest = self.layout.downloads / asset.name
        warnings: list[str] = []
        if dest.exists():
            try:
                return (dest, *self._verify_file(dest, asset), warnings)  # type: ignore[return-value]
            except ChecksumMismatch:
                pass  # damaged cache entry was removed; fetch again
        try:
            self.http.download(asset.url, dest, expected_size=asset.size or None)
        except (DownloadError, NetworkUnavailable) as e:
            raise InstallError(str(e)) from e
        sha, mode = self._verify_file(dest, asset)
        if mode == "tofu-first":
            warnings.append(
                "GitHub bu dosya için sha256 özeti yayımlamamış: özet ilk kullanımda kaydedildi "
                "(güvenme-ilk-kullanım); sonraki indirmeler bununla karşılaştırılır"
            )
        return dest, sha, mode, warnings

    def _verify_file(self, path: Path, asset: Any) -> tuple[str, str]:
        """Size and hash. A mismatch deletes the file and raises."""
        size = path.stat().st_size
        if asset.size and size != asset.size:
            path.unlink(missing_ok=True)
            raise ChecksumMismatch(
                f"{asset.name}: boyut {size}, beklenen {asset.size}; dosya silindi"
            )
        got = sha256_file(path)
        tofu_p = self.layout.slicers / "checksums.json"
        tofu = read_json(tofu_p) if tofu_p.exists() else {}
        if asset.sha256:
            if got != asset.sha256:
                path.unlink(missing_ok=True)
                raise ChecksumMismatch(
                    f"{asset.name}: sha256 uyuşmuyor, beklenen {asset.sha256}, gelen {got}; dosya silindi"
                )
            return got, "published"
        prev = tofu.get(asset.name)
        if prev:
            if prev["sha256"] != got:
                path.unlink(missing_ok=True)
                raise ChecksumMismatch(f"{asset.name}: ilk görülen özetle uyuşmuyor; dosya silindi")
            return got, "tofu-match"
        tofu[asset.name] = {"sha256": got, "first_seen": now_iso()}
        atomic_write_json(tofu_p, tofu)
        return got, "tofu-first"

    # ================================================================== external slicers
    def find_external(self) -> list[Path]:
        """The user's own OrcaSlicer, where the platform usually puts it. Nothing is run."""
        home = Path.home()
        cands: list[Path] = []
        if sys.platform == "darwin":
            cands = [Path("/Applications/OrcaSlicer.app"), home / "Applications/OrcaSlicer.app"]
        elif sys.platform == "win32":
            for env in ("ProgramFiles", "LOCALAPPDATA"):
                if os.environ.get(env):
                    cands.append(Path(os.environ[env]) / "OrcaSlicer")
        else:
            cands = [
                Path("/usr/bin/orca-slicer"),
                Path("/opt/OrcaSlicer"),
                home / "Applications/OrcaSlicer.AppImage",
            ]
        return [c for c in cands if c.exists()]

    def add_external(self, path: Path) -> str:
        """Register the user's own slicer; it is usable only after it passes the smoke test."""
        p = Path(path).expanduser()
        binary = find_binary(p) if p.is_dir() else (p if p.is_file() else None)
        if binary is None:
            raise SlicerManagerError(f"OrcaSlicer çalıştırılabilir dosyası bulunamadı: {p}")
        version = _binary_version(binary)
        if not version:
            raise SlicerManagerError(f"sürüm okunamadı: {binary}")
        ident = f"{EXTERNAL_PREFIX}{version}"
        self._update_state(
            lambda st: st.externals.__setitem__(
                ident, ExternalRecord(path=str(binary), version=version)
            )
        )
        return ident

    # ================================================================== resolve an install
    def resolve_install(self, version: str) -> SlicerInstall:
        st = self._read_state()
        if version in st.externals:
            ex = st.externals[version]
            return SlicerInstall(ex.version, Path(ex.path), Path(ex.path).parent, "external", None)
        d = self.layout.version_dir(version)
        meta_p = d / "install.json"
        if not meta_p.exists():
            raise SlicerManagerError(f"kurulu sürüm yok: {version}")
        meta = read_json(meta_p)
        binary = d / meta["binary"]
        if not binary.exists():
            raise SlicerManagerError(f"{version} kurulumu bozuk: {binary} yok")
        return SlicerInstall(
            meta["version"], binary, d, "managed", meta.get("profile_tag") or self._tag_for(version)
        )

    def library(self, tag: str) -> ProfileLibrary:
        """System profiles of ``tag`` (downloaded once), plus the user's profiles."""
        lib = self._libraries.get(tag)
        if lib is None:
            root = ensure_profiles(self.layout.profiles, self.layout.downloads, tag, self.http)
            lib = ProfileLibrary(root, tag, self.layout.user_profiles)
            self._libraries[tag] = lib
        return lib

    def _tag_for_install(self, inst: SlicerInstall) -> str:
        if inst.profile_tag:
            return inst.profile_tag
        st = self._read_state()
        if st.active and st.active in (st.smoke or {}):
            return st.smoke[st.active].result.profile_tag
        existing = (
            sorted(
                (p.name for p in self.layout.profiles.glob("v*") if p.is_dir()),
                key=lambda t: version_key(t),
                reverse=True,
            )
            if self.layout.profiles.is_dir()
            else []
        )
        if existing:
            return existing[0]
        raise SlicerManagerError(
            "harici slicer için eşleşecek profil etiketi yok: önce bir sürüm kurun"
        )

    def backend(self, version: str | None = None) -> OrcaSlicerBackend:
        """A backend bound to ``version`` (default: the active one) and its system profiles."""
        v = version or self._read_state().active
        if not v:
            raise NoActiveSlicer("etkin slicer yok: önce install + activate")
        inst = self.resolve_install(v)
        return OrcaSlicerBackend(inst, self.library(self._tag_for_install(inst)))

    # ================================================================== smoke
    def _default_smoke(self, inst: SlicerInstall, previous: SmokeResult | None) -> SmokeResult:
        library = self.library(self._tag_for_install(inst))
        return run_smoke(inst, library, previous=previous)

    def smoke(self, version: str) -> SmokeResult:
        """Run the smoke test for an installed (or external) version and record the outcome. A
        failure puts a managed version on the rejected list; an infrastructure problem
        (profiles unavailable) records nothing and raises."""
        inst = self.resolve_install(version)
        st = self._read_state()
        prev = (
            st.smoke.get(st.active).result
            if st.active and st.active != version and st.active in st.smoke
            else None
        )
        try:
            result = self._smoke_runner(inst, prev)
        except (ProfileSourceError, NetworkUnavailable) as e:
            raise SlicerManagerError(f"duman testi çalıştırılamadı: {e}") from e

        def record(s: State) -> None:
            s.smoke[version] = SmokeRecord(
                version=version, at=result.at, ok=result.ok, result=result
            )
            if result.ok:
                s.rejected.pop(version, None)
                self._event(s, "smoke-passed", version, golden_warnings=len(result.golden_warnings))
            else:
                reasons = result.failures()[:12]
                if inst.kind == "managed":
                    s.rejected[version] = Rejection(
                        at=result.at, profile_tag=result.profile_tag, reasons=reasons
                    )
                self._event(s, "smoke-failed", version, reasons=reasons[:6])

        self._update_state(record)
        return result

    # ================================================================== activate / rollback
    def activate(self, version: str) -> ActivationResult:
        try:
            with file_lock(self.layout.lock_file, wait_s=0):
                return self._activate_locked(version)
        except LockBusy as e:
            raise InstallBusy("başka bir kurulum veya etkinleştirme sürüyor") from e

    def _fail(self, version: str, reason: str) -> ActivationResult:
        def rec(s: State) -> ActivationResult:
            s.last_activation_error = {"version": version, "at": now_iso(), "reason": reason}
            self._event(s, "activation-failed", version, reason=reason)
            return ActivationResult(ok=False, active=s.active, previous=s.previous, reason=reason)

        return self._update_state(rec)

    def _activate_locked(self, version: str) -> ActivationResult:
        static_bad = KNOWN_BAD.get(version.removeprefix(EXTERNAL_PREFIX))
        if static_bad:
            return self._fail(version, f"bilinen kötü sürüm: {static_bad}")
        try:
            self.resolve_install(version)
        except SlicerManagerError as e:
            return self._fail(version, str(e))
        st = self._read_state()
        if st.active == version:
            return ActivationResult(ok=True, active=version, previous=st.previous)
        rec = st.smoke.get(version)
        if rec is None or not rec.ok:
            try:
                result = self.smoke(version)
            except SlicerManagerError as e:
                return self._fail(version, str(e))
            if not result.ok:
                return self._fail(
                    version, "duman testi geçmedi: " + "; ".join(result.failures()[:4])
                )
            warnings = result.golden_warnings
        else:
            warnings = rec.result.golden_warnings

        def switch(s: State) -> ActivationResult:
            if s.active != version:
                s.previous, s.active = s.active, version
            s.last_activation_error = None
            self._event(s, "activated", version, previous=s.previous)
            return ActivationResult(
                ok=True, active=s.active, previous=s.previous, golden_warnings=list(warnings)
            )

        return self._update_state(switch)

    def rollback(self) -> ActivationResult:
        """Make the previously active version active again (it passed its smoke test then)."""
        try:
            with file_lock(self.layout.lock_file, wait_s=0):
                st = self._read_state()
                prev = st.previous
                if not prev:
                    return self._fail("-", "geri dönülecek önceki sürüm yok")
                if KNOWN_BAD.get(prev.removeprefix(EXTERNAL_PREFIX)):
                    return self._fail(prev, "önceki sürüm bilinen kötü listesinde")
                try:
                    self.resolve_install(prev)
                except SlicerManagerError as e:
                    return self._fail(prev, str(e))

                def swap(s: State) -> ActivationResult:
                    s.active, s.previous = prev, s.active
                    s.last_activation_error = None
                    self._event(s, "rolled-back", prev, previous=s.previous)
                    return ActivationResult(ok=True, active=s.active, previous=s.previous)

                return self._update_state(swap)
        except LockBusy as e:
            raise InstallBusy("başka bir kurulum veya etkinleştirme sürüyor") from e

    # ================================================================== update (the rule)
    def update(self, max_candidates: int = 3) -> UpdateResult:
        """Newest stable release that passes the smoke test becomes active; a newer one that
        fails is quarantined and the next older candidate (still newer than the active one) is
        tried. The active version never changes unless something passed."""
        try:
            check = self.check_latest()
        except NetworkUnavailable as e:
            return UpdateResult(ok=False, active=self._read_state().active, error=str(e))
        attempts: list[dict[str, Any]] = []
        for cand in check.candidates[:max_candidates]:
            if cand.known_bad:
                continue
            entry: dict[str, Any] = {"version": cand.version}
            attempts.append(entry)
            try:
                inst = self.install(cand.version)
                entry["verification"] = inst.verification
                act = self.activate(cand.version)
            except SlicerManagerError as e:
                entry["error"] = str(e)
                continue
            entry["ok"] = act.ok
            if act.ok:
                return UpdateResult(ok=True, active=act.active, attempts=attempts)
            entry["error"] = act.reason
        st = self._read_state()
        return UpdateResult(
            ok=not check.candidates,
            active=st.active,
            attempts=attempts,
            error=None if not check.candidates else "hiçbir aday duman testini geçemedi",
        )

    # ================================================================== status
    def status(self) -> SlicerStatus:
        st = self._read_state()
        bad = self.known_bad()
        installed: list[InstalledInfo] = []
        warnings: list[str] = []
        if self.layout.engine_dir.is_dir():
            for d in sorted(self.layout.engine_dir.iterdir(), key=lambda p: p.name):
                meta_p = d / "install.json"
                if not meta_p.exists():
                    continue
                meta = read_json(meta_p)
                rec = st.smoke.get(d.name)
                installed.append(
                    InstalledInfo(
                        version=d.name,
                        kind="managed",
                        path=str(d),
                        verification=meta.get("verification"),
                        sha256=meta.get("sha256"),
                        smoke_ok=rec.ok if rec else None,
                        smoke_at=rec.at if rec else None,
                        known_bad=bad.get(d.name),
                    )
                )
                if meta.get("verification") == "tofu-first":
                    warnings.append(
                        f"{d.name}: yayımlanmış sha256 yok, bütünlük güvenme-ilk-kullanım ile kaydedildi"
                    )
        for ident, ex in st.externals.items():
            rec = st.smoke.get(ident)
            installed.append(
                InstalledInfo(
                    version=ident,
                    kind="external",
                    path=ex.path,
                    smoke_ok=rec.ok if rec else None,
                    smoke_at=rec.at if rec else None,
                    known_bad=bad.get(ex.version),
                )
            )
        return SlicerStatus(
            platform=self.platform,
            platform_tested=self.platform in PLATFORMS_TESTED,
            active=st.active,
            previous=st.previous,
            installed=installed,
            last_smoke=st.smoke.get(st.active) if st.active else None,
            known_bad=bad,
            last_activation_error=st.last_activation_error,
            warnings=warnings,
        )


# ---------------------------------------------------------------------- helpers
def _is_version(s: str) -> bool:
    return bool(re.fullmatch(r"\d+\.\d+\.\d+", s))


def find_binary(root: Path) -> Path | None:
    """The OrcaSlicer executable inside an unpacked release (or a user's install)."""
    if root.is_file():
        return root
    if root.suffix == ".app":
        cand = root / "Contents" / "MacOS" / "OrcaSlicer"
        return cand if cand.exists() else None
    patterns = (
        "*.app/Contents/MacOS/OrcaSlicer",  # macOS
        "**/orca-slicer.exe",
        "**/OrcaSlicer.exe",  # Windows portable zip (untested)
        "squashfs-root/AppRun",
        "**/AppRun",  # Linux AppImage extracted (untested)
        "orca-slicer",
        "bin/orca-slicer",
    )
    for pat in patterns:
        hits = sorted(root.glob(pat))
        if hits:
            return hits[0]
    return None


def _binary_version(binary: Path) -> str | None:
    plist = binary.parent.parent / "Info.plist"
    if plist.exists():
        with open(plist, "rb") as f:
            v = plistlib.load(f).get("CFBundleShortVersionString")
        if v:
            return str(v)
    try:  # the CLI's first help line is "OrcaSlicer-<version>:"; run in a scratch dir (it logs to cwd)
        with tempfile.TemporaryDirectory(prefix="orca-ver-") as scratch:
            out = subprocess.run(
                [str(binary), "--datadir", scratch, "--help"],
                capture_output=True,
                text=True,
                timeout=30,
                stdin=subprocess.DEVNULL,
                check=False,
                cwd=scratch,
            ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(r"OrcaSlicer-(\d+\.\d+\.\d+)", out)
    return m.group(1) if m else None


def _run(cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=False, **kw)


def _extract(kind: str, file: Path, dest: Path) -> dict[str, Any]:
    if kind == "dmg":
        return _extract_dmg(file, dest)
    if kind == "zip":
        return _extract_zip(file, dest)
    if kind == "appimage":
        return _extract_appimage(file, dest)
    raise InstallError(f"bu dosya türü otomatik kurulamaz: {kind}")


def _extract_dmg(dmg: Path, dest: Path) -> dict[str, Any]:
    """Mount read-only (no Finder, no auto-open), copy the .app with ditto, always detach."""
    if sys.platform != "darwin":
        raise InstallError("DMG yalnızca macOS'ta açılır")
    info: dict[str, Any] = {}
    with tempfile.TemporaryDirectory(prefix="orca-mnt-") as mp:
        r = _run(
            [
                "hdiutil",
                "attach",
                "-readonly",
                "-nobrowse",
                "-noautoopen",
                "-mountpoint",
                mp,
                str(dmg),
            ],
            stdin=subprocess.DEVNULL,
        )
        if r.returncode != 0:
            raise InstallError(f"hdiutil attach başarısız: {r.stderr.strip()}")
        try:
            apps = sorted(Path(mp).glob("*.app"))
            if not apps:
                raise InstallError(f"{dmg.name} içinde .app yok")
            target = dest / apps[0].name
            c = _run(["ditto", str(apps[0]), str(target)])
            if c.returncode != 0:
                raise InstallError(f"ditto başarısız: {c.stderr.strip()}")
        finally:
            d = _run(["hdiutil", "detach", mp])
            if d.returncode != 0:
                _run(["hdiutil", "detach", "-force", mp])
    # A browser download carries a quarantine flag; ours does not, but clear it either way so
    # Gatekeeper never blocks a managed copy on first run.
    info["quarantine_was_set"] = (
        _run(["xattr", "-p", "com.apple.quarantine", str(target)]).returncode == 0
    )
    _run(["xattr", "-dr", "com.apple.quarantine", str(target)])
    cs = _run(["codesign", "--verify", "--deep", "--strict", str(target)])
    info["codesign_verify"] = "ok" if cs.returncode == 0 else cs.stderr.strip()[:300]
    sp = _run(["spctl", "--assess", "--type", "execute", "-vv", str(target)])
    info["spctl_assess"] = (sp.stderr or sp.stdout).strip().replace("\n", " | ")[:300]
    info["app"] = target.name
    return info


def _extract_zip(zpath: Path, dest: Path) -> dict[str, Any]:
    with zipfile.ZipFile(zpath) as z:
        for m in z.namelist():  # zip-slip guard
            if Path(m).is_absolute() or ".." in Path(m).parts:
                raise InstallError(f"zip içinde güvensiz yol: {m}")
        z.extractall(dest)
    return {}


def _extract_appimage(path: Path, dest: Path) -> dict[str, Any]:
    target = dest / path.name
    shutil.copy2(path, target)
    target.chmod(target.stat().st_mode | stat.S_IXUSR)
    # `--appimage-extract` unpacks to ./squashfs-root without needing FUSE.
    r = _run([str(target), "--appimage-extract"], cwd=dest)
    if r.returncode != 0:
        raise InstallError(f"appimage açılamadı: {r.stderr.strip()}")
    return {"appimage": target.name}
