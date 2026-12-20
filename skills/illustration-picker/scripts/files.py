"""Files of a project: read and written inside one folder only, never through a link.

A project can come from elsewhere (a download, a git clone, which creates links). A file name
read in it, or a link placed in it, must not make the tool read or write anywhere else.
"""

from __future__ import annotations

import os
import re
import stat
from pathlib import Path

MAX_READ = 64 * 1024 * 1024  # bytes; no file of a project is larger, an image included


class FileRefused(OSError):
    """A file the tool does not read or write. code says why: outside, not_plain, too_large."""

    def __init__(self, code: str, path: Path | str) -> None:
        super().__init__("%s: %s" % (code, path))
        self.code = code
        self.path = Path(path)


def inside(folder: Path | str, name: str, flat: bool = False, root: Path | str | None = None) -> Path | None:
    """The path of name in folder, or None when it would leave root (folder by default): "..",
    an absolute path, a drive, a network path, or a link, of the file or of any folder between
    root and it. flat refuses any sub-folder in name."""
    name = str(name or "")
    if not name or "\x00" in name or re.match(r"^([\\/]|[A-Za-z]:)", name) or (flat and re.search(r"[\\/]", name)):
        return None
    root = os.path.abspath(root or folder)
    lexical = os.path.normpath(os.path.join(os.path.abspath(folder), name))
    rel = os.path.relpath(lexical, root)
    if rel == "." or rel == ".." or rel.startswith(".." + os.sep) or os.path.isabs(rel):
        return None
    if os.path.normcase(os.path.realpath(lexical)) != os.path.normcase(os.path.join(os.path.realpath(root), rel)):
        return None
    return Path(lexical)


def _checked(path: Path | str, root: Path | str) -> Path:
    path = Path(path)
    if inside(path.parent, path.name, flat=True, root=root) is None:
        raise FileRefused("outside", path)
    return path


def read_file(path: Path | str, root: Path | str, limit: int = MAX_READ) -> bytes:
    """The bytes of a plain file inside root (not a link, a device nor a pipe), limit at most."""
    path = _checked(path, root)
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise FileRefused("not_plain", path)
        data = f.read(limit + 1)
    if len(data) > limit:
        raise FileRefused("too_large", path)
    return data


def write_file(path: Path | str, data: bytes | str, root: Path | str) -> None:
    """Write a whole file inside root, never through a link, and replace it in one step: a
    half-written file is never left behind."""
    path = _checked(path, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(".%s.%d.tmp" % (path.name, os.getpid()))
    with open(tmp, "xb") as f:
        f.write(data.encode("utf-8") if isinstance(data, str) else data)
    os.replace(tmp, path)


def slug(name: str) -> str:
    """File-safe form of a name: every character but letters, digits, ".", "_" and "-" is "-"."""
    return re.sub(r"[^A-Za-z0-9._-]", "-", name.strip())


def relative_to(path: Path | str, base: Path | str) -> str | None:
    """path relative to base, with "/", or None when it is not under base (another drive too)."""
    try:
        rel = os.path.relpath(os.path.abspath(path), os.path.abspath(base))
    except ValueError:
        return None
    return None if rel == ".." or rel.startswith(".." + os.sep) or os.path.isabs(rel) else rel.replace(os.sep, "/")
