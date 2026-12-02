"""Fetch the readable system-profile JSON of an OrcaSlicer git tag.

The release bundles of 2.5.x carry only a binary cache (``*.opc``), so the JSON comes from the
tag's source archive. Only ``resources/profiles/<Vendor>.json`` and the ``machine`` /
``process`` / ``filament`` JSON files are kept (about 90 MB of the 130 MB archive is images).
The archive hash and the commit recorded in its header are stored next to the profiles;
GitHub publishes no digest for source archives, so this is trust-on-first-use over HTTPS.
"""

from __future__ import annotations

import re
import shutil
import tarfile
import tempfile
from pathlib import Path

from ._http import Http, sha256_file
from ._util import atomic_write_json, file_lock, now_iso

REPO = "OrcaSlicer/OrcaSlicer"
ARCHIVE_URL = "https://codeload.github.com/" + REPO + "/tar.gz/refs/tags/{tag}"
COMPLETE = ".cadai-complete.json"
_KEEP = re.compile(
    r"^[^/]+/resources/profiles/(?P<rel>[^/]+\.json|[^/]+/(?:machine|process|filament)/.+\.json)$"
)


class ProfileSourceError(RuntimeError):
    pass


def profiles_root(profiles_dir: Path, tag: str) -> Path:
    return profiles_dir / tag


def is_complete(root: Path) -> bool:
    return (root / COMPLETE).exists()


def ensure_profiles(profiles_dir: Path, downloads_dir: Path, tag: str, http: Http) -> Path:
    """Return the profile root for ``tag``, downloading and extracting it once."""
    root = profiles_root(profiles_dir, tag)
    if is_complete(root):
        return root
    with file_lock(profiles_dir / f".{tag}.lock", wait_s=600):
        if is_complete(root):
            return root
        archive = downloads_dir / f"OrcaSlicer-{tag}-source.tar.gz"
        try:
            if not archive.exists():
                http.download(ARCHIVE_URL.format(tag=tag), archive)
        except Exception as e:
            raise ProfileSourceError(f"{tag} profilleri indirilemedi: {e}") from e
        sha = sha256_file(archive)
        tmp = Path(tempfile.mkdtemp(prefix=f".{tag}-", dir=profiles_dir))
        try:
            commit = _extract(archive, tmp)
            atomic_write_json(
                tmp / COMPLETE,
                {
                    "tag": tag,
                    "archive_sha256": sha,
                    "commit": commit,
                    "verification": "trust-on-first-use (no published digest for source archives)",
                    "extracted_at": now_iso(),
                },
            )
            if root.exists():
                shutil.rmtree(root)
            tmp.rename(root)
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)
            archive.unlink(missing_ok=True)  # a damaged archive must not be reused
            raise
        archive.unlink(missing_ok=True)
        return root


def _extract(archive: Path, dest: Path) -> str | None:
    n = 0
    commit = None
    try:
        with tarfile.open(archive, "r|gz") as tf:
            commit = (tf.pax_headers or {}).get("comment")
            for member in tf:
                if not member.isfile():
                    continue
                m = _KEEP.match(member.name)
                if not m or ".." in Path(member.name).parts:
                    continue
                target = dest / m["rel"]
                target.parent.mkdir(parents=True, exist_ok=True)
                src = tf.extractfile(member)
                if src is None:
                    continue
                with open(target, "wb") as out:
                    shutil.copyfileobj(src, out)
                n += 1
    except (tarfile.TarError, OSError, EOFError) as e:
        raise ProfileSourceError(f"profil arşivi bozuk: {e}") from e
    if n < 100:
        raise ProfileSourceError(f"profil arşivinde yalnızca {n} dosya bulundu")
    return commit
