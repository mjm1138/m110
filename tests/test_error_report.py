"""Global error handling + report building (BETA §5). qapp comes from pytest-qt."""
import logging
import sys

import pytest

pytest.importorskip("PySide6")

from m110.ui import error_report


def _exc_info():
    try:
        raise RuntimeError("boom-xyz")
    except RuntimeError:
        return sys.exc_info()


def test_build_report_with_and_without_traceback(qapp):
    r = error_report.build_report(_exc_info())
    assert r.startswith("M110")                 # version/env header
    assert "OS:" in r
    assert "Traceback" in r and "boom-xyz" in r
    plain = error_report.build_report()
    assert "Traceback" not in plain


def test_issue_url_prefills_and_caps(qapp):
    url = error_report.issue_url("short report")
    assert url.startswith("https://github.com/mjm1138/m110/issues/new?")
    assert "title=" in url and "body=" in url
    # a giant report is truncated so the URL stays under browser caps
    big = "x" * 20000
    capped = error_report.issue_url(big)
    assert "truncated" in capped
    assert len(capped) < 6000


def test_handle_exception_logs_and_returns_report(qapp):
    # The `m110` logger sets propagate=False, so capture with our own handler.
    records = []
    handler = logging.Handler()
    handler.emit = records.append
    logger = logging.getLogger("m110")
    logger.addHandler(handler)
    try:
        report = error_report.handle_exception(*_exc_info())
    finally:
        logger.removeHandler(handler)
    assert report and "boom-xyz" in report
    assert any("Uncaught exception" in r.getMessage() for r in records)
    assert any(r.exc_info for r in records)     # traceback attached for the log file


def test_handle_exception_ignores_keyboard_interrupt(qapp):
    try:
        raise KeyboardInterrupt()
    except KeyboardInterrupt:
        assert error_report.handle_exception(*sys.exc_info()) is None


def test_crash_dialog_reentrancy_guard(qapp, monkeypatch):
    """A second crash while a dialog is up must not stack another dialog."""
    calls = []
    monkeypatch.setattr(error_report, "_showing", True)
    monkeypatch.setattr(error_report, "ErrorReportDialog",
                        lambda *a, **k: calls.append(1))
    error_report._show_crash_dialog("report")   # guarded → no dialog constructed
    assert calls == []


def test_crash_dialog_constructs_and_copies(qapp):
    dlg = error_report.ErrorReportDialog("the report text", is_crash=True)
    try:
        dlg._copy()
        assert qapp.clipboard().text() == "the report text"
        from PySide6.QtWidgets import QPushButton
        labels = {b.text() for b in dlg.findChildren(QPushButton)}
        assert {"Copy report", "Report a problem…", "Continue", "Quit M110"} <= labels
    finally:
        dlg.deleteLater()


def test_a_store_file_error_is_a_warning_once_not_a_crash(qapp, monkeypatch):
    """R-UI-SHELL-5: a refused save (e.g. settings.json unreadable on every
    splitter move) shows one plain warning, never the crash dialog."""
    from m110 import config
    shown, crashed = [], []
    monkeypatch.setattr(error_report, "_dispatcher", error_report._Dispatcher())
    monkeypatch.setattr(error_report, "_told_store_errors", set())
    monkeypatch.setattr(error_report, "show_store_error", shown.append)
    monkeypatch.setattr(error_report, "_show_crash_dialog", crashed.append)
    # the queued connection was bound at construction; rebind to the patch
    error_report._dispatcher.notice_requested.disconnect()
    error_report._dispatcher.notice_requested.connect(lambda m, p: shown.append((m, p)))
    for _ in range(3):
        try:
            raise config.SettingsUnreadable("Couldn't read M110's settings file (x)",
                                            "/x/settings.json")
        except config.SettingsUnreadable:
            error_report.handle_exception(*sys.exc_info())
    qapp.processEvents()
    assert shown == [("Couldn't read M110's settings file (x)", "/x/settings.json")]
    assert crashed == []


def test_the_store_notice_reveals_the_file_it_names(qapp, tmp_path, monkeypatch):
    """settings.json lives in hidden ~/.m110: the warning that says to fix it
    offers to show it, and only when there's a file to show."""
    from m110.ui import widgets
    revealed = []
    monkeypatch.setattr(widgets, "reveal_in_manager", revealed.append)
    f = tmp_path / "settings.json"
    f.write_text("{", encoding="utf-8")
    box, reveal = error_report.store_error_box("Couldn't read it", f)
    try:
        assert reveal is not None and reveal.text() == widgets.reveal_label()
        reveal.click()
        assert revealed == [f]
    finally:
        box.deleteLater()
    for path in (None, tmp_path / "gone.toml"):
        box, reveal = error_report.store_error_box("Couldn't read it", path)
        assert reveal is None
        box.deleteLater()


@pytest.mark.parametrize("make", ["settings", "store", "library"])
def test_every_store_file_error_knows_its_file(make, tmp_path, monkeypatch):
    from m110 import catalog, config, tomlstr
    if make == "settings":
        f = tmp_path / "settings.json"
        f.write_text("{", encoding="utf-8")
        monkeypatch.setattr(config, "SETTINGS_FILE", f)
        with pytest.raises(config.SettingsUnreadable) as e:
            config.save_setting("x", 1)
    elif make == "store":
        f = tmp_path / "pins.toml"
        f.write_text("[pins\n", encoding="utf-8")
        with pytest.raises(tomlstr.StoreFileUnreadable) as e:
            tomlstr.check_rewritable(f)
    else:
        f = tmp_path / "library.toml"
        f.write_text("[catalog\n", encoding="utf-8")
        monkeypatch.setattr(config, "LIBRARY_TOML", f)
        with pytest.raises(catalog.LibraryParseError) as e:
            catalog.load_library()
    assert error_report.store_file_path(e.value) == f
