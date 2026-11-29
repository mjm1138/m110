"""A malformed library.toml (R-X-5 / R-UI-SHELL-5).

Read-only views degrade to an empty Library, and say so in the log; anything
that files, writes or caches from the Library refuses instead of working from
an empty one."""
import logging

import pytest

from m110 import catalog, config, ingest, objects, prioritize
from tests._helpers import add_library, seed_root

BROKEN = "[catalog.m31]\nid = \"M31\"\npublish = True\n"      # the classic hand-edit


@pytest.fixture
def m110_log():
    """Messages logged to "m110" (it may not propagate to caplog's root handler)."""
    records = []
    handler = logging.Handler()
    handler.emit = records.append
    logger = logging.getLogger("m110")
    logger.addHandler(handler)
    yield lambda: "\n".join(r.getMessage() for r in records)
    logger.removeHandler(handler)


@pytest.fixture
def broken(tmp_path, monkeypatch):
    root = seed_root(tmp_path, monkeypatch)
    add_library(root, {"m31": {"id": "M31", "name": "Andromeda", "type": "galaxy"}})
    config.LIBRARY_TOML.write_text(BROKEN, encoding="utf-8")
    return root


def test_a_view_reads_it_as_empty_and_logs(broken, m110_log):
    assert catalog.library_or_empty() == {}
    assert "library.toml" in m110_log()


def test_an_absent_library_is_simply_empty(tmp_path, monkeypatch):
    seed_root(tmp_path, monkeypatch)
    config.LIBRARY_TOML.unlink()
    assert catalog.library_or_empty() == {}
    assert objects.object_folder_name("m31") == "m31"
    assert ingest._library() == {}


def test_journal_paths_refuse_rather_than_guess_the_folder(broken):
    """Falling back to the slug would read and write Objects/m31/, not Objects/M31/."""
    with pytest.raises(catalog.LibraryParseError):
        objects.object_folder_name("m31")
    with pytest.raises(catalog.LibraryParseError):
        objects.journal_path("m31")


def test_ingest_filing_refuses_rather_than_file_without_the_library(broken):
    with pytest.raises(catalog.LibraryParseError):
        ingest.canonical_target("Andromeda Galaxy")


def test_ingest_hints_degrade_to_the_reference(broken):
    assert "m31" in catalog.load_coords()          # the bundled reference still answers
    assert ingest.annotate_holding([]) == []


def test_the_priority_cache_is_not_rewritten_without_the_library(broken, m110_log):
    path = config.DERIVED_DIR / "prioritized.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{"keep": "me"}', encoding="utf-8")
    assert prioritize.refresh_prioritized(observability_fn=lambda *a, **k: None) == []
    assert path.read_text(encoding="utf-8") == '{"keep": "me"}'
    assert "not refreshed" in m110_log()


def test_journal_display_reads_degrade_but_decisions_do_not(broken):
    assert objects.read_journal("m31") == ({}, "")
    with pytest.raises(catalog.LibraryParseError):
        objects.has_notes("m31")                 # gates pruning an object
    with pytest.raises(catalog.LibraryParseError):
        objects.read_journal_text("m31")         # the editor's read-before-write
    with pytest.raises(catalog.LibraryParseError):
        objects.write_journal("m31", "x")
