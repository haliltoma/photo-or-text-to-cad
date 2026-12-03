"""File handling for the PARENT process around directories a sandboxed worker could write.

Rule: the parent never trusts a path the sandbox could write to. Everything it reads or
creates there goes through these helpers:

* reads open with ``O_NOFOLLOW | O_NONBLOCK`` and then ``fstat`` the descriptor: only a
  regular file (no link, FIFO, device, directory), with a single hard link and a bounded
  size, is accepted. ``O_NONBLOCK`` means a FIFO can never block the parent.
* writes into such directories use ``O_CREAT | O_EXCL | O_NOFOLLOW`` after an ``lstat``
  proved the name is free, so an existing link is never followed.
* directory contents are audited against a fixed allow-list of names.

All helpers are called only while no sandboxed process of that run is alive (the process
group is killed before the supervisor returns), so there is no check/use race with the worker.
"""

from __future__ import annotations

import os
import shutil
import stat
from collections.abc import Collection
from pathlib import Path

_CHUNK = 1 << 20
# Windows has no O_NOFOLLOW / O_NONBLOCK / O_CLOEXEC: links are rejected by an explicit lstat
# (symlinks, junctions and any other reparse point), FIFOs do not exist, handles are made
# non-inheritable with O_NOINHERIT, and O_BINARY stops the CRT from translating line ends.
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_NONBLOCK = getattr(os, "O_NONBLOCK", 0)
_CLOEXEC = getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOINHERIT", 0)
_BINARY = getattr(os, "O_BINARY", 0)
_REPARSE = 0x400  # FILE_ATTRIBUTE_REPARSE_POINT


def _entry_stat(entry: os.DirEntry) -> os.stat_result:
    """``DirEntry.stat`` leaves ``st_nlink`` at 0 on Windows; ask the file system itself."""
    return os.lstat(entry.path) if os.name == "nt" else entry.stat(follow_symlinks=False)


