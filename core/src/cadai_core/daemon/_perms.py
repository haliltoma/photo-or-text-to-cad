"""Owner-only files: ``0600`` on POSIX, an ACL with the current user alone on Windows.

On Windows ``os.chmod`` cannot express this (the mode is only the read-only bit), so the file's
ACL is rewritten with ``icacls``: inheritance removed, full control for the current user only.
Files live under the user's profile (``%APPDATA%``) anyway; the ACL makes the token file
unreadable to other local accounts even if the profile were shared. Limits: administrators and
SYSTEM can still take ownership; the ACL is set on the temp file before the atomic replace,
so there is no window with the default ACL.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path


def _user() -> str:
    name = os.environ.get("USERNAME", "")
    domain = os.environ.get("USERDOMAIN", "")
    return f"{domain}\\{name}" if domain and name else name


def _icacls(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["icacls", *args],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def make_owner_only(path: str | Path) -> None:
    """Best effort on Windows (a failure leaves the user-profile location as the only guard)."""
    if os.name != "nt":
        os.chmod(path, 0o600)
        return
    user = _user()
    if user:
        _icacls(str(path), "/inheritance:r", "/grant:r", f"{user}:(F)")


def is_owner_only(path: str | Path) -> bool:
    """POSIX: mode is exactly 0600. Windows: exactly one principal has an ACE."""
    if os.name != "nt":
        return (os.stat(path).st_mode & 0o777) == 0o600
    principals = re.findall(r"(\S+):\(", _icacls(str(path)).stdout.replace(str(path), ""))
    me = os.environ.get("USERNAME", "").lower()
    return len(principals) == 1 and bool(me) and principals[0].lower().endswith(me)


def describe_acl(path: str | Path) -> str:
    """Raw ACL text, for test failure messages."""
    if os.name != "nt":
        return oct(os.stat(path).st_mode & 0o777)
    return f"{_icacls(str(path)).stdout!r} USERNAME={os.environ.get('USERNAME')!r}"
