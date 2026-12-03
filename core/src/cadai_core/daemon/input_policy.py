"""What ``add_input`` accepts when it is given a local path (core/API.md, "Input files from the AI").

Two callers, two rules. The AI (the MCP client) is untrusted: it may name files only inside the
user's own document folders (Desktop, Documents, Downloads, Pictures and their equivalents on
the platform) and the folders the user allowed in the app; anything else is refused with the
hint to drag the file into the app. The user's own files (added by the app, after a drag and
drop or a file dialog) need no folder: that is their choice.

For BOTH, these never pass: any hidden component (a name starting with a dot) below the home
directory, ``Library`` (macOS) and ``AppData`` (Windows), ``.env*`` names, the daemon's own data
directory; only a short list of extensions, only regular files up to a size limit, images by
content. Every rule is applied to the path as given AND to the real path after symbolic links
are resolved, so a link cannot smuggle a forbidden file in or lead out of an allowed folder.
Each refusal says what to do instead.
"""

from __future__ import annotations

import os
import re
import stat
import sys
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path, PurePath

DEFAULT_INPUT_MAX_BYTES = 200 << 20
COPY_CHUNK = 1 << 20

IMAGE_SUFFIXES: tuple[str, ...] = (
    ".png", ".jpg", ".jpeg", ".webp", ".heic", ".gif", ".bmp", ".tif", ".tiff",
)
FILE_SUFFIXES: tuple[str, ...] = (
    ".stl", ".step", ".stp", ".3mf", ".obj", ".ply", ".glb", ".dxf", ".svg", ".pdf",
    ".txt", ".md", ".json", ".csv",
)

#: Below the user's home these top-level folders hold other programs' data and credentials (the
#: dot-names are covered by the hidden-component rule).
SYSTEM_HOME_DIRS: tuple[str, ...] = ("library", "appdata")
#: The user's own document folders, below the home (or a OneDrive folder): what the AI may read.
DOCUMENT_DIRS: tuple[str, ...] = ("Desktop", "Documents", "Downloads", "Pictures")
_XDG_KEYS = {
    "XDG_DESKTOP_DIR": "Desktop",
    "XDG_DOCUMENTS_DIR": "Documents",
    "XDG_DOWNLOAD_DIR": "Downloads",
    "XDG_PICTURES_DIR": "Pictures",
}
MAX_ALLOWED_FOLDERS = 20
_HEIF_BRANDS = frozenset({
    b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"hevm", b"hevs", b"mif1", b"msf1",
})


class InputRejected(Exception):
    """The path is not acceptable; ``message`` says why and ``hint`` what to do instead."""

    def __init__(self, message: str, hint: str) -> None:
        super().__init__(message)
        self.message, self.hint = message, hint