def _reject_link(path: str | Path) -> None:
    """Raise :class:`UnsafeFile` if ``path`` itself is a link (what O_NOFOLLOW does on POSIX)."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        raise
    except OSError as exc:
        raise UnsafeFile(f"cannot stat {os.path.basename(path)!r}: {exc.strerror}") from exc
    if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & _REPARSE:
        raise UnsafeFile(f"{os.path.basename(path)!r} is a link")


class UnsafeFile(OSError):
    """A path the sandbox could influence is not what the parent expects."""


def _open_regular(path: str | Path, max_bytes: int, *, single_link: bool) -> int:
    flags = os.O_RDONLY | _NOFOLLOW | _NONBLOCK | _CLOEXEC | _BINARY
    _reject_link(path)
    try:
        fd = os.open(path, flags)
    except FileNotFoundError:
        raise
    except OSError as exc:  # ELOOP for a symlink, EACCES ...
        raise UnsafeFile(f"cannot open {os.path.basename(path)!r} safely: {exc.strerror}") from exc
    try:
        st = os.fstat(fd)
        name = os.path.basename(path)
        if not stat.S_ISREG(st.st_mode):
            raise UnsafeFile(f"{name!r} is not a regular file")
        if single_link and st.st_nlink != 1:
            raise UnsafeFile(f"{name!r} has {st.st_nlink} hard links")
        if st.st_size > max_bytes:
            raise UnsafeFile(f"{name!r} is {st.st_size} bytes, over the {max_bytes} byte limit")
    except BaseException:
        os.close(fd)
        raise
    return fd


def read_regular_bytes(path: str | Path, max_bytes: int, *, single_link: bool = True) -> bytes:
    """Contents of a regular file of at most ``max_bytes``; raises :class:`UnsafeFile`."""
    fd = _open_regular(path, max_bytes, single_link=single_link)
    with os.fdopen(fd, "rb") as f:
        data = f.read(max_bytes + 1)
    if len(data) > max_bytes:  # grew while reading
        raise UnsafeFile(f"{os.path.basename(path)!r} is over the {max_bytes} byte limit")
    return data


def write_new_file(path: str | Path, data: bytes, mode: int = 0o600) -> None:
    """Create ``path`` (which must not exist, not even as a dangling link) and fill it."""
    try:
        os.lstat(path)
    except FileNotFoundError:
        pass
    else:
        raise UnsafeFile(f"{os.path.basename(path)!r} already exists")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW | _CLOEXEC | _BINARY
    fd = os.open(path, flags, mode)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


def copy_regular_file(
    src: str | Path, dst: str | Path, max_bytes: int, *, single_link: bool = True
) -> None:
    """Copy a regular file to a NEW path (same safety rules as above)."""
    fd = _open_regular(src, max_bytes, single_link=single_link)
    with os.fdopen(fd, "rb") as fin:
        try:
            os.lstat(dst)
        except FileNotFoundError:
            pass
        else:
            raise UnsafeFile(f"{os.path.basename(dst)!r} already exists")
        out_fd = os.open(
            dst,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW | _CLOEXEC | _BINARY,
            0o600,
        )
        copied = 0
        with os.fdopen(out_fd, "wb") as fout:
            while chunk := fin.read(_CHUNK):
                copied += len(chunk)
                if copied > max_bytes:
                    raise UnsafeFile(f"{os.path.basename(src)!r} is over the byte limit")
                fout.write(chunk)


def deliver_file(src: str | Path, dst: Path, max_bytes: int, magic: bytes) -> None:
    """Move a worker-made file (checked, magic number included) to the caller's ``dst``.

    ``dst`` is replaced atomically; if ``dst`` is a link, the link itself is replaced, the
    target is never touched.
    """
    head = read_regular_bytes(src, max_bytes)
    if not head.startswith(magic):
        raise UnsafeFile(f"{os.path.basename(src)!r} does not look like a {magic!r} file")
    tmp = dst.with_name(f".{dst.name}.{os.getpid()}.{os.urandom(4).hex()}.tmp")
    try:
        write_new_file(tmp, head, 0o644)
        os.replace(tmp, dst)
    finally:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass


def audit_dir(directory: Path, allowed: Collection[str], max_file_bytes: int) -> dict[str, int]:
    """Check every entry of ``directory``; return ``{name: size}``.

    Anything but a regular, single-link file with an allowed name and a bounded size is
    rejected (symlink, FIFO, device, socket, directory, other name, oversized).
    """
    found: dict[str, int] = {}
    with os.scandir(directory) as it:
        for e in it:
            st = _entry_stat(e)
            if e.name not in allowed:
                raise UnsafeFile(f"unexpected entry {e.name!r} in the output directory")
            if getattr(st, "st_file_attributes", 0) & _REPARSE or not stat.S_ISREG(st.st_mode):
                kind = "a link" if stat.S_ISLNK(st.st_mode) else "not a regular file"
                raise UnsafeFile(f"output {e.name!r} is {kind}")
            if st.st_nlink != 1:
                raise UnsafeFile(f"output {e.name!r} has {st.st_nlink} hard links")
            if st.st_size > max_file_bytes:
                raise UnsafeFile(
                    f"output {e.name!r} is {st.st_size} bytes, over the {max_file_bytes} byte limit"
                )
            found[e.name] = st.st_size
    return found


def purge_dir(directory: Path) -> None:
    """Remove everything inside ``directory`` without following links (best effort)."""
    try:
        with os.scandir(directory) as it:
            entries = list(it)
    except OSError:
        return
    for e in entries:
        try:
            if e.is_dir(follow_symlinks=False):
                shutil.rmtree(e.path, ignore_errors=True)
            else:
                os.unlink(e.path)
        except OSError:
            pass


def prepare_out_dir(directory: Path, known: Collection[str]) -> None:
    """Make ``directory`` an empty, real directory, or raise :class:`UnsafeFile`.

    Created if missing. If it exists it must be a real directory (not a link) holding
    nothing but regular files whose names are in ``known`` (the previous build's own
    outputs); those are removed. Anything else makes the call fail and is left untouched.
    """
    try:
        st = os.lstat(directory)
    except FileNotFoundError:
        directory.mkdir(parents=True, exist_ok=True)
        st = os.lstat(directory)
    if not stat.S_ISDIR(st.st_mode):
        raise UnsafeFile(f"output directory {str(directory)!r} is not a real directory (link?)")
    with os.scandir(directory) as it:
        entries = list(it)
    for e in entries:
        est = _entry_stat(e)
        if e.name not in known or not stat.S_ISREG(est.st_mode) or est.st_nlink != 1:
            raise UnsafeFile(
                f"output directory is not empty: {e.name!r} is not a leftover of a previous "
                "build; pass an empty directory"
            )
    for e in entries:
        os.unlink(e.path)
