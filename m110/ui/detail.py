"""Shared per-object detail pane — the inspector (used by the Catalog page; opened
from anywhere).

In the 1.0 order (mock A): the hero, whole, in a full-width slot on the well · the
serif title and its facts · an **Integration** card (total, progress to the goal,
status) · **Details** as an aligned key/value grid · **Processing** actions ·
**Notes** (the object's `journal.md`, shown without its own `# title` line; Edit
shows the raw file) · the gallery (double-click → image viewer) · integration
goals per telescope · the processing-status and sessions tables.
"""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, QSize, QUrl, Signal
from PySide6.QtGui import QPixmap, QIcon, QImageReader, QDesktopServices
from PySide6.QtWidgets import (
    QLabel, QWidget, QVBoxLayout, QHBoxLayout, QTextBrowser, QListWidget,
    QListWidgetItem, QScrollArea, QPlainTextEdit, QPushButton, QTableWidgetItem,
    QToolButton, QMenu, QMessageBox, QDialog, QFrame, QGridLayout, QProgressBar,
    QSizePolicy,
)

from m110 import (build_images, config, derived, devices, integration_goals, objects,
                  processing, refresh, siril)
from m110.build_derived import session_device
from m110.ui import theme
from m110.ui.handoff_dialog import can_hand_off
from m110.ui.image_viewer import ScalableImage, ImageViewer
from m110.ui.theme import icons
from m110.ui.theme.fonts import tabular
from m110.ui.widgets import (
    status_label, targets_for_slug, make_table, make_numeric, keep_identity_column,
    fit_table_height,
    working_dirs_for_slug, launch_siril, stack_in_stackingwizard, open_in_default,
    reveal_in_manager, reveal_label, defer, connect_context_menu, FlowLayout,
    dark_gap_item, section_label, object_title, serif_font, STATUS_TOOLTIP,
)


_GALLERY_TILE = 120   # px — square icon size for the object-page contact sheet



def _section_label(text: str) -> QLabel:
    lbl = section_label(text)
    lbl.setContentsMargins(0, theme.tokens.SPACE["md"], 0, 0)
    return lbl


def _fmt_hm(minutes: float) -> str:
    m = int(round(minutes or 0))
    return f"{m // 60}:{m % 60:02d}"


def fmt_duration(minutes: float) -> str:
    """Integration in words for the inspector card: "29 h 57 m", "45 m", "20 h"."""
    m = int(round(minutes or 0))
    h, m = divmod(m, 60)
    if not h:
        return f"{m} m"
    return f"{h} h" if not m else f"{h} h {m:02d} m"


def facts_line(e: dict) -> str:
    """The line under the title: "Galaxy · mag 6.9 · 27′×14′ · Feb–Apr"."""
    kind = str(e.get("type") or "").replace("_", " ").strip()
    bits = [kind[:1].upper() + kind[1:]] if kind else []
    if e.get("magnitude") is not None:
        bits.append(f"mag {e['magnitude']}")
    if e.get("size"):
        bits.append(str(e["size"]))
    if e.get("season"):
        bits.append(str(e["season"]))
    return " · ".join(bits)


def details_rows(slug: str, e: dict, t: dict | None) -> list[tuple[str, str]]:
    """The inspector's DETAILS grid, in order: what was captured (sessions,
    frames, filters, last capture, telescope) and then what the object is
    (catalogs, type, magnitude, size, season, coordinates, …). One list, so the
    old "Object details" paragraph and the status line's numbers live in one place."""
    from m110 import catalog
    t = t or {}
    rows: list[tuple[str, str]] = []
    if t:
        rows.append(("Sessions", str(t.get("session_count", 0))))
        rows.append(("Frames", f"{int(t.get('frames', 0) or 0):,}"))
        if t.get("filters"):
            rows.append(("Filters", " · ".join(t["filters"])))
        if t.get("last_capture"):
            rows.append(("Last capture", str(t["last_capture"])))
        devs = sorted(t.get("by_device") or {})
        if devs:
            reg = devices.load_registry()
            rows.append(("Telescope" if len(devs) == 1 else "Telescopes",
                         ", ".join(devices.label(d, reg) for d in devs)))
    cats = catalog.catalogs_for_slug(slug)
    if cats:
        rows.append(("Catalogs", ", ".join(f"{n} ({d})" for n, d in cats)))
    if e.get("type"):
        rows.append(("Type", str(e["type"]).replace("_", " ")))
    if e.get("magnitude") is not None:
        rows.append(("Magnitude", str(e["magnitude"])))
    if e.get("size"):
        rows.append(("Size", str(e["size"])))
    if e.get("season"):
        rows.append((f"Season (at {_SEASON_LATITUDE})", str(e["season"])))
    # Coordinates: prefer the Library entry, else the bundled reference (so a
    # migrated store without per-entry coords still shows them). Both decimal
    # degrees and sexagesimal (HMS/DMS) — the latter for mounts that want it.
    ra, dec = e.get("ra_deg"), e.get("dec_deg")
    if ra is None or dec is None:
        rd = catalog.load_coords().get(slug)
        if rd:
            ra, dec = rd
    if ra is not None and dec is not None:
        rows.append(("RA", f"{_ra_hms(ra)}  ({float(ra):.4f}°)"))
        rows.append(("Dec", f"{_dec_dms(dec)}  ({float(dec):+.4f}°)"))
    if e.get("filter"):
        rows.append(("Filter rule", str(e["filter"])))
    targets = targets_for_slug(slug)
    if targets:
        rows.append(("Capture targets", ", ".join(sorted(targets))))
    # A framing whose frames don't stack with the object's main capture (a
    # mosaic) is tracked apart, so its hours are missing from the total above —
    # say where they went rather than letting them vanish.
    apart = [(f, d) for f, d in (t.get("framings") or {}).items() if not d.get("counted")]
    for folder, d in sorted(apart):
        rows.append((f"Tracked separately · {folder}",
                     f"{_fmt_hm(d.get('integration_min', 0.0))} · "
                     f"{d.get('frames', 0)} frames · "
                     f"{d.get('session_count', 0)} sessions "
                     f"(not stackable with the above)"))
    if e.get("notes"):
        rows.append(("Remarks", str(e["notes"])))
    rows.append(("Slug", slug))
    return rows


