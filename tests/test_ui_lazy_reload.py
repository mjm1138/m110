"""A finished sync rebuilds only the page on screen (plus Deep Sky and Media, which
the sidebar counts read); every other page is rebuilt when it is next shown.

Rebuilding all eight pages on the UI thread froze the window after every sync,
mostly for pages nobody was looking at (docs-archive/sync-perf-2026-12, P1)."""
import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QDialog  # noqa: E402

from tests._helpers import seed_root  # noqa: E402


def _window(qapp):
    from m110.ui.main import MainWindow
    win = MainWindow()
    win._ready = False    # no launch sync, no update-check thread
    return win


def _count_reloads(win, monkeypatch):
    calls = []
    for p in win.pages:
        monkeypatch.setattr(p, "reload", lambda p=p: calls.append(p))
    return calls


def test_a_sync_rebuilds_the_visible_page_and_marks_the_rest(tmp_path, monkeypatch, qapp):
    seed_root(tmp_path, monkeypatch)
    win = _window(qapp)
    try:
        win.go_to(win._overview_index)
        calls = _count_reloads(win, monkeypatch)
        win._on_refresh_done({})
        assert set(calls) == {win.overview, win.catalog, win.media_page}
        assert len(calls) == 3
        assert win._stale_pages == {win.journal, win.import_page, win.processing,
                                    win.planning, win.devices}
    finally:
        win.deleteLater(); qapp.processEvents()


def test_a_stale_page_is_rebuilt_once_when_shown(tmp_path, monkeypatch, qapp):
    seed_root(tmp_path, monkeypatch)
    win = _window(qapp)
    try:
        win.go_to(win._overview_index)
        calls = _count_reloads(win, monkeypatch)
        win._on_refresh_done({})
        calls.clear()
        win.go_to(win._journal_index)
        assert calls == [win.journal]
        assert win.journal not in win._stale_pages
        win.go_to(win._overview_index)          # fresh since the sync: no rebuild
        win.go_to(win._journal_index)           # rebuilt already: no second one
        assert calls == [win.journal]
    finally:
        win.deleteLater(); qapp.processEvents()


def test_a_page_on_screen_is_never_left_stale(tmp_path, monkeypatch, qapp):
    """Whatever page is showing when the sync lands is the one rebuilt."""
    seed_root(tmp_path, monkeypatch)
    win = _window(qapp)
    try:
        for i, page in enumerate(win.pages):
            win.go_to(i)
            calls = _count_reloads(win, monkeypatch)
            win._on_refresh_done({})
            assert page in calls
            assert page not in win._stale_pages
            for p in list(win._stale_pages):    # show them all, as a user would
                win.go_to(win.pages.index(p))
            assert not win._stale_pages
    finally:
        win.deleteLater(); qapp.processEvents()


def test_a_stale_page_is_rebuilt_before_its_header_is_read(tmp_path, monkeypatch, qapp):
    """The header shows the page's subtitle; reading it before the rebuild would
    show the pre-sync text."""
    seed_root(tmp_path, monkeypatch)
    win = _window(qapp)
    try:
        win.go_to(win._overview_index)
        order = []
        for p in win.pages:
            monkeypatch.setattr(p, "reload", lambda p=p: order.append(("reload", p)))
        win._on_refresh_done({})
        order.clear()
        real = win._show_header_for
        monkeypatch.setattr(win, "_show_header_for",
                            lambda i: (order.append(("header", win.pages[i])), real(i)))
        win.go_to(win._devices_index)
        assert order == [("reload", win.devices), ("header", win.devices)]
    finally:
        win.deleteLater(); qapp.processEvents()


def test_a_stale_page_waits_out_a_modal(tmp_path, monkeypatch, qapp):
    """Showing a stale page from under a modal (a menu shortcut, say) must not
    tear its widgets down inside the nested loop; it is rebuilt once the modal
    has gone, if it is still the page on screen."""
    seed_root(tmp_path, monkeypatch)
    win = _window(qapp)
    try:
        win.go_to(win._overview_index)
        calls = _count_reloads(win, monkeypatch)
        win._on_refresh_done({})
        calls.clear()
        dlg = QDialog(win)
        dlg.setWindowModality(Qt.ApplicationModal)
        dlg.show()
        qapp.processEvents()
        win.go_to(win._processing_index)
        assert calls == []
        assert win.processing in win._stale_pages
        dlg.close()
        qapp.processEvents()
        win._reload_if_stale(win.processing)    # (the retry timer's slot)
        assert calls == [win.processing]
    finally:
        win.deleteLater(); qapp.processEvents()


def test_a_parked_sync_still_rebuilds_only_the_visible_page(tmp_path, monkeypatch, qapp):
    """A sync parked behind a modal applies the same rule when it lands."""
    seed_root(tmp_path, monkeypatch)
    win = _window(qapp)
    try:
        win.go_to(win._planning_index)
        calls = _count_reloads(win, monkeypatch)
        dlg = QDialog(win)
        dlg.setWindowModality(Qt.ApplicationModal)
        dlg.show()
        qapp.processEvents()
        win._on_refresh_done({})
        assert calls == []
        dlg.close()
        qapp.processEvents()
        win._retry_pending_refresh()
        assert set(calls) == {win.planning, win.catalog, win.media_page}
    finally:
        win.deleteLater(); qapp.processEvents()


def test_stale_pages_show_the_synced_store(tmp_path, monkeypatch, qapp):
    """End to end, no stubs: a note that arrives with a sync is not on the Journal
    while it sits unseen, and is there the moment the Journal is opened."""
    seed_root(tmp_path, monkeypatch)
    from m110 import catalog, objects
    win = _window(qapp)
    try:
        win.go_to(win._overview_index)
        assert win.journal.card_count() == 0
        catalog.add_library_entry("m-51", {"id": "M51", "name": "Whirlpool Galaxy"})
        objects.write_journal("m-51", "# M51\n\nClouds rolled in after an hour.\n")
        win._on_refresh_done({})
        assert win.journal in win._stale_pages
        assert win.journal.card_count() == 0     # not rebuilt while hidden
        win.go_to(win._journal_index)
        assert win.journal.card_count() == 1
    finally:
        win.deleteLater(); qapp.processEvents()
