"""One TOML basic-string encoder for every hand-written store file.

The stores (`library.toml`, `goals.toml`, `pins.toml`, `devices.toml`,
`integration_goals.toml`, site profiles) are written as text, not through a TOML
library. Each used to carry its own quoter that escaped only ``\\`` and ``"``; a
newline or other control character in a value then produced a file `tomllib`
rejects, and the tolerant loaders read that as *empty* (R-LIBRARY-01). Qt-free.
"""
from __future__ import annotations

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
