"""Offscreen UI gaps for the Library/detail area (§B/C): status label+colour
mapping, NumItem ordering, and the detail-pane gallery presence (captured object
shows thumbnails + a hero; uncaptured shows none). Natural M/NGC + season sort
keys themselves are unit-tested in test_catalog.py."""
import pytest

pytest.importorskip("PySide6")
PIL = pytest.importorskip("PIL")
from PIL import Image  # noqa: E402

from m110 import catalog, config, derived, refresh  # noqa: E402
from tests._helpers import add_library, messier_member, seed_root, seed_sandbox  # noqa: E402


def _png(path, color=(40, 80, 160)):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (200, 120), color).save(path)


# ── status label + colours (widgets.status_label / theme status_color) ───────

def test_status_label_and_colours():
    from m110.ui import widgets
    from m110.ui.theme import tokens
    assert widgets.status_label("deep_stack", True) == "Deep"
    assert widgets.status_label("initial", True) == "Initial"
    assert widgets.status_label("deep_stack", False) == "—"      # uncaptured → muted dash
    assert widgets.status_label(None, True) == "—"
    # status_color now follows the active theme palette
    tokens.set_active(tokens.DARK)
    assert widgets.status_color("deep_stack").name() == tokens.DARK.status_deep
    tokens.set_active(tokens.LIGHT)
    assert widgets.status_color("deep_stack").name() == tokens.LIGHT.status_deep
    assert widgets.status_color("initial").name() == tokens.LIGHT.status_initial


def test_in_progress_reads_as_its_share_of_the_goal():
    from m110.ui import widgets
    from m110.ui.theme import tokens
    assert widgets.status_label("in_progress", True, 0.625) == "62%"
    assert widgets.status_label("in_progress", True) == "In progress"
    assert widgets.status_label("in_progress", False, 0.5) == "—"
    # the share only changes the in-progress text
    assert widgets.status_label("initial", True, 0.1) == "Initial"
    tokens.set_active(tokens.LIGHT)
    assert widgets.status_color("in_progress").name() == tokens.LIGHT.status_progress
    tokens.set_active(tokens.DARK)
    assert widgets.status_color("in_progress").name() == tokens.DARK.status_progress
    tokens.set_active(tokens.LIGHT)
    # a status column sorts by state, not label text ("62%" < "Deep")
    rank = widgets.STATUS_RANK
    assert rank["initial"] < rank["in_progress"] < rank["deep_stack"]


def test_numitem_sorts_by_key_not_lexically():
    from m110.ui.widgets import NumItem
    # natural M-number order: M2 before M10 (lexical would put M10 first)
    a = NumItem("M2", catalog.catalog_sort_key("M2"))
    b = NumItem("M10", catalog.catalog_sort_key("M10"))
    assert a < b and not (b < a)


# ── detail-pane gallery presence ─────────────────────────────────────────────

def test_detail_gallery_present_when_captured(tmp_path, monkeypatch, qapp):
    root = seed_root(tmp_path, monkeypatch)
    slug, tid = messier_member()
    # a light (→ capture status) + a finished render (→ a gallery thumbnail)
    lights = config.lights_dir(tid); lights.mkdir(parents=True)
    (lights / f"Light_{tid}_30.0s_LP_20260529-010101.fit").write_text("x")
    _png(config.finished_dir(tid) / f"{tid}_final.png")
    refresh.run_refresh()                       # scan + derive + render (thumbnails)

    from m110.ui.detail import DetailPane
    d = DetailPane()
    try:
        d.show_object(slug, catalog.load_library()[slug],
                      derived.totals_by_slug().get(slug, {}))
        qapp.processEvents()
        assert d._gallery is not None and d._gallery.count() >= 1
        assert d._gallery_items                 # parallel list backing the viewer
    finally:
        d.deleteLater()
        qapp.processEvents()