def _fold(parts: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(p.casefold() for p in parts)


def _is_under(path: PurePath, directory: PurePath) -> bool:
    d = _fold(directory.parts)
    return len(path.parts) >= len(d) and _fold(path.parts[: len(d)]) == d


def _homes(home: Path | None) -> list[Path]:
    base = home if home is not None else Path.home()
    seen: list[Path] = [base]
    try:
        resolved = base.resolve()
    except (OSError, RuntimeError):
        resolved = base
    if resolved != base:
        seen.append(resolved)
    return seen


def _hidden_below_home(path: Path, homes: list[Path]) -> tuple[str, str] | None:
    """``(home-relative path of the first offending part, why)`` for a path below a home
    directory that has a hidden component (a dot-name) or starts in Library / AppData."""
    for home in homes:
        if not _is_under(path, home) or len(path.parts) <= len(home.parts):
            continue
        rel = path.parts[len(home.parts) :]
        if rel[0].casefold() in SYSTEM_HOME_DIRS:
            return rel[0], "holds other programs' data and credentials"
        for i, part in enumerate(rel):
            if part.startswith("."):
                return "/".join(rel[: i + 1]), "is a hidden folder or file"
    return None


def _check_location(
    path: Path, shown: str, data_dir: Path, homes: list[Path], example: str
) -> None:
    """Refuse a forbidden place; ``path`` is either the path as given or its real path."""
    for part in path.parts:
        if part.casefold().startswith(".env"):
            raise InputRejected(
                f"invalid path: '{shown}' has a path component starting with '.env' "
                "(environment and secret files are not accepted)",
                f"field 'path'. Copy the file you mean to share to a folder without '.env' in "
                f"its path first. {example}",
            )
    if _is_under(path, data_dir):
        raise InputRejected(
            "invalid path: files inside the daemon data directory cannot be added as inputs",
            f"field 'path'. Give the original file outside the data directory. {example}",
        )
    hidden = _hidden_below_home(path, homes)
    if hidden is not None:
        where, why = hidden
        raise InputRejected(
            f"invalid path: '{shown}' is in a credentials or configuration directory "
            f"(~/{where}, {why}) and is not accepted as input",
            f"field 'path'. Copy the file you mean to share to a normal folder (Documents, "
            f"Desktop) first. {example}",
        )


def _xdg_dirs(home: Path) -> list[Path]:
    """The folders named in ``~/.config/user-dirs.dirs`` (Linux), read by the daemon itself."""
    out: list[Path] = []
    try:
        text = (home / ".config" / "user-dirs.dirs").read_text(encoding="utf-8")
    except OSError:
        return out
    for line in text.splitlines():
        key, _, value = line.partition("=")
        if key.strip() in _XDG_KEYS:
            raw = value.strip().strip('"').replace("$HOME", str(home))
            if os.path.isabs(raw):
                out.append(Path(raw))
    return out


def default_input_roots(home: Path | None = None, platform: str | None = None) -> list[Path]:
    """The user's document folders: what the AI may name without the user's say-so.
    ``platform`` (``sys.platform`` by default) adds the Linux XDG folders and, on Windows, the
    folders a OneDrive sync moved the documents to."""
    platform = platform or sys.platform
    base = home if home is not None else Path.home()
    bases = [base]
    if platform.startswith("win"):
        try:
            bases += sorted(p for p in base.glob("OneDrive*") if p.is_dir())
        except OSError:
            pass
    roots = [b / name for b in bases for name in DOCUMENT_DIRS]
    if platform.startswith("linux"):
        roots += _xdg_dirs(base)
    return roots


def check_allowed_folder(
    raw: str, *, data_dir: Path, home: Path | None = None
) -> Path:
    """Validate one folder the user adds to "allowed folders" (the app's setting): an existing
    directory, not the filesystem root or the home itself (too wide), not hidden, not Library,
    not the data directory. Returns its real path."""
    example = '{"folders": ["/Users/me/Projects/parts"]}'
    if "\0" in raw or not os.path.isabs(raw) or ".." in Path(raw).parts:
        raise InputRejected("invalid folder: must be an absolute path without '..'", example)
    homes = _homes(home)
    given = Path(os.path.normpath(raw))
    try:
        real = given.resolve(strict=True)
    except (OSError, RuntimeError):
        raise InputRejected("invalid folder: no such folder", example) from None
    if not real.is_dir():
        raise InputRejected("invalid folder: not a directory", example)
    if real.parent == real or any(real == h or real == h.resolve() for h in homes):
        raise InputRejected(
            "invalid folder: the filesystem root and the home folder are too wide",
            "allow one project or documents folder instead",
        )
    for p in (given, real):
        _check_location(p, raw, data_dir, homes, example)
    return real


def _safe_exists(path: Path) -> bool:
    try:
        return path.exists()
    except OSError:
        return False


def _inside(path: Path, roots: Iterable[Path]) -> bool:
    return any(_is_under(path, r) for r in roots)


#: Text that reads like a credential: a key block, a field with a secret's name, a well-known
#: token shape. Data, so a test can pin each; a part description has none of them.
_Q = r"""["']?"""  # an optional quote around a field name
_SECRET_FIELD = "|".join(
    (
        rf"{_Q}\b(?:(?:access|refresh|id|auth|api|bearer|session|oauth)[_-]?)?token{_Q}\s*[:=]",
        rf"{_Q}\bapi[_-]?key{_Q}\s*[:=]",
        rf"{_Q}\b(?:client[_-]?)?secret(?:[_-]?key)?{_Q}\s*[:=]",
        rf"{_Q}\bpass(?:word|wd){_Q}\s*[:=]",
        rf"{_Q}\bprivate[_-]?key{_Q}\s*[:=]",
        rf"{_Q}\b(?:aws[_-]?)?(?:secret|access)[_-]?(?:access[_-]?)?key(?:[_-]?id)?{_Q}\s*[:=]",
        r"""["']auths["']\s*:""",
        r"""["']credentials?["']\s*:""",
    )
)
_TOKEN_SHAPE = (
    r"AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|sk-[A-Za-z0-9_-]{20,}"
    r"|xox[baprs]-[A-Za-z0-9-]{10,}|eyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,}\."
)
SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private key block", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY")),
    ("secret field", re.compile(_SECRET_FIELD, re.IGNORECASE)),
    ("token shape", re.compile(rf"\b(?:{_TOKEN_SHAPE})")),
)
TEXT_SUFFIXES = (".json", ".txt", ".md", ".csv")


