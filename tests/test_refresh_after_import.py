"""The refresh an Import finished work runs (`refresh.refresh_after_import`): derive,
then re-render only the target's objects. No scan, and every other object's
gallery entry is left as it was."""
import json

import pytest
from PySide6.QtWidgets import QDialog, QMessageBox

from m110 import config, derived, refresh, scan_sessions
from tests._helpers import seed_capture, seed_root, seed_sandbox

PIL = pytest.importorskip("PIL")
from PIL import Image  # noqa: E402


def _png(path, color=(40, 80, 160)):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 48), color).save(path)


def _no_scan(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("an import's refresh must not rescan the lights")
    monkeypatch.setattr(scan_sessions, "scan", boom)


def test_it_renders_the_target_and_keeps_every_other_entry(tmp_path, monkeypatch):
    root = seed_root(tmp_path, monkeypatch)
    slug, tid = seed_capture(root)
    refresh.run_refresh()                                   # a full sync, with images
    manifest = config.DERIVED_DIR / "images.json"
    blob = json.loads(manifest.read_text()) if manifest.exists() else {}
    blob["other"] = [{"name": "kept.png", "thumb": "abc.jpg"}]   # another object's entry
    manifest.write_text(json.dumps(blob))

    _png(config.finished_dir(tid) / "final.png")            # what the import copied in
    _no_scan(monkeypatch)
    summary = refresh.refresh_after_import(tid)

    after = json.loads(manifest.read_text())
    assert [im["name"] for im in after[slug]] == ["final.png"]
    assert after["other"] == blob["other"]
    assert (config.HERO_DIR / f"{slug}.jpg").is_file()
    assert summary["target"] == tid and summary["rendered"]["pruned"] == 0
    # …and the derive ran: the processing rollup sees the finished render.
    folder = derived.load_processing()["folders"][tid]
    assert folder["latest_processed"] == "final.png"


def test_it_renders_the_object_the_import_was_started_from(tmp_path, monkeypatch):
    """A target with no captured sessions isn't in the totals' folders; the slug
    the dialog was opened for is rendered anyway."""
    root = seed_root(tmp_path, monkeypatch)
    slug, tid = seed_capture(root)
    _png(config.finished_dir(tid) / "final.png")
    monkeypatch.setattr(refresh.build_derived, "write", lambda outputs: None)
    real = refresh.build_derived.compute

    def no_folder(*a, **k):
        out = real(*a, **k)
        out["totals"]["by_folder"].pop(tid, None)
        out["totals"]["by_folder"]["elsewhere"] = {"slugs": [slug]}
        return out
    monkeypatch.setattr(refresh.build_derived, "compute", no_folder)
    calls = []
    monkeypatch.setattr(refresh.catalog, "load_library", lambda: {})
    from m110 import build_images
    monkeypatch.setattr(build_images, "render_images",
                        lambda cat, totals, slugs=None, **k: calls.append(slugs) or {})
    refresh.refresh_after_import(tid, slugs=[slug])
    assert calls == [[slug]]


def test_it_stops_at_a_cancel_before_writing(tmp_path, monkeypatch):
    root = seed_root(tmp_path, monkeypatch)
    slug, tid = seed_capture(root)
    written = []
    monkeypatch.setattr(refresh.build_derived, "write", written.append)
    with pytest.raises(refresh.RefreshCancelled):
        refresh.refresh_after_import(tid, should_cancel=lambda: True)
    assert written == []


# ── the shell: Import finished work → the targeted refresh ───────────────────

def _window(root, qapp):
    from m110.ui.main import MainWindow
    win = MainWindow()
    win._ready = False
    qapp.processEvents()        # the launch sync's singleShot(0) passes while not ready
    return win


def test_a_finished_import_runs_the_targeted_refresh(tmp_path, monkeypatch, qapp, qtbot):
    root = seed_root(tmp_path, monkeypatch)
    slug, tid = seed_capture(root)
    seed_sandbox(tid)
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *a, **k: QMessageBox.Yes))
    win = _window(root, qapp)
    started = []
    monkeypatch.setattr(win, "_start_refresh_worker",
                        lambda w: started.append((w.import_target, w.import_slug)))
    win._ready = True
    try:
        from m110.ui.import_dialog import ImportDialog
        dlg = ImportDialog(tid, slug, parent=win)
        dlg.imported.connect(lambda t, s=slug: win.catalog.finished_imported.emit(t, s))
        qtbot.waitUntil(dlg._import_btn.isEnabled)
        dlg._do_import()
        qtbot.waitUntil(lambda: dlg.result() == QDialog.Accepted)
        assert started == [(tid, slug)]                     # not a full Sync
    finally:
        win._ready = False
        win.close()
        win.deleteLater()
        qapp.processEvents()


