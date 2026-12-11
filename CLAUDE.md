# M110 — Claude Code / contributor context

**M110** is a cross-platform desktop app for managing a smart-telescope deep-sky
imaging collection: catalog/library, capture tracking, ingest from the telescope,
processing round-trips (Siril, AstroWizard), session planning, backup, publishing,
and an MCP assistant. North star: **"Lightroom for smart telescopes."**

- **Name:** M110 = the completion number of the Messier catalog. Package id `m110`;
  deliberately avoids the ZWO "Seestar" trademark. Tagline: *Complete the catalog.*
- **License:** Apache-2.0 (`LICENSE` / `NOTICE`).

**This file is deliberately short — it is loaded into every turn.** The long-form
per-module notes, the data-store detail, the full conventions and the gotchas
archive live in **[`DONE.md`](DONE.md) → "Engineering reference — archived from
CLAUDE.md"**. **Grep that section by module or symbol name before changing a
subsystem** — it records *how and why* each piece is built, which is usually the
missing context behind "why is it done this way?".

---

## TL;DR for a new session

```bash
cd ~/Documents/Code/m110
source .venv/bin/activate          # or: python3 -m venv .venv && pip install -e ".[dev]"
m110                               # run the app  (== python -m m110.ui.main)
m110-stack "NGC 6543"              # measure + propose a stack (read-only; --run executes)
m110-stack "NGC 6543" --engine stackhammer   # the same, with Stackhammer doing the stack
pytest -q                          # run tests
```

- **Python 3.11+** (dev/CI on 3.14). Engine is **Qt-free**; the UI is **PySide6**,
  importing the engine **in-process** (no API server).
- The app **owns its data store** (default `~/Documents/M110`), created and seeded
  on first launch. It needs no other project to run.
- Offscreen smoke (no display): `QT_QPA_PLATFORM=offscreen python -m m110.ui.main`.

### Working in a git worktree

One venv at the main checkout serves every worktree, but the editable install
hardcodes **main's** package dir, so *how you launch* decides which code runs:

```bash
cd ~/Documents/Code/m110/.claude/worktrees/<name>
source ~/Documents/Code/m110/.venv/bin/activate
python -m m110.ui.main             # ✅ the worktree's code  (NOT `m110`)
pytest -q                          # ✅ the worktree's code
PYTHONPATH=$PWD python tools/x.py  # ✅ tools/ needs the path set
```

**The `m110` console script always runs `main`'s code from any worktree** (its
`sys.path[0]` is `.venv/bin`); same trap for `python tools/<script>.py`. Rule:
**`-m` or `pytest` from the worktree root; everything else needs `PYTHONPATH=$PWD`.**
Never `pip install -e .` inside a worktree (re-points the shared venv). Runbook +
safe-data-root protocol: [`TESTING.md`](TESTING.md) §0.

---

## Where it came from