def test_detail_gallery_grid_is_compact_and_square(tmp_path, monkeypatch, qapp):
    from PySide6.QtCore import QSize
    seed_root(tmp_path, monkeypatch)
    slug, tid = messier_member()
    lights = config.lights_dir(tid); lights.mkdir(parents=True)
    (lights / f"Light_{tid}_30.0s_LP_20260529-010101.fit").write_text("x")
    long_name = f"Stacked_120_{tid}_30s_LP_20260524-030000_processed.png"
    _png(config.finished_dir(tid) / long_name)
    refresh.run_refresh()

    from m110.ui.detail import DetailPane, _GALLERY_TILE
    d = DetailPane()
    try:
        d.show_object(slug, catalog.load_library()[slug],
                      derived.totals_by_slug().get(slug, {}))
        qapp.processEvents()
        g = d._gallery
        assert g is not None and g.count() >= 1
        assert g.iconSize() == QSize(_GALLERY_TILE, _GALLERY_TILE)      # denser tile
        assert g.gridSize().width() > 0 and g.gridSize().height() > 0   # explicit → aligned
        item = g.item(0)
        assert not item.icon().isNull()
        assert item.toolTip() == long_name        # full name kept even though it elides
    finally:
        d.deleteLater()
        qapp.processEvents()


def test_detail_no_gallery_when_uncaptured(tmp_path, monkeypatch, qapp):
    root = seed_root(tmp_path, monkeypatch)
    add_library(root, {"ngc-7000": {"id": "NGC 7000", "name": "NA", "type": "nebula"}})
    refresh.run_refresh()
    from m110.ui.detail import DetailPane
    d = DetailPane()
    try:
        d.show_object("ngc-7000", catalog.load_library()["ngc-7000"], {})
        qapp.processEvents()
        assert d._gallery is None               # no images → no gallery widget
    finally:
        d.deleteLater()
        qapp.processEvents()


# ── row thumbnails (Library / Sessions / Processing) ─────────────────────────

def _row_item_for_slug(table, slug, col=0):
    from PySide6.QtCore import Qt
    for r in range(table.rowCount()):
        it = table.item(r, col)
        if it is not None and it.data(Qt.UserRole) == slug:
            return it
    return None


def test_catalog_row_gets_async_thumbnail(tmp_path, monkeypatch, qapp, qtbot):
    seed_root(tmp_path, monkeypatch)
    slug, tid = messier_member()
    lights = config.lights_dir(tid); lights.mkdir(parents=True)
    (lights / f"Light_{tid}_30.0s_LP_20260529-010101.fit").write_text("x")
    _png(config.finished_dir(tid) / f"{tid}_final.png")
    refresh.run_refresh()

    from m110.ui.pages.catalog import CatalogPage
    page = CatalogPage()
    try:
        item = _row_item_for_slug(page.table, slug)
        assert item is not None
        qtbot.waitUntil(lambda: not item.icon().isNull(), timeout=2000)
    finally:
        page.deleteLater()
        qapp.processEvents()


def test_sessions_row_gets_async_thumbnail(tmp_path, monkeypatch, qapp, qtbot):
    seed_root(tmp_path, monkeypatch)
    slug, tid = messier_member()
    lights = config.lights_dir(tid); lights.mkdir(parents=True)
    (lights / f"Light_{tid}_30.0s_LP_20260529-010101.fit").write_text("x")
    _png(config.finished_dir(tid) / f"{tid}_final.png")
    refresh.run_refresh()

    from m110.ui.pages.sessions import SessionsPage
    page = SessionsPage()
    try:
        item = _row_item_for_slug(page._table, slug, col=1)
        assert item is not None
        qtbot.waitUntil(lambda: not item.icon().isNull(), timeout=2000)
    finally:
        page.deleteLater()
        qapp.processEvents()


# ── viewer metadata overlay (detail._gallery_meta) ────────────────────────────

def _stack_fits(path, stackcnt=12, exptime=30.0):
    np = pytest.importorskip("numpy")
    astropy_fits = pytest.importorskip("astropy.io.fits")
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (np.random.default_rng(0).random((64, 64)) * 1000).astype("float32")
    h = astropy_fits.PrimaryHDU(data)
    h.header["STACKCNT"] = stackcnt
    h.header["EXPTIME"] = exptime
    h.header["LIVETIME"] = stackcnt * exptime
    h.writeto(path)