def test_the_catalog_import_path_emits_finished_imported(tmp_path, monkeypatch, qapp):
    """`CatalogPage._on_import` hands the dialog's `imported` to the shell as
    (target, slug), not as a bare `dirty` (which would be a full Sync)."""
    import inspect
    from m110.ui.pages import catalog as cat_mod
    src = inspect.getsource(cat_mod.CatalogPage._on_import)
    assert "finished_imported.emit" in src and "dirty.emit" not in src


def test_an_import_during_a_sync_is_queued_then_run(tmp_path, monkeypatch, qapp):
    root = seed_root(tmp_path, monkeypatch)
    win = _window(root, qapp)
    started = []

    def fake_start(w):
        win._refreshing = True
        started.append(w.import_target)
    monkeypatch.setattr(win, "_start_refresh_worker", fake_start)
    monkeypatch.setattr(win, "_apply_refresh", lambda summary: None)
    win._ready = True
    try:
        win._refreshing = True                              # a focus sync is running
        win._refresh_after_import("M 72", "m72")
        assert started == []                                # not dropped, not raced
        win._on_refresh_done({})                            # …the sync finishes
        assert started == []          # not from inside the finished worker's slot
        qapp.processEvents()
        assert started == ["M 72"]
        win._refreshing = False
        win._on_refresh_done({})                            # nothing left queued
        qapp.processEvents()
        assert started == ["M 72"]
    finally:
        win._ready = False
        win._refreshing = False
        win.close()
        win.deleteLater()
        qapp.processEvents()


def test_the_worker_runs_only_the_import_refresh(tmp_path, monkeypatch, qapp):
    from m110 import processing
    from m110.ui.main import RefreshWorker
    calls = []
    monkeypatch.setattr(refresh, "refresh_after_import",
                        lambda t, slugs=None, should_cancel=None:
                        calls.append((t, slugs)) or {"target": t})
    monkeypatch.setattr(refresh, "run_refresh",
                        lambda **k: pytest.fail("a full sync ran"))
    for name in ("prepare_missing", "reconcile_rejected", "rematch_calibration"):
        monkeypatch.setattr(processing, name,
                            lambda *a, n=name, **k: pytest.fail(f"{n} ran"))
    w = RefreshWorker(import_target="M 72", import_slug="m72")
    got = []
    w.done.connect(got.append)
    w.run()                                                 # synchronously, this thread
    assert calls == [("M 72", ["m72"])] and got == [{"target": "M 72"}]


def test_a_new_hero_rebuilds_the_grid_even_when_totals_are_unchanged(
        tmp_path, monkeypatch, qapp):
    """An import of finished work changes no session, so the totals are the same
    after its refresh — but the hero is new. Deep Sky must rebuild its tiles and
    rows (re-requesting the hero), not only the open inspector: it used to keep
    showing the old hero until something else rebuilt the views."""
    import os
    root = seed_root(tmp_path, monkeypatch)
    slug, tid = seed_capture(root)
    _png(config.finished_dir(tid) / "first.png")
    refresh.run_refresh()
    win = _window(root, qapp)
    try:
        page = win.catalog
        rebuilt = []
        real = page._rebuild_views
        monkeypatch.setattr(page, "_rebuild_views", lambda: (rebuilt.append(1), real()))
        page.reload()
        assert rebuilt == []                                # nothing changed: cheap path
        hero = config.HERO_DIR / f"{slug}.jpg"
        before = hero.stat().st_mtime_ns
        _png(config.finished_dir(tid) / "second.png", color=(200, 20, 20))
        os.utime(config.finished_dir(tid) / "second.png",
                 ns=(before + 10**9, before + 10**9))       # newest: the new hero
        refresh.refresh_after_import(tid)
        assert hero.stat().st_mtime_ns != before            # the hero was re-rendered
        page.reload()
        assert rebuilt == [1]
    finally:
        win.close()
        win.deleteLater()
        qapp.processEvents()