class _NotesView(QTextBrowser):
    """The rendered notes, as tall as their text: the pane scrolls, so a fixed
    220 px box only left a well of empty space under a two-line note (or a
    second scrollbar under a long one)."""

    def __init__(self, markdown: str):
        super().__init__()
        self.setProperty("type", "notes")              # the notebook voice: serif
        self.setFont(serif_font(theme.tokens.FONT_SIZE["section"]))
        self.setOpenExternalLinks(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.document().documentLayout().documentSizeChanged.connect(self._fit)
        self.setMarkdown(markdown)

    def _fit(self, *_):
        doc_h = self.document().size().height()
        m = self.contentsMargins()
        self.setFixedHeight(max(40, int(doc_h) + m.top() + m.bottom() + 4))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.document().setTextWidth(self.viewport().width())
        self._fit()


def _notes_view(markdown: str) -> QTextBrowser:
    return _NotesView(markdown)


def _gallery_meta(slug: str, im: dict) -> dict[str, str]:
    """Best-effort display metadata for one gallery image, for the viewer's
    info overlay — derived only from what's already computed in derived.py,
    never guessed beyond what the data model actually supports (e.g. filter
    is only included when every session for this object agrees on one)."""
    meta: dict[str, str] = {}
    if im.get("label"):
        meta["Source"] = im["label"]
    if im.get("mtime"):
        meta["Date"] = datetime.fromtimestamp(im["mtime"]).strftime("%Y-%m-%d")
    if im.get("size_mb") is not None:
        meta["Size"] = f"{im['size_mb']:.1f} MB"
    for f in derived.load_processing().get("queue", []):
        if slug in f.get("slugs", []) and f.get("latest_processed") == im.get("name"):
            sm = f.get("stack_meta")
            if sm:
                meta["Integration"] = f"{sm['stack_integration_hms']} ({sm['stack_frames']} fr)"
            break
    filters = derived.totals_by_slug().get(slug, {}).get("filters", [])
    if len(filters) == 1:
        meta["Filter"] = filters[0]
    return meta


def _square_icon(path, size: int) -> QIcon:
    """A center-cropped-to-square QIcon for the gallery grid. Cached thumbs
    aren't square (aspect-preserved from the source frame), so letterboxing
    them inside a square icon leaves dead space on two sides — crop first."""
    img = QImageReader(str(path)).read()
    if img.isNull():
        return QIcon()
    w, h = img.width(), img.height()
    side = min(w, h)
    crop = img.copy((w - side) // 2, (h - side) // 2, side, side)
    scaled = crop.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return QIcon(theme.display_pixmap(scaled))


# The bundled season strings are hand-set for ~40°N (the reference site). Real
# latitude-aware season derivation arrives with the planning phase (ROADMAP item 1);
# until then we label the implied latitude rather than imply universality.
_SEASON_LATITUDE = "40°N"


def _ra_hms(deg: float) -> str:
    """RA decimal degrees → sexagesimal hours, e.g. 202.4696 → '13h29m52.7s'."""
    h = float(deg) / 15.0
    hh = int(h)
    mm = int((h - hh) * 60)
    ss = (h - hh - mm / 60) * 3600
    return f"{hh:02d}h{mm:02d}m{ss:04.1f}s"


def _dec_dms(deg: float) -> str:
    """Dec decimal degrees → signed sexagesimal, e.g. 47.1952 → '+47°11′43″'."""
    d = float(deg)
    sign = "-" if d < 0 else "+"
    d = abs(d)
    dd = int(d)
    mm = int((d - dd) * 60)
    ss = (d - dd - mm / 60) * 3600
    return f"{sign}{dd:02d}°{mm:02d}′{ss:02.0f}″"


class DetailPane(QScrollArea):
    # Opens/closes the journal editor → the shell locks nav + actions so a
    # selection change or auto-refresh can't discard in-progress edits.
    editing_changed = Signal(bool)
    # The user asks to import finished processing output for an object.
    import_requested = Signal(str)
    # Object Notes were saved → other views (e.g. the Journal feed) should reload.
    saved = Signal(str)
    # The user dismissed the pane (✕) — the host page decides what that means
    # (e.g. clear the table selection, go back to a full-width table).
    closed = Signal()
    # An integration goal was set or cleared; derived data is already rebuilt, so
    # every view showing a status should reload.
    goals_changed = Signal()

    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self._content = QWidget()
        s = theme.tokens.SPACE
        # Two stacked layouts: the hero's slot runs edge to edge (no margins), the
        # body below it is padded. Everything but the hero goes in `_lay`.
        outer = QVBoxLayout(self._content)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self._hero_slot = QVBoxLayout()
        self._hero_slot.setContentsMargins(0, 0, 0, 0)
        outer.addLayout(self._hero_slot)
        self._lay = QVBoxLayout()
        self._lay.setAlignment(Qt.AlignTop)
        self._lay.setContentsMargins(s["md"], s["md"], s["md"], s["md"])
        self._lay.setSpacing(s["sm"])
        outer.addLayout(self._lay, 1)
        self.setWidget(self._content)
        # The title block — name, facts, ✕ at the top right — is pinned above the
        # scrolling body: a child of the scroll area itself (not of `_content`),
        # with the viewport pushed down to make room for it (`_place_header`). The
        # name and the close button never scroll away, and the hero sits under it.
        self._header = QFrame(self)
        self._header.setObjectName("inspectorHeader")
        self._header_lay = QVBoxLayout(self._header)
        self._header_lay.setContentsMargins(s["md"], s["md"], s["md"], s["sm"])
        self._header_lay.setSpacing(s["xs"])
        self._header.hide()
        # Viewport margins don't move the scrollbars: a spacer the header's height
        # at the top of the vertical one starts it below the header, not under it.
        self._bar_spacer = QWidget()
        self._bar_spacer.setFixedHeight(0)
        self.addScrollBarWidget(self._bar_spacer, Qt.AlignTop)
        self._current = None        # (slug, e, t) of the shown object
        self._goal_models: list[str] = []
        self._editing = False
        self._gallery = None
        self._galleries = []        # one QListWidget per finished/working group
        self._gallery_items = []    # [{name, path, meta}, ...] for the viewer
        self._hero_widget = None    # ScalableImage for the current hero (right-click)
        self.placeholder()

    def is_editing(self) -> bool:
        return self._editing

    @staticmethod
    def _has_finished_work(slug: str) -> bool:
        """Any registered workflow with output waiting — not just Siril, since
        an AstroWizard finish is the other half of the handoff this pane offers."""
        return any(processing.workflows_with_output(t)
                   for t in targets_for_slug(slug))

    @staticmethod
    def _has_working_folder(slug: str) -> bool:
        return any(config.siril_dir(t).is_dir() for t in targets_for_slug(slug))

    def _siril_button(self, dirs) -> QPushButton:
        """"Process in Siril": one working folder launches on click; a split
        sandbox (per-filter / per-calibration job folders, or several capture
        targets) gets a drop-down on the button itself, one entry per folder —
        the choice is visible where the user clicked, never a second popup."""
        btn = QPushButton("Process in Siril")
        btn.setToolTip("Launch Siril with this object's working "
                       "folder set as the working directory")
        if len(dirs) == 1:
            btn.clicked.connect(
                lambda _=False, d=dirs[0][1]: launch_siril(self, d))
            return btn
        menu = QMenu(btn)
        for label, d in dirs:
            # Deferred: `triggered` fires inside the menu's own loop, and the
            # launch can open a fallback dialog.
            menu.addAction(label).triggered.connect(
                lambda _=False, d=d: defer(self, lambda: launch_siril(self, d)))
        btn.setMenu(menu)
        btn.setToolTip("Launch Siril in one of this object's working folders "
                       "(split by filter or calibration)")
        return btn

    def _reveal_working_folder(self, slug: str):
        """Open the object's Siril sandbox(es) in the file manager, so the user
        sets Siril's working directory to the sandbox itself (not the object dir
        one level up, where output goes unnoticed by the importer)."""
        opened = False
        for tgt in targets_for_slug(slug):
            sb = config.siril_dir(tgt)
            if sb.is_dir():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(sb)))
                opened = True
        if not opened:
            QMessageBox.information(
                self, "Reveal working folder",
                "No processing working folder exists yet for this object — it's "
                "created automatically after you import captures.")

    def _send_to_astrowizard(self, slug: str):
        """Preview-then-confirm handoff of one stack (ROADMAP item 14a).

        Imported lazily: this pulls `m110.stacking`, which is only ever needed
        when the user actually asks for a handoff.
        """
        from m110.ui.handoff_dialog import HandoffDialog

        dlg = HandoffDialog(slug, parent=self)
        if dlg.exec():
            # The sandbox is new content on disk — let the shell pick it up.
            self.saved.emit(slug)

    def _clear(self):
        self._gallery = None
        self._galleries = []
        self._hero_widget = None
        self._clear_layout(self._header_lay)
        self._header.hide()                     # placeholder + editor: no header
        self._place_header()
        self._clear_layout(self._hero_slot)
        self._clear_layout(self._lay)

    def _place_header(self):
        """Fit the pinned header to the pane's width (the title wraps) and push the
        viewport — and its scrollbar — down by its height."""
        fw = self.frameWidth()
        w = self.width() - 2 * fw
        h = 0
        if not self._header.isHidden():
            lay = self._header_lay
            h = (lay.totalHeightForWidth(w) if lay.hasHeightForWidth()
                 else lay.totalSizeHint().height())
            self._header.setGeometry(fw, fw, w, h)
            self._header.raise_()
        if self.viewportMargins().top() != h:
            self.setViewportMargins(0, h, 0, 0)
            self._bar_spacer.setFixedHeight(h)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_header()

    @staticmethod
    def _clear_layout(layout):
        # Recurses into nested layouts (addLayout): their buttons (Edit /
        # Save+Cancel) must go too, or they leak and pile up on every re-render
        # (and clicking a stale one can crash on teardown).
        from m110.ui.widgets import clear_layout
        clear_layout(layout)

    def placeholder(self):
        self._current = None
        self._clear()
        self._lay.addWidget(QLabel("Select an object to see details."))

    def show_object(self, slug: str, e: dict, t: dict):
        self._current = (slug, e, t)
        self._goal_models = []
        self._editing = False
        self._clear()
        captured = bool(t)

        from m110 import catalog
        ids = catalog.object_identifiers(slug, e)

        # 1 · the hero: a full-width slot on the well, the whole image fitted in it.
        hp = objects.hero_path(slug)
        if hp:
            pm = theme.display_pixmap(QPixmap(str(hp)))
            if not pm.isNull():
                self._hero_widget = ScalableImage(pm, max_height=460, fit="contain")
                self._hero_widget.setCursor(Qt.PointingHandCursor)
                self._hero_widget.setToolTip("Double-click to open in the viewer")
                self._hero_widget.doubleClicked.connect(self._open_hero_viewer)
                connect_context_menu(self._hero_widget, self._hero_context_menu)
                self._hero_slot.addWidget(self._hero_widget)

        # 2 · the title block, pinned above the hero (`_header`): serif name + its
        # facts, and the close button at the pane's top right.
        title = object_title(" · ".join(ids), e.get("name") or "")
        self._close_btn = QToolButton()
        self._close_btn.setIcon(icons.icon("x"))
        self._close_btn.setAutoRaise(True)
        self._close_btn.setToolTip("Close")
        self._close_btn.setAccessibleName("Close")
        self._close_btn.setCursor(Qt.PointingHandCursor)
        self._close_btn.clicked.connect(self.closed.emit)
        header_row = QHBoxLayout()
        header_row.addWidget(title, 1)
        header_row.addWidget(self._close_btn, 0, Qt.AlignTop)
        self._header_lay.addLayout(header_row)
        facts = QLabel(facts_line(e))
        facts.setProperty("muted", True)
        facts.setWordWrap(True)
        self._header_lay.addWidget(facts)
        self._header.show()
        self._place_header()

        fm, body = objects.read_journal(slug)
        if fm.get("hero_caption"):
            cap = QLabel(fm["hero_caption"])
            cap.setWordWrap(True)
            cap.setProperty("caption", True)
            self._lay.addWidget(cap)

        # 3 · Integration · 4 · Details · 5 · Processing
        self._lay.addWidget(self._integration_card(t))
        self._add_details_section(slug, e, t)
        if captured:
            self._add_action_row(slug)

        # 6 · Notes — without the journal's own `# id — name` (the title above
        # already says it); Edit shows the file as written.
        header = QHBoxLayout()
        header.addWidget(_section_label("Notes"))
        header.addStretch(1)
        edit_btn = QPushButton("Edit")
        edit_btn.setToolTip("Edit this object's notes (Objects/<id>/journal.md)")
        edit_btn.clicked.connect(self._enter_edit)
        header.addWidget(edit_btn, 0, Qt.AlignBottom)
        self._lay.addLayout(header)
        shown = objects.strip_title_heading(body)
        if shown.strip():
            self._lay.addWidget(_notes_view(objects.journal_to_markdown(shown)))
        else:
            empty = QLabel("<i>No notes yet — click Edit to start.</i>")
            empty.setProperty("muted", True)
            self._lay.addWidget(empty)

        imgs = [im for im in derived.images_for(slug) if im.get("thumb")]
        if imgs:
            # Per-image state = the tier (finished/ folder → "finished", stacks /
            # device-stacks → "working"), overridden by the user's curation (#17).
            curation = objects.get_curation(slug)
            self._gallery_items = []
            self._galleries = []
            finished = [im for im in imgs if self._img_state(im, curation) == "finished"]
            working = [im for im in imgs if self._img_state(im, curation) == "working"]
            gal_head = QHBoxLayout()
            gal_head.addWidget(_section_label(f"Gallery ({len(imgs)})"))
            gal_head.addStretch(1)
            hint = QLabel("Double-click to view · right-click to curate")
            hint.setProperty("caption", True)
            gal_head.addWidget(hint, 0, Qt.AlignBottom)
            self._lay.addLayout(gal_head)
            if finished:
                self._add_gallery_group("Finished", finished, slug)
            if working:
                # Label the working group only when there's also a finished one to
                # distinguish (a fresh object is all "working" — no need to shout).
                self._add_gallery_group("Working files" if finished else None,
                                        working, slug)
            self._gallery = self._galleries[0] if self._galleries else None

        # 7 · the per-telescope goals and the two tables
        if captured:
            self._add_goals_section(slug, e, t)
            self._add_processing_section(slug)
            self._add_sessions_section(slug)

        self._lay.addStretch(1)

    # ---- 1.0 inspector blocks ----
    def _integration_card(self, t: dict) -> QFrame:
        """Total integration, a bar to the goal, and the status in words —
        "Deep · goal 20 h on Seestar S50" — for the telescope model the object's
        status rolls up to (`progress_model`). Uncaptured: says so."""
        card = QFrame()
        card.setProperty("card", True)
        card.setObjectName("integrationCard")
        s = theme.tokens.SPACE
        v = QVBoxLayout(card)
        v.setContentsMargins(s["md"], s["sm"] + 2, s["md"], s["sm"] + 2)
        v.setSpacing(s["xs"] + 2)
        top = QHBoxLayout()
        top.addWidget(QLabel("Integration"))
        top.addStretch(1)
        total = QLabel(fmt_duration(t.get("integration_min", 0.0)) if t else "—")
        f = tabular(total.font())
        f.setWeight(f.Weight.DemiBold)
        total.setFont(f)
        total.setObjectName("integrationTotal")
        top.addWidget(total)
        v.addLayout(top)
        if not t:
            note = QLabel("Not captured yet")
            note.setProperty("muted", True)
            v.addWidget(note)
            return card
        status = t.get("status")
        progress = max(0.0, min(1.0, float(t.get("progress") or 0.0)))
        bar = QProgressBar()
        bar.setObjectName("integrationBar")
        bar.setProperty("status", status or "")
        bar.setRange(0, 1000)
        bar.setValue(round(progress * 1000))
        bar.setTextVisible(False)
        bar.setFixedHeight(6)
        bar.setToolTip(f"{int(progress * 100)}% of the integration goal")
        v.addWidget(bar)
        v.addWidget(self._status_line(t))
        return card

    @staticmethod
    def _status_line(t: dict) -> QLabel:
        status = t.get("status")
        words = status_label(status, True, t.get("progress"))      # Deep · 62% · Initial
        model = t.get("progress_model")
        goal_min = ((t.get("by_model") or {}).get(model) or {}).get("goal_min")
        text = words
        if goal_min:
            reg = devices.load_registry()
            text += (f" · goal {fmt_duration(goal_min)} on "
                     f"{integration_goals.model_label(model, reg)}")
        c = theme.status_color(status)
        lbl = QLabel(f"<span style='color:{c.name()}'>●</span>&nbsp; {text}")
        lbl.setTextFormat(Qt.RichText)
        lbl.setProperty("muted", True)
        lbl.setWordWrap(True)
        lbl.setToolTip(STATUS_TOOLTIP.get(status, ""))
        lbl.setObjectName("integrationStatus")
        return lbl

    def _add_details_section(self, slug: str, e: dict, t: dict):
        """DETAILS: capture facts first (what you shot), then the object's own
        (what it is), as an aligned key/value grid — not a paragraph of
        `Key: value` lines."""
        self._lay.addWidget(_section_label("Details"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(theme.tokens.SPACE["lg"])
        grid.setVerticalSpacing(theme.tokens.SPACE["xs"])
        grid.setColumnStretch(1, 1)
        for r, (k, val) in enumerate(details_rows(slug, e, t)):
            key = QLabel(k)
            key.setProperty("muted", True)
            key.setAlignment(Qt.AlignLeft | Qt.AlignTop)
            value = QLabel(val)
            value.setWordWrap(True)
            value.setTextInteractionFlags(Qt.TextSelectableByMouse)
            value.setFont(tabular(value.font()))
            value.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            grid.addWidget(key, r, 0)
            grid.addWidget(value, r, 1)
        self._lay.addLayout(grid)


    def _add_goals_section(self, slug: str, e: dict, t: dict):
        """One row per telescope model that captured the object, plus the one
        Planning is set to: its progress against its integration goal, and one Set
        goal… button (its dialog also offers Use default for a goal you set)."""
        reg = devices.load_registry()
        goals = integration_goals.load()
        by_model = t.get("by_model") or {}
        models = sorted(by_model, key=lambda m: (-by_model[m].get("fraction", 0.0), m))
        active = integration_goals.active_model(reg)
        if active not in models:
            models.append(active)
        self._lay.addWidget(_section_label("Integration goals"))
        self._goal_models = list(models)          # Object › Set Goal… uses the first
        for model in models:
            have = (by_model.get(model) or {}).get("integration_min", 0.0)
            goal, source = integration_goals.resolve(slug, e.get("type"), model, goals, reg)
            _factor, calibrated = integration_goals.speed_factor(model, reg)
            whose = ("your goal" if source == integration_goals.SOURCE_USER
                     else "default" if calibrated else "default — f-ratio unknown")
            frac = integration_goals.fraction(have, goal)
            row = QHBoxLayout()
            text = QLabel(
                f"<b>{integration_goals.model_label(model, reg)}</b> · "
                f"{have:.0f} of {goal:.0f} min ({int(frac * 100)}%) · {whose}")
            text.setTextFormat(Qt.RichText)
            # Wraps, so a long model name + progress never sets the pane's minimum
            # width (unwrapped, it clipped the buttons at the default window size).
            text.setWordWrap(True)
            reason = goals.get(slug, {}).get(model, {}).get("reason")
            if reason:
                text.setToolTip(reason)
            row.addWidget(text, 1)
            set_btn = QPushButton("Set Goal…")
            set_btn.clicked.connect(
                lambda _=False, m=model: self._set_goal(slug, e, m))
            row.addWidget(set_btn, 0, Qt.AlignTop)
            self._lay.addLayout(row)

    def _set_goal(self, slug: str, e: dict, model: str):
        from m110 import catalog
        from m110.ui.goal_dialog import GoalDialog
        reg = devices.load_registry()
        goals = integration_goals.load()
        goal, src = integration_goals.resolve(slug, e.get("type"), model, goals, reg)
        _f, calibrated = integration_goals.speed_factor(model, reg)
        dlg = GoalDialog(
            catalog.object_label(catalog.object_identifiers(slug, e)) or slug,
            integration_goals.model_label(model, reg), goal,
            integration_goals.default_goal(e.get("type"), model, reg),
            goals.get(slug, {}).get(model, {}).get("reason", ""),
            calibrated=calibrated, custom=src == integration_goals.SOURCE_USER,
            parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            if dlg.use_default():
                integration_goals.clear_goal(slug, model)
            else:
                integration_goals.set_goal(slug, model, dlg.minutes(), dlg.reason())
        except integration_goals.GoalsFileUnreadable as exc:
            QMessageBox.warning(self, "Couldn't save the goal", str(exc))
            return
        self._goals_saved(slug, e)

    def _goals_saved(self, slug: str, e: dict):
        """Statuses follow the goal at once: rebuild derived data (no scan), show
        this object afresh, and tell the host every other view is stale. Deferred:
        the re-render tears down the very button whose click is still running."""
        refresh.rederive()

        def rerender():
            self.show_object(slug, e, derived.totals_by_slug().get(slug, {}))
            self.goals_changed.emit()
        defer(self, rerender)

    def _add_action_row(self, slug: str):
        """PROCESSING: the object's processing actions, as one wrapping row, with
        **Process in Siril** as the accent button (the usual next step).

        Sits *below* the hero and the facts: the pane opens on the picture and
        what's known about it, and the tool buttons are the next step, not the
        headline. A `FlowLayout` rather than a `QHBoxLayout` — with every workflow available
        this is five buttons, and a horizontal box's minimum width is the sum of
        theirs, which in a `QScrollArea` meant the whole pane grew a horizontal
        scrollbar in any window narrower than the row. The flow row wraps instead.

        Processing-prep happens automatically (per the Preferences workflow
        setting), so there is no manual "Prepare" button — offer import when a
        sandbox has finished output to bring back, and a Reveal that opens the
        sandbox so Siril's working directory is set to the right place."""
        btn_row = FlowLayout(hspacing=theme.tokens.SPACE["sm"],
                             vspacing=theme.tokens.SPACE["sm"])
        if self._has_finished_work(slug):
            imp_btn = QPushButton("Import Finished Work…")
            imp_btn.setToolTip("Bring your processed renders/stack into the "
                               "Library and tidy the working folder")
            imp_btn.clicked.connect(lambda: self.import_requested.emit(slug))
            btn_row.addWidget(imp_btn)
        if self._has_working_folder(slug):
            siril_btn = self._siril_button(working_dirs_for_slug(slug))
            # Outside a dialog `default` only styles: the accent fill (QSS
            # `QPushButton:default`), like the default button of a sheet.
            siril_btn.setDefault(True)
            btn_row.addWidget(siril_btn)
            rev_btn = QPushButton("Reveal Working Folder")
            rev_btn.setToolTip("Open this object's Siril working folder "
                               "(Images/<target>/siril/). Point Siril's "
                               "working directory here — not the folder above it.")
            rev_btn.clicked.connect(
                lambda _=False, s=slug: self._reveal_working_folder(s))
            btn_row.addWidget(rev_btn)
        # Gated on having a *stack*, not a working folder: a device stack or
        # an imported one is just as finishable as a fresh Siril result, and
        # a target can have those with no sandbox at all.
        if can_hand_off(slug):
            aw_btn = QPushButton("Send to AstroWizard…")
            aw_btn.setToolTip("Link one of this object's stacks into its "
                              "AstroWizard folder, ready to open")
            aw_btn.clicked.connect(
                lambda _=False, s=slug: self._send_to_astrowizard(s))
            sw_btn = QPushButton("Stack in StackingWizard…")
            sw_btn.setToolTip("Open StackingWizard on this object's frames, "
                              "ready to stack and hand to AstroWizard")
            sw_btn.clicked.connect(
                lambda _=False, s=slug: stack_in_stackingwizard(self, s))
            btn_row.addWidget(sw_btn)
            btn_row.addWidget(aw_btn)
        if btn_row.count():
            self._lay.addWidget(_section_label("Processing"))
            self._lay.addLayout(btn_row)
        else:
            btn_row.deleteLater()

    # ---- enrichment sections (Phase 3) ----
    def _section_table(self, title: str, headers: list[str], rows: list[list],
                       numeric: tuple[int, ...] = ()):
        """A titled read-only table; `numeric` columns are right-aligned with
        tabular figures (their headers follow — `widgets.AlignedHeader`)."""
        self._lay.addWidget(_section_label(title))
        tbl = make_table(headers)
        tbl.setSortingEnabled(False)
        for r in rows:
            i = tbl.rowCount()
            tbl.insertRow(i)
            for c, val in enumerate(r):
                item = val if isinstance(val, QTableWidgetItem) else QTableWidgetItem(val)
                if c in numeric:
                    make_numeric(item)
                tbl.setItem(i, c, item)
        tbl.resizeColumnsToContents()
        keep_identity_column(tbl, 0)
        fit_table_height(tbl, max_rows=6)      # whole row fits; scroll past 6 rows
        self._lay.addWidget(tbl)

    def _add_processing_section(self, slug: str):
        queue = [f for f in derived.load_processing().get("queue", [])
                 if slug in f.get("slugs", [])]
        if not queue:
            return
        rows = []
        for f in queue:
            sm = f.get("stack_meta")
            nl = f.get("new_lights_since_stack", 0)
            latest = f.get("latest_processed")
            rows.append([
                f.get("folder", ""),
                status_label(f.get("status"), True),
                f"{f.get('integration_hms', '')} ({f.get('frames', 0)} fr)",
                f"{sm['stack_integration_hms']} ({sm['stack_frames']} fr)" if sm else "—",
                f"+{nl}" if nl else "—",
                f"{latest} · {f.get('latest_processed_at', '')}" if latest else "—",
            ])
        self._section_table(
            "Processing status",
            ["Target", "Status", "Raw integ", "In stack", "+ new", "Latest stack"],
            rows, numeric=(2, 3, 4))

    def _add_sessions_section(self, slug: str):
        rows = [s for s in derived.load_sessions() if slug in s.get("slugs", [])]
        if not rows:
            return
        rows.sort(key=lambda s: s.get("date", ""), reverse=True)
        registry = devices.load_registry()
        out = [[
            s.get("date", ""),
            str(s.get("frames", 0)),
            str(s.get("exposure_s", "")),
            s.get("filter", ""),
            _fmt_hm(s.get("integration_min", 0.0)),
            s.get("mount_mode", ""),
            devices.label(session_device(s), registry),
            dark_gap_item(s),
        ] for s in rows]
        self._section_table(
            "Sessions", ["Date", "Frames", "Exp (s)", "Filter", "Integration", "Mount",
                         "Device",
                         "Dark"], out, numeric=(1, 2, 4))

    @staticmethod
    def _img_state(im: dict, curation: dict) -> str:
        """"finished" | "working" for a gallery image (`objects.image_state` —
        shared with the publish finished-only filter)."""
        return objects.image_state(im.get("name") or "", im.get("label") or "",
                                   curation)

    def _add_gallery_group(self, title, imgs: list, slug: str):
        """One labelled icon-grid of gallery images; items index into the shared
        `_gallery_items` (so the viewer navigates across both groups)."""
        if title:
            lbl = QLabel(title)
            lbl.setProperty("caption", True)
            self._lay.addWidget(lbl)
        gallery = QListWidget()
        gallery.setProperty("well", True)
        gallery.setViewMode(QListWidget.IconMode)
        gallery.setIconSize(QSize(_GALLERY_TILE, _GALLERY_TILE))
        gallery.setResizeMode(QListWidget.Adjust)
        gallery.setMovement(QListWidget.Static)
        gallery.setUniformItemSizes(True)
        gallery.setTextElideMode(Qt.ElideMiddle)
        pad = theme.tokens.SPACE["sm"]
        cell_h = _GALLERY_TILE + pad * 2 + gallery.fontMetrics().height()
        gallery.setGridSize(QSize(_GALLERY_TILE + pad * 2, cell_h))
        gallery.setSpacing(4)
        rows = (len(imgs) + 2) // 3
        gallery.setMinimumHeight(cell_h * min(max(rows, 1), 3) + 16)
        for im in imgs:
            tp = config.RENDERS_DIR / im["thumb"]
            if not tp.is_file():
                continue
            name = im.get("name") or ""
            idx = len(self._gallery_items)         # global index across both groups
            item = QListWidgetItem(_square_icon(tp, _GALLERY_TILE), name)
            item.setToolTip(name)
            item.setData(Qt.UserRole, idx)
            gallery.addItem(item)
            full = im.get("full")
            # "path" = what to *display* (the render for a FITS); "src" = the
            # actual file on disk, which Reveal/Open/Export must act on. Older
            # derived data has no "src" → fall back to the viewable path.
            view = str(config.DATA_ROOT / full) if full else str(tp)
            rel_src = im.get("src")
            src = str(config.DATA_ROOT / rel_src) if rel_src else view
            self._gallery_items.append({
                "name": name, "path": view, "src": src,
                "meta": _gallery_meta(slug, im),
                "_state": self._img_state(im, objects.get_curation(slug)),
            })
        gallery.itemDoubleClicked.connect(self._open_gallery_item)
        connect_context_menu(
            gallery, lambda pos, g=gallery: self._gallery_context_menu(g, pos))
        self._galleries.append(gallery)
        self._lay.addWidget(gallery)

    def _export_stem(self):
        """Object designation for export filenames — the catalog id (e.g. "M42",
        "NGC7000"), filename-safe; falls back to the slug."""
        if not self._current:
            return None
        slug, e, _ = self._current
        obj_id = (e or {}).get("id") or slug
        return str(obj_id).replace(" ", "")

    def _open_gallery_item(self, item):
        # `itemDoubleClicked` is emitted from inside the gallery's own
        # `QAbstractItemView::mouseDoubleClickEvent`. Opening the (modal) viewer
        # here keeps that C++ frame alive for as long as the viewer is up — and a
        # sync finishing meanwhile rebuilds this pane, deleting the gallery out
        # from under Qt (the 0.3.0b3 SIGSEGV). Defer past the handler, on a
        # snapshot of the items so a rebuild can't shift the index either.
        idx = item.data(Qt.UserRole)
        if not isinstance(idx, int) or not (0 <= idx < len(self._gallery_items)):
            return
        items, stem = list(self._gallery_items), self._export_stem()
        defer(self, lambda: ImageViewer(items, idx, parent=self,
                                        export_stem=stem).exec())

    def _gallery_context_menu(self, gallery, pos):
        item = gallery.itemAt(pos)
        if item is None or not self._current:
            return
        idx = item.data(Qt.UserRole)
        if not isinstance(idx, int) or idx >= len(self._gallery_items):
            return
        self._run_image_menu(self._gallery_items[idx],
                             gallery.viewport().mapToGlobal(pos))

    def _hero_context_menu(self, pos):
        """Same menu as a gallery tile, on the big hero image — acting on the
        hero's *source* file (not the rendered hero JPG)."""
        if not self._current or self._hero_widget is None:
            return
        gi = self._hero_gallery_item(self._current[0])
        if gi is not None:
            self._run_image_menu(gi, self._hero_widget.mapToGlobal(pos))

    def _hero_gallery_index(self, slug):
        """Index into `_gallery_items` of the current hero's source image, or None.

        The *index* rather than the dict, because double-clicking the hero opens the
        viewer at that position so Prev/Next then walk the gallery from there — the
        hero is one of the gallery's images, not a separate thing."""
        fm, _ = objects.read_journal(slug)
        name = fm.get("hero")
        if name:
            for i, gi in enumerate(self._gallery_items):
                if gi["name"] == name:
                    return i
        src = build_images.hero_source_path(slug)
        if src is not None:
            sp = str(src)
            for i, gi in enumerate(self._gallery_items):
                # Match on the *source* file — for a FITS hero "path" is the
                # render, which would never equal the hero's source.
                if gi.get("src", gi["path"]) == sp:
                    return i
        return None

    def _hero_gallery_item(self, slug):
        """The gallery-item dict for the current hero's source image, so the hero
        menu reuses the same actions (set-hero / curation / export / open)."""
        idx = self._hero_gallery_index(slug)
        return self._gallery_items[idx] if idx is not None else None

    def _open_hero_viewer(self):
        """Double-click the hero → the image viewer, exactly as double-clicking that
        same image in the gallery would: same item list, positioned at the hero, so
        Prev/Next carry on through Finished and Working files.

        Deferred for the reason `_open_gallery_item` documents — the signal comes
        from inside `mouseDoubleClickEvent`, and opening a modal there keeps that C++
        frame alive while a background sync could rebuild this pane (the 0.3.0b3
        SIGSEGV). Works off a snapshot so a rebuild can't shift the index either."""
        if not self._current:
            return
        idx = self._hero_gallery_index(self._current[0])
        if idx is None:
            return          # hero isn't one of the gallery's images — nothing to open
        items, stem = list(self._gallery_items), self._export_stem()
        defer(self, lambda: ImageViewer(items, idx, parent=self,
                                        export_stem=stem).exec())

    def _run_image_menu(self, gi, global_pos):
        """Shared right-click menu for a single image (gallery tile or hero)."""
        name, state = gi["name"], gi.get("_state")
        menu = QMenu(self)
        hero_act = menu.addAction("Set as Hero")
        menu.addSeparator()
        if state == "finished":
            mark_act = menu.addAction("Mark as Working")
            target = "working"
        else:
            mark_act = menu.addAction("Mark as Finished")
            target = "finished"
        menu.addSeparator()
        export_act = menu.addAction("Export for Sharing…")
        menu.addSeparator()
        open_act = menu.addAction("Open in Default App")
        reveal_act = menu.addAction(reveal_label())
        chosen = menu.exec(global_pos)
        # These three act on the real file (`src`), never the render: revealing a
        # .fit must land on the .fit, and exporting must re-render it at full
        # resolution rather than upscaling its ~480px thumbnail.
        src = gi.get("src", gi["path"])
        if chosen is hero_act:
            self._set_hero(name)
        elif chosen is mark_act:
            self._set_curation(name, target)
        elif chosen is export_act:
            self._export_for_sharing(src)
        elif chosen is open_act:
            open_in_default(src)
        elif chosen is reveal_act:
            reveal_in_manager(src)

    # ---- the Object menu's verbs (main window › Object) ----
    # Every per-object action the pane's buttons and context menus offer is also a
    # menu command (HIG: a context menu is a shortcut, never a command's only home).
    # These answer "is it available for the shown object?" and perform it, using
    # the same handlers the buttons use.
    def current_slug(self) -> str | None:
        return self._current[0] if self._current else None

    def available_commands(self) -> set[str]:
        slug = self.current_slug()
        if not slug:
            return set()
        have = {"set_goal"} if self._goal_models else set()
        if self._has_finished_work(slug):
            have.add("import_finished")
        if self._has_working_folder(slug):
            have |= {"siril", "reveal"}
        if can_hand_off(slug):
            have |= {"astrowizard", "stackingwizard"}
        if self._hero_gallery_item(slug) is not None:
            have.add("export")
        return have

    def siril_dirs(self) -> list:
        slug = self.current_slug()
        return working_dirs_for_slug(slug) if slug else []

    def cmd_set_goal(self):
        if self._current and self._goal_models:
            slug, e, _t = self._current
            self._set_goal(slug, e, self._goal_models[0])

    def cmd_import_finished(self):
        if self.current_slug():
            self.import_requested.emit(self.current_slug())

    def cmd_reveal_working_folder(self):
        if self.current_slug():
            self._reveal_working_folder(self.current_slug())

    def cmd_send_to_astrowizard(self):
        if self.current_slug():
            self._send_to_astrowizard(self.current_slug())

    def cmd_stack_in_stackingwizard(self):
        if self.current_slug():
            stack_in_stackingwizard(self, self.current_slug())

    def cmd_export_for_sharing(self):
        """Export the hero's source image (the gallery's own action, on the hero)."""
        gi = self._hero_gallery_item(self.current_slug()) if self.current_slug() else None
        if gi is not None:
            self._export_for_sharing(gi.get("src", gi["path"]))

    def _export_for_sharing(self, path):
        from m110.ui.export_dialog import ExportShareDialog   # lazy: avoid cycle
        ExportShareDialog(path, self, default_stem=self._export_stem()).exec()

    def _set_hero(self, name: str):
        slug, e, t = self._current
        objects.set_frontmatter_key(slug, "hero", name)
        build_images.rebuild_hero(slug)          # re-render now (identity cache fix)
        self.show_object(slug, e, t)             # reflect the new hero
        self.saved.emit(slug)                    # shell reloads other views' thumbnails

    def _set_curation(self, name: str, state):
        slug, e, t = self._current
        objects.set_curation(slug, name, state)
        self.show_object(slug, e, t)             # regroup finished/working in place

    # ---- journal editing ----
    def _enter_edit(self):
        if not self._current:
            return
        slug, e, t = self._current
        self._editing = True
        self.editing_changed.emit(True)
        self._clear()

        self._lay.addWidget(QLabel(
            f"<b>Editing Notes</b> &mdash; {e.get('id', '')} "
            f"&middot; <code>Objects/{objects.object_folder_name(slug)}/journal.md</code>"))

        self._editor = QPlainTextEdit()
        self._editor.setPlainText(objects.read_journal_text(slug))
        self._editor.setFont(theme.mono_font())
        self._editor.setMinimumHeight(360)
        self._editor.setLineWrapMode(QPlainTextEdit.WidgetWidth)   # wrap to pane width
        self._lay.addWidget(self._editor)

        hint = QLabel("Frontmatter between the <code>---</code> fences feeds the "
                      "gallery (name / hero_caption / hero); everything below is Markdown.")
        hint.setWordWrap(True)
        hint.setProperty("caption", True)
        self._lay.addWidget(hint)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self._cancel_edit)
        save = QPushButton("Save")
        save.setDefault(True)
        save.clicked.connect(self._save_edit)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        self._lay.addLayout(buttons)
        self._lay.addStretch(1)
        self._editor.setFocus()

    def _save_edit(self):
        if not self._current:
            return
        slug, e, t = self._current
        objects.write_journal(slug, self._editor.toPlainText())
        self._editing = False
        self.editing_changed.emit(False)
        self.show_object(slug, e, t)
        self.saved.emit(slug)        # let the shell reload other views (Journal feed)

    def _cancel_edit(self):
        if not self._current:
            return
        slug, e, t = self._current
        self._editing = False
        self.editing_changed.emit(False)
        self.show_object(slug, e, t)
