"""Shared widgets — status pill delegate + table helpers."""
import pytest
from PySide6.QtCore import QRect
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import (
    QStyleOptionViewItem, QTableWidget, QTableWidgetItem, QWidget,
)

from m110.ui import theme
from m110.ui.widgets import (
    STATUS_ROLE, StatusPillDelegate, make_table, status_label,
)


def _opt_index_for(qapp, status, captured):
    t = QTableWidget(1, 1)
    d = StatusPillDelegate(t)
    t.setItemDelegateForColumn(0, d)
    it = QTableWidgetItem(status_label(status, captured))
    it.setData(STATUS_ROLE, status if captured else None)
    t.setItem(0, 0, it)
    idx = t.model().index(0, 0)
    opt = QStyleOptionViewItem()
    d.initStyleOption(opt, idx)
    opt.rect = QRect(0, 0, 160, 28)
    return d, opt, idx, t


def test_pill_delegate_paints_captured(qapp):
    theme.install(qapp)
    d, opt, idx, _t = _opt_index_for(qapp, "deep_stack", True)
    pm = QPixmap(160, 28)
    p = QPainter(pm)
    d.paint(p, opt, idx)              # must not raise
    p.end()
    assert d.sizeHint(opt, idx).width() > opt.rect.width() - 160  # widened for the chip


def test_pill_delegate_paints_uncaptured_dash(qapp):
    theme.install(qapp)
    d, opt, idx, _t = _opt_index_for(qapp, None, False)
    pm = QPixmap(160, 28)
    p = QPainter(pm)
    d.paint(p, opt, idx)              # muted-dash path, must not raise
    p.end()


def test_make_table_has_alternating_rows(qapp):
    t = make_table(["A", "B"])
    assert t.alternatingRowColors() is True


