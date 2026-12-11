"""Catalog page — the catalog joined with capture status (master table +
grid), toggleable, + the shared per-object detail pane. Hosts object
selection; other pages route here via `select_object`. Sort persists across
in-session rebuilds; list/grid choice and grid zoom persist across launches."""
from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QSize, QThread, Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QStackedWidget, QTableWidget,
    QTableWidgetItem, QMessageBox, QInputDialog, QLineEdit, QLabel, QComboBox,
    QHeaderView, QMenu, QSlider,
)

from m110 import (config, derived, devices, goals, integration_goals, objects, pins,
                  processing, siril, skymap, catalog as catalog_mod)
from m110.catalog import (
    library_or_empty, load_library, catalog_sort_key, season_sort_key, object_identifiers,
    object_label, list_bundled_catalogs,
)
from m110.ui import undo
from m110.ui.detail import DetailPane
from m110.ui.image_grid import (
    TileItem, TileModel, JustifiedGridView, KEY_ROLE,
    GRID_ZOOM_MIN, GRID_ZOOM_MAX, GRID_ZOOM_DEFAULT,
)
from m110.ui.sky_map import SkyMapView, chart_palette, status_colors
from m110.ui.theme.tokens import SPACE
from m110.ui.widgets import (
    compact_table, keep_identity_column,
    NumItem, STATUS_RANK, status_label, status_color, muted_color, targets_for_slug,
    StatusPillDelegate, STATUS_ROLE, STATUS_TOOLTIP, make_numeric,
    ThumbnailLoader, RowThumbnails, ROW_THUMB_SIZE,
    working_dirs_for_slug, add_siril_actions, launch_siril, mono_font,
    add_rematch_actions, rematch_targets_for_slug, add_target_actions,
    connect_context_menu, make_search_field, make_view_switcher, restyle_view_switcher, header_group,
)

def object_tooltip(label: str, name: str, t: dict | None) -> str:
    """The one hover text for an object, shared by the list, grid and map:
    designation, common name, then where its capture stands."""
    lines = [label, name]
    if t:
        n = int(t.get("session_count") or 0)
        lines.append(" · ".join(x for x in (
            status_label(t.get("status"), True, t.get("progress")),
            t.get("integration_hms", ""),
            f"{n} session{'' if n == 1 else 's'}") if x))
    else:
        lines.append("Not captured yet")
    return "\n".join(x for x in lines if x)


LIBRARY_VIEW_KEY = "library_view_mode"   # "list" | "grid" | "map"
VIEW_MODES = ("list", "grid", "map")      # the Feed is its own page now (Journal)
LIBRARY_ZOOM_KEY = "library_grid_zoom"   # int px


class _EnrichOneWorker(QThread):
    """Online (Simbad) enrichment for a single object, off the UI thread."""
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, slug, parent=None):
        super().__init__(parent)
        self._slug = slug

    def run(self):
        try:
            self.done.emit(catalog_mod.fill_missing_metadata(self._slug, online=True))
        except catalog_mod.OnlineLookupError as e:
            self.failed.emit(str(e))
        except Exception as e:                           # pragma: no cover - defensive
            self.failed.emit(f"{type(e).__name__}: {e}")