def test_gallery_meta_includes_source_date_size(tmp_path, monkeypatch, qapp):
    seed_root(tmp_path, monkeypatch)
    slug, tid = messier_member()
    lights = config.lights_dir(tid); lights.mkdir(parents=True)
    (lights / f"Light_{tid}_30.0s_LP_20260529-010101.fit").write_text("x")
    _png(config.finished_dir(tid) / f"{tid}_final.png")
    refresh.run_refresh()

    from m110.ui.detail import DetailPane
    d = DetailPane()
    try:
        d.show_object(slug, catalog.load_library()[slug],
                      derived.totals_by_slug().get(slug, {}))
        qapp.processEvents()
        meta = d._gallery_items[0]["meta"]
        assert meta.get("Source") == "Finished render"
        assert meta.get("Date")             # some YYYY-MM-DD string
        assert "MB" in meta.get("Size", "")
    finally:
        d.deleteLater()
        qapp.processEvents()


def test_gallery_meta_filter_single_vs_mixed(tmp_path, monkeypatch, qapp):
    seed_root(tmp_path, monkeypatch)
    slug, tid = messier_member()
    lights = config.lights_dir(tid); lights.mkdir(parents=True)
    (lights / f"Light_{tid}_30.0s_LP_20260529-010101.fit").write_text("x")
    _png(config.finished_dir(tid) / f"{tid}_final.png")
    refresh.run_refresh()

    from m110.ui.detail import DetailPane
    d = DetailPane()
    try:
        d.show_object(slug, catalog.load_library()[slug],
                      derived.totals_by_slug().get(slug, {}))
        qapp.processEvents()
        assert d._gallery_items[0]["meta"].get("Filter") == "LP"

        # a second session with a *different* filter → now ambiguous, dropped
        (lights / f"Light_{tid}_30.0s_IRCUT_20260530-010101.fit").write_text("x")
        refresh.run_refresh()
        d.show_object(slug, catalog.load_library()[slug],
                      derived.totals_by_slug().get(slug, {}))
        qapp.processEvents()
        assert "Filter" not in d._gallery_items[0]["meta"]
    finally:
        d.deleteLater()
        qapp.processEvents()


def test_gallery_meta_integration_from_matching_stack(tmp_path, monkeypatch, qapp):
    seed_root(tmp_path, monkeypatch)
    slug, tid = messier_member()
    lights = config.lights_dir(tid); lights.mkdir(parents=True)
    (lights / f"Light_{tid}_30.0s_LP_20260529-010101.fit").write_text("x")
    _stack_fits(config.stacks_dir(tid) / "stack.fit", stackcnt=12, exptime=30.0)
    refresh.run_refresh()

    from m110.ui.detail import DetailPane
    d = DetailPane()
    try:
        d.show_object(slug, catalog.load_library()[slug],
                      derived.totals_by_slug().get(slug, {}))
        qapp.processEvents()
        stack_item = next((im for im in d._gallery_items if im["name"] == "stack.fit"), None)
        assert stack_item is not None
        assert "12 fr" in stack_item["meta"].get("Integration", "")
    finally:
        d.deleteLater()
        qapp.processEvents()


def test_processing_row_gets_async_thumbnail(tmp_path, monkeypatch, qapp, qtbot):
    seed_root(tmp_path, monkeypatch)
    slug, tid = messier_member()
    lights = config.lights_dir(tid); lights.mkdir(parents=True)
    (lights / f"Light_{tid}_30.0s_LP_20260529-010101.fit").write_text("x")
    _png(config.finished_dir(tid) / f"{tid}_final.png")   # hero source for the thumbnail
    seed_sandbox(tid)   # unimported Siril output → shows in the "Ready to import" group
    refresh.run_refresh()

    from m110.ui.pages.processing import ProcessingPage
    page = ProcessingPage()
    try:
        item = None
        for i in range(page._lay.count()):
            w = page._lay.itemAt(i).widget()
            if hasattr(w, "rowCount"):
                found = _row_item_for_slug(w, slug)
                if found is not None:
                    item = found
                    break
        assert item is not None
        qtbot.waitUntil(lambda: not item.icon().isNull(), timeout=2000)
    finally:
        page.deleteLater()
        qapp.processEvents()