def test_make_numeric_right_aligns_with_tabular_figures(qapp):
    """Number columns use the system font's tabular figures, not a monospace —
    mono is reserved for technical strings (critique §2.2)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QTableWidgetItem
    from m110.ui.theme import fonts
    from m110.ui.widgets import make_numeric, NumItem
    theme.install(qapp)
    mono = fonts.load_fonts()
    it = make_numeric(QTableWidgetItem("42"))
    assert it.textAlignment() & Qt.AlignmentFlag.AlignRight
    assert it.font().isFeatureSet(QFont.Tag("tnum"))
    if mono:
        assert it.font().family() != mono
        assert make_numeric(QTableWidgetItem("x.fit"), mono=True).font().family() == mono
    assert NumItem("3:04", 184).font().isFeatureSet(QFont.Tag("tnum"))


def test_thumbnail_loader_decodes_async_and_caches(tmp_path, qapp, qtbot):
    PIL = pytest.importorskip("PIL")
    from PIL import Image
    from m110.ui.widgets import ThumbnailLoader

    img_path = tmp_path / "hero.jpg"
    Image.new("RGB", (200, 100), (10, 20, 30)).save(img_path)

    loader = ThumbnailLoader()
    results = []
    loader.request(img_path, 20, results.append)
    qtbot.waitUntil(lambda: len(results) == 1, timeout=2000)
    assert results[0] is not None and not results[0].isNull()

    # same (path, size) again → cache hit, callback fires synchronously
    results2 = []
    loader.request(img_path, 20, results2.append)
    assert len(results2) == 1 and results2[0] is not None


def test_drain_thumbnail_pool_waits_for_inflight_decode(tmp_path, qapp):
    """drain_thumbnail_pool() must block until an in-flight decode finishes, so no
    pool thread is still running native Qt image code when Qt tears down — the
    intermittent CI SIGSEGV (exit 139) the drain exists to prevent."""
    pytest.importorskip("PIL")
    from PIL import Image
    from PySide6.QtCore import QThreadPool, QCoreApplication
    from m110.ui.widgets import ThumbnailLoader, drain_thumbnail_pool

    img_path = tmp_path / "hero.jpg"
    Image.new("RGB", (300, 200), (5, 6, 7)).save(img_path)

    loader = ThumbnailLoader()
    results = []
    loader.request(img_path, 24, results.append)     # queues a background decode
    drain_thumbnail_pool(10000)                       # must wait for it to finish
    assert QThreadPool.globalInstance().activeThreadCount() == 0
    QCoreApplication.processEvents()                  # deliver the queued result
    assert results and results[0] is not None and not results[0].isNull()


def test_thumbnail_loader_drops_callbacks_for_deleted_qt_objects(tmp_path, qapp, qtbot):
    """A decode that lands after the Qt object its callback touches was destroyed
    is dropped by the loader, for every caller shape: a bound method, a lambda
    closing over `self`, and a lambda holding a table item as a default arg (the
    Devices dark-library rows)."""
    pytest.importorskip("PIL")
    import shiboken6
    from PIL import Image
    from PySide6.QtCore import QCoreApplication
    from m110.ui.widgets import ThumbnailLoader, drain_thumbnail_pool, _qt_owners

    img_path = tmp_path / "late.jpg"
    Image.new("RGB", (90, 60), (9, 8, 7)).save(img_path)

    class Receiver(QWidget):
        def __init__(self):
            super().__init__()
            self.got = []

        def take(self, pm):
            self.got.append(pm)

    dead, live = Receiver(), Receiver()
    item = QTableWidgetItem("dark")
    hits = []
    assert _qt_owners(dead.take) == (dead,)
    assert item in _qt_owners(lambda pm, it=item: hits.append(it))

    loader = ThumbnailLoader()
    loader.request(img_path, 31, dead.take)
    loader.request(img_path, 31, lambda pm: dead.take(pm))
    loader.request(img_path, 31, lambda pm, it=item: hits.append((it.text(), pm)))
    loader.request(img_path, 31, live.take)
    shiboken6.delete(dead)
    shiboken6.delete(item)
    with qtbot.captureExceptions() as raised:
        drain_thumbnail_pool(10000)
        QCoreApplication.processEvents()
    assert not raised, raised
    assert hits == []
    assert len(live.got) == 1 and live.got[0] is not None


def test_thumbnail_loader_missing_file_calls_back_none(tmp_path, qapp):
    from m110.ui.widgets import ThumbnailLoader

    loader = ThumbnailLoader()
    results = []
    loader.request(tmp_path / "missing.jpg", 20, results.append)
    assert results == [None]


def test_row_thumbnails_reset_drops_stale_slug(tmp_path, qapp, monkeypatch):
    from m110 import config
    from m110.ui.widgets import ThumbnailLoader, RowThumbnails

    monkeypatch.setattr(config, "HERO_DIR", tmp_path / "hero")
    config.HERO_DIR.mkdir(parents=True)
    PIL = pytest.importorskip("PIL")
    from PIL import Image
    Image.new("RGB", (40, 40), (1, 2, 3)).save(config.HERO_DIR / "m1.jpg")

    thumbs = RowThumbnails(ThumbnailLoader())
    item = QTableWidgetItem("M1")
    thumbs.add("m1", item)
    placeholder = item.icon().cacheKey()   # width reserved before the decode lands
    # a rebuild resets tracking before the slug reappears (or not) — an apply
    # for a slug no longer tracked must be a no-op, not touch a stale item.
    thumbs.reset()
    thumbs._apply("m1", QPixmap(4, 4))   # simulate a late callback landing post-reset
    assert item.icon().cacheKey() == placeholder


def test_row_thumbnails_reserve_icon_width_up_front(qapp):
    """A row is fitted before its thumbnail decodes; without a placeholder the late
    icon pushed the name into an elided "NG…" (Processing, critique §1.5)."""
    from m110.ui.widgets import ThumbnailLoader, RowThumbnails, ROW_THUMB_SIZE
    thumbs = RowThumbnails(ThumbnailLoader())
    item = QTableWidgetItem("NGC 6888")
    thumbs.add("no-hero-yet", item)              # no hero on disk at all
    assert not item.icon().isNull()
    assert item.icon().availableSizes()[0].width() == ROW_THUMB_SIZE


def test_no_widget_label_eats_an_ampersand_as_a_mnemonic():
    """Qt reads a single "&" in a button/checkbox/group-box label as a mnemonic
    marker: it is consumed and the next character is underlined. "Automation &
    retention" therefore rendered as "Automation  retention" in the Backup dialog.
    A literal ampersand has to be written "&&".

    A source scan rather than a widget walk: it covers every label in the UI,
    including ones behind a dialog that a test would have to construct, and it's
    the same shape as the assistant's static AST checks."""
    import re
    from pathlib import Path

    ui = Path(__file__).resolve().parents[1] / "m110" / "ui"
    # A label passed straight to a widget constructor / setter.
    call = re.compile(
        r"(?:QGroupBox|QCheckBox|QPushButton|QRadioButton|QLabel|QAction|QMenu)\("
        r"\s*(['\"])(.*?)\1"
        r"|set(?:Title|Text)\(\s*(['\"])(.*?)\3")
    # A lone "&" — not "&&", and not an HTML entity (QLabel accepts rich text).
    lone = re.compile(r"(?<!&)&(?!&|amp;|nbsp;|lt;|gt;|quot;|#)")

    offenders = []
    for py in sorted(ui.rglob("*.py")):
        for m in call.finditer(py.read_text(encoding="utf-8")):
            text = m.group(2) if m.group(2) is not None else m.group(4)
            if text and lone.search(text):
                offenders.append(f"{py.relative_to(ui)}: {text!r}")
    assert not offenders, (
        "these labels contain a single '&', which Qt eats as a mnemonic — "
        "write '&&' for a literal ampersand:\n  " + "\n  ".join(offenders))