class CatalogPage(QWidget):
    HEADERS = ["Object", "Name", "Type", "Season", "Mag", "Size", "Filter",
               "Status", "Integration", "Sessions"]

    editing_changed = Signal(bool)   # journal editor open/close (shell locks nav)
    dirty = Signal()                 # disk changed (import) → shell should refresh
    finished_imported = Signal(str, str)   # (target, slug): Import finished work landed
    notes_saved = Signal(str)        # Object Notes saved → shell reloads other views
    pins_changed = Signal()          # Pin/Deprioritize override toggled → lightweight reload (#3)
    goals_changed = Signal()         # integration goal / goal scope changed; derived rebuilt
    subtitle_changed = Signal(str)   # the toolbar subtitle (object count · hours)
    view_mode_changed = Signal(str)  # List / Grid / Map (keeps the View menu in step)
    selection_changed = Signal(object)   # selected slug or None (Object menu enablement)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cat = library_or_empty()       # a malformed file: the sync reports it
        self._totals = derived.totals_by_slug()
        self._heroes = self._hero_signature()
        self._sort_col = 0
        self._sort_order = Qt.AscendingOrder
        self._catalog_filter = None       # None = all objects; else a catalog id
        self._catalogs = self._offered_catalogs()
        self._enrich_worker = None        # in-flight online enrichment (single)
        self._thumb_loader = ThumbnailLoader(self)
        self._thumbs = RowThumbnails(self._thumb_loader)
        self._all_tile_items: list[TileItem] = []

        # Grid (thumbnail) is the default "home" view — the Lightroom-style wall of
        # objects. A user's explicit list/grid/map choice persists and overrides this.
        # (A saved "feed" predates the Journal page and falls back to the grid.)
        view_mode = config.get_setting(LIBRARY_VIEW_KEY, "grid")
        self._view_mode = view_mode if view_mode in VIEW_MODES else "grid"
        zoom = config.get_setting(LIBRARY_ZOOM_KEY, GRID_ZOOM_DEFAULT)
        self._zoom = max(GRID_ZOOM_MIN, min(GRID_ZOOM_MAX, int(zoom)))

        self.table = self._build_table()
        self.table.itemSelectionChanged.connect(self._on_table_select)

        self._grid_model = TileModel(self)
        # Justified: the slider sets a target tile size, the rows fill the width.
        self.grid_view = JustifiedGridView(self._zoom)
        self.grid_view.setModel(self._grid_model)
        self._grid_delegate = self.grid_view.tile_delegate()
        self.grid_view.tileSideChanged.connect(self._request_grid_thumbnails)
        self.grid_view.selectionModel().selectionChanged.connect(self._on_grid_select)
        # Grid: a click selects, a double-click (or Return / Space) opens the
        # inspector. Opening it narrows the justified grid and reflows every tile,
        # so a single click that opened it put a double-click's second click on a
        # different object. Selecting alone never changes the layout.
        self.grid_view.doubleClicked.connect(self._on_grid_double_click)
        self.grid_view.installEventFilter(self)
        connect_context_menu(self.grid_view, self._show_context_menu)

        # Map view = the sky chart (ROADMAP item 12). Rendering costs ~0.1s, so
        # it is built lazily and only re-rendered while it is the visible view —
        # `_map_dirty` records that the filtered set moved underneath it.
        self.map_view = SkyMapView()
        self._reference = None              # bundled reference, read on first need
        self.map_view.canvas.describe = self._describe_slug
        # Clicking a marker is selection *within* the view, like clicking a row —
        # not `select_object`, which is the routing entry point other pages use
        # and clears the search + catalog filter to guarantee the target is
        # visible. On the map the object is visibly right there, so clearing the
        # user's filters would be both pointless and destructive.
        self.map_view.object_clicked.connect(self._on_map_click)
        self._map_dirty = True
        self._map_slug = None              # the map's own "selection"
        self._visible_slugs: list[str] = []

        self._view_stack = QStackedWidget()
        self._view_stack.addWidget(self.table)          # 0
        self._view_stack.addWidget(self.grid_view)      # 1
        self._view_stack.addWidget(self.map_view)       # 2
        self._view_stack.setCurrentWidget(self._view_widget(self._view_mode))

        self.detail = DetailPane()
        self.detail.editing_changed.connect(self._on_detail_editing)
        self.detail.import_requested.connect(self._on_import)
        self.detail.saved.connect(self.notes_saved)      # re-emit to the shell
        self.detail.goals_changed.connect(self.goals_changed)
        self.detail.closed.connect(self._on_detail_closed)
        self.detail.hide()                                # nothing selected yet

        # The page's toolbar controls — view switcher, catalog picker, search. The
        # shell's header bar adopts `header_controls` (UI_ROADMAP → 1.0 redesign →
        # Toolbar), replacing the four stacked rows that sat above the grid. Built
        # here so a standalone page (tests) still owns them; hidden until adopted.
        self._catalog_combo = QComboBox()
        self._catalog_combo.setToolTip("Show one catalog's objects")
        self._catalog_combo.setAccessibleName("Catalog")
        self._catalog_combo.setMaximumWidth(220)
        self._fill_catalog_combo()
        self._catalog_combo.currentIndexChanged.connect(self._on_catalog_changed)

        # Its own bottom row — a thin status-bar strip below the views, so the
        # slider appearing/disappearing with grid mode can't move anything else.
        self._zoom_slider = QSlider(Qt.Horizontal)
        self._zoom_slider.setMinimum(GRID_ZOOM_MIN)
        self._zoom_slider.setMaximum(GRID_ZOOM_MAX)
        self._zoom_slider.setValue(self._zoom)
        self._zoom_slider.setFixedWidth(120)
        self._zoom_slider.setToolTip("Tile size")
        self._zoom_slider.valueChanged.connect(self._on_zoom_changing)
        self._zoom_slider.sliderReleased.connect(self._on_zoom_released)
        zoom_row = QHBoxLayout()
        zoom_row.setContentsMargins(0, 2, 0, 2)
        zoom_row.addStretch(1)
        zoom_row.addWidget(QLabel("Tile size:"))
        zoom_row.addWidget(self._zoom_slider)
        self._zoom_row_widget = QWidget()
        self._zoom_row_widget.setLayout(zoom_row)
        self._zoom_row_widget.setVisible(self._view_mode == "grid")

        self._search = make_search_field("Search objects")
        self._search.textChanged.connect(self._apply_filter)
        # The stat line is now the toolbar subtitle; the label keeps the text (and
        # stays the page's own record of it) but is never laid out.
        self._stat = QLabel(self)
        self._stat.hide()

        self._view_seg, self._view_group, self._view_btns = make_view_switcher(
            [("list", "list", "List"), ("grid", "layout-grid", "Grid"),
             ("map", "globe", "Map")], self._view_mode)
        for mode, b in self._view_btns.items():
            b.toggled.connect(lambda on, m=mode: on and self._set_view_mode(m))

        self.header_controls = header_group(
            [self._view_seg, self._catalog_combo, self._search], self)

        left = QWidget()
        self._left_lay = QVBoxLayout(left)
        self._left_lay.setContentsMargins(0, 0, 0, 0)
        self._left_lay.setSpacing(0)
        self._left_lay.addWidget(self._view_stack, 1)
        self._left_lay.addWidget(self._zoom_row_widget)

        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.addWidget(left)
        self.splitter.addWidget(self.detail)
        self.splitter.setSizes([560, 460])

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.splitter, 1)

        self._all_tile_items = self._build_tile_items()
        self._apply_filter()               # first grid population
        self._update_stat()

    @property
    def _status_col(self) -> int:
        return self.HEADERS.index("Status")

    # ---- shell hooks ----
    def is_editing(self) -> bool:
        return self.detail.is_editing()

    def set_locked(self, locked: bool):
        self.table.setEnabled(not locked)
        self.grid_view.setEnabled(not locked)

    def select_object(self, slug: str):
        # Route from another page (or a Journal card) → ensure the target row isn't
        # filtered out (clear search + catalog filter), then select it.
        self._search.clear()
        if self._catalog_filter is not None:
            self._catalog_combo.setCurrentIndex(0)   # "All objects" → triggers rebuild
        if self._select_slug(slug):
            self.open_inspector()          # a route asks to see the object

    def _on_catalog_changed(self, _idx: int):
        self._catalog_filter = self._catalog_combo.currentData()
        self._rebuild_views()
        self._update_stat()

    def restyle(self):
        restyle_view_switcher(self._view_btns)
        """Theme changed — repaint views (status/muted colors) from new tokens.

        The chart bakes its colors into the SVG, so the map is re-rendered rather
        than merely repainted."""
        self.map_view.restyle()
        self._map_dirty = True
        self._rebuild_views()

    # ---- header bar (the shell's toolbar) ----
    def subtitle(self) -> str:
        """The toolbar subtitle for this place ("65 objects · 34 deep · 316.8 h")."""
        return self._stat.text()

    def reload(self):
        new_cat = library_or_empty()
        new_totals = derived.totals_by_slug()
        changed = (new_cat != self._cat) or (new_totals != self._totals)
        self._cat, self._totals = new_cat, new_totals
        # An Import finished work moves no totals but can re-render a hero: the
        # tiles and rows only re-request their thumbnails on a rebuild, so a new
        # hero is a change too (one stat per captured object).
        heroes = self._hero_signature()
        if heroes != self._heroes:
            self._heroes = heroes
            changed = True
        # Goals and captures both move which catalogs are worth filtering by.
        offered = self._offered_catalogs()
        if offered != self._catalogs:
            self._catalogs = offered
            self._fill_catalog_combo()
            changed = True
        if changed:
            self._rebuild_views()          # preserves selection + sort
            self._update_stat()
        else:
            self._refresh_open_detail()    # cheap: pick up image-only changes

    def _hero_signature(self) -> dict[str, int]:
        """{slug: hero JPG mtime_ns} for the captured objects that have one."""
        sig = {}
        for slug in self._totals:
            try:
                sig[slug] = (config.HERO_DIR / f"{slug}.jpg").stat().st_mtime_ns
            except OSError:
                continue
        return sig

    def _update_stat(self):
        members = self._filter_members()
        slugs = [s for s in self._cat if members is None or s in members]
        captured = sum(1 for s in slugs if s in self._totals)
        deep = sum(1 for s in slugs
                   if self._totals.get(s, {}).get("status") == "deep_stack")
        # Fresh, unfiltered Library with nothing in it → an orienting hint instead
        # of a bare "0 total" (#onboarding).
        if not self._cat and self._catalog_filter is None and not self._search.text().strip():
            self._stat.setText("Empty — import from your telescope to begin")
            self.subtitle_changed.emit(self._stat.text())
            return
        prefix = ""
        if self._catalog_filter:
            name = next((c["name"] for c in self._catalogs
                         if c["id"] == self._catalog_filter), self._catalog_filter)
            prefix = f"{name} — "
        integ_min = sum(self._totals.get(s, {}).get("integration_min", 0)
                        for s in slugs if s in self._totals)
        integ = f" · {integ_min / 60:.1f} h" if integ_min else ""
        n = len(slugs)
        self._stat.setText(f"{prefix}{n} object{'s' if n != 1 else ''} · "
                           f"{captured} captured · {deep} deep{integ}")
        self.subtitle_changed.emit(self._stat.text())

    def _apply_filter(self, *_):
        q = self._search.text().strip().lower()

        for r in range(self.table.rowCount()):
            hide = False
            if q:
                hay = " ".join(self.table.item(r, c).text() for c in (0, 1, 2)).lower()
                hide = q not in hay
            self.table.setRowHidden(r, hide)

        def keep(ti: TileItem) -> bool:
            if q:
                e = self._cat.get(ti.key, {})
                hay = f"{ti.title} {e.get('name', '')} " \
                      f"{str(e.get('type', '')).replace('_', ' ')}".lower()
                if q not in hay:
                    return False
            return True

        # QAbstractListModel.set_items() resets the model (Qt clears the
        # attached selection model's state on any reset, but does NOT
        # reliably re-emit selectionChanged for it) — QListView has no
        # setRowHidden equivalent, so narrowing the grid means rebuilding its
        # data, not hiding rows like the table. Preserve + restore the
        # selection across that reset so typing in the search box doesn't
        # silently drop it on every keystroke; if the selected object no
        # longer matches, explicitly hide the (now stale) detail pane rather
        # than relying on a selectionChanged signal that may not fire.
        kept = [ti for ti in self._all_tile_items if keep(ti)]
        # The map draws whatever the object views are showing, so search and the
        # catalog filter reach it without it knowing they exist.
        self._visible_slugs = [ti.key for ti in kept]
        self._map_dirty = True
        prev = self._selected_slug() if self._view_mode == "grid" else None
        self._grid_model.set_items(kept)
        self._request_grid_thumbnails()
        self._render_map()
        if prev and not self._select_slug(prev):
            self._show_selection(None)

    # ---- catalog filter ----
    def _offered_catalogs(self) -> list[dict]:
        """The bundled catalogs you've set as **goals** — the lists you're
        actually working, which is what the filter is for. A catalog you aren't
        tracking isn't a useful lens on your collection even when a capture
        happens to fall inside it (most Messier objects are also in one of the
        Popular lists, which is exactly the noise this removes)."""
        active = set(goals.active_goal_ids())
        return [c for c in list_bundled_catalogs() if c["id"] in active]

    def _fill_catalog_combo(self):
        """(Re)populate the filter, keeping the current choice if it still
        qualifies — goals change and captures land, so the offer moves."""
        keep = self._catalog_filter
        blocked = self._catalog_combo.blockSignals(True)
        self._catalog_combo.clear()
        self._catalog_combo.addItem("All objects", None)
        for c in self._catalogs:
            self._catalog_combo.addItem(f"{c['name']} ({len(c['members'])})", c["id"])
        idx = self._catalog_combo.findData(keep) if keep else 0
        self._catalog_combo.setCurrentIndex(max(idx, 0))
        self._catalog_combo.blockSignals(blocked)
        self._catalog_filter = self._catalog_combo.currentData()

    def _filter_members(self) -> set | None:
        """Slugs of the selected catalog, or None for 'All objects'."""
        if not self._catalog_filter:
            return None
        for c in self._catalogs:
            if c["id"] == self._catalog_filter:
                return set(c["members"])
        return set()

    # ---- shared data (table + grid both build from this) ----
    def _current_items(self):
        """Catalog-filtered + naturally sorted (slug, entry) pairs, plus the
        per-slug identifier list — the source both views build from."""
        cat = self._cat
        self._pins = pins.load()          # slug → "pin"|"deprioritize", for the row markers
        members = self._filter_members()
        pc = self._catalog_filter
        items = [(slug, e) for slug, e in cat.items()
                 if members is None or slug in members]
        ids = {slug: object_identifiers(slug, e, primary_catalog=pc)
               for slug, e in items}
        items.sort(key=lambda kv: catalog_sort_key(ids[kv[0]][0] if ids[kv[0]] else ""))
        return items, ids

    def reload_pins(self):
        """Re-read Pin/Deprioritize state and refresh the row markers, preserving
        selection — used when a pin is toggled elsewhere (Goals / Summary, #3)."""
        prev = self._selected_slug()
        self._rebuild_views()
        if prev:
            self._select_slug(prev)

    def _pin_marker(self, slug: str) -> str:
        """A ▲ (pinned) / ▼ (muted) prefix for an object label, or '' (#3)."""
        st = getattr(self, "_pins", {}).get(slug)
        return "▲ " if st == pins.PIN else "▼ " if st == pins.DEPRIORITIZE else ""

    def _build_tile_items(self) -> list[TileItem]:
        totals = self._totals
        items, ids = self._current_items()
        out = []
        for slug, e in items:
            t = totals.get(slug, {})
            captured = bool(t)
            subtitle = (f"{t.get('integration_hms', '')} · "
                        f"{t.get('session_count', '')} sessions") if captured else ""
            label = object_label(ids[slug])
            out.append(TileItem(
                key=slug,
                thumb_path=objects.hero_path(slug) if captured else None,
                title=self._pin_marker(slug) + label,
                subtitle=subtitle,
                tooltip=object_tooltip(label, str(e.get("name") or ""), t),
                status=t.get("status") if captured else None,
                status_text=(status_label(t.get("status"), True, t.get("progress"))
                             if captured else None),
                muted=not captured,
            ))
        return out

    # ---- table ----
    def _build_table(self) -> QTableWidget:
        totals = self._totals
        items, ids = self._current_items()

        table = compact_table(QTableWidget(len(items), len(self.HEADERS)))
        table.setHorizontalHeaderLabels(self.HEADERS)
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.setSelectionMode(QTableWidget.SingleSelection)
        table.verticalHeader().setVisible(False)
        table.setSortingEnabled(False)
        table.setAlternatingRowColors(True)
        table.setItemDelegateForColumn(self._status_col, StatusPillDelegate(table))
        table.setIconSize(QSize(ROW_THUMB_SIZE, ROW_THUMB_SIZE))
        self._thumbs.reset()
        registry = devices.load_registry()     # model names for the status tooltip

        for row, (slug, e) in enumerate(items):
            t = totals.get(slug, {})
            captured = bool(t)

            oid = ids[slug]
            obj = NumItem(self._pin_marker(slug) + object_label(oid),
                          catalog_sort_key(oid[0] if oid else ""))
            obj.setData(Qt.UserRole, slug)
            table.setItem(row, 0, obj)
            if captured:
                self._thumbs.add(slug, obj)
            table.setItem(row, 1, QTableWidgetItem(str(e.get("name") or "")))
            table.setItem(row, 2, QTableWidgetItem(str(e.get("type") or "").replace("_", " ")))
            season = str(e.get("season") or "")
            table.setItem(row, 3, NumItem(season, season_sort_key(season)))

            mag = e.get("magnitude")
            table.setItem(row, 4, make_numeric(NumItem("" if mag is None else f"{mag}",
                                          float(mag) if mag is not None else 99.0)))
            table.setItem(row, 5, QTableWidgetItem(str(e.get("size") or "")))
            table.setItem(row, 6, QTableWidgetItem(str(e.get("filter") or "")))

            status = t.get("status") if captured else None
            # Sorted by state, then by how far along it is — not by the label text.
            status_item = NumItem(
                status_label(status, captured, t.get("progress")),
                (STATUS_RANK.get(status, -1), float(t.get("progress") or 0.0)))
            status_item.setForeground(status_color(status) if captured else muted_color())
            status_item.setData(STATUS_ROLE, status)
            table.setItem(row, self._status_col, status_item)

            integ_min = float(t.get("integration_min", 0) or 0)
            table.setItem(row, 8, make_numeric(
                NumItem(t.get("integration_hms", "") if captured else "", integ_min)))
            sc = int(t.get("session_count", 0) or 0)
            table.setItem(row, 9, make_numeric(
                NumItem(str(sc) if captured else "", float(sc))))

            # The whole row hovers alike (and like the grid tile and map marker);
            # the status cell adds what the status means and the per-telescope goals.
            row_tip = object_tooltip(object_label(oid), str(e.get("name") or ""), t)
            extra = [STATUS_TOOLTIP[status]] if status in STATUS_TOOLTIP else []
            if t.get("by_model"):
                extra += integration_goals.progress_lines(t["by_model"], registry)
            for c in range(len(self.HEADERS)):
                table.item(row, c).setToolTip(
                    "\n\n".join([row_tip, "\n".join(extra)]) if c == self._status_col
                    and extra else row_tip)

            if not captured:
                for c in range(len(self.HEADERS)):
                    if c != self._status_col:
                        table.item(row, c).setForeground(muted_color())

        table.resizeColumnsToContents()
        # The designation never elides; the common name gives way instead, so the
        # list fits the window rather than scrolling sideways.
        keep_identity_column(table, 0)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        table.setSortingEnabled(True)
        table.sortByColumn(self._sort_col, self._sort_order)
        table.horizontalHeader().sortIndicatorChanged.connect(self._on_sort_changed)
        connect_context_menu(table, self._show_context_menu)
        return table

    def _on_sort_changed(self, col: int, order):
        self._sort_col = col
        self._sort_order = order

    def _rebuild_views(self):
        prev = self._selected_slug()
        new_table = self._build_table()
        new_table.itemSelectionChanged.connect(self._on_table_select)
        self._view_stack.removeWidget(self.table)
        self.table.deleteLater()
        self.table = new_table
        self._view_stack.insertWidget(0, self.table)
        # Whatever view is active stays active. (This used to hardcode
        # list-or-grid, which silently dropped Map back to the grid on any
        # rebuild — a catalog-filter change, a pin toggle, a theme switch —
        # while the segment still read "Map".)
        self._view_stack.setCurrentWidget(self._view_widget(self._view_mode))
        self._all_tile_items = self._build_tile_items()
        self._apply_filter()
        if not (prev and self._select_slug(prev)):
            self.detail.placeholder()
            self.detail.hide()

    # ---- map view ----
    def _on_map_click(self, slug: str):
        """A marker was clicked — select it in place, leaving the filters alone."""
        self._select_slug(slug)

    def _describe_slug(self, slug: str) -> str:
        """The shared hover text for a map marker. A goal's unshot members are
        charted too, and those live only in the bundled reference."""
        e = self._cat.get(slug)
        if e is None:
            if self._reference is None:
                self._reference = catalog_mod.load_reference()
            e = self._reference.get(slug, {})
        ids = object_identifiers(slug, e, primary_catalog=self._catalog_filter)
        return object_tooltip(object_label(ids) or slug, str(e.get("name") or ""),
                              self._totals.get(slug))

    def _map_has(self, slug: str) -> bool:
        """Whether `slug` is currently drawn on either disc."""
        return any(m["slug"] == slug
                   for chart in self.map_view.charts() for m in chart["objects"])

    def _render_map(self, force: bool = False):
        """Draw the currently filtered objects on the sky chart.

        Only while the map is the visible view: a render costs ~0.1s, which is
        cheap enough to do synchronously but not on every keystroke of a search
        the user cannot see the result of. `_map_dirty` carries the intent
        forward so switching to the map picks up whatever changed meanwhile.
        """
        if self._view_mode != "map":
            self._map_dirty = True
            return
        if not (self._map_dirty or force):
            return
        try:
            charts, warnings = skymap.render(
                self._map_slugs(), colors=status_colors(),
                palette=chart_palette(), font_family=mono_font().family(),
                # a goal scoped to one telescope colours by that telescope alone
                scope=goals.goal_scope(self._catalog_filter or ""))
        except skymap.SkymapDepsMissing as exc:
            self.map_view.show_unavailable(str(exc))
            self._map_dirty = False
            return
        self.map_view.set_charts(charts, warnings, self._empty_map_message())
        self.map_view.set_selected(self._map_slug)
        self._map_dirty = False

    def _map_slugs(self) -> list[str]:
        """What to plot: everything the object views are showing, plus — when
        you're looking at one goal — the rest of that goal's members, drawn in
        the "not yet shot" tier.

        That's the whole point of filtering to a catalog on the map: you want to
        see your progress *against the list*, so the gaps have to be on the chart
        too. Unfiltered, the map stays a picture of what you have.
        """
        slugs = list(self._visible_slugs)
        members = self._filter_members()
        if members is None:
            return slugs
        q = self._search.text().strip().lower()
        have = set(slugs)
        rest = []
        for slug in sorted(members):
            if slug in have or slug in self._cat:
                continue                      # already plotted, or filtered out
            if q:
                e = catalog_mod.load_reference().get(slug, {})
                hay = f"{e.get('id', slug)} {e.get('name', '')}".lower()
                if q not in hay:
                    continue
            rest.append(slug)
        return slugs + rest

    def _empty_map_message(self) -> str:
        """Why the sky is bare — named for whichever filter emptied it."""
        if self._search.text().strip():
            return "Nothing matches your search."
        name = next((c["name"] for c in self._catalogs
                     if c["id"] == self._catalog_filter), None)
        if name:
            return f"No objects from {name} are in your Library yet."
        return "Your Library is empty — import captures or add an object to begin."

    # ---- view-agnostic selection ----
    def _selected_slug(self):
        if self._view_mode == "map":
            return self._map_slug
        if self._view_mode == "list":
            items = self.table.selectedItems()
            return self.table.item(items[0].row(), 0).data(Qt.UserRole) if items else None
        sel = self.grid_view.selectionModel().selectedIndexes()
        return sel[0].data(KEY_ROLE) if sel else None

    def _select_slug(self, slug) -> bool:
        if self._view_mode == "map":
            # The map has no selection model: it rings the object and shows the
            # detail pane, switching hemispheres if it is on the other disc.
            # Like the other views, an object the current filter excludes is a
            # miss — so a rebuild that filters out the selection closes the
            # detail pane instead of leaving a stale one open.
            if not self._map_has(slug):
                return False
            self._map_slug = slug
            self.map_view.set_selected(slug)
            if slug in self._cat:
                self.detail.show_object(slug, self._cat[slug],
                                        self._totals.get(slug, {}))
                self.detail.show()
                self.selection_changed.emit(slug)
            return True
        if self._view_mode == "list":
            for r in range(self.table.rowCount()):
                if self.table.item(r, 0).data(Qt.UserRole) == slug:
                    self.table.selectRow(r)
                    self.table.scrollToItem(self.table.item(r, 0))
                    return True
            return False
        idx = self._grid_model.index_of(slug)
        if not idx.isValid():
            return False
        self.grid_view.setCurrentIndex(idx)
        self.grid_view.selectionModel().select(
            idx, self.grid_view.selectionModel().SelectionFlag.ClearAndSelect)
        self.grid_view.scrollTo(idx)
        return True

    def _on_table_select(self):
        if self._view_mode != "list":
            return
        self._show_selection(self._selected_slug())

    def _on_grid_select(self, *_args):
        if self._view_mode != "grid":
            return
        slug = self._selected_slug()
        if not slug or not self.detail.isHidden():
            # Nothing selected closes it; an open inspector follows the
            # selection (the splitter holds still, so nothing reflows).
            self._show_selection(slug)
        else:
            self.selection_changed.emit(slug)   # selected, inspector stays shut

    def _on_grid_double_click(self, idx):
        if self._view_mode == "grid" and idx.isValid():
            self.open_inspector(idx.data(KEY_ROLE))

    def eventFilter(self, obj, ev):
        if (obj is self.grid_view and ev.type() == QEvent.Type.KeyPress
                and ev.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space)
                and self._selected_slug()):
            self.open_inspector()
            return True
        return super().eventFilter(obj, ev)

    def open_inspector(self, slug: str | None = None) -> None:
        """Show the inspector for `slug` (default: the selection)."""
        slug = slug or self._selected_slug()
        if slug and slug in self._cat:
            self._show_selection(slug)

    def _show_selection(self, slug):
        if not slug:
            self.detail.hide()
            self.selection_changed.emit(None)
            return
        self.detail.show_object(slug, self._cat[slug], self._totals.get(slug, {}))
        self.detail.show()
        self.selection_changed.emit(slug)

    def selected_slug(self) -> str | None:
        """The selected object in whichever view is showing (Object menu)."""
        return self._selected_slug()

    def _on_detail_closed(self):
        # Every view clears its own selection — the map's is `_map_slug`, not a
        # selection model, so the old `else` branch cleared the *grid's* (a no-op
        # there) and left the ring drawn. And the hide is explicit rather than a
        # side effect of the resulting selection-changed signal: the map emits no
        # such signal, so on that view ✕ did nothing at all.
        if self._view_mode == "map":
            self._map_slug = None
            self.map_view.set_selected(None)
        elif self._view_mode == "list":
            self.table.clearSelection()
        # The grid keeps its selection: the inspector opens on a double-click
        # there, so the Object menu still has something to act on.
        self.detail.hide()

    def _refresh_open_detail(self):
        if self.detail.isHidden():
            return                         # rebuilt when it next opens
        slug = self._selected_slug()
        if slug and slug in self._cat:
            self.detail.show_object(slug, self._cat[slug], self._totals.get(slug, {}))

    # ---- view toggle + zoom ----
    def _view_widget(self, mode: str) -> QWidget:
        return {"list": self.table, "grid": self.grid_view, "map": self.map_view}[mode]

    def view_mode(self) -> str:
        return self._view_mode

    def set_view_mode(self, mode: str) -> None:
        """Public entry (View menu): switch to List / Grid / Map."""
        if mode in VIEW_MODES:
            self._set_view_mode(mode)

    def _set_view_mode(self, mode: str):
        if mode == self._view_mode or mode not in VIEW_MODES:
            return
        prev_slug = self._selected_slug()
        self._view_mode = mode
        self._view_stack.setCurrentWidget(self._view_widget(mode))
        self._zoom_row_widget.setVisible(mode == "grid")
        config.save_setting(LIBRARY_VIEW_KEY, mode)
        # Keep the segment buttons in sync when the mode is set programmatically
        # (e.g. select_object switching Feed → Grid); setChecked only re-enters
        # _set_view_mode with the same mode, which the guard above no-ops.
        if not self._view_btns[mode].isChecked():
            self._view_btns[mode].setChecked(True)
        self.view_mode_changed.emit(mode)
        if mode == "map":
            self._render_map()
        if prev_slug:
            self._select_slug(prev_slug)
        elif mode == "map":
            self._map_slug = None
            self.map_view.set_selected(None)
        else:
            self._view_widget(mode).clearSelection()

    def _on_zoom_changing(self, value: int):
        self._zoom = value
        self.grid_view.set_target_size(value)

    def _on_zoom_released(self):
        self._request_grid_thumbnails()
        config.save_setting(LIBRARY_ZOOM_KEY, self._zoom)

    def _request_grid_thumbnails(self, *_):
        """Decode tiles at their real size in device pixels (they grow with the
        window: the grid is justified)."""
        px = self.grid_view.thumbnail_px()
        self.grid_view.note_decoded(px)
        self._grid_model.request_thumbnails(self._thumb_loader, px)

    # ---- editing lock ----
    def _on_detail_editing(self, editing: bool):
        self.table.setEnabled(not editing)
        self.grid_view.setEnabled(not editing)
        self.editing_changed.emit(editing)

    # ---- context menu: fill / enrich metadata ----
    def _slug_at(self, pos):
        if self._view_mode == "list":
            item = self.table.itemAt(pos)
            return self.table.item(item.row(), 0).data(Qt.UserRole) if item else None
        idx = self.grid_view.indexAt(pos)
        return idx.data(KEY_ROLE) if idx.isValid() else None

    def _object_menu(self, slug):
        """Build the object right-click menu; return ``(menu, actions)``. Separated
        from :meth:`_on_context_menu`'s ``exec`` so the action set + enabled state is
        testable headless — a modal ``exec`` can't run offscreen and PySide6's
        ``QMenu.exec`` can't be monkeypatched."""
        entry = self._cat.get(slug, {})
        ref_fill = catalog_mod._compute_fill(entry, catalog_mod.load_reference().get(slug, {}))
        missing = bool(ref_fill)                       # reference has a value we lack
        has_gaps = catalog_mod._has_gaps({**entry, **ref_fill})   # …still gaps after that
        menu = QMenu(self)
        # Fill / Enrich are offered only when there's actually something to do — most
        # catalog objects carry full reference metadata, so on those both are disabled.
        # Disabled entries now render greyed via the `QMenu::item:disabled` QSS rule; a
        # disabled item can't be `chosen`, so the dispatch below needs no re-guarding.
        fill_act = menu.addAction("Fill In Missing Metadata")
        fill_act.setEnabled(missing)
        online_act = menu.addAction("Enrich Online")
        online_act.setEnabled(has_gaps and self._enrich_worker is None)
        siril_dirs = working_dirs_for_slug(slug)
        if siril_dirs:
            menu.addSeparator()
        process_acts = add_siril_actions(menu, siril_dirs)
        # Re-match Calibration lives here too, not only on the Processing page:
        # an object worth re-calibrating with new darks needn't be in its queue.
        rematch_acts = add_rematch_actions(menu, rematch_targets_for_slug(slug))
        menu.addSeparator()
        target_acts = add_target_actions(menu, targets_for_slug(slug))
        if target_acts:
            menu.addSeparator()
        published = entry.get("publish", True) is not False
        publish_act = menu.addAction(
            "Exclude from Publishing" if published else "Include in Publishing")
        menu.addSeparator()
        state = pins.get_state(slug)
        pin_act = menu.addAction("Unpin" if state == pins.PIN
                                 else "Pin as Priority")
        depri_act = menu.addAction("Un-deprioritize" if state == pins.DEPRIORITIZE
                                   else "Deprioritize")
        menu.addSeparator()
        remove_act = menu.addAction("Remove from Library")
        return menu, {"fill": fill_act, "online": online_act, "process": process_acts,
                      "rematch": rematch_acts, "target": target_acts,
                      "publish": publish_act, "pin": pin_act, "depri": depri_act,
                      "remove": remove_act, "published": published, "state": state}

    def _show_context_menu(self, pos):
        # Opened one event cycle after the click (`connect_context_menu`): the
        # menu's nested loop must not run inside the view's own C++ mouse handler,
        # or a sync finishing meanwhile deletes this very table mid-dispatch.
        slug = self._slug_at(pos)
        if slug is None:
            return
        menu, act = self._object_menu(slug)
        viewport = self.table.viewport() if self._view_mode == "list" else self.grid_view.viewport()
        chosen = menu.exec(viewport.mapToGlobal(pos))
        state = act["state"]
        if chosen is act["fill"]:
            self._fill_one(slug)
        elif chosen is act["online"]:
            self._enrich_one_online(slug)
        elif chosen in act["process"]:
            launch_siril(self, act["process"][chosen])
        elif chosen in act["rematch"]:
            self.open_rematch(act["rematch"][chosen])
        elif chosen in act["target"]:
            self.open_target(act["target"][chosen])
        elif chosen is act["publish"]:
            self._toggle_publish(slug, not act["published"])
        elif chosen is act["pin"]:
            self._set_pin(slug, None if state == pins.PIN else pins.PIN)
        elif chosen is act["depri"]:
            self._set_pin(slug, None if state == pins.DEPRIORITIZE else pins.DEPRIORITIZE)
        elif chosen is act["remove"]:
            self._remove_one(slug)

    def open_target(self, target: str) -> None:
        """Preview, then confirm, merging or renaming one capture target (#241);
        a change syncs the store (`dirty`)."""
        from m110.ui.target_dialog import open_target_dialog
        open_target_dialog(self, target, on_changed=lambda _dest: self.dirty.emit())

    def open_rematch(self, target: str) -> None:
        """Preview, then confirm, re-matching one capture target's calibration."""
        from m110.ui.rematch_dialog import open_rematch
        open_rematch(self, target)

    def _set_pin(self, slug: str, state):
        """Apply a Pin/Deprioritize/clear override (undoable), refresh the marker,
        keep selection (#3)."""
        def changed():
            self._rebuild_views()
            self._select_slug(slug)
            self.pins_changed.emit()
        undo.run(undo.SetPinCommand(slug, state, changed))

    def toggle_pin(self, slug: str, state: str) -> None:
        """Object menu: toggle `state` ('pin' / 'deprioritize') on `slug`."""
        self._set_pin(slug, None if pins.get_state(slug) == state else state)

    def _toggle_publish(self, slug: str, publish: bool):
        if catalog_mod.set_publish_flag(slug, publish):
            self._cat = load_library()
            self._rebuild_views()
            self._select_slug(slug)

    def _fill_one(self, slug: str):
        try:
            filled = catalog_mod.fill_missing_metadata(slug)
        except catalog_mod.LibraryParseError as e:
            QMessageBox.warning(self, "Library file error", str(e))
            return
        if not filled:
            QMessageBox.information(self, "Nothing to fill",
                                   "This object already has all available metadata.")
            return
        self._cat = load_library()
        self._rebuild_views()
        self._select_slug(slug)
        fields = ", ".join(sorted(filled))
        QMessageBox.information(self, "Metadata filled",
                               f"Filled from the reference: {fields}.")

    def _remove_one(self, slug: str):
        oid = self._cat.get(slug, {}).get("id") or slug
        if slug in self._totals:
            # Captured objects ARE the collection — removing one is futile: the next
            # refresh re-promotes any capture folder (add_captured_objects). Explain
            # instead of removing-then-reappearing.
            QMessageBox.information(
                self, "Can't remove",
                f"{oid} has captures, so it's part of your collection and would "
                "reappear on the next refresh.\n\nTo drop it, remove its capture "
                "folders under Images/ first.")
            return
        # No confirmation: Edit › Undo puts it back (HIG — undo beats a "are you
        # sure?"). The journal under Objects/ is never touched.
        if slug not in self._cat:
            return
        def changed():
            self._cat = load_library()
            self._rebuild_views()
            self._update_stat()
            self.pins_changed.emit()        # other pages list Library objects too
        undo.run(undo.RemoveFromLibraryCommand(slug, changed))

    def _enrich_one_online(self, slug: str):
        if self._enrich_worker is not None:
            return
        self._enrich_worker = _EnrichOneWorker(slug, self)
        self._enrich_worker.done.connect(lambda f: self._on_enrich_one(slug, f))
        self._enrich_worker.failed.connect(self._on_enrich_one_failed)
        self._enrich_worker.finished.connect(self._clear_enrich_worker)
        self._enrich_worker.start()

    def _on_enrich_one(self, slug: str, filled: dict):
        if not filled:
            QMessageBox.information(self, "Nothing to enrich",
                                   "Simbad had nothing to add for this object.")
            return
        self._cat = load_library()
        self._rebuild_views()
        self._select_slug(slug)
        QMessageBox.information(self, "Enriched online",
                               f"Filled from Simbad: {', '.join(sorted(filled))}.")

    def _on_enrich_one_failed(self, msg: str):
        QMessageBox.warning(self, "Online lookup unavailable", msg)

    def _clear_enrich_worker(self):
        self._enrich_worker = None

    # ---- import (prep is automatic on ingest) ----
    def _pick_target(self, targets: list[str], title: str) -> str | None:
        if len(targets) == 1:
            return targets[0]
        target, ok = QInputDialog.getItem(
            self, title, "This object maps to multiple capture targets:",
            sorted(targets), 0, False)
        return target if ok else None

    def _pick_workflow(self, workflows):
        """Which tool's output to import. Skips the prompt when only one has
        anything — asking a one-option question is noise."""
        if len(workflows) == 1:
            return workflows[0]
        labels = [w.label for w in workflows]
        label, ok = QInputDialog.getItem(
            self, "Choose workflow", "Finished work is waiting in:",
            labels, 0, False)
        return workflows[labels.index(label)] if ok else None

    def _on_import(self, slug: str):
        # {target: [Workflow, ...]} — with two workflows a target can have work
        # waiting in either, so the target is no longer enough to identify a run.
        by_target = {t: processing.workflows_with_output(t)
                     for t in targets_for_slug(slug)}
        targets = [t for t, wfs in by_target.items() if wfs]
        if not targets:
            QMessageBox.information(self, "Nothing to import",
                                   "No finished processing output found for this object.")
            return
        target = self._pick_target(targets, "Choose capture target")
        if target is None:
            return
        wf = self._pick_workflow(by_target[target])
        if wf is None:
            return
        from m110.ui.import_dialog import ImportDialog
        dlg = ImportDialog(target, slug, workflow=wf, parent=self)
        dlg.imported.connect(lambda t, s=slug: self.finished_imported.emit(t, s))
        dlg.exec()
