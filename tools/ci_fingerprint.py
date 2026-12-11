#!/usr/bin/env python3
"""What CI has to re-test for this tree: a fingerprint of the code and of the docs.

CI ran the whole suite (~7–10 min per Python) on every push, so a BUGS.md edit
pushed to a PR that had just gone green paid for the full suite again. This
fingerprints the checked-out tree in three tiers, by path:

* **notes** — engineering notes nothing reads (ROADMAP, DONE, BUGS, …): ignored.
* **docs**  — text the docs builder and its tests read (CHANGELOG, README,
  `docs/`, `site/`): their own hash. Changing only these runs the `docs`-marked
  tests (`pytest -m docs`), about a minute with the install.
* **code**  — everything else, **including any file not listed here**: a new file
  is code until someone decides otherwise, so a skip can only ever be too rare,
  never wrong.

`ci.yml` keys a cache marker on (Python, ISO week, code, docs) after a green run:
an exact match skips the tests, a match on code alone runs the docs tier, no
match runs the full suite. The week in the key gives identical code one full run
a week, so upstream dependency drift (an `mcp` release breaking the server, say)
still surfaces without a code change.

Stdlib only and reads the git index (`git ls-files -s`), so it needs no install
and no history: a shallow checkout is enough. Prints ``key=value`` lines for
``$GITHUB_OUTPUT``.
"""
from __future__ import annotations

import fnmatch
import hashlib
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

#: Engineering notes: no code, test, tool or build step reads these (they appear
#: only in comments and docstrings), so editing one can't change a test result.
NOTES = (
    "ROADMAP.md", "DONE.md", "BUGS.md", "TESTING.md", "TESTING-REMAINING.md",
    "DATA_MODEL.md", "UI_ROADMAP.md", "CLAUDE.md", "ANNOUNCE-BETA.md",
    "Features.md", "Why M110.md", "RELEASING.md", "CONTRIBUTING.md",
    "CODE_OF_CONDUCT.md", "SECURITY.md", "docs-archive/*",
)

#: Read by `tools/build_docs.py` (and so `tests/test_build_docs.py`, the `docs`
#: tier) or by the install (`pyproject.toml`'s ``readme``).
DOCS = ("CHANGELOG.md", "README.md", "docs/*", "site/*")


def tier(path: str) -> str:
    """``"notes"``, ``"docs"`` or ``"code"`` for a repo-relative POSIX path."""
    if any(fnmatch.fnmatchcase(path, g) for g in NOTES):
        return "notes"
    if any(fnmatch.fnmatchcase(path, g) for g in DOCS):
        return "docs"
    return "code"


def fingerprints(entries: list[tuple[str, str, str]]) -> dict[str, str]:
    """``{"code": hash, "docs": hash}`` over ``(mode, blob sha, path)`` index
    entries. Order-independent; a rename, a mode change (an executable bit) or
    new content changes the hash, a notes edit never does."""
    h = {"code": hashlib.sha256(), "docs": hashlib.sha256()}
    for mode, sha, path in sorted(entries, key=lambda e: e[2]):
        t = tier(path)
        if t != "notes":
            h[t].update(f"{mode} {sha} {path}\n".encode())
    return {k: v.hexdigest()[:24] for k, v in h.items()}


def index_entries(root: Path = ROOT) -> list[tuple[str, str, str]]:
    out = subprocess.run(["git", "ls-files", "-s", "-z"], cwd=root, check=True,
                         capture_output=True).stdout.decode()
    entries = []
    for rec in filter(None, out.split("\0")):
        meta, path = rec.split("\t", 1)
        mode, sha, _stage = meta.split()
        entries.append((mode, sha, path))
    return entries


def week(now: datetime | None = None) -> str:
    y, w, _d = (now or datetime.now(timezone.utc)).isocalendar()
    return f"{y}-W{w:02d}"


def main() -> int:
    fp = fingerprints(index_entries())
    print(f"code={fp['code']}")
    print(f"docs={fp['docs']}")
    print(f"week={week()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
