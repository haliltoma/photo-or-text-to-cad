"""What ``add_input`` accepts when it is given a local path (core/API.md, "Input files from the AI").

The path comes from the AI, so the daemon treats it as untrusted: only a short list of
extensions, only regular files up to a size limit, images are checked by content, and nothing
from credential or configuration directories, ``.env*`` paths or the daemon's own data
directory. Every rule is applied to the path as given AND to the real path after symbolic
links are resolved, so a link cannot smuggle a forbidden file in. Each refusal says what to
do instead.
"""

from __future__ import annotations

import os
import stat
from collections.abc import Callable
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

#: Directories below the user's home that hold credentials or configuration.
FORBIDDEN_HOME_DIRS: tuple[tuple[str, ...], ...] = (
    (".ssh",), (".aws",), (".gnupg",), (".config",), (".claude",), ("Library", "Keychains"),
)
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
    for home in homes:
        for parts in FORBIDDEN_HOME_DIRS:
            if _is_under(path, home.joinpath(*parts)):
                where = "/".join(parts)
                raise InputRejected(
                    f"invalid path: '{shown}' is in a credentials or configuration directory "
                    f"(~/{where}) and is not accepted as input",
                    f"field 'path'. Copy the file you mean to share to a normal folder first. "
                    f"{example}",
                )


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
) -> Path:
    """Validate ``raw`` for ``kind`` ("image" or "file"); returns the real path to copy from."""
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
