"""One TOML basic-string encoder for every hand-written store file.

The stores (`library.toml`, `goals.toml`, `pins.toml`, `devices.toml`,
`integration_goals.toml`, site profiles) are written as text, not through a TOML
library. Each used to carry its own quoter that escaped only ``\\`` and ``"``; a
newline or other control character in a value then produced a file `tomllib`
rejects, and the tolerant loaders read that as *empty* (R-LIBRARY-01).

`write_store` is the one whole-file writer for those stores: it refuses to rewrite
a file that exists but won't parse (`StoreFileUnreadable`), since the data handed
to it came from a reader that saw that file as empty (R-X-5/R-X-9). Qt-free.
"""
from __future__ import annotations

import os
import tempfile
import tomllib
from pathlib import Path

_SHORT = {"\b": "\\b", "\t": "\\t", "\n": "\\n", "\f": "\\f", "\r": "\\r",
          '"': '\\"', "\\": "\\\\"}


def basic_string(s) -> str:
    """`s` as a quoted TOML basic string that `tomllib` reads back unchanged:
    backslash, quote and the short escapes, other C0 controls and DEL as
    ``\\uXXXX``."""
    out = []
    for ch in str(s):
        if ch in _SHORT:
            out.append(_SHORT[ch])
        elif ch < " " or ch == "\x7f":
            out.append(f"\\u{ord(ch):04X}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


class StoreFileUnreadable(ValueError):
    """A hand-written TOML store file exists but couldn't be read or parsed, so it
    must not be rewritten: its tolerant reader saw it as empty, and a whole-file
    write built from that would drop everything in it. The message is user-facing;
    ``path`` is the file, for a Reveal button."""

    def __init__(self, message: str, path=None):
        super().__init__(message)
        self.path = path


def unreadable(path, exc) -> StoreFileUnreadable:
    """The `StoreFileUnreadable` for `path`, with the reason and the way out."""
    return StoreFileUnreadable(
        f"Couldn't read {Path(path).name} ({path}): {exc}. Nothing was changed; "
        "fix or remove the file and try again.", path)


def check_rewritable(path) -> None:
    """Raise `StoreFileUnreadable` if `path` exists but isn't readable TOML.
    An absent file is fine (the write creates it)."""
    path = Path(path)
    try:
        with open(path, "rb") as f:
            tomllib.load(f)
    except FileNotFoundError:
        return
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise unreadable(path, exc) from exc


def write_store(path, text: str) -> None:
    """Rewrite store file `path` whole with `text` — refusing, writing nothing, if
    the file there now can't be parsed (`check_rewritable`), and landing by temp
    file + `os.replace` so a crash or a concurrent reader never sees half a file."""
    path = Path(path)
    check_rewritable(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        mode = path.stat().st_mode & 0o777          # keep the file's permissions
    except FileNotFoundError:
        mode = 0o644                                # mkstemp's own 0600 is too tight
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