M110 ports a mature text-based astrophotography workflow (the sibling **Astronomy**
project: TOML/JSONL/Markdown + scripts + a static site) into an installable engine
with a native GUI. `scan_sessions` / `build_derived` / the image pipeline were
faithful ports; byte-for-byte compat was consciously retired with the two-axis
store (#13) — validate against this repo's fixtures, not the originals. M110 is
standalone (own seed catalog, own derived data). Canonical roadmap:
[`ROADMAP.md`](ROADMAP.md); shipped-work archive: [`DONE.md`](DONE.md).

---

## Architecture

```
PySide6 UI  (m110/ui/)   ── imports in-process ──▶   headless engine (m110/)
```

- **Headless engine = source of truth.** Pure Python, **no Qt imports** in engine
  modules, so it stays testable and reusable (CLI, MCP server, a future client).
- **UI is a thin client.** Renders engine data, calls engine functions. Slow work
  runs on `QThread` workers behind modal progress dialogs with a working Cancel.

### Data store

**Canonical model: [`DATA_MODEL.md`](DATA_MODEL.md)** (entity hierarchy, per-file
catalog, lifecycle, future seams). Quick sketch — two visible content axes (objects
and capture targets are many-to-many) plus one hidden machine-state dir:

```
<data_root>/                        (default ~/Documents/M110)
  Objects/<catalog id>/journal.md   catalog-object axis (a stub for every Library object)
  Images/<target>/                  capture-target axis
    lights/ rejected/ stacks/ device-stacks/ finished/ previews/
    siril/  astrowizard/            per-workflow sandboxes (config.SANDBOX_LINKED_INPUTS)
  Media/<Category>_photo|_video/    lunar/planetary/scenery media
  Calibration/<device>/             device-level master darks/flats/biases (device = `capture_profiles.device_key`)
    darks/ flats/ biases/           per-target Images/<t>/darks/… overrides it
  Inbox/                            ingest holding area
  Plans/                            saved field guides
  .m110_internal_data/              library.toml goals.toml pins.toml devices.toml integration_goals.toml
                                    sessions.jsonl profiles/ derived/ renders/ .store_version (=6)
```

- **Data-root resolution** (`config.py`): `M110_DATA_ROOT` env → saved preference
  (`~/.m110/settings.json`) → default. `ensure_data_root()` migrates
  (`migrate.migrate_store()`, idempotent, version-stamped, never destructive),
  creates the skeleton, seeds an **empty** `library.toml` (the Library *is* the
  captured collection) — all idempotent, never overwrites. Root change = restart.
- Settings live **outside** the data root at `~/.m110/settings.json`; the log at
  `~/.m110/logs/m110.log`.

---

## Module map

Full descriptions (design rationale, invariants, the bugs each seam fixed) are in
DONE.md's archived reference — grep the module name there.

**Engine (`m110/`, Qt-free):**

| Module | Role |
|---|---|
| `config.py` | data-root resolution + bootstrap/seed, per-target path helpers, `capture_folders()` (resolve an outside-supplied target by enumeration, never by joining it), settings, Seestar mount detection (`VOLUMES_DIR`), `FIT_EXTS`/`is_fits_file`, `rejected_dir`, `SANDBOX_LINKED_INPUTS`/`SANDBOX_DIRNAMES` (the one registry of workflow sandboxes), `SANDBOX_SCRATCH` (tool scratch: not archived, not backed up) |
| `migrate.py` | in-place idempotent store migration (two-axis layout; v5 marks the retired `priorities.toml` as unread) |
| `catalog.py` | Library (`library.toml`) vs bundled reference/catalog lists; add/remove/enrich entries; `season_from_ra`; `object_identifiers`; Simbad via optional astroquery (`OnlineLookupError`) |
| `derived.py` | read generated rollups (`derived/*.json`) |
| `processing.py` | workflow registry (Siril + AstroWizard), `run_autoprep`, `prepare_missing` (creates only absent sandboxes), `reconcile_rejected` |
| `scan_sessions.py` | `Images/<target>/lights/` → `sessions.jsonl`; header-driven (`DATE-OBS`/`EXPTIME`/`FILTER`, `EQMODE`), Seestar filename only as a fast path; capture facts (TELESCOP/GAIN/CCD-TEMP) from a bounded, per-file-cached header sample (`_HeaderCache`) + the inferred on-device dark (`dark_*`) |
| `build_derived.py` | totals/priorities/summary/processing/goals JSON; `deep_threshold`; per-model `by_model` + the three-state `status` (rolled up to the most advanced model); stack headers read through `StackHeaderCache` (`derived/stack_headers.json`); a composite's summed STACKCNT/LIVETIME resolved from its layer stacks (`_resolve_counts`) |
| `integration_goals.py` | integration goals per (object, telescope model): `integration_goals.toml` (`set_goal`/`clear_goal`), `model_key` (preset, else device key), `speed_factor` = (f/f_S50)², `default_goal`, `resolve`, `state` (Initial <25% · in progress · deep), `rollup`, `capture_report` (assistant) |
| `build_images.py` | thumbnails + heroes + `images.json`, content-hash cached; hero keyed on source identity (`.src` sidecar) |
| `ingest.py` | read-only scan **plan** (`scan_directory_plan`, recursive, layout registry incl. Seestar + Dwarf 3 + N.I.N.A. + store-shaped `calibration`) + gated `apply_ops` (the only writer); holding area (collision-safe `_hold_names`) + identification aids; kinds `cal-*` → `Calibration/<device>/` |
| `capture_profiles.py` | which capture software wrote a frame (#203), from header cards only: built-in `CaptureProfile`s (`nina`, `seestar-app`, `dwarf-app`, `generic`) → `device_key` (N.I.N.A.'s S50 serial from `INSTRUME`), `darks_applied` (**per frame, by capture path**), `object_name` (panel → `<obj>_mosaic`), `filter_name` (N.I.N.A.'s Seestar `IR` → `IRCUT`), `facts(hdr)`; every header reader takes device/flag/filter from here |
| `devices.py` | telescope identity, keyed on the device key (`capture_profiles.device_key`: TELESCOP for app frames, INSTRUME-derived for N.I.N.A.): `folder_name` (the key verbatim), `preset_key` (→ `DEVICE_PRESETS`), `display_name`, `darks_applied_on_device` (Seestar); the registry `devices.toml` (`load_registry`/`save_device`: nickname, retired, preset) + `label`/`model_name`/`serial` |
| `calibration.py` | header-only matching of lights to the device master library (masters + `raw_sets` of raw frames, `MatchResult.files()`): `library`, `match_masters` (dark = EXPTIME/GAIN/XBINNING + nearest CCD-TEMP; bias = binning, prefer gain; flat = binning + unambiguous filter, `FILTER_INDEX`), `match_for_target` (mixed settings or two telescopes refused), `facts_from_frames` (the stacker's entry); never matches a dark for a `darks_applied_on_device` telescope. Seestar rule v2: `device_clock` (the ONE filename-clock parser), `applied_dark` (run start) + `applied_darks` (sticky 2.5 °C mid-run switch), `split_runs`; `master_stats` + `device_rollup` → `derived/devices.json` |
| `roundtrip.py` | tool-neutral half of a processing sandbox: classify, keep-both collision handling, `scan_finished`/`apply_import`/`archive_run`, `prune_archives` (keep-N, name-parsed only), the `Sandbox` descriptor; the run guard (`RUN_MARKER`, `stack_in_progress`, `require_idle`, `sandbox_busy`) |
| `siril.py` | prepare-and-guide round-trip: `plan_prep`/`apply_prep` (hardlinked `lights/`; calibration = the target's own frames else a library match **per filter**, linked **per job dir**; a filter needing different calibration per subset is split into job folders, recorded in `siril/.m110_jobs.json` → `job_group`; the masters manifest `siril/.m110_calibration.json` for Stackhammer (`calibration_manifest`/`read_manifest`); Naztronomy preset preserved once hand-edited), `autoprep`, import delegations over `SANDBOX`, `prune_rejected`, `working_dirs` |
| `astrowizard.py` | the finishing round-trip (thin `roundtrip` consumer): `is_master`/`is_autosave`/`is_handoff` (sidecar-keyed, never filename), `prepare_lights` |
| `stacking.py` | headless Siril stacking (`m110-stack`): `build_plan` (read-only) vs `run_siril`; per-subset calibration (`calibration_subsets` → select/calibrate `-prefix`/`merge`) and masters built from raw sets; three-phase solve·register·stack; `calibration_for_stack` (job-dir masters, else the device library on the *selected* frames → `calibrate -dark/-flat/-bias`; `--no-calibration`); `clear_scratch`; `apply_handoff`, `handoff_candidates`, `_is_stretched` (HISTORY cards) |
| `stackhammer.py` | the second stacking engine (`m110-stack --engine stackhammer`): `find_binary` (Settings › Tools → the script installed in Siril → standard places → PATH), read-only `settings`/`prepare`/`plan` over the binary's `--json`, `validate` (settings in Stackhammer's own names, checked against the installed binary; `ADVANCED` is the only list kept here), presets (`presets/stackhammer_presets.json`, `write_preset` the one writer), `build_plan`, `execute` (prepare's steps one `siril-cli` run each → `plan` → `run --json` → `clean`) |
| `launch.py` | external-app launcher (`_TOOLS` registry: Siril, AstroWizard, StackingWizard; Stackhammer as a `cli` entry for its Settings path); `find_app`, `launch_processing`, `launch_with_file`, sanitized `_child_env()` |
| `tomlstr.py` | `basic_string`: the one TOML basic-string encoder behind every hand-written store file (escapes control characters); `write_store`: the one whole-file writer, refusing a file that won't parse (`StoreFileUnreadable`), temp + `os.replace` |
| `targets.py` | Merge or Rename Capture Target (#241): read-only `plan(source, typed)` → `TargetPlan` (rename = one dir rename + `next-steps.md` path rewrite; merge = frames move first with keep-both, then the source sandbox's verified links/scratch drop and the rest goes to `<sandbox>/archive/merged-<src>-<ts>/`), `fold_journal`, Library retire/rename, alias; gated `apply` (`require_idle`, `siril_inside`, unimported output) |
| `hints.py` | user-editable finished/intermediate filename vocabulary (`finished_hints` setting) |
| `objects.py` | journal read/write, frontmatter upserts, per-image curation |
| `refresh.py` | `run_refresh()` = add_captured_objects → scan → derive → render; `rederive()` = derive only (a goal/scope/optics change); `refresh_after_import(target)` = derive + render that target's objects only (Import finished work; `render_images(slugs=)` merges into `images.json`) |
| `logsetup.py` | rotating log at `~/.m110/logs/m110.log` |
| `running_app.py` | the GUI's record of itself (`~/.m110/running.json`: pid, data root, its own `m110-stack` argv) so the assistant names the running app's install (`stacker`, `shell_command`: `~`-for-home + `shlex.quote`) |
| `media.py` | recursive non-catalog media listing, poster resolution, sidecar cleanup |
| `webexport.py` | size-budgeted PNG/JPEG export for sharing |
| `backup/` | snapshot engine: `destination` (folder or `s3://`), `backends/` (local, memory, S3), `mirrored` + `pooled` formats, `scope` (denylist + `essentials` tier), `slots` (Local + Cloud, each its own settings; `update_slot` is the writer), `retention` (24h-grace GC), `probe`, `schedule` (per slot), `recovery`, `contain` (a manifest path is untrusted: checked before a restore joins it); façade in `__init__` |
| `planning.py` | twilight (memoized), `observability`, `night_track`, `plan_night`, `sequence_plan`, moon impact (topocentric AltAz) |
| `fieldguide.py` | printable observing plan markdown; saved under `Plans/`; Start · Duration · End (`time_cells`) and a saved guide's span read back (`guide_span`) |
| `planning_config.py` | site profiles (`profiles/*.toml`), glow layer, `DEVICE_PRESETS`, active-profile selection, the **active telescope** (`active_device_key`/`set_active_device`, `device_for` = preset + `devices.toml` planning overrides; `load_device()` resolves to it), `geocode` |
| `prioritize.py` | deterministic ranker; slow `build_contexts` split from instant `rank`; cached `derived/prioritized.json` |
| `horizon.py` / `glow.py` | horizon mask + light-dome floor (Walker's Law over GeoNames `cities1000`) |
| `goals.py` / `pins.py` | per-store active goals + custom lists, each optionally scoped to one telescope model (`goal_scope`, `scoped_totals`); `board` (a goal's members as board cells: missing/initial/progress/deep, scope-aware); manual pin/deprioritize overrides |
| `updates.py` | GitHub release check (`packaging`), throttle prefs, `version_tag`/`user_guide_url` (pinned to the release tag) |
| `assistant/` | MCP assistant: `registry` (tools populated by importing `tools/`; states the write contract), 19 provider-neutral tools, `serialize`, `proposals`, `outbox` (the tools' one writer, create-only; `fieldguide.save` only under direct save), `apply` (app-side only), `mcp_server` (SDK v2, stdout→stderr) |
| `seed/` | bundled `objects.toml` reference, `catalogs/*.toml`, GeoNames subset; generated by `tools/gen_*.py` at build time |
| `publish/` | publisher registry: `site` (Jinja2 static site + stale sweep), `ghpages` (system git, replace/incremental modes, streamed progress, cancel kills push), `select`, `images` (gallery levels), `options` |

**UI (`m110/ui/`, PySide6):**

| Module | Role |
|---|---|
| `main.py` | shell: grouped sidebar → 8 places (`sidebar.PLACES`: **Overview · Deep Sky · Media · Journal · Import · Processing · Planning · Devices**, routed by page index via `go_to`), header bar, Overview lands; `_build_menus()` (File/Edit/View/Object/Library/Window/Help, `MenuRole` hoisting, `AppMenuTranslator` → "Settings…"); expanded title-bar band on macOS; `RefreshWorker`; auto-sync on launch/focus/ingest (a finished sync rebuilds only the page on screen + Deep Sky/Media; the rest are `_stale_pages`, rebuilt when shown); transient status bar; `open_object(slug)`; `_ready` gates launch workers |
| `sidebar.py` · `toolbar.py` · `undo.py` · `macos_chrome.py` | the source list (`PLACES`, headers, icons, live counts) · the header bar (place title/subtitle + each page's `header_controls`; window drag area) · the Undo stack (`run(cmd)`; `SetPinCommand`, `RemoveFromLibraryCommand`) · AppKit-only chrome (empty unified `NSToolbar` centres the traffic lights; cocoa-plugin only) |
| `widgets.py` | shared table/thumbnail helpers (`ThumbnailLoader`, `fit_table_height`, `fit_cell_widgets`; `compact_table` installs `AlignedHeader` — titles follow their column's cell alignment — and `RowBandFiller` — stripes/selection run past the last column; `keep_identity_column`; `clear_layout` hides before deleting), launch helpers, **`drain_worker`**, `ProgressDialog` (never a bare `QProgressDialog`: macOS puts its Cancel flush against the bar), **`modal_loop_active`/`defer`/`connect_context_menu`** |
| `image_grid.py` | reusable tile grid, app-data-agnostic: `TileModel`, `TileDelegate` (overlay caption: title + status dot; `caption_layout`), `JustifiedGridView` (rows fill the width; counts columns against Qt's wrap bound = viewport − reserved scrollbar; a reflow scrolls an on-screen selection back into view) |
| `detail.py` | per-object `DetailPane` (the inspector), mock A order: `_header` (title + `facts_line` + ✕, pinned above the scrolling body: viewport margins + a scrollbar spacer) then `_hero_slot` (the whole hero aspect-fitted in a full-width slot on the well — `fit="contain"`, never cropped; grid tiles still crop) then `_lay`: Integration card · DETAILS (`details_rows`) · PROCESSING actions · Notes (`objects.strip_title_heading`, `_NotesView` fits its text) · Finished/Working gallery + image menu · integration goals (per model, Set goal… → `goal_dialog`) · processing-status/sessions tables |
| `pages/catalog.py` | Deep Sky: List/Grid/Map views, `header_controls` (view switcher, catalog picker, search), right-click actions (shortcuts to the Object menu); Grid: a click selects, a double-click / Return / Space opens the inspector (`open_inspector`) — selecting never reflows the grid |
| `pages/overview.py` + `catalog_board.py` | landing dashboard of collapsible sections, led by the **catalog board** (`CatalogBoard`, one goal's members as painted cells; picker → `overview_board_goal`), then goals as `GoalBar` rows, pins, integration (`StatusBarDelegate` mini bars), checklists, manage goals |
| `pages/processing.py` · `pages/sessions.py` · `pages/journal.py` · `pages/media.py` | Siril queue · session log (dialog) · the Journal place (object-card feed) · the Media place |
| `pages/planning.py` + `night_timeline.py` + `field_guide_dialog.py` + `site_profile_editor.py` | planning pane: ranking, night plan/sequencer, saved guides, site profiles; astropy workers fire only on explicit actions |
| `pages/import_page.py` · `ingest_dialog.py` · `holding_inspect_dialog.py` · `preset_conflict_dialog.py` | import flow: Source row (combo + Browse…) → scan preview → confirm; the table area shows a message in the table's place (nothing chosen → the next step: the mounted Seestar, else Choose Folder…, recents; a chosen folder with no frames → "No frames found in <folder>", still chosen); holding area (one line while empty), bulk assign; ask before replacing a differing Siril preset |
| `import_dialog.py` · `handoff_dialog.py` · `export_dialog.py` · `add_object_dialog.py` · `image_viewer.py` | import finished work · send stack to a workflow · export for sharing · add object · gallery viewer |
| `target_dialog.py` | Merge or Rename Capture Target dialog (preview on a worker → Merge/Rename; an edit withdraws the preview); reached from Object › Merge or Rename Capture Target and the Deep Sky right-click |
| `media_detail.py` · `media_cleanup_dialog.py` | media detail pane · sidecar cleanup |
| `preferences.py` · `backup_pane.py` · `publish_dialog.py` · `restore_dialog.py` · `mcp_details_dialog.py` | the **Settings window** (`SettingsWindow`: non-modal single instance via `MainWindow._show_settings(pane)`, pane bar, instant apply, fits each pane) · its Backup pane (`BackupPane`: summary + Local drive / Cloud segment, one `_SlotPanel` each, every field persists on commit; File › Back Up Now runs the background queue) · publish · restore (From: picker across slots) · MCP connection details |
| `about_dialog.py` · `update_notice.py` · `error_report.py` · `first_run_dialog.py` | about + update status · update banner/worker · crash dialog + excepthook · first-launch prompt |
| `pages/devices.py` | the **Devices** rail page: device list + detail (identity → `devices.toml`, objects, dark library, captures, `SensorChart`), dark ↔ capture cross-selection, Reveal menus — from `derived/devices.json`; `widgets.dark_gap_item`/`dark_labels` are the shared **Dark** cell, `reveal_in_manager` selects the file |
| `theme/` | design system: `tokens` (light/dark/night; image-well role, `on_well`), `contrast` (WCAG/L\* checks), `qss.build_qss`, `manager.ThemeManager` (follows OS; `night` only explicitly — View › Night Vision, `set_night`), `night` (`night_image`/`display_image`/`display_pixmap`: images red at 50% at night — every image site goes through it), `fonts` (bundled Newsreader serif w/ lining figures, JetBrains Mono, `tabular()`), `icons` (bundled Lucide, recolored from tokens), `brand` (recolored logo, fixed app icon). **Pull colors/spacing from tokens, never hardcode hex** |

---

## Conventions & rules

- **Feature branch per unit of work** (`feature/<short-name>` off `main`); docs-only
  edits may go straight to `main`. **Close out every change** with `pytest -q` green
  **and** the matching doc updates in the same commit: `ROADMAP.md`/`BUGS.md`
  (what landed), `DATA_MODEL.md`/`TESTING.md` when the data model or manual-test
  surface changed, a user-facing **`CHANGELOG.md` `[Unreleased]`** entry (written for
  a user; engineering detail goes in `DONE.md`). `tools/release.py` only *moves*
  `[Unreleased]` and hard-fails when it is empty. If a release was cut while your
  branch was open, merging `main` back silently lands your entries *inside* the
  released section (no conflict) — move them back under `[Unreleased]` by hand.
- **Full disclosure on user-facing security bugs** in `CHANGELOG.md` `### Security`:
  name the vector and real impact, calibrated in both directions, linking
  `docs-archive/SECURITY_ASSESSMENT.md`.
- **Record data-model changes in `DATA_MODEL.md`**; on-disk changes also bump
  `.store_version` and add an idempotent, never-destructive `migrate.py` step.
- **Never write into the content tree without explicit confirmation.** Every write
  feature is **preview-then-confirm**: a read-only `scan_*_plan()`, then one gated
  writer (`apply_ops`) after the dialog confirms.
- **Engine stays Qt-free** (no `PySide6` in `m110/*.py`; only under `m110/ui/`).
- **Slow ops run on a `QThread` worker** behind a modal `widgets.ProgressDialog` with a
  working Cancel (`threading.Event`). Workers talk to widgets only via signals.
- **Minimal main-window chrome.** One control per meaning, sensible defaults;
  density belongs in detail panes and dialogs (`UI_ROADMAP.md` → Vision).
- **Tests run on temp fixtures, never live data.** A session-autouse seal in
  `tests/conftest.py` points `M110_DATA_ROOT`, the `config.*` globals,
  `SETTINGS_FILE` and `APP_CONFIG_DIR` at a throwaway dir for the whole run; keep
  per-test `seed_root` + the MainWindow `_ready = False` guard anyway.
- **The manual-test harness ships with the change.** Carry engine renames through
  `tools/make_test_corpus.py` (+ `create_test_harness.sh`) in the same commit
  (`tests/test_make_test_corpus.py` runs the real generator), and ask what the
  corpus must *contain* for a tester to see the feature.
- **Dependencies:** core = PySide6, astropy, numpy, pillow, tifffile. Extras:
  `online` (astroquery), `s3` (boto3 + keyring), `publish` (jinja2 + markdown),
  `dev` (pytest, pytest-qt), `build` (pyinstaller, self-references `online`+`s3`).
  Optional `uranometria` (sky map) is **not** declared in `pyproject.toml` (not on
  PyPI); build jobs install it explicitly and the specs `collect_data_files` it.
  **Frozen-build rule:** anything that reads dist-info or data files at import
  (astropy `copy_metadata`, its PLY parsetabs, botocore service models,
  uranometria JSON) must be collected in the PyInstaller specs — and **validated
  against a real PyInstaller build**, not a loose-`.py` reconstruction (#64, #74, #75).

---

## Testing

```bash
pytest -q                 # all (~2200 tests, fixture-based)
pytest -q tests/test_ingest.py
QT_QPA_PLATFORM=offscreen python -m m110.ui.main
```

UI is driven offscreen with **pytest-qt** (`qtbot`); shared fixtures in
`tests/_helpers.py`, offscreen platform in `tests/conftest.py`. Rendering has
golden-image tests (`tests/test_render_golden.py`; refresh with
`M110_UPDATE_GOLDENS=1`). Add tests alongside any engine change; for UI, prefer
extracting logic into the engine and testing that — and **click every button you
add in a test** (`tests/test_ui_button_wiring.py`). Manual/regression runbook:
[`TESTING.md`](TESTING.md). Open issues: [`BUGS.md`](BUGS.md).

---

## Roadmap

**[`ROADMAP.md`](ROADMAP.md)** is canonical (decisions, build order, status);
completed milestones are archived to [`DONE.md`](DONE.md). At a glance: v0.1 "the
Library" feature-complete; two-axis store; ingest with any-directory recursive
scan + holding area; Seestar + Dwarf 3; preference-driven automatic
processing-prep; Siril + AstroWizard round-trips and headless stacking; publishing
to a folder or GitHub Pages; backup to folder or S3; session planning (prioritizer,
site profiles, night sequencer, field guides); read-only MCP assistant. Decisions:
open-source / Developer-ID distribution, PySide6 over a headless engine, processing
is prepare-and-guide (the stacker is the one place M110 drives Siril).

---

## Gotchas — the short list

Each line is a rule; the full story (repro, measurements, why the obvious fix was
wrong) is under the same heading in DONE.md's archived reference.

**Launching external tools**
- On macOS launch Siril via `/usr/bin/open -a … --args -d <dir>`, never a direct
  `Popen`: its hardened bundled Python is SIGKILLed unless Siril is its own
  responsible process. `--args` only applies on a cold start.
- Every launched tool gets `launch._child_env()`: strips `VIRTUAL_ENV`/`PYTHON*`/
  `_MEI*` **and** the bundled-Qt vars (`QT_PLUGIN_PATH`, `QML*_IMPORT_PATH`) — the
  two-Qt SIGABRT only bites a **frozen** build, so regression-test the sanitizer.
- The macOS `.app` must set `LSBackgroundOnly: False` explicitly (the console MCP
  EXE makes PyInstaller stamp it True → no menu bar, no Dock icon). Diagnose with
  `lsappinfo list`, not the spec.

**Data & files**
- FITS extensions are `.fit` **and** `.fits` — always via `config.is_fits_file`, never a bare suffix check: it also rejects the `._` AppleDouble sidecars a Mac leaves on NFS/SMB (#161). Any new store enumeration skips `config.is_hidden_name` names.
- Session facts come from the FITS **header**, not filenames (device conventions differ).
- **Unreadable ≠ absent.** A read feeding a write, delete, filing decision or cache
  raises on an unreadable file; only display reads degrade (and log). Use
  `tomlstr.write_store`, `config.save_setting`, `catalog.library_or_empty()` (views
  only), `pooled._get_or_none` — never `except Exception: return {}` before a writer.
- **Seestar *app* subs are already dark-subtracted on the device**; the same S50 under
  N.I.N.A./Alpaca is not. The flag is per frame (`capture_profiles.darks_applied`,
  carried as `darks_applied` in every facts dict); never key it on the model alone.
  Its `darklibrary/` masters are reference data; which one a capture got is inferred
  from the filename clock (`calibration.device_clock`, the only filename-time read)
  corroborated by CCD-TEMP.
- A walk that skips `lights/`/sandboxes must **prune at the directory** (`roundtrip._walk_files`), never `rglob` then filter — the skipped trees are the whole capture, three times over, per target per sync.
- **An unchanged Sync reads no headers.** Anything new on the sync path reads through a cache (`_HeaderCache.observed`, `calibration.frame_facts`) and runs once per sync, not once per target. `tests/test_sync_perf.py`'s read budget fails otherwise (`docs-archive/sync-perf-2026-12/REPORT.md`).
- Copy from the Seestar (SMB) with `shutil.copyfile` → `.part` → `os.replace`; `copy2` EPERMs.
- Never trust mtime for provenance/freshness; use header dates (`DATE-OBS`, stack `DATE`).
- The real Siril stack often sits in `working_files/`, not `stacks/`; readers look there.
- Anything that moves or unlinks inside a sandbox asks first: `roundtrip.require_idle` (user-driven, raises) or `sandbox_busy` (automatic, skips). A live `m110-stack` run owns its `process/`.
- `processing.json` stamps `generated_at`, so it churns; everything else in `derived/` is deterministic.
- A `derived/` file is read at launch **before** Sync rewrites it, so after an upgrade
  it has the previous version's schema: readers use `.get`/normalizers (e.g.
  `derived.normalize_device`), never raw new keys.
- A backup destination that can't hardlink is probed up front (`backup.probe_destination`,
  on a worker) and switches to the pooled format, telling the user. Pooled objects are
  mode 0444, so Windows deletes need `chmod` first.
- Library = per-store `library.toml` (mutable corpus); reference = `seed/objects.toml`;
  catalogs = `seed/catalogs/*.toml` (immutable). Captured folders are auto-added to the
  Library on refresh (`catalog.add_captured_objects`).
- Processing-prep is automatic + idempotent (full on ingest, missing-only on refresh;
  hand-edited presets preserved). No manual "Prepare" button.
- Calibration masters are matched from **headers only** (`calibration.py`); never
  teach a downstream reader to parse a master's filename. The library also holds
  **raw** frames (`_is_raw`), used only as `raw_sets`, never one by one.
- The capture-path rule reads the **original lights**, never Siril's `process/`
  output: Siril drops `SWCREATE`, so a N.I.N.A. `pp_` frame reads as unknown.
- Siril options take **whole-token** quotes: `"-dark=<path>"` (`stacking._siril_opt`).
  `-dark="<path>"` keeps the quotes in the name and fails. `setcompress` persists
  across Siril runs, so set it explicitly before writing anything you name later.
- Stackhammer's options are **not mirrored** in M110: relay `settings --json`, validate
  against the installed binary, pass `prepare.sequence` to `plan`/`run` (their `--seq`
  default differs). Tests never find a real binary (`conftest._no_real_stackhammer`).
- Siril calibration links go in **each job dir** (`siril/<FILTER>/darks/`), never only
  the sandbox root: the Naztronomy script resolves `darks/` against Siril's cwd.

**Qt lifetime & threading**
- **Drop every worker reference through `widgets.drain_worker(w)`** (wait → deleteLater).
  Dropping it inside the worker's own result slot defeats the teardown guard and
  qFatals on close; undrained `QThreadPool` decodes were the CI SIGSEGV.
- **Never tear down widgets under a nested event loop, and never open a modal/menu
  from inside an item-view handler.** Check `modal_loop_active()` before rebuilding;
  open dialogs/menus via `defer()` / `connect_context_menu()` off a snapshot of the data.
  Assert the policy (`tests/test_ui_modal_safety.py`); the crash itself segfaults pytest.
- Cross-thread Qt only via signals; never touch widgets from a worker.

**Qt rendering & styling**
- Never `QIcon(path)` for a fixed-size icon — before Qt 6.12.1 JPEGs decode straight
  to the target size and squash (pyproject still admits those Qt versions); PNGs
  don't, so a synthetic test passes. Use `ThumbnailLoader` / `detail._square_icon`.
- Styling any property of a widget hands its whole rendering to QSS, sub-controls
  included (spinbox arrows need the bundled chevrons). Item check indicators are
  stylesheet-drawn on purpose — keep the `::indicator` rules and `:checked` image.
- Measure a styled control against native before "fixing" its size (`sizeHint()`
  with vs without the sheet in a real cocoa app). QSS `min-height` is an
  anti-clipping floor, not sizing.
- `QT_QPA_PLATFORM=offscreen` falls back to Fusion; it cannot validate macOS
  painting, and a delegate that raises in `paint` passes model-state tests —
  render a real window to a QPixmap when touching a delegate.
- A callback body isn't evaluated until clicked: click buttons in tests and keep the
  unbound-name AST scan (`tests/test_ui_button_wiring.py`).
- The blanket `QWidget { font-size }` rule beats `setFont`'s size: give a label a
  type role (`*[type="title"]` …) and set the face/features with `fonts.serif_font`.
- `resizeRowsToContents` honours the **hidden** vertical header's section hint —
  keep `QHeaderView::section:vertical { padding: 0 }` or fitted rows grow to 29 px.
- macOS title-bar band (`ExpandedClientAreaHint`): the window title must stay empty
  (AppKit draws it over the sidebar), the PreferencesRole label comes from Qt's
  translation (`AppMenuTranslator`), and AppKit adds View › Enter Full Screen itself.
- A `QTranslator.translate` override returns **None** for "no translation", never
  `""`: Qt takes the first non-null answer, so `""` blanks every Qt-supplied string
  (dialog Yes/Cancel/OK buttons, Hide/Quit M110). Test it installed on the app.
- `&` in a widget label is a mnemonic — write `&&` (source-scanned).
- A dialog's reject button says "Cancel" only while there are unsaved edits (track
  dirty from `textChanged`, not `textEdited`); otherwise "Close".

**Safety when scripting the app**
- Never validate rendering/refresh against a live data root.
- An ad-hoc GUI script must isolate **`config.SETTINGS_FILE` and `APP_CONFIG_DIR`**,
  not just `M110_DATA_ROOT` — settings live in `~/.m110`, and constructing a dialog
  is enough to overwrite real preferences. Prefer a sealed pytest case.
- Screenshots: build `MainWindow()` offscreen, set `win._ready = False` (no store
  writes, no update-check thread), pump events, `win.render(pm)` at 2×.

---

## Repo layout

```
m110/            engine package (+ ui/ subpackage, seed/ data, assistant/, backup/, publish/)
tests/           pytest suite (fixture-based, goldens/)
tools/           release.py · build_docs.py · make_test_corpus.py · smoke_mcp.py ·
                 drill_backup_s3.py (real MinIO) · repro_modal_uaf.py · gen_*.py
packaging/       common/ (PyInstaller shims + hooks) · macos/ · linux/ · windows/
site/            m110.space landing page + docs/<tag>/ versioned user guide (committed)
.github/         ci.yml (pytest; skips code it already passed — `tools/ci_fingerprint.py`, docs tier = `-m docs`) · release.yml (tag builds) · issue/PR templates
docs/            user guide · docs-archive/  point-in-time records
ROADMAP.md · DONE.md · BUGS.md · TESTING.md · DATA_MODEL.md · UI_ROADMAP.md · CHANGELOG.md
README.md · CONTRIBUTING.md · CODE_OF_CONDUCT.md · SECURITY.md · LICENSE / NOTICE
.venv/           local virtualenv (gitignored; shared by every worktree)
```
