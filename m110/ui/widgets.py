"""Shared UI helpers used across the Library pages."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import (
    Qt, QObject, QPoint, QRect, QRectF, QRunnable, QSize, QThreadPool, QTimer,
    QUrl, Signal,
)
from PySide6.QtGui import (
    QColor, QDesktopServices, QFont, QIcon, QImage, QImageReader, QPainter, QPalette,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QFrame, QHBoxLayout, QHeaderView, QLayout, QMessageBox,
    QSizePolicy, QStackedWidget, QStyle, QStyledItemDelegate, QStyleOptionViewItem,
    QTableWidget, QTableWidgetItem, QWidget, QVBoxLayout, QToolButton, QLabel,
    QProgressBar, QProgressDialog, QStyleOptionProgressBar, QStylePainter, QLineEdit,
)
import shiboken6

from m110 import derived, objects, siril
from m110.ui.theme import muted_color, status_color, mono_font  # theme-driven (re-exported)
from m110.ui.theme.fonts import section_font, serif_font, tabular
from m110.ui.theme.tokens import SPACE


class FlowLayout(QLayout):
    """A layout that lays its items out left-to-right and wraps to the next line
    when the row is full — the standard Qt "flow layout", which Qt ships only as
    an example.

    Use it for a row of actions whose count varies: a `QHBoxLayout` reports its
    full width as its *minimum*, so inside a `QScrollArea` a long enough row
    stops shrinking and hands the whole pane a horizontal scrollbar instead. A
    flow layout's minimum is its widest single item, and it answers
    `heightForWidth`, so the scroll area grows the pane downward instead.
    """

    def __init__(self, parent=None, hspacing: int = -1, vspacing: int = -1):
        super().__init__(parent)
        self._items: list = []
        self._hspace = hspacing
        self._vspace = vspacing
        self.setContentsMargins(0, 0, 0, 0)

    # ── QLayout contract ──
    def addItem(self, item):
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int):
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientations(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    # ── helpers ──
    def horizontal_spacing(self) -> int:
        return self._hspace if self._hspace >= 0 else self._smart_spacing(Qt.Horizontal)

    def vertical_spacing(self) -> int:
        return self._vspace if self._vspace >= 0 else self._smart_spacing(Qt.Vertical)

    def _smart_spacing(self, orientation) -> int:
        parent = self.parent()
        if parent is None:
            return SPACE["sm"]
        if parent.isWidgetType():
            return parent.style().layoutSpacing(
                QSizePolicy.PushButton, QSizePolicy.PushButton, orientation)
        return parent.spacing()

    def _do_layout(self, rect, test_only: bool) -> int:
        m = self.contentsMargins()
        effective = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y = effective.x(), effective.y()
        line_height = 0
        hs, vs = self.horizontal_spacing(), self.vertical_spacing()
        for item in self._items:
            hint = item.sizeHint()
            next_x = x + hint.width() + hs
            if next_x - hs > effective.right() + 1 and line_height > 0:
                x = effective.x()
                y = y + line_height + vs
                next_x = x + hint.width() + hs
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            line_height = max(line_height, hint.height())
        return y + line_height - rect.y() + m.bottom()

# The three status words, the same everywhere (UI_ROADMAP 1.0 → Status hues +
# names): Deep · n% · Initial. "Deep" is explained once, in STATUS_TOOLTIP.
STATUS_LABEL = {"deep_stack": "Deep", "in_progress": "In progress",
                "initial": "Initial"}
STATUS_TOOLTIP = {
    "deep_stack": "Deep — reached its integration goal for this telescope",
    "in_progress": "Part-way to its integration goal",
    "initial": "Captured, but under a quarter of its integration goal",
}
# Per-cell role carrying the raw status key (e.g. "deep_stack") so the pill delegate
# can pick a theme color while the cell still sorts by its visible text.
STATUS_ROLE = Qt.ItemDataRole.UserRole + 7


def status_label(status: str | None, captured: bool,
                 progress: float | None = None) -> str:
    """A capture status's pill text. ``in_progress`` reads as its share of the
    integration goal ("62%") when `progress` (0..1) is known."""
    if not captured:
        return "—"
    if status == "in_progress" and progress is not None:
        return f"{int(progress * 100)}%"
    return STATUS_LABEL.get(status, status or "—")


# Capture status order, for sorting a status column by state, not by label text.
STATUS_RANK = {"initial": 0, "in_progress": 1, "deep_stack": 2}


def paint_status_chip(painter: QPainter, rect: QRectF, text: str, color: QColor):
    """Fill `rect` with the app's tasteful tinted-rounded status-chip look
    (alpha-tinted background, colored text, fully rounded) — the caller sizes
    and positions `rect`; this just paints into it. Shared by the Library
    table's `StatusPillDelegate` and the grid's `TileDelegate`."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    bg = QColor(color); bg.setAlpha(38)
    painter.setBrush(bg); painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
    painter.setPen(color)
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
    painter.restore()


def chip_color(status: str | None, option) -> QColor:
    """The status chip's colour for one painted item: the status's theme colour,
    except on a selected item, where it takes the selection's text colour — a blue
    "in progress" chip would otherwise vanish into a blue selection highlight."""
    if option.state & QStyle.StateFlag.State_Selected:
        # The selection's own text colour, in the group it's drawn in: macOS paints
        # an unfocused view's selection light grey with dark text, not blue + white.
        group = (QPalette.ColorGroup.Active if option.state & QStyle.StateFlag.State_Active
                 else QPalette.ColorGroup.Inactive)
        return option.palette.color(group, QPalette.ColorRole.HighlightedText)
    return status_color(status)


class StatusPillDelegate(QStyledItemDelegate):
    """Paints the capture status as a tasteful tinted rounded chip (color from the
    active theme via `STATUS_ROLE`), keeping the cell sortable by its plain text."""
    _HPAD = 10

    def paint(self, painter, option, index):
        # Let the base style paint the row/selection background (text suppressed).
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text = opt.text
        opt.text = ""
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)

        status = index.data(STATUS_ROLE)
        if not text or text == "—" or not status:
            painter.save()
            painter.setPen(muted_color())
            painter.drawText(option.rect, Qt.AlignmentFlag.AlignCenter, text or "—")
            painter.restore()
            return
        color = chip_color(status, option)
        fm = opt.fontMetrics
        h = fm.height() + 4
        w = fm.horizontalAdvance(text) + self._HPAD * 2
        rect = QRectF(option.rect.left() + 8, option.rect.center().y() - h / 2 + 1, w, h)
        paint_status_chip(painter, rect, text, color)

    def sizeHint(self, option, index):
        s = super().sizeHint(option, index)
        return QSize(s.width() + self._HPAD * 2 + 16, max(s.height(), 24))