def secret_in_text(data: bytes) -> str | None:
    """Name of the kind of secret ``data`` (text) openly contains, or None."""
    text = data.decode("utf-8", errors="replace")
    for name, rx in SECRET_PATTERNS:
        if rx.search(text):
            return name
    return None


def _image_matches(suffix: str, head: bytes) -> bool:
    """Does the start of the file really look like the image type its extension claims?"""
    if suffix == ".png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if suffix in (".jpg", ".jpeg"):
        return head.startswith(b"\xff\xd8\xff")
    if suffix == ".gif":
        return head.startswith((b"GIF87a", b"GIF89a"))
    if suffix == ".bmp":
        return head.startswith(b"BM") and len(head) >= 14
    if suffix in (".tif", ".tiff"):
        return head.startswith((b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"))
    if suffix == ".webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    if suffix == ".heic":
        return head[4:8] == b"ftyp" and head[8:12] in _HEIF_BRANDS
    return False


def check_input_path(
    raw: str,
    kind: str,
    *,
    data_dir: Path,
    max_bytes: int = DEFAULT_INPUT_MAX_BYTES,
    home: Path | None = None,
    from_ai: bool = True,
    extra_roots: Sequence[Path] = (),
    platform: str | None = None,
) -> Path:
    """Validate ``raw`` for ``kind`` ("image" or "file"); returns the real path to copy from.

    ``from_ai`` (the default: the safe side) limits the path to the user's document folders and
    ``extra_roots`` (the folders the user allowed). ``from_ai=False`` is the user's own pick."""
    example = (
        '{"kind": "image", "path": "/Users/me/photo.png"}' if kind == "image"
        else '{"kind": "file", "path": "/Users/me/part.step"}'
    )
    if "\0" in raw or not os.path.isabs(raw):
        raise InputRejected("invalid path: must be an absolute local path",
                            f"field 'path'. Example: {example}")
    if ".." in Path(raw).parts:
        raise InputRejected("invalid path: '..' is not allowed",
                            f"field 'path'. Give the full path without '..'. {example}")
    homes = _homes(home)
    as_given = Path(os.path.normpath(raw))
    _check_location(as_given, raw, data_dir, homes, example)  # before touching the disk
    try:
        resolved = as_given.resolve(strict=True)
    except (OSError, RuntimeError):
        raise InputRejected("invalid path: no such file",
                            f"field 'path'. Check the spelling and that the file exists. "
                            f"{example}") from None
    if resolved != as_given:
        _check_location(resolved, raw, data_dir, homes, example)  # where a link really leads
    if from_ai:
        roots = [*default_input_roots(home, platform), *extra_roots]
        real_roots = [r.resolve() for r in roots if _safe_exists(r)]
        if not (_inside(as_given, roots) or _inside(as_given, real_roots)) or not _inside(
            resolved, real_roots
        ):
            raise InputRejected(
                f"invalid path: '{raw}' is not in one of the user's document folders "
                f"({', '.join(DOCUMENT_DIRS)}) or a folder they allowed",
                "field 'path'. Ask the user to drag the file into the app window, or to allow "
                f"its folder in the app's settings (allowed folders). {example}",
            )

    suffix = resolved.suffix.lower()
    images, files = ", ".join(IMAGE_SUFFIXES), ", ".join(FILE_SUFFIXES)
    if kind == "image":
        if suffix not in IMAGE_SUFFIXES:
            use = " Use kind 'file' for this file." if suffix in FILE_SUFFIXES else ""
            raise InputRejected(
                f"invalid path: extension '{suffix}' is not an image type for kind 'image'",
                f"field 'path'. Image extensions: {images}.{use}",
            )
    elif suffix not in FILE_SUFFIXES:
        use = " Use kind 'image' for this file." if suffix in IMAGE_SUFFIXES else ""
        raise InputRejected(
            f"invalid path: extension '{suffix}' is not accepted for kind 'file'",
            f"field 'path'. Allowed file extensions: {files}.{use} Convert or rename if needed.",
        )

    try:
        info = resolved.stat()
    except OSError:
        raise InputRejected("invalid path: no such file", f"field 'path'. {example}") from None
    if not stat.S_ISREG(info.st_mode):
        raise InputRejected("invalid path: not a regular file",
                            f"field 'path'. Give a file, not a folder or device. {example}")
    if info.st_size > max_bytes:
        raise InputRejected(
            "invalid path: file too large",
            f"field 'path'. Limit is {max_bytes} bytes ({max_bytes >> 20} MiB); "
            "export a smaller or decimated version.",
        )
    if kind == "image":
        try:
            fd = os.open(resolved, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
            with os.fdopen(fd, "rb") as f:
                head = f.read(16)
        except OSError:
            raise InputRejected("invalid path: the file cannot be read",
                                f"field 'path'. {example}") from None
        if not _image_matches(suffix, head):
            raise InputRejected(
                f"invalid path: the content of '{resolved.name}' is not a {suffix[1:].upper()} "
                "image",
                "field 'path'. The file's content must match its extension; re-export it as a "
                "real image or use kind 'file' if it is not one.",
            )
    return resolved


def copy_input_file(
    source: Path, target: Path, max_bytes: int, progress: Callable[[int], None] | None = None
) -> int:
    """Copy ``source`` to ``target``, at most ``max_bytes``; a file that is not a regular file
    or that grew past the limit since it was checked is refused. Returns the bytes copied."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        if os.name == "nt":  # no O_NOFOLLOW there: refuse symlinks, junctions, any reparse point
            st = os.lstat(source)
            if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400:
                raise OSError("link")
        fd = os.open(source, flags)
    except OSError:
        raise InputRejected("invalid path: the file cannot be read",
                            "field 'path'. It may have been moved; give the path again.") from None
    with os.fdopen(fd, "rb") as src:
        if not stat.S_ISREG(os.fstat(src.fileno()).st_mode):
            raise InputRejected("invalid path: not a regular file",
                                "field 'path'. Give a file, not a folder or device.")
        total = 0
        with target.open("wb") as dst:
            while chunk := src.read(COPY_CHUNK):
                total += len(chunk)
                if total > max_bytes:
                    raise InputRejected(
                        "invalid path: file too large",
                        f"field 'path'. Limit is {max_bytes} bytes ({max_bytes >> 20} MiB).")
                dst.write(chunk)
                if progress is not None:
                    progress(total)
    return total
