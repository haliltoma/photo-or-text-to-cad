"""Download, verify and unpack an OrcaSlicer release into slicers/<version>/."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import stat
import subprocess
import tempfile
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .github import Asset, Release, find_release, platform_key
from .httpcache import USER_AGENT, offline
from .paths import downloads_dir, home  # noqa
from .state import now


class ChecksumMismatch(RuntimeError):
    pass


class InstallError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------- integrity ----------

def _tofu_path() -> Path:
    return home() / "checksums.json"


def _tofu_load() -> dict:
    p = _tofu_path()
    return json.loads(p.read_text()) if p.exists() else {}


def _tofu_record(name: str, sha: str) -> None:
    d = _tofu_load()
    d[name] = {"sha256": sha, "first_seen": now()}
    _tofu_path().parent.mkdir(parents=True, exist_ok=True)
    tmp = _tofu_path().with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=2, sort_keys=True))
    os.replace(tmp, _tofu_path())


def expected_hash(asset: Asset) -> tuple[str | None, str]:
    """Returns (expected sha256 or None, mode). Modes:
    published  - the release API publishes a digest; it is authoritative.
    tofu-match - no published digest, but we saw this file name before; must equal that hash.
    tofu-first - no published digest and never seen: accept, record the hash, flag it."""
    if asset.sha256:
        return asset.sha256, "published"
    prev = _tofu_load().get(asset.name)
    if prev:
        return prev["sha256"], "tofu-match"
    return None, "tofu-first"


def verify(path: Path, asset: Asset) -> str:
    """Hash `path`; raise ChecksumMismatch (and delete the file) on mismatch. Returns mode."""
    want, mode = expected_hash(asset)
    got = sha256_file(path)
    if want is not None and got != want:
        path.unlink(missing_ok=True)
        raise ChecksumMismatch(
            f"{asset.name}: sha256 mismatch ({mode}): expected {want}, got {got}; file deleted")
    if mode == "tofu-first":
        _tofu_record(asset.name, got)
    return mode


def download(asset: Asset) -> tuple[Path, str, str]:
    """Download (or reuse a verified cached copy). Returns (path, sha256, verification mode)."""
    downloads_dir().mkdir(parents=True, exist_ok=True)
    dest = downloads_dir() / asset.name
    if dest.exists():
        try:
            mode = verify(dest, asset)
            return dest, sha256_file(dest), mode
        except ChecksumMismatch:
            pass  # corrupt cache entry was deleted; fetch again
    if offline():
        raise InstallError(f"offline and {asset.name} is not in the download cache")
    part = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(asset.url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as f:
            shutil.copyfileobj(r, f, 1 << 20)
    except (urllib.error.URLError, OSError) as e:
        part.unlink(missing_ok=True)
        raise InstallError(f"download failed: {e}") from e
    try:
        mode = verify(part, asset)
    except ChecksumMismatch:
        raise  # verify() already deleted the bad file
    os.replace(part, dest)
    return dest, sha256_file(dest), mode


# ---------- unpack per platform ----------

def _run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def extract_dmg(dmg: Path, dest: Path) -> dict:
    """Mount read-only (no Finder, no auto-open), copy the .app with ditto, always detach."""
    info: dict = {}
    with tempfile.TemporaryDirectory(prefix="orca-mnt-") as mp:
        r = _run(["hdiutil", "attach", "-readonly", "-nobrowse", "-noautoopen",
                  "-mountpoint", mp, str(dmg)], stdin=subprocess.DEVNULL)
        if r.returncode != 0:
            raise InstallError(f"hdiutil attach failed: {r.stderr.strip()}")
        try:
            apps = sorted(Path(mp).glob("*.app"))
            if not apps:
                raise InstallError(f"no .app inside {dmg.name}")
            target = dest / apps[0].name
            c = _run(["ditto", str(apps[0]), str(target)])
            if c.returncode != 0:
                raise InstallError(f"ditto failed: {c.stderr.strip()}")
        finally:
            d = _run(["hdiutil", "detach", mp])
            if d.returncode != 0:
                _run(["hdiutil", "detach", "-force", mp])
    # A file fetched by urllib/curl carries no quarantine flag, but a browser download does;
    # strip it so a managed copy is never blocked by Gatekeeper's first-run prompt.
    q = _run(["xattr", "-p", "com.apple.quarantine", str(target)])
    info["quarantine_was_set"] = q.returncode == 0
    _run(["xattr", "-dr", "com.apple.quarantine", str(target)])
    cs = _run(["codesign", "--verify", "--deep", "--strict", str(target)])
    info["codesign_verify"] = "ok" if cs.returncode == 0 else cs.stderr.strip()[:300]
    sp = _run(["spctl", "--assess", "--type", "execute", "-vv", str(target)])
    info["spctl_assess"] = (sp.stderr or sp.stdout).strip().replace("\n", " | ")[:300]
    info["app"] = target.name
    return info


def extract_zip(zpath: Path, dest: Path) -> dict:  # Windows: untested on this machine
    with zipfile.ZipFile(zpath) as z:
        for m in z.namelist():  # zip-slip guard
            if Path(m).is_absolute() or ".." in Path(m).parts:
                raise InstallError(f"unsafe path in zip: {m}")
        z.extractall(dest)
    return {}


def extract_appimage(path: Path, dest: Path) -> dict:  # Linux: untested on this machine
    target = dest / path.name
    shutil.copy2(path, target)
    target.chmod(target.stat().st_mode | stat.S_IXUSR)
    # `--appimage-extract` unpacks to ./squashfs-root without needing FUSE.
    r = _run([str(target), "--appimage-extract"], cwd=dest)
    if r.returncode != 0:
        raise InstallError(f"appimage extract failed: {r.stderr.strip()}")
    return {"appimage": target.name}


# ---------- orchestration ----------

@dataclass
class Installed:
    version: str
    path: Path
    meta: dict


def install(version: str, release: Release | None = None) -> Installed:
    plat = platform_key()
    rel = release or find_release(version, plat)
    final = home() / rel.version
    if (final / "install.json").exists():
        return Installed(rel.version, final, json.loads((final / "install.json").read_text()))
    assert rel.asset is not None
    file, sha, mode = download(rel.asset)
    home().mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=f".tmp-{rel.version}-", dir=home()))
    try:
        if plat.startswith("mac"):
            extra = extract_dmg(file, tmp)
        elif plat.startswith("win"):
            extra = extract_zip(file, tmp)
        else:
            extra = extract_appimage(file, tmp)
        meta = {"version": rel.version, "tag": rel.tag, "asset": rel.asset.name, "url": rel.asset.url,
                "sha256": sha, "verification": mode, "installed_at": now(),
                "platform": plat, "machine": platform.machine(), **extra}
        (tmp / "install.json").write_text(json.dumps(meta, indent=2))
        if final.exists():
            shutil.rmtree(final)
        os.replace(tmp, final)  # atomic publish: a version dir either is complete or absent
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return Installed(rel.version, final, meta)