class NumItem(QTableWidgetItem):
    """Table item that sorts by an arbitrary key (number or tuple)."""

    def __init__(self, text: str, sort_key):
        super().__init__(text)
        self._key = sort_key
        self.setFont(tabular())        # numbers stack in a column: tabular figures

    def __lt__(self, other):
        if isinstance(other, NumItem):
            return self._key < other._key
        return super().__lt__(other)


def _dark_temp(name: str) -> str | None:
    """The temperature a Seestar master's filename states ("…_13.9C_…" → "13.9"),
    for display only — the dark's real facts come from its header."""
    import re
    m = re.search(r"_(-?\d+(?:\.\d+)?)C_", name)
    return m.group(1) if m else None


def dark_labels(row: dict) -> list[str]:
    """The labels of the darks a session's telescope applied, in order — the same
    "Oct 15 21:52 · 13.9 °C" the Devices page's dark library shows. A rollup
    capture carries them (from the masters' headers); a plain session row only has
    the filenames, so they are read from those, for display only."""
    from m110 import calibration
    refs = row.get("dark_refs") or ([row["dark_ref"]] if row.get("dark_ref") else [])
    if row.get("dark_labels") and len(row["dark_labels"]) == len(refs):
        return list(row["dark_labels"])
    out = []
    for name in refs:
        t = _dark_temp(name)
        out.append(calibration.dark_label(calibration.device_clock(name),
                                          float(t) if t else None))
    return out


def dark_gap_item(row: dict) -> QTableWidgetItem:
    """A session's **Dark** cell: the dark its telescope subtracted on-device
    (inferred, `calibration.applied_darks`) and the widest gap between a sub's
    sensor temperature and the dark in use — "Oct 15 19:28 · 24.9 °C · Δ10.5 ⚠", or
    "3 darks · Δ6.7" when the telescope switched darks mid-capture (all of them in
    the tooltip) — sortable by the gap. The dark is named exactly as the Devices
    page's dark library names it. The ⚠ and the tooltip carry the warning, so it
    never rests on color alone."""
    from m110 import calibration
    from m110.ui import theme
    if not row.get("dark_ref"):
        it = NumItem("—", -1.0)
        it.setToolTip("No dark link: this telescope doesn't subtract darks on board, "
                      "or the capture predates its dark library.")
        return it
    gap = row.get("dark_gap_c")
    warn = gap is not None and gap > calibration.DARK_GAP_WARN_C
    labels = dark_labels(row)
    text = (labels[0] if len(labels) == 1 else f"{len(labels)} darks") + \
           (f" · Δ{gap:.1f}" if gap is not None else "") + (" ⚠" if warn else "")
    it = NumItem(text, gap if gap is not None else -1.0)
    tmin, tmax = row.get("temp_min"), row.get("temp_max")
    tip = [("Darks the telescope applied on-device, in order:" if len(labels) > 1
            else "Dark the telescope applied on-device:")]
    tip += [f"  {lab}" for lab in labels]
    tip.append(f"Link: {row.get('dark_link')} (rule {row.get('dark_rule')})"
               + (" for the first; the switches are inferred" if len(labels) > 1 else ""))
    if tmin is not None and tmax is not None:
        tip.append(f"Sensor during the capture: {tmin:g}–{tmax:g} °C")
    if warn:
        tip.append(f"More than {calibration.DARK_GAP_WARN_C:g} °C off: hot pixels in "
                   "the drifted subs are over- or under-subtracted. m110-stack "
                   "--max-dark-gap can leave them out.")
        it.setForeground(QColor(theme.active_tokens().warn))
    it.setToolTip("\n".join(tip))
    return it
    gap, dt = row.get("dark_gap_c"), row.get("dark_temp_c")
    warn = gap is not None and gap > calibration.DARK_GAP_WARN_C
    temps = [t for t in (_dark_temp(n) for n in row.get("dark_refs") or []) if t]
    text = ("→".join(temps) + " °C" if len(temps) > 1
            else f"{dt:g} °C" if dt is not None else "?") + \
           (f" · Δ{gap:.1f}" if gap is not None else "") + (" ⚠" if warn else "")
    it = NumItem(text, gap if gap is not None else -1.0)
    tmin, tmax = row.get("temp_min"), row.get("temp_max")
    refs = row.get("dark_refs") or [row["dark_ref"]]
    tip = [("Darks the telescope applied on-device, in order: " if len(refs) > 1
            else "Dark the telescope applied on-device: ") + ", ".join(refs),
           f"Link: {row.get('dark_link')} (rule {row.get('dark_rule')})"
           + (" for the first; the switches are inferred" if len(refs) > 1 else "")]
    if tmin is not None and tmax is not None:
        tip.append(f"Sensor during the capture: {tmin:g}–{tmax:g} °C")
    if warn:
        tip.append(f"More than {calibration.DARK_GAP_WARN_C:g} °C off: hot pixels in "
                   "the drifted subs are over- or under-subtracted. m110-stack "
                   "--max-dark-gap can leave them out.")
        it.setForeground(QColor(theme.active_tokens().warn))
    it.setToolTip("\n".join(tip))
    return it


def make_numeric(item: QTableWidgetItem, mono: bool = False) -> QTableWidgetItem:
    """Right-align a numeric cell and give it **tabular figures** in the system font,
    so columns of numbers line up. `mono=True` is for genuinely technical strings
    only (a FITS value, a filename). Returns the item for chaining."""
    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    item.setFont(mono_font() if mono else tabular())
    return item


def targets_for_slug(slug: str) -> list[str]:
    """Capture targets (Images/<target>/) that feed this catalog object."""
    by_folder = derived.load_totals().get("by_folder", {})
    return [f for f, info in by_folder.items() if slug in info.get("slugs", [])]


# ── external-app launch (#19: Process in… / Open In…) ────────────────────────

def working_dirs_for_slug(slug: str) -> list[tuple[str, Path]]:
    """(label, dir) for every Siril working directory across an object's capture
    targets — one (target, sandbox) for the common case, or one row per
    per-filter job folder when the sandbox is split. Single-filter sandbox dirs
    are named "siril"; per-filter job dirs carry the filter name."""
    out: list[tuple[str, Path]] = []
    for tgt in targets_for_slug(slug):
        out.extend(_labelled_dirs(tgt))
    return out


def can_process_slug(slug: str) -> bool:
    """True if the object has a processing working folder to launch/reveal."""
    return bool(working_dirs_for_slug(slug))


def _labelled_dirs(target: str) -> list[tuple[str, Path]]:
    """(label, dir) for one capture target's Siril working dirs."""
    return [(target if d.name == "siril" else f"{target} · {d.name}", d)
            for d in siril.working_dirs(target)]


def target_working_dirs(target: str) -> list[tuple[str, Path]]:
    """(label, dir) for one capture target's Siril working dirs."""
    return _labelled_dirs(target)


