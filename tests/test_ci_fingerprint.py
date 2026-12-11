"""`tools/ci_fingerprint.py`: CI's skip decision. A wrong tier silently skips
tests, so the lists are guarded here, not just the arithmetic."""
import io
import re
import sys
import tokenize
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import ci_fingerprint as cf  # noqa: E402


@pytest.mark.parametrize("path, want", [
    ("BUGS.md", "notes"), ("DONE.md", "notes"), ("Why M110.md", "notes"),
    ("docs-archive/sync-perf-2026-12/REPORT.md", "notes"),
    ("CHANGELOG.md", "docs"), ("README.md", "docs"), ("docs/processing.md", "docs"),
    ("site/docs/v1/index.html", "docs"),
    ("m110/build_derived.py", "code"), ("tests/test_x.py", "code"),
    (".github/workflows/ci.yml", "code"), ("pyproject.toml", "code"),
    ("tests/MANUAL_TEST_TEMPLATE.md", "code"),     # not listed → code
    ("m110/README.md", "code"), ("NEW_NOTES.md", "code"),
])
def test_tier(path, want):
    assert cf.tier(path) == want


BASE = [("100644", "a" * 40, "m110/x.py"), ("100644", "b" * 40, "CHANGELOG.md"),
        ("100644", "c" * 40, "BUGS.md")]


def _swap(entries, path, **kw):
    out = []
    for mode, sha, p in entries:
        if p == path:
            mode, sha = kw.get("mode", mode), kw.get("sha", sha)
        out.append((mode, sha, p))
    return out


def test_a_notes_edit_changes_nothing_a_docs_edit_only_docs():
    base = cf.fingerprints(BASE)
    assert cf.fingerprints(_swap(BASE, "BUGS.md", sha="d" * 40)) == base
    assert cf.fingerprints(BASE + [("100644", "e" * 40, "DONE.md")]) == base
    docs = cf.fingerprints(_swap(BASE, "CHANGELOG.md", sha="d" * 40))
    assert docs["code"] == base["code"] and docs["docs"] != base["docs"]


def test_content_mode_rename_and_new_files_change_the_code_hash():
    base = cf.fingerprints(BASE)["code"]
    assert cf.fingerprints(_swap(BASE, "m110/x.py", sha="d" * 40))["code"] != base
    assert cf.fingerprints(_swap(BASE, "m110/x.py", mode="100755"))["code"] != base
    renamed = [(m, s, "m110/y.py" if p == "m110/x.py" else p) for m, s, p in BASE]
    assert cf.fingerprints(renamed)["code"] != base
    assert cf.fingerprints(BASE + [("100644", "f" * 40, "tools/new.py")])["code"] != base


def test_order_independent():
    assert cf.fingerprints(BASE) == cf.fingerprints(list(reversed(BASE)))


def test_the_real_index_is_read():
    entries = cf.index_entries()
    paths = {p for _m, _s, p in entries}
    assert "tools/ci_fingerprint.py" in paths and "BUGS.md" in paths
    fp = cf.fingerprints(entries)
    assert re.fullmatch(r"[0-9a-f]{24}", fp["code"]) and fp["code"] != fp["docs"]


def test_week():
    assert cf.week(datetime(2026, 12, 31, tzinfo=timezone.utc)) == "2026-W53"
    assert cf.week(datetime(2027, 1, 4, tzinfo=timezone.utc)) == "2027-W01"


def test_every_listed_note_exists():
    """A renamed note left in NOTES is harmless, but a stale list hides that the
    renamed file is now (safely) code; keep it honest."""
    for g in cf.NOTES:
        assert (ROOT / g.rstrip("/*")).exists(), g


def _string_literals(path: Path):
    """Every string-literal token's text in a Python file (docstrings included;
    comments are not tokens of this kind)."""
    toks = tokenize.generate_tokens(io.StringIO(path.read_text(encoding="utf-8")).readline)
    for t in toks:
        if t.type == tokenize.STRING or t.type == getattr(tokenize, "FSTRING_MIDDLE", -1):
            yield t.string


def test_no_code_reads_a_note():
    """The notes tier is skipped outright, so nothing may open one. A path
    literal — a string that *is* the name or ends in `/<name>` — would; prose
    mentioning a note (docstrings) is fine."""
    names = [g for g in cf.NOTES if not g.endswith("*")]
    pat = re.compile(r"""^[rbfu]*['"]{1,3}(?:.*/)?(%s)['"]{1,3}$"""
                     % "|".join(re.escape(n) for n in names))
    archive = re.compile(r"""^[rbfu]*['"]docs-archive(/|['"])""")
    files = [*ROOT.glob("m110/**/*.py"), *ROOT.glob("tools/*.py"),
             *ROOT.glob("tests/*.py"), *ROOT.glob("packaging/**/*.py")]
    own = {ROOT / "tools/ci_fingerprint.py", Path(__file__).resolve()}  # list them by design
    hits = [(f.relative_to(ROOT), s) for f in files if f.resolve() not in own
            for s in _string_literals(f) if pat.match(s) or archive.match(s)]
    assert not hits, f"code reads a file ci_fingerprint calls a note: {hits}"


def test_every_test_that_reads_docs_is_in_the_docs_tier():
    """A docs-only change runs only `-m docs`: a test reading CHANGELOG/README/
    docs/ outside that marker would be skipped exactly when it matters."""
    reads_docs = re.compile(
        r"""build_docs|['"]CHANGELOG\.md['"]|(?:ROOT|REPO)\s*/\s*['"](?:docs|site|README\.md)""")
    unmarked = []
    for f in sorted(ROOT.glob("tests/test_*.py")):
        src = f.read_text(encoding="utf-8")
        if f.name == Path(__file__).name:
            continue
        if reads_docs.search(src) and "pytest.mark.docs" not in src:
            unmarked.append(f.name)
    assert not unmarked, unmarked


def test_the_workflow_uses_the_fingerprint_and_the_docs_tier():
    wf = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "tools/ci_fingerprint.py" in wf
    assert "pytest -q -m docs" in wf