# ── FlowLayout ───────────────────────────────────────────────────────────────

def _flow_of_buttons(n=5):
    from PySide6.QtWidgets import QPushButton
    from m110.ui.widgets import FlowLayout
    host = QWidget()
    flow = FlowLayout(host, hspacing=8, vspacing=8)
    btns = [QPushButton(f"Action number {i}…") for i in range(n)]
    for b in btns:
        flow.addWidget(b)
    return host, flow, btns


def test_flow_layout_wraps_instead_of_widening(qapp):
    """The whole point: a row that doesn't fit wraps to more lines, and its
    *minimum* width is one button — not the sum — so a scroll area never has to
    grow a horizontal scrollbar for it."""
    host, flow, btns = _flow_of_buttons()
    row_w = sum(b.sizeHint().width() for b in btns) + 8 * (len(btns) - 1)
    one_line = flow.heightForWidth(row_w + 10)
    assert one_line == max(b.sizeHint().height() for b in btns)
    narrow = flow.heightForWidth(btns[0].sizeHint().width() + 4)
    assert narrow >= len(btns) * one_line + 8 * (len(btns) - 1)   # one per line
    assert flow.hasHeightForWidth()
    assert flow.minimumSize().width() == max(b.minimumSizeHint().width() for b in btns)
    # Geometry really is applied: at a narrow width the buttons stack vertically.
    host.resize(btns[0].sizeHint().width() + 4, narrow)
    flow.setGeometry(host.rect())
    ys = [b.geometry().y() for b in btns]
    assert ys == sorted(ys) and len(set(ys)) == len(btns)
    host.deleteLater(); qapp.processEvents()


def test_flow_layout_take_at_hands_items_back(qapp):
    """`DetailPane._clear_layout` empties layouts with `takeAt(0)` — a layout
    that didn't hand its items back would leak every button on each re-render."""
    host, flow, btns = _flow_of_buttons(3)
    taken = []
    while flow.count():
        taken.append(flow.takeAt(0).widget())
    assert taken == btns
    assert flow.itemAt(0) is None and flow.takeAt(0) is None
    host.deleteLater(); qapp.processEvents()



def test_reveal_selects_a_file_on_macos_and_windows(tmp_path, monkeypatch, qapp):
    """Reveal shows the file *selected* (Finder `open -R`, Explorer `/select,`);
    a folder, or any path on Linux, opens the folder."""
    import subprocess
    import sys
    from PySide6.QtGui import QDesktopServices
    from m110.ui import widgets
    f = tmp_path / "MasterDark_5_20.0s_13.9C_20261015-215239.fit"
    f.write_bytes(b"x")
    ran, opened = [], []
    monkeypatch.setattr(subprocess, "Popen", lambda args, **kw: ran.append(args))
    monkeypatch.setattr(QDesktopServices, "openUrl",
                        lambda url: opened.append(url.toLocalFile()) or True)
    monkeypatch.setattr(sys, "platform", "darwin")
    widgets.reveal_in_manager(f)
    assert ran[-1] == ["/usr/bin/open", "-R", str(f)]
    assert widgets.reveal_label() == "Reveal in Finder"
    widgets.reveal_in_manager(tmp_path)                 # a folder just opens
    assert opened[-1] == str(tmp_path)
    monkeypatch.setattr(sys, "platform", "win32")
    widgets.reveal_in_manager(f)
    assert ran[-1] == ["explorer", f"/select,{f}"]
    monkeypatch.setattr(sys, "platform", "linux")
    widgets.reveal_in_manager(f)
    assert opened[-1] == str(tmp_path) and len(ran) == 2