SIRIL_ACTION = "Process in Siril"


def add_siril_actions(menu, dirs: list[tuple[str, Path]]) -> dict:
    """Add "Process in Siril" to `menu` for `dirs` and return {action: dir}.

    One working folder → one plain entry. Several (a sandbox split into job
    folders, or an object fed by more than one capture target) → a "Process in
    Siril" **submenu** with one entry per folder. Every choice lives in the one
    menu the user already opened: a second popup at the cursor after the first
    closes was easy to miss, and read as "nothing happened". No dirs → nothing
    added. `QMenu.exec` returns a submenu's action like any other, so callers
    dispatch with ``chosen in acts``."""
    if not dirs:
        return {}
    if len(dirs) == 1:
        return {menu.addAction(SIRIL_ACTION): dirs[0][1]}
    sub = menu.addMenu(SIRIL_ACTION)
    return {sub.addAction(lbl): d for lbl, d in dirs}


REMATCH_ACTION = "Re-match Calibration…"
REMATCH_MENU = "Re-match Calibration"


def rematch_targets_for_slug(slug: str) -> list[str]:
    """The object's capture targets that have a Siril working folder — what
    Re-match Calibration can act on (the dialog works one target at a time)."""
    return [t for t in targets_for_slug(slug) if siril.working_dirs(t)]


def add_rematch_actions(menu, targets: list[str]) -> dict:
    """Add "Re-match Calibration…" to `menu` for `targets`; return {action: target}.

    Same shape as :func:`add_siril_actions`: one target → one plain entry;
    several (an object fed by more than one capture target) → a submenu with one
    entry per target. No targets → nothing added."""
    if not targets:
        return {}
    if len(targets) == 1:
        return {menu.addAction(REMATCH_ACTION): targets[0]}
    sub = menu.addMenu(REMATCH_MENU)
    return {sub.addAction(f"{t}…"): t for t in targets}


TARGET_ACTION = "Merge or Rename Capture Target…"
TARGET_MENU = "Merge or Rename Capture Target"


def add_target_actions(menu, targets: list[str]) -> dict:
    """Add "Merge or Rename Capture Target…" to `menu` for `targets` (#241);
    return {action: target}. Same shape as :func:`add_rematch_actions`."""
    if not targets:
        return {}
    if len(targets) == 1:
        return {menu.addAction(TARGET_ACTION): targets[0]}
    sub = menu.addMenu(TARGET_MENU)
    return {sub.addAction(f"{t}…"): t for t in targets}


def stack_in_stackingwizard(parent, slug: str) -> None:
    """Open StackingWizard and reveal the finishing sandbox for it to be pointed at.

    Reveal *and* launch, deliberately. StackingWizard takes no arguments at all —
    verified in its shipped bytecode, not assumed — so M110 can start it and
    nothing more; the folder chooser is the only way in, and the point of the
    reveal is that the right folder is already on screen when it asks. From there
    its recursive walk finds `astrowizard/lights/` and it writes the master back
    into that root itself."""
    from m110 import config, launch      # local, like the other launch helpers
    prepared = [config.astrowizard_dir(t) for t in targets_for_slug(slug)
                if (config.astrowizard_dir(t) / "lights").is_dir()]
    base = prepared[0] if prepared else None
    if base is None:
        QMessageBox.information(
            parent, "Stack in StackingWizard",
            "This object has no finishing folder with frames in it yet. Tick "
            "AstroWizard in Settings › Processing, and "
            "M110 will set one up on the next refresh.")
        return
    reveal_in_manager(base)
    try:
        launch.launch_processing("stackingwizard", base)
    except launch.LaunchError as exc:
        QMessageBox.information(
            parent, "Stack in StackingWizard",
            f"{exc}\n\nThe folder is open — point StackingWizard at it yourself.")


def launch_siril(parent, working_dir: Path) -> None:
    """Launch Siril with `working_dir` as its working directory; on failure,
    explain and offer to reveal the folder instead."""
    from m110 import launch
    try:
        launch.launch_processing("siril", working_dir)
    except launch.LaunchError as exc:
        box = QMessageBox(parent)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Process in Siril")
        box.setText(str(exc))
        box.setInformativeText(
            "Opening the working folder instead — set it as Siril's working "
            "directory. You can set Siril's location in Settings › "
            "Tools.")
        reveal_btn = box.addButton("Reveal folder", QMessageBox.AcceptRole)
        box.addButton("OK", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is reveal_btn:
            reveal_in_manager(working_dir)


def open_in_default(path) -> None:
    """Open a file/dir with the OS default application."""
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def reveal_label() -> str:
    """The platform's name for `reveal_in_manager` — what a menu item should say."""
    import sys
    if sys.platform == "darwin":
        return "Reveal in Finder"
    if sys.platform.startswith("win"):
        return "Show in Explorer"
    return "Reveal in file manager"


def reveal_in_manager(path) -> None:
    """Show `path` in the OS file manager. A file is **selected** in its folder
    (Finder ``open -R``, Explorer ``/select,``); a folder is opened. Linux file
    managers have no portable select, so a file opens its folder there."""
    import subprocess
    import sys
    p = Path(path)
    if p.is_file() and sys.platform == "darwin":
        from m110 import launch
        subprocess.Popen(["/usr/bin/open", "-R", str(p)], env=launch._child_env(),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return
    if p.is_file() and sys.platform.startswith("win"):
        subprocess.Popen(["explorer", f"/select,{p}"])
        return
    target = p if p.is_dir() else p.parent
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))


TABLE_ROW_HEIGHT = 26     # compact density (1.0): ~24–28 px rows, no toggle

_H_MASK = (Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignRight
           | Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignJustify)
_HEADER_PROBE_ROWS = 8    # rows sampled for a column's alignment


def column_alignment(model, col: int) -> Qt.AlignmentFlag:
    """The horizontal alignment a column's **cells** use: the first non-empty cell's
    `TextAlignmentRole` among the top few rows (left when unset). A column of
    numbers is right-aligned cell by cell (`make_numeric`); this reads that back."""
    if model is None:
        return Qt.AlignmentFlag.AlignLeft
    for row in range(min(model.rowCount(), _HEADER_PROBE_ROWS)):
        idx = model.index(row, col)
        if not idx.data(Qt.ItemDataRole.DisplayRole):
            continue
        a = idx.data(Qt.ItemDataRole.TextAlignmentRole)
        if a is None:
            return Qt.AlignmentFlag.AlignLeft
        h = Qt.AlignmentFlag(int(a)) & _H_MASK
        return h if h else Qt.AlignmentFlag.AlignLeft
    return Qt.AlignmentFlag.AlignLeft