def test_processing_sorts_by_new_desc_and_survives_reload(tmp_path, monkeypatch, qapp):
    from PySide6.QtCore import Qt
    seed_root(tmp_path, monkeypatch)
    members = iter(catalog.load_bundled_catalog("messier")["members"].items())
    _, tid_a = next(members)
    _, tid_b = next(members)
    # Both unstacked → "+ new" = light count: tid_a +1, tid_b +3.
    for tid, n in ((tid_a, 1), (tid_b, 3)):
        lights = config.lights_dir(tid)
        lights.mkdir(parents=True)
        for i in range(n):
            (lights / f"Light_{tid}_30.0s_LP_2026052{i}-010101.fit").write_text("x")
    refresh.run_refresh(render=False)

    from m110.ui.pages.processing import ProcessingPage, _DEFAULT_SORT

    def first_table(page):
        for i in range(page._lay.count()):
            w = page._lay.itemAt(i).widget()
            if hasattr(w, "rowCount"):
                return w
        raise AssertionError("no table on the Processing page")

    page = ProcessingPage()
    try:
        tbl = first_table(page)
        hdr = tbl.horizontalHeader()
        # Default: "+ new" descending — the target with the most new lights on top.
        assert (hdr.sortIndicatorSection(), hdr.sortIndicatorOrder()) == _DEFAULT_SORT
        assert tbl.item(0, 0).text() == tid_b

        # The user picks Target ascending; a reload (the focus auto-sync rebuilds
        # every table) must keep that choice, not reset to the default.
        hdr.setSortIndicator(0, Qt.AscendingOrder)
        page.reload()
        tbl = first_table(page)
        hdr = tbl.horizontalHeader()
        assert hdr.sortIndicatorSection() == 0
        assert hdr.sortIndicatorOrder() == Qt.AscendingOrder
        assert tbl.item(0, 0).text() == sorted([tid_a, tid_b])[0]
    finally:
        page.deleteLater()
        qapp.processEvents()


def test_a_selected_status_chip_takes_the_selection_text_colour(qapp):
    """A blue "in progress" chip would vanish into a blue selection highlight."""
    from PySide6.QtGui import QPalette
    from PySide6.QtWidgets import QStyle, QStyleOptionViewItem
    from m110.ui import widgets
    opt = QStyleOptionViewItem()
    assert widgets.chip_color("in_progress", opt) == widgets.status_color("in_progress")
    opt.state |= QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_Active
    assert widgets.chip_color("in_progress", opt) == \
        opt.palette.color(QPalette.ColorGroup.Active, QPalette.ColorRole.HighlightedText)
    # an unfocused view's selection is drawn in the Inactive group (grey on macOS)
    opt.state &= ~QStyle.StateFlag.State_Active
    assert widgets.chip_color("in_progress", opt) == \
        opt.palette.color(QPalette.ColorGroup.Inactive, QPalette.ColorRole.HighlightedText)


def test_processing_in_stack_cell_marks_a_composites_lower_bound(tmp_path, monkeypatch, qapp):
    """A composite whose only recorded layer is its SUBEXPS base shows "≥" and says
    why on hover; no rejection% is shown for it."""
    import json
    seed_root(tmp_path, monkeypatch)
    config.DERIVED_DIR.mkdir(parents=True, exist_ok=True)
    (config.DERIVED_DIR / "processing.json").write_text(json.dumps({
        "counts": {"out_of_date": 1}, "queue": [{
            "folder": "M81 M82", "status": "out_of_date", "integration_min": 1815.7,
            "integration_hms": "30:16", "frames": 5015, "new_lights_since_stack": 216,
            "slugs": [], "stack_meta": {
                "stack_file": "HaBlend.fit", "stack_frames": 1798,
                "stack_integration_min": 646.2, "stack_integration_hms": "10:46",
                "stack_count_basis": "subexps", "stack_count_lower_bound": True,
                "frames_at_stack": 4799}}]}), encoding="utf-8")

    from m110.ui.pages.processing import ProcessingPage
    page = ProcessingPage()
    try:
        tbl = next(page._lay.itemAt(i).widget() for i in range(page._lay.count())
                   if hasattr(page._lay.itemAt(i).widget(), "rowCount"))
        assert tbl.item(0, 2).text() == "≥ 10:46 (1798 fr)"
        assert "lower bound" in tbl.item(0, 2).toolTip()
        assert tbl.item(0, 3).text() == "—"
    finally:
        page.deleteLater()
        qapp.processEvents()
