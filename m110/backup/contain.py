"""Containment for a restore: a manifest's file paths are **data read from the
backup destination** (a folder on a shared drive, an S3 bucket), not something
this process wrote, so the writer checks them before it joins one to the target
(readability audit R-BACKUP-PUBLISH-8; the F1/F9 lesson: guard at the writer).

`Path(target) / "/abs/x"` discards the target and `../x` walks out of it — the
zip-slip shape. A path M110 wrote is always a plain forward-slash relative path,
so anything else is refused, never "cleaned up".

The check is on the path's *text*, deliberately not on `resolve()`: a store may
legitimately keep `Images/` on another volume behind a symlink, and a restore
only ever writes regular files, so it cannot plant a link for a later entry to
follow. Qt-free, standard library only (`recovery.RESTORE_SCRIPT` carries its
own copy of the rule, since it must run without M110).
"""
from __future__ import annotations

import os
import re

_SHA256 = re.compile(r"[0-9a-f]{64}\Z")


def unsafe_rel(rel) -> bool:
    """True when `rel` is not a plain relative path that stays under the folder
    it is joined to: absolute, empty, or with an empty / `.` / `..` segment (and,
    on Windows, a drive or a backslash, which are separators there)."""
    if not isinstance(rel, str) or not rel or "\x00" in rel:
        return True
    segments = rel.split("/")
    if any(seg in ("", ".", "..") for seg in segments):
        return True
    if os.name == "nt" and any("\\" in seg or ":" in seg for seg in segments):
        return True
    return False


def split_safe(rels) -> tuple[list[str], list[str]]:
    """`(safe, refused)` — the paths a restore may write, and the ones it must
    report instead."""
    safe, refused = [], []
    for rel in rels:
        (refused if unsafe_rel(rel) else safe).append(rel)
    return safe, refused


def is_sha256(value) -> bool:
    """A pooled object's name is its lowercase hex SHA-256; anything else in a
    manifest would be joined into the object key as a path."""
    return isinstance(value, str) and bool(_SHA256.match(value))


__all__ = ["is_sha256", "split_safe", "unsafe_rel"]