class AlignedHeader(QHeaderView):
    """A horizontal table header whose section titles align **with their column**:
    a right-aligned number column gets a right-aligned title (HIG; critique §1.5).

    Every table goes through `compact_table`, so this is the one place the rule
    lives — a page only has to right-align its number cells (`make_numeric`) and the
    title follows. An explicit `TextAlignmentRole` on the header item still wins."""

    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setSectionsClickable(True)
        self.setHighlightSections(True)

    def setModel(self, model):
        old = self.model()
        if old is not None:
            for sig in (old.rowsInserted, old.modelReset, old.layoutChanged,
                        old.dataChanged):
                try:
                    sig.disconnect(self._repaint)
                except (RuntimeError, TypeError):
                    pass
        super().setModel(model)
        if model is not None:
            # Titles follow the cells, so repaint when the cells change. The header
            # is its own widget: Qt doesn't repaint it for a cell edit.
            for sig in (model.rowsInserted, model.modelReset, model.layoutChanged,
                        model.dataChanged):
                sig.connect(self._repaint)

    def _repaint(self, *_):
        self.viewport().update()

    def section_alignment(self, logical: int) -> Qt.AlignmentFlag:
        m = self.model()
        if m is None:
            return self.defaultAlignment()
        explicit = m.headerData(logical, Qt.Orientation.Horizontal,
                                Qt.ItemDataRole.TextAlignmentRole)
        if explicit is not None:
            return Qt.AlignmentFlag(int(explicit))
        return column_alignment(m, logical) | Qt.AlignmentFlag.AlignVCenter

    # The sort indicator is drawn at the section's right edge, and the styled
    # header doesn't shrink the label for it — so a right-aligned title ran under
    # the arrow ("+ nev"). Pad a sorted right-aligned title by the arrow's room.
    _SORT_ROOM = "  "     # two en spaces (don't collapse like ASCII spaces)

    def initStyleOptionForIndex(self, option, logical):
        super().initStyleOptionForIndex(option, logical)
        align = self.section_alignment(logical)
        option.textAlignment = align
        if (align & Qt.AlignmentFlag.AlignRight and self.isSortIndicatorShown()
                and self.sortIndicatorSection() == logical):
            option.text = option.text + self._SORT_ROOM


class RowBandFiller(QObject):
    """Carry each row's stripe and selection across the strip past the last column.

    Qt paints alternating-row and selection colour only inside cells. Tables no
    longer stretch a right-aligned last column (that pushed numbers away from their
    titles), so their columns often end short of the table's right edge — and the
    rows' bands stopped there, under a header that runs the full width. Native
    macOS tables carry both bands to the edge; this does the same.

    An event filter on the viewport: it paints the empty strip just before the
    table paints its cells (the viewport's background is already filled), so it
    never draws over a cell. Colours come from the table's palette, which the
    stylesheet's `alternate-background-color` / `selection-background-color` set."""

    def __init__(self, table):
        super().__init__(table)      # parented: no Python ref back to the table,
        table.viewport().installEventFilter(self)   # which would keep it alive

    def empty_strip_left(self) -> int:
        """Viewport x where the columns end (== viewport width when they fill it)."""
        h = self.parent().horizontalHeader()
        return h.length() - h.offset()

    def eventFilter(self, obj, event):
        if event.type() == event.Type.Paint and obj is self.parent().viewport():
            self._paint(obj, event.rect())
        return False

    def _paint(self, vp, clip) -> None:
        t = self.parent()
        x0 = self.empty_strip_left()
        model = t.model()
        if x0 >= vp.width() or model is None:
            return
        n = model.rowCount(t.rootIndex())
        if n == 0:
            return
        first = t.rowAt(max(clip.top(), 0))
        if first < 0:
            return
        last = t.rowAt(clip.bottom())
        if last < 0:
            last = n - 1
        pal = t.palette()
        group = (QPalette.ColorGroup.Disabled if not t.isEnabled()
                 else QPalette.ColorGroup.Active if t.isActiveWindow()
                 else QPalette.ColorGroup.Inactive)
        sel = t.selectionModel()
        root = t.rootIndex()
        p = QPainter(vp)
        try:
            for row in range(first, last + 1):
                if t.isRowHidden(row):
                    continue
                if sel is not None and sel.isRowSelected(row, root):
                    color = pal.color(group, QPalette.ColorRole.Highlight)
                elif t.alternatingRowColors() and t.verticalHeader().visualIndex(row) % 2:
                    color = pal.color(group, QPalette.ColorRole.AlternateBase)
                else:
                    continue
                y = t.rowViewportPosition(row)
                p.fillRect(QRect(x0, y, vp.width() - x0, t.rowHeight(row)), color)
        finally:
            p.end()


def compact_table(t: QTableWidget) -> QTableWidget:
    """The 1.0 table look: compact rows, no cell grid (alternating rows separate
    them), headers aligned with their columns rather than centered — a right-aligned
    number column gets a right-aligned title (`AlignedHeader`)."""
    t.verticalHeader().setDefaultSectionSize(TABLE_ROW_HEIGHT)
    t.verticalHeader().setMinimumSectionSize(TABLE_ROW_HEIGHT - 4)
    t.setShowGrid(False)
    if not isinstance(t.horizontalHeader(), AlignedHeader):
        old = t.horizontalHeader()
        hdr = AlignedHeader(t)
        hdr.setStretchLastSection(old.stretchLastSection())
        t.setHorizontalHeader(hdr)
    if t.findChild(RowBandFiller) is None:
        RowBandFiller(t)
    t.horizontalHeader().setDefaultAlignment(
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    return t


def keep_identity_column(tbl: QTableWidget, col: int = 0) -> None:
    """Never elide the column that says which row is which (Object, Target, Device).

    The column sizes itself to its contents — live, so a row thumbnail that lands
    after the table was fitted widens it instead of cutting "NGC 6888" to "NG…" —
    and stops being user-resizable. Give the slack to a descriptive column instead
    (`stretch_last`)."""
    tbl.horizontalHeader().setSectionResizeMode(
        col, QHeaderView.ResizeMode.ResizeToContents)


def clear_layout(layout) -> None:
    """Empty a layout for a rebuild, **hiding** what it held.

    `deleteLater()` alone leaves the old widgets visible children until control
    returns to the loop that posted the delete — and a modal opened right after a
    rebuild (a sync's backup nudge) runs its own nested loop, which doesn't run
    them. The old tables then paint over the new ones until the modal closes.
    Hiding and unparenting first takes them off screen at once."""
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()
            continue
        sub = item.layout()
        if sub is not None:
            clear_layout(sub)
            sub.deleteLater()


def make_table(headers: list[str], stretch_last: bool = False) -> QTableWidget:
    """A read-only, row-selectable, sortable, compact table (vertical header hidden)."""
    t = compact_table(QTableWidget(0, len(headers)))
    t.setHorizontalHeaderLabels(headers)
    t.setEditTriggers(QTableWidget.NoEditTriggers)
    t.setSelectionBehavior(QTableWidget.SelectRows)
    t.setSelectionMode(QTableWidget.SingleSelection)
    t.verticalHeader().setVisible(False)
    t.setSortingEnabled(True)
    t.setAlternatingRowColors(True)
    if stretch_last:
        t.horizontalHeader().setStretchLastSection(True)
    return t


def fit_table_height(tbl: QTableWidget, max_rows: int | None = None,
                     half_row_pad: bool = True) -> None:
    """Size a populated table to its content so it neither truncates a row nor
    leaves dead space. Call **after** rows are inserted.

    `header + frame + Σ row heights` (+ ½ a row when `half_row_pad`, which both
    stops the last row clipping and — when capped — peeks the next row as a scroll
    hint). With `max_rows`, height caps at that many rows and the vertical scrollbar
    turns on for the rest; otherwise the whole table is shown with no inner scroll."""
    tbl.resizeRowsToContents()
    n = tbl.rowCount()
    default_h = tbl.verticalHeader().defaultSectionSize()
    row_h = tbl.rowHeight(0) if n else default_h
    shown = n if (max_rows is None or n <= max_rows) else max_rows
    body = sum(tbl.rowHeight(i) for i in range(shown)) if n else default_h
    pad = row_h // 2 if half_row_pad else 0
    capped = max_rows is not None and n > max_rows
    tbl.setVerticalScrollBarPolicy(
        Qt.ScrollBarAsNeeded if capped else Qt.ScrollBarAlwaysOff)
    header = tbl.horizontalHeader().height() + 2 * tbl.frameWidth()
    tbl.setFixedHeight(header + body + pad)


# The app QSS pads table items — `QTableView::item { padding: xs sm }` in
# `theme/qss.py` — and Qt lays a cell **widget** out inside that padded rect too.
# Nothing else knows about it: `resizeColumnsToContents` measures *items* and skips
# cell widgets entirely, and the default row height is sized for one line of text.
# So a row of buttons gets clipped in both directions at once — horizontally into a
# column sized for an empty item, vertically into a ~24 px row when the buttons need
# 30. Kept in the same units the stylesheet uses (not hardcoded pixels) so the two
# can't drift; `tests/test_ui_cell_widgets.py::test_padding_constants_match_the_stylesheet`
# fails the build if they ever do.
#
# These two lines and the `QTableView::item` rule in `theme/qss.py` are ONE edit, and
# the failure is asymmetric: lowering these WITHOUT the QSS hands a cell widget less
# room than it needs and clips it (measured: a 30px button given 26px), while lowering
# the QSS without these only wastes a few pixels. That regex test is the guard —
# don't "simplify" it away.
CELL_WIDGET_PAD_H = 2 * (SPACE["sm"] - 2)
CELL_WIDGET_PAD_V = 2 * (SPACE["xs"] // 2)


def drain_worker(worker):
    """Wait for a QThread to genuinely finish, then schedule its deletion. Returns
    None so a caller clears its reference in one line: `self._w = drain_worker(self._w)`.

    **Every** drop of a worker reference should go through here, because the unsafe
    version is not obviously unsafe. Our workers emit their result signals from
    *inside* `run()` (`done`/`failed`/`probed`), so a slot connected to them runs on
    the GUI thread while the worker thread is still executing its last statements.
    Dropping the reference there with a bare `deleteLater()` leaves a **live QThread
    parented to the dialog with nobody holding it**: closing the dialog then runs
    `QObjectPrivate::deleteChildren()` over a running thread, which is a qFatal —
    "QThread: Destroyed while thread is still running" — and an instant SIGABRT, not
    a catchable exception.

    Worse, it slips past the `_stop_worker`-style teardown guards, which check
    `is not None` after the reference has already been cleared. The guard looks
    present and does nothing.

    The `wait()` costs nothing on the finish path (`run()` is one statement from
    returning) and is the entire point on the teardown path. `export_dialog` learned
    this in isolation; three other dialogs kept the unsafe version until a user hit
    it by closing the Backup dialog while a slow destination probe was mid-flight."""
    if worker is None:
        return None
    if worker.isRunning():
        worker.wait()
    worker.deleteLater()
    return None


def fit_cell_widgets(tbl: QTableWidget, *cols: int) -> None:
    """Size `cols` — and every row — so no cell **widget** is clipped.

    Call **after** the rows are populated and **before** `fit_table_height`, which
    sums row heights and would otherwise bake in the pre-growth ones.

    Rows are measured across *all* columns, not just `cols`: a combo box in an
    un-listed column raises the row just as a button does. Widths are only touched
    for the columns you name, so a stretch column stays stretchy.

    This replaces per-page magic numbers. The Import page's holding table carried
    hand-tuned widths (150/130/210) from the first time this bit — issue #65, the
    *Assign* button clipped to *ssig* — which fixed that row and nothing else, and
    silently goes stale the moment a label, the font, or the padding changes."""
    rows, cols_n = tbl.rowCount(), tbl.columnCount()
    grid = 1 if tbl.showGrid() else 0       # the grid line eats a pixel of the cell
    for c in cols:
        need = max((tbl.cellWidget(r, c).sizeHint().width()
                    for r in range(rows) if tbl.cellWidget(r, c) is not None),
                   default=0)
        if need:
            tbl.setColumnWidth(c, need + CELL_WIDGET_PAD_H + grid)
    tallest = max((tbl.cellWidget(r, c).sizeHint().height()
                   for r in range(rows) for c in range(cols_n)
                   if tbl.cellWidget(r, c) is not None), default=0)
    if tallest:
        # Set the *minimum section size*, not per-row heights: `fit_table_height`
        # (and any later reload) calls `resizeRowsToContents`, which re-measures
        # from the items and would drop a row straight back to one line of text —
        # cell widgets aren't consulted. A minimum is a floor Qt won't resize below,
        # so it survives, and it keeps the rows uniform rather than only growing
        # whichever ones happen to hold a widget.
        tbl.verticalHeader().setMinimumSectionSize(
            tallest + CELL_WIDGET_PAD_V + grid)
        for r in range(rows):
            tbl.setRowHeight(r, max(tbl.rowHeight(r),
                                    tallest + CELL_WIDGET_PAD_V + grid))


def section_label(text: str) -> QLabel:
    """A panel section label: tracked small capitals, muted (``DETAILS``)."""
    lbl = QLabel(text)
    lbl.setProperty("type", "section")
    lbl.setFont(section_font())
    return lbl


def serif_label(text: str, kind: str = "title", *, bold: bool = False,
                italic: bool = False) -> QLabel:
    """A Newsreader label at a type-scale role ('display' 30 · 'title' 22 ·
    'heading' 17), lining numerals forced — object names and titles."""
    from m110.ui.theme.tokens import FONT_SIZE
    lbl = QLabel(text)
    lbl.setProperty("type", kind)
    lbl.setFont(serif_font(FONT_SIZE[kind],
                           weight=QFont.Weight.DemiBold if bold else QFont.Weight.Normal,
                           italic=italic))
    return lbl


def object_title(designation: str, name: str = "", kind: str = "title") -> QLabel:
    """An object's name as a star atlas sets it: the designation in a strong serif,
    the common name in italic beside it (``M81 *Bode's Galaxy*``)."""
    import html
    lbl = serif_label("", kind)
    lbl.setTextFormat(Qt.TextFormat.RichText)
    text = f"<span style='font-weight:600'>{html.escape(designation)}</span>"
    if name:
        text += f"&nbsp; <i>{html.escape(name)}</i>"
    lbl.setText(text)
    lbl.setWordWrap(True)
    return lbl


class CollapsibleSection(QWidget):
    """A titled group whose body toggles open/closed via its header — the
    macOS-native disclosure-triangle pattern (a rotating arrow beside a bold
    title). `on_toggle(expanded)` fires on every change so the owning page can
    persist the open/closed state across a rebuild (pages reload on window focus,
    which would otherwise reset every section to its default). Add content to
    `.body` (a QVBoxLayout)."""

    def __init__(self, title: str, expanded: bool = True, on_toggle=None, parent=None):
        super().__init__(parent)
        self._on_toggle = on_toggle
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self._btn = QToolButton()
        self._btn.setText(title)
        self._btn.setCheckable(True)
        self._btn.setChecked(expanded)
        self._btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self._btn.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow)
        self._btn.setObjectName("sectionHeader")     # tracked small caps (QSS)
        self._btn.setFont(section_font())
        self._btn.toggled.connect(self._on_toggled)
        lay.addWidget(self._btn)
        self._body = QWidget()
        self.body = QVBoxLayout(self._body)
        self.body.setContentsMargins(18, 2, 0, 6)
        lay.addWidget(self._body)
        self._body.setVisible(expanded)

    def set_title(self, title: str):
        self._btn.setText(title)

    def _on_toggled(self, on: bool):
        self._btn.setArrowType(Qt.DownArrow if on else Qt.RightArrow)
        self._body.setVisible(on)
        if self._on_toggle is not None:
            self._on_toggle(on)


# ── async row thumbnails (Library / Sessions / Processing) ──────────────────

ROW_THUMB_SIZE = 20   # matches StatusPillDelegate's sizeHint floor — no row growth

# Two center-crop tunings, keyed alongside (path, size) in the cache since the
# same source decoded for a tiny row icon vs. a bigger grid/gallery tile wants
# a different crop. "row": aggressive half-width square, tuned for ~20px icons
# where a full-frame squash reads as noise. "square": a milder min(w, h) crop
# (matches detail._square_icon()'s tuning) for tiles big enough to keep more
# of the frame.
_thumb_cache: dict[tuple[str, int, str], tuple[float, QImage]] = {}
_THUMB_CACHE_CAP = 512


def _shown(img: QImage) -> QPixmap:
    """The cache keeps the decoded original; night vision filters on the way out,
    so toggling it repaints from cache rather than re-decoding."""
    from m110.ui import theme
    return QPixmap.fromImage(theme.display_image(img))


class _ThumbSignals(QObject):
    done = Signal(str, int, str, object)   # path, size, crop, QImage | None


class _ThumbLoadTask(QRunnable):
    """Decodes one image at a target size off the UI thread, then crops to a
    center square before the final scale-down. Smart-scope frames put the
    subject dead-center, and heroes aren't square (often letterboxed) — at
    icon size a full-frame squash reads as noise, while a tight center crop
    reads as the object. Builds a QImage (thread-safe), never a QPixmap
    (main-thread only)."""

    def __init__(self, path: str, size: int, crop: str, signals: _ThumbSignals):
        super().__init__()
        self._path, self._size, self._crop, self._signals = path, size, crop, signals

    def run(self):
        img = QImageReader(self._path).read()
        if img.isNull():
            self._signals.done.emit(self._path, self._size, self._crop, None)
            return
        w, h = img.width(), img.height()
        side = max(min(w, h) if self._crop == "square" else min(w // 2, h), 1)
        crop = img.copy((w - side) // 2, (h - side) // 2, side, side)
        scaled = crop.scaled(self._size, self._size,
                              Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self._signals.done.emit(self._path, self._size, self._crop, scaled)


def source_stamp(path) -> tuple | None:
    """Which version of an image file a decode was asked for: (mtime_ns, size), or
    None when it can't be stat'ed. Identity only — "is this still the file we
    decoded" — never a statement about when the picture was made."""
    try:
        st = os.stat(path)
    except (OSError, TypeError):
        return None
    return (st.st_mtime_ns, st.st_size)


class ThumbnailSlots:
    """The decoded thumbnail shown for each key, and which version of its source
    file (`source_stamp`) it came from.

    Views decode a hero again as their cells grow, and a smaller decode can land
    after a larger one; keeping the larger one is right only while both are the
    *same picture*. When the source changes (an Import finished work picks a new
    hero) the new decode must win even if it is smaller — the old rule kept the
    previous, sharper hero for as long as the tiles stayed narrower than when it
    was first decoded, which after opening the inspector was for good. A decode of
    a version that has since been re-requested is dropped instead."""

    def __init__(self):
        self._pixmaps: dict[str, QPixmap] = {}
        self._held: dict[str, tuple | None] = {}     # key -> stamp of the pixmap shown
        self._wanted: dict[str, tuple | None] = {}   # key -> stamp last requested

    def get(self, key: str) -> QPixmap | None:
        return self._pixmaps.get(key)

    def want(self, key: str, path) -> tuple | None:
        """Record that `key` is being decoded from `path` as it is now; pass the
        returned stamp to `offer` with the decode."""
        stamp = source_stamp(path)
        self._wanted[key] = stamp
        return stamp

    def offer(self, key: str, pm, stamp: tuple | None = None) -> bool:
        """Show `pm` for `key` unless it is stale; True when it was taken."""
        if pm is None or pm.isNull():
            return False
        if key in self._wanted and self._wanted[key] != stamp:
            return False      # decoded from a version that has since been replaced
        old = self._pixmaps.get(key)
        if (old is not None and not old.isNull() and self._held.get(key) == stamp
                and old.width() > pm.width()):
            return False      # the same picture, already decoded sharper
        self._pixmaps[key] = pm
        self._held[key] = stamp
        return True

    def retain(self, keys) -> None:
        """Forget every key not in `keys` (a rebuild keeps the rest to avoid a flash
        of empty cells while they decode again)."""
        keys = set(keys)
        for d in (self._pixmaps, self._held, self._wanted):
            for k in [k for k in d if k not in keys]:
                del d[k]


def _qt_owners(callback) -> tuple:
    """The Qt objects a thumbnail `callback` will touch: its bound `self`, the
    objects its closure captured, and its default arguments — the shapes every
    caller writes (`lambda pm, s=slug: self._on_thumb(s, pm)`,
    `lambda pm, it=item: _set_icon(it, pm)`)."""
    candidates = [getattr(callback, "__self__", None)]
    candidates += list(getattr(callback, "__defaults__", None) or ())
    for cell in getattr(callback, "__closure__", None) or ():
        try:
            candidates.append(cell.cell_contents)
        except ValueError:          # an unfilled cell
            pass
    return tuple(o for o in candidates if isinstance(o, shiboken6.Shiboken.Object))


def _owners_alive(owners) -> bool:
    return all(shiboken6.isValid(o) for o in owners)


class ThumbnailLoader(QObject):
    """Async, cached small-image loader for table/grid icon cells. Decodes off
    the UI thread and memo-caches by (path, size, crop, mtime) so re-sorts/
    rebuilds don't redecode; a re-render (mtime change) invalidates the entry.

    **Callback lifetime.** A loader is shared by a page and outlives the widgets
    that ask it for thumbnails: the Overview rebuilds its `CatalogBoard` after a
    sync, a table clears its items, while their decodes are still in flight. A
    callback that lands after the Qt object it would touch was destroyed is
    dropped here, for every caller: the loader notes the Qt objects the callback
    is bound to or captured (`_qt_owners`) when it is queued, and skips it once
    any of them is deleted (`shiboken6.isValid`). Calling it anyway raised
    "Internal C++ object (CatalogBoard) already deleted" (1.0.0b2 crash report)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._signals = _ThumbSignals()
        self._signals.done.connect(self._on_done)
        self._pending: dict[tuple[str, int, str], tuple[float, list]] = {}

    def request(self, path: Path, size: int, callback, crop: str = "row"):
        """callback(QPixmap | None) — called immediately on a cache hit, else
        once the background decode completes. `crop`: "row" (aggressive,
        tiny row icons) or "square" (milder, bigger tiles)."""
        key = (str(path), size, crop)
        try:
            mtime = path.stat().st_mtime
        except OSError:
            callback(None)
            return
        cached = _thumb_cache.get(key)
        if cached and cached[0] == mtime:
            callback(_shown(cached[1]))
            return
        entry = (callback, _qt_owners(callback))
        pending = self._pending.get(key)
        if pending is not None:
            pending[1].append(entry)
            return
        self._pending[key] = (mtime, [entry])
        QThreadPool.globalInstance().start(_ThumbLoadTask(key[0], size, crop, self._signals))

    def _on_done(self, path: str, size: int, crop: str, img):
        key = (path, size, crop)
        entry = self._pending.pop(key, None)
        if entry is None:
            return
        mtime, callbacks = entry
        pm = None
        if img is not None:
            if len(_thumb_cache) > _THUMB_CACHE_CAP:
                _thumb_cache.clear()
            _thumb_cache[key] = (mtime, img)
            pm = _shown(img)
        for cb, owners in callbacks:
            if _owners_alive(owners):     # its widget may be gone by now
                cb(pm)


def modal_loop_active() -> bool:
    """True while a modal dialog or a popup (menu, combo drop-down) is up.

    Those run a **nested event loop**, and anything `deleteLater()`'d inside one
    is destroyed as soon as that loop iterates — i.e. while the C++ event handler
    that opened it is still on the stack. Rebuilding a page from under a nested
    loop therefore frees the very widget Qt is mid-dispatch on
    (`QAbstractItemView::mouseDoubleClickEvent` resuming on a deleted view = the
    0.3.0b3 SIGSEGV). Callers that tear down widgets must wait this out."""
    return (QApplication.activeModalWidget() is not None
            or QApplication.activePopupWidget() is not None)


def defer(widget, fn) -> None:
    """Run `fn` after the current Qt event handler has returned.

    For anything opening a modal/popup out of an item-view signal
    (`itemDoubleClicked`, `customContextMenuRequested`, …): those are emitted
    from inside the view's own C++ mouse handler, so a nested loop started there
    keeps that frame alive across every event it pumps. Deferring by one event
    cycle means no nested loop ever runs beneath an item-view frame. `widget` is
    the context object — if it's destroyed first, `fn` never runs."""
    QTimer.singleShot(0, widget, fn)


def connect_context_menu(view, handler) -> None:
    """Wire a custom context menu on `view`, opened **after** the mouse handler
    returns (`defer`). Every right-click menu goes through here: a `QMenu.exec()`
    called straight from `customContextMenuRequested` runs its nested loop inside
    the view's C++ mouse handler, so any rebuild that lands meanwhile deletes the
    view mid-dispatch. `handler` takes the click position."""
    view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    view.customContextMenuRequested.connect(
        lambda pos: defer(view, lambda: handler(pos)))


def drain_thumbnail_pool(msecs: int = 5000) -> None:
    """Block until background thumbnail decodes finish.

    `ThumbnailLoader` decodes images on the **global** `QThreadPool`. A task still
    running on a pool thread when Qt is torn down — app quit, or a test's
    QApplication teardown — runs native Qt image code against a half-destroyed Qt
    and **segfaults**: the intermittent CI SIGSEGV (exit 139) that passes on
    re-run, and a rare crash on quit mid-load. Call this before teardown so no
    decode outlives Qt. Best-effort — returns after `msecs` even if one is stuck."""
    QThreadPool.globalInstance().waitForDone(msecs)


class RowThumbnails:
    """Wires a table's rows to async hero thumbnails (`objects.hero_path`).
    Call `reset()` at the start of each table (re)build, `add(slug, item)` per
    captured row. A completed decode is applied to whichever item(s) are
    current for that slug — since `reset()` replaces the tracking dict on every
    rebuild, a callback that lands after a rebuild simply finds nothing (or the
    current row) for a stale slug, never a deleted Qt item."""

    def __init__(self, loader: ThumbnailLoader, size: int = ROW_THUMB_SIZE):
        self._loader = loader
        self._size = size
        self._items: dict[str, list] = {}

    def reset(self):
        self._items = {}

    def _placeholder(self) -> QIcon:
        pm = QPixmap(self._size, self._size)
        pm.fill(Qt.GlobalColor.transparent)
        return QIcon(pm)

    def add(self, slug: str, item: QTableWidgetItem):
        # Reserve the thumbnail's width now, with a transparent placeholder: the
        # table is fitted before the async decode lands, and an icon arriving later
        # would push the name into an elided "NG…". It also keeps every row's name
        # at the same indent, whether or not the object has a hero yet.
        item.setIcon(self._placeholder())
        hp = objects.hero_path(slug)
        if hp is None:
            return
        self._items.setdefault(slug, []).append(item)
        self._loader.request(hp, self._size, lambda pm, slug=slug: self._apply(slug, pm))

    def _apply(self, slug: str, pm):
        if pm is None:
            return
        icon = QIcon(pm)
        for item in self._items.get(slug, []):
            if shiboken6.isValid(item):   # the table may have been torn down
                item.setIcon(icon)


class SegmentStack(QStackedWidget):
    """A QStackedWidget that sizes to its **current** page, not its widest one.

    A plain stack reports `max(page.sizeHint())` and stretches the current page
    to that, so parking a 2-button segment next to a 4-button one hands the short
    control ~100px of surplus. `make_segment`'s buttons are Fixed-width, and a
    QBoxLayout with nowhere to put surplus spreads it *between* the items — which
    is how "List | Grid" ended up drawn as two detached buttons rather than one
    joined pill.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.currentChanged.connect(lambda _i: self.updateGeometry())

    def sizeHint(self):
        w = self.currentWidget()
        return w.sizeHint() if w is not None else super().sizeHint()

    def minimumSizeHint(self):
        w = self.currentWidget()
        return w.minimumSizeHint() if w is not None else super().minimumSizeHint()


def make_segment(items, active_key):
    """A joined macOS-style segmented control: exclusive checkable buttons packed
    into a bordered frame (`#segControl` / `#segButton` in the QSS). `items` =
    [(key, label)]. Returns (frame, group, {key: button}).

    Shared so every segment in the app is the same control — the Library's
    Deep-sky|Media and List|Grid|Feed|Map rows, and the sky map's N|S toggle.
    """
    frame = QFrame()
    frame.setObjectName("segControl")
    row = QHBoxLayout(frame)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(0)
    group = QButtonGroup(frame)
    group.setExclusive(True)
    btns: dict[str, QToolButton] = {}
    n = len(items)
    for i, (key, label) in enumerate(items):
        b = QToolButton()
        b.setObjectName("segButton")
        # Position so the QSS can round only the outer corners of the end buttons.
        b.setProperty("segpos", "solo" if n == 1 else
                      "first" if i == 0 else "last" if i == n - 1 else "mid")
        b.setText(label)
        b.setCheckable(True)
        b.setCursor(Qt.PointingHandCursor)
        group.addButton(b)
        btns[key] = b
        row.addWidget(b)
    btns[active_key].setChecked(True)
    return frame, group, btns


# ── header-bar controls (the shell toolbar; UI_ROADMAP → 1.0 redesign) ────────

def make_view_switcher(items, active_key):
    """An icon segmented control for view modes (List · Grid · Map) — the same
    `#segControl` as `make_segment`, with Lucide icons and the label as tooltip.
    `items` = [(key, icon_name, label)]. Returns (frame, group, {key: button})."""
    from m110.ui.theme import icons
    frame, group, btns = make_segment([(k, "") for k, _i, _l in items], active_key)
    frame.setProperty("iconSegments", True)
    for key, icon_name, label in items:
        b = btns[key]
        b.setIcon(icons.icon(icon_name, "text_secondary", selected_role="text_primary"))
        b.setProperty("iconName", icon_name)
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        b.setToolTip(f"View as {label}")
        b.setAccessibleName(label)
    return frame, group, btns


def restyle_view_switcher(btns: dict) -> None:
    """Re-tint a view switcher's icons after a theme change."""
    from m110.ui.theme import icons
    for b in btns.values():
        name = b.property("iconName")
        if name:
            b.setIcon(icons.icon(name, "text_secondary", selected_role="text_primary"))


class SearchField(QLineEdit):
    """A real search field: leading magnifier, clear button, `search` role so the
    shell's Edit › Find (⌘F) can focus it. The magnifier is a token-tinted icon, so
    it re-tints itself when the theme changes (night vision included)."""

    def __init__(self, placeholder: str = "Search"):
        super().__init__()
        from m110.ui import theme
        from m110.ui.theme import icons
        self.setObjectName("searchField")
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        self.setAccessibleName(placeholder)
        self._glyph = self.addAction(icons.icon("search", "text_secondary"),
                                     QLineEdit.ActionPosition.LeadingPosition)
        self.setMinimumWidth(160)
        self.setMaximumWidth(240)
        mgr = theme.manager()
        if mgr is not None:
            mgr.changed.connect(self.restyle)

    def restyle(self) -> None:
        from m110.ui.theme import icons
        self._glyph.setIcon(icons.icon("search", "text_secondary"))


def make_search_field(placeholder: str = "Search"):
    return SearchField(placeholder)


def header_group(widgets, parent=None) -> QWidget:
    """Pack a page's toolbar controls into one row the shell's header bar can adopt.
    Created hidden under the page, so a standalone page keeps ownership."""
    w = QWidget(parent)
    w.setObjectName("headerControls")
    row = QHBoxLayout(w)
    row.setContentsMargins(0, 0, 0, 0)
    from m110.ui.theme.tokens import SPACE
    row.setSpacing(SPACE["sm"])
    for x in widgets:
        row.addWidget(x)
    w.hide()
    return w


class _SpacedProgressBar(QProgressBar):
    """A progress bar that keeps `gap` px of empty space under itself.

    QProgressDialog has no layout: it puts Cancel `PM_LayoutVerticalSpacing` below
    the bar, and the macOS style reports -1 there, so the two touch. The dialog
    sizes and places everything from the bar's `sizeHint`, so the gap goes in the
    hint and the bar paints only the top part (a QSS margin opens the gap too, but
    the percentage is still centred in the whole rect and hangs below the bar)."""

    def __init__(self, gap: int, parent=None):
        super().__init__(parent)
        self._gap = gap

    def sizeHint(self) -> QSize:
        return super().sizeHint() + QSize(0, self._gap)

    def minimumSizeHint(self) -> QSize:
        return super().minimumSizeHint() + QSize(0, self._gap)

    def paintEvent(self, _event):
        opt = QStyleOptionProgressBar()
        self.initStyleOption(opt)
        opt.rect = self.rect().adjusted(0, 0, 0, -self._gap)
        QStylePainter(self).drawControl(QStyle.CE_ProgressBar, opt)


class ProgressDialog(QProgressDialog):
    """The app's progress dialog: a QProgressDialog with room between the bar and
    Cancel. Use it in place of QProgressDialog everywhere."""

    def __init__(self, label: str, cancel: str, minimum: int, maximum: int,
                 parent=None):
        super().__init__(label, cancel, minimum, maximum, parent)
        self.setBar(_SpacedProgressBar(SPACE["md"], self))
        # setBar resets the range to the new bar's 0..100 — put the caller's back.
        self.setRange(minimum, maximum)
