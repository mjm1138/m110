# Bugs & Improvements

Open issues + the improvement backlog. **Completed items are archived in
[`DONE.md`](DONE.md)** (with a concise fixed-bugs log); this file tracks only
what's still open. Larger items map to [`ROADMAP.md`](ROADMAP.md) phases.

Legend: `[ ]` open · `[~]` partially done

---

## Build, CI & dependencies

- [x] **CI's Python 3.11 leg core-dumped mid-suite (PySide6 6.12.0 leaks `None`)**
  (done — `fix/ci-311-abort`). From 2026-10-14 every `test (3.11)` run died with
  `Aborted (core dumped)` (exit 134) around 76–80%, naming no test; 3.14 passed and
  `main` had only a docs commit since the last green run. The installed-package diff
  between the green and red runs pointed at PySide6 6.11.2 → 6.12.0, and a diagnostic
  run (`python -X faulthandler -m pytest -v --capture=sys`) caught
  `Fatal Python error: none_dealloc: deallocating None` inside
  `test_thumbnail_aspect.py`'s per-pixel `QImage.setPixel` loop. 6.12.0 returns `None`
  from void calls without a reference; ~400k calls exhaust `None`'s refcount. Only
  3.11 is hit because 3.12+ made `None` immortal (PEP 683) — which also hid it from
  the macOS dev venv (3.14) and the release builds (3.12). Fix: `pyproject.toml`
  excludes `PySide6==6.12.0` on Python < 3.12; `tests/test_qt_refcount.py` counts
  `None`'s refcount across 10k void calls on 3.11, so a recurrence fails cleanly
  instead of aborting pytest. Widen the pin once a fixed PySide6 ships.

## Processing & curation UX  *(→ ROADMAP item 7)*

- [x] **"In stack" overcounted Siril composites** (done 2026-12-10,
  `feature/composite-stack-counts`). The live `M81 M82` row read *In stack* 64:37
  (10788 fr) against 30:16 raw: its newest stack, an RGB-composition Ha blend, sums
  every layer's `STACKCNT`/`LIVETIME` (exactly 6× its own `SUBEXPS` base, `EXPTIME`
  −263), and July's `M81-M82_finished.fit` claimed 11128 = 3×3256 + 2×680.
  `build_derived` now resolves a composite from its layer stacks, else its `SUBEXPS`
  base as a lower bound, else the next stack. Tests: `test_build_derived.py`
  composites, `test_ui_library.py::test_processing_in_stack_cell_marks_a_composites_lower_bound`.
  Not covered: a PixelMath sum that stays below the captured total carries no
  header signal and is still read as-is.

- [x] **Stackhammer planning crashed on a filter split into several job folders**
  ([#235](https://github.com/mjm1138/m110/issues/235), 1.0 blocker; done 2026-12-04).
  `siril.job_group()` returns `list[Path]` and `stackhammer.build_plan()` joined it
  straight into a note (`', '.join(group)`), so `m110-stack <job dir> --engine
  stackhammer` and `plan_stackhammer` raised `TypeError` for any job in a split
  filter. Fix: join the names. Test:
  `test_stackhammer.py::test_a_split_filter_job_is_planned_and_names_its_group`.
  The note's wording and excluding a night under Stackhammer are 1.x follow-ups,
  not part of the blocker.

- [x] **A successful stack deleted a user's own `process/` beside a loose folder**
  (done — readability audit R-PROCESSING-1, 2026-11-29). `resolve_layout` returns the
  *parent* as `working` for a loose folder of subs, and `_execute`'s post-run cleanup
  was a bare `rmtree(working / "process")`. `clear_scratch` spared a pre-existing
  `process/` with no `.seq` at the start of the run, but Siril then wrote sequences
  into it, so the end-of-run delete removed it whole. Fix: `_is_foreign_scratch`
  (exists, non-empty, no `.seq`) is taken before the run; if true the cleanup keeps
  the folder and says so. Tests:
  `test_stacking.py::test_a_successful_run_never_deletes_a_process_folder_it_did_not_make`,
  `::test_a_successful_run_still_cleans_its_own_scratch`.

- [x] **"Process in Siril" seemed to do nothing on a split target** (done —
  `feature/siril-menu`). 2026-11-12, NGC 6543 (LP + IRCUT job folders), Processing
  page right-click. Choosing the entry closed the menu and opened a *second* chooser
  `QMenu` at the cursor; it was easy to miss, and dismissing it launched nothing.
  Fix: `widgets.add_siril_actions` puts the job folders in a **Process in Siril ▸**
  submenu of the same right-click menu (Library and Processing), and the detail-pane
  button gets a `setMenu` drop-down; the follow-up chooser is gone.
  `tests/test_ui_siril_menus.py` drives each entry point.
- [x] **One undecodable image left an object with no hero** (done —
  `feature/hero-fallback`). 2026-10-27, TESTING.md walk-through: the Dwarf 3 `M1`
  from `M110-test-import-source` has a 3-byte placeholder `stacked-16_…png` beside a
  valid `stacked-16_….fits` and `stacked.jpg`. Hero selection preferred the PNG,
  `_render_hero` couldn't open it, and nothing else was tried — M1 had no hero after
  Refresh. The real-world trigger is a truncated or partially copied raster. Fix:
  `build_images._hero_candidates` lists every source in the existing preference
  order (frontmatter `hero` → `hero_image` → tiers, PNG > JPG, newest → every
  discovered image newest first, FITS included) and `_render_first_hero` uses the
  first that renders; the `.src` sidecar names the file used. A truncated PNG
  (header parses, pixels don't) fails at `thumbnail()`, which `_render_hero`
  already caught, so both shapes fall through. Costs one failed decode per refresh
  while the bad file stays ahead of the good one.
- [x] **An import mid-stack swept the running stack's scratch into the archive**
  (done — `feature/stack-in-progress-guard`). 2026-10-20, M1: *Import finished
  work* ran while `m110-stack --run` was between its plate-solve and registration
  phases. `roundtrip.archive_run` moved every child of the job dir that
  `archive_keep` doesn't protect, which included the live `process/` (3.5 GB, the
  solved `bkg_pp_lights_` sequence) and the open `siril_stack.log`. Phase 2 failed
  with Siril's *"No sequence `bkg_pp_lights_' found"* and m110-stack said only
  *"Registration failed (exit 1)"*. No data was lost. The same hazard applied to a
  Siril GUI run. Fix: `m110-stack --run` writes `.m110-stack.running` (pid, host,
  start time, phase) for the whole run; `roundtrip.require_idle` makes
  `apply_import`/`archive_run` raise `StackInProgress` before any write;
  `autoprep` (both workflows) and `prune_rejected` skip the target via
  `roundtrip.sandbox_busy`, which also counts `process/` written in the last
  5 min (the Siril GUI heuristic); the import dialog refuses up front, and warns
  plus defaults cleanup to *Leave as-is* on recent scratch activity; a phase whose
  input sequence vanished says so (`stacking.scratch_lost`).
  `tests/test_stack_in_progress.py`.

- [x] **Siril prep linked calibration frames where a mixed-filter job never
  looks** (done — `feature/calibration-library`, ported from `feature/draco`).
  `plan_prep` hardlinked darks/flats/biases once, at the sandbox root, while the
  Naztronomy script resolves `darks/` against Siril's working directory — the
  per-filter job folder (`siril/<FILTER>/`) on a mixed-filter target — so every
  such job ran uncalibrated with the preset's toggles on. Never caught because
  every calibration test used a single-filter target, where root and job dir
  coincide. Fix: `calib_links` are built per job inside the filter loop.
  `tests/test_siril.py::test_prep_multi_filter_links_calibration_into_each_job_dir`.

- [x] **`m110-stack --feather 0` was ignored; `--drizzle 0` turned drizzle on at
  scale 0** ([#193](https://github.com/mjm1138/m110/issues/193); done —
  `feature/stack-zero-overrides`). `build_plan`'s override block tested `if
  ov.feather:`, so 0 read as "not given" and a mosaic kept `-feather=30` — through the
  assistant's `plan_stack(feather=0)` too, whose `overrides_applied` and `how_to_run`
  then disagreed with its `stack_script`. `--drizzle 0` hit `if ov.drizzle is not
  None:` → `drizzle=True, drizzle_scale=0`, `debayer=False`. Fix: numeric overrides
  test against `None`; `feather=0` stores `None` (so `build_ssf_stack` omits the flag)
  with "disabled on the command line" and, on a mosaic, the NGC 7000 tiling warning;
  `drizzle=0` takes the `--no-drizzle` branch; negative values raise `StackingError`.
  `tests/test_stacking.py` (zero-valued overrides section, on a two-tile mosaic).

- [x] **A library re-match leaves the previous master linked in a Siril job** (done — `siril._retire_stale_links`, tests in `test_rematch.py`; already fixed, ticked in the 2026-11-23 blocker audit).
  `apply_prep` is idempotent and never removes a link, so when the matched master
  changes (new library darks arrive, or the lights' temperature shifts) the job's
  `darks/` holds two files — the Naztronomy script then treats them as raw subs, and
  `m110-stack` reports raw darks and calibrates nothing. Fix: on re-prep, replace a
  `darks/`/`flats/`/`biases/` dir whose links all point into `Calibration/` with the
  new match (never touch a user-placed file).

- [x] **The library flat is matched per target, not per filter job** (done — `plan_prep` matches each filter on its own frames, `_calibration_subsets`, #203; regression test `test_library_flat_is_matched_per_filter_job` added 2026-11-23). `plan_prep`
  calls `calibration.match_for_target` once, so on a multi-filter target the flat
  for the dominant filter is linked into every filter's job. Fix: match per job
  (`facts_from_frames` over that job's lights). Latent until a device ships
  library flats for more than one filter.

- [x] **`plan_stack`'s `how_to_run` gave a bare `m110-stack` that isn't on PATH**
  ([#192](https://github.com/mjm1138/m110/issues/192); done —
  `feature/stack-how-to-run`). The helper lives in the bundle
  (`M110.app/Contents/MacOS/`) or a venv's `bin/`, so the pasted command failed
  with *command not found*, and the skill's examples taught the bare name too.
  The server's own sibling isn't the answer either: Claude's MCP server can be the
  bundle while the GUI runs from the dev venv. Fix: new `m110/running_app.py` —
  the GUI records itself in `~/.m110/running.json` (pid, data root, the argv of its
  own `m110-stack`, install kind, version; removed at exit, and only by its owner);
  `stacker()` trusts the record while the pid lives and the data root matches,
  else falls back to the server's own install (`stack_command`, mirroring
  `client_config.server_command`, AppImage via `--stack`). `shell_command` writes
  `$HOME` as an unquoted `~` and `shlex.quote`s every word (repr broke on `$`,
  backslashes, both quote characters). `plan_stack` adds `how_to_measure` and a
  `stacker` block (install, version, `matches_running_app`, note); the skill says
  to give the command verbatim and name the install. Known limit: a GUI run from a
  worktree via `python -m` records the shared venv's `m110-stack`, i.e. main's code.
  `tests/test_running_app.py`, `tests/test_assistant_tools.py`.

- [ ] **`m110-stack` heartbeat repeats a stale "100.00%" through the whole stack
  pass.** Seen on NGC 6543/IRCUT (1360 frames, 2.0× drizzle, `-vv`,
  2026-09-24): after `Computing normalization...` finished, every 10 s line read
  `stack  (n:nn in this step)  |  100.00%` for 8+ minutes while Siril sat at
  ~580% CPU doing the actual stack. That reads as "finished but hung", and the
  user asked whether the script was broken. Siril prints **no `progress:` lines
  during the stacking pass itself** from `siril-cli` — the last ones in the log
  are the normalization sub-step's `100.00%` and `Opening images for stacking,
  100.00%`, then `log: Computing weights based on noise...` / `log: Starting
  stacking...` and silence until the end.

  Cause in `run_siril()` (`m110/stacking.py`): `state["progress"]` is cleared
  only on a `running command:` stage change, and `log:` lines never touch it, so
  the heartbeat keeps quoting a percentage that belongs to a sub-step that has
  already ended. Fix options: (a) let a `log:` line supersede the progress text
  (so the heartbeat shows `Starting stacking...`), and/or (b) track when
  `progress` last changed and, once it is stale (say >30 s), render it as
  `last progress 100.00% (normalization) 6:12 ago — Siril reports none during
  the stack pass` rather than as live. (a) alone is probably enough and matches
  what the log actually says. The "in this step" timer was correct throughout —
  it is only the progress field that misleads.

- [x] **Backups threw away every archived processing run** (done —
  `feature/backup-sandbox-scope`). `scope.is_excluded` skipped a workflow sandbox
  **wholesale**, on the reasoning that it is a "regenerable working area". True of
  the hardlink trees inside it; false of everything else. `siril/archive/<ts>/`
  holds each past run's `_og`/`_crop`/`_stretch`/`_spcc`/`starless_`/`starmask_`
  intermediates — hours of hand-work, plus StarNet and third-party tool output —
  and `apply_import` copies only the *deliverable* to `finished/`/`stacks/`, so the
  backup was the last copy and never had it. Measured on the developer's library:
  **32 GB of authored output in 50 archived runs across 32 targets**, silently
  outside every snapshot since backup shipped.

  The naive fix is worse than the bug. Un-excluding the sandbox adds **178 GB to a
  186 GB backup** — because 139 GB of it is `siril/lights/`, hardlinks to frames
  already in the snapshot, and the **mirrored format dedups by relative path**, so
  `Images/M42/siril/lights/x.fit` and `Images/M42/lights/x.fit` are unrelated keys
  and both get stored in full. (Pooled is content-addressed and would have absorbed
  it for free — but mirrored is the default, and the one a user can restore without
  M110.) So the exclusion narrowed rather than lifted: `config.SANDBOX_LINKED_INPUTS`
  declares, per workflow, which subdirectories are link trees; backup skips those and
  keeps the rest. Net **+39 GB (+21%)** instead of +178 GB (+96%).

  The authority is now a mapping whose keys *are* `SANDBOX_DIRNAMES`, so a new
  workflow cannot be registered without answering the linked-inputs question —
  the point being that both ways of getting it wrong are silent, and in opposite
  directions (a doubled backup nobody reads the size of; missing history nobody
  notices until they want it back). `tests/test_sandbox_dirs.py` asserts both
  halves and that a sub appears in a snapshot exactly once.

- [x] **A partial plate solve threw away a whole stack** (done —
  `feature/partial-platesolve`). `m110-stack` generated one Siril script that ran
  `seqplatesolve` and then `seqapplyreg`. When the solve came back partial, Siril
  reported "Sequence processing partially succeeded", **computed the astrometric
  registration anyway and wrote it into the `.seq`** — and *then* failed the
  script at "Finalizing sequence processing failed". Everything after the solve
  was skipped, so a usable registration sat on disk while the run reported
  `Registration failed (exit 1)` and stopped. On M81/LP: 123 of 221 frames solved,
  `bkg_pp_lights_.seq` written with 123 selected and valid homographies, zero
  registered frames produced.

  **It is the reference frame, not the failure count.** "Any partial solve aborts"
  was the first reading and it is wrong. Three runs on the same Siril 1.4.4:

  | run | frames | unsolved | outcome |
  |---|---|---|---|
  | M27 | 2312 | 76 (3.3%) | finished successfully |
  | M81/LP | 221 | 98 (44%) | `Finalizing sequence processing failed` |
  | M81/LP | 114 | **1 (0.9%)** | `Finalizing sequence processing failed` |

  The third settles it: one frame failed out of 114, and it was frame #1 — the
  sequence reference. `Reference image was not platesolved, changing reference`
  appears in both failing logs and neither passing one. The fix does not rest on
  the trigger being right, though: phase 1 now ends before registration either
  way, so whatever trips finalize cannot reach `seqapplyreg`.

  Fix: **three phases, three Siril invocations** — solve · apply registration ·
  stack. Phase 1 now ends at `seqplatesolve`, so its abort costs nothing; phase 2
  is a separate process that reads the `.seq` back off disk and registers the
  solved subset. Verified against the real artifacts: a fresh `seqapplyreg` over
  that abandoned sequence registers 117 frames (123 solved ∩ the quality filters).

  Two things fell out of it. **`seqapplyreg` was never passing `-filter-included`**
  — that flag was on `stack`, one phase later — so Siril built its filter from the
  quality percentiles alone: 206 of the 221 M81 frames rather than 117, with the
  thresholds themselves computed over a population most of which had no solution.
  Siril's own fallback runs too late to save it, and the M27 log shows the order:
  the four quality filters resolve to "a total of images processed of 2157", *then*
  "Some images were not registered, excluding them", *then* "Using selected images
  filter (2236/2312)". And the error was unactionable: solve failures **cluster by
  night** (2026-06-28 lost 94 of 104, 2026-07-03 all 3, the other two nights 0 and
  1), which is the whole diagnosis, so the run now parses the tally and the failed
  frames out of the log, attributes them to the night each frame came from, and
  names the culprits as a ready-to-paste `--exclude-night`. It carries on with the
  solved subset when at least `--min-solved` percent (default 25) came through —
  below that the failures are more likely the setup than the sky, and it says so
  instead of stacking a remnant.

- [x] **Frame-selection flags silently did nothing after a failed run** (done —
  `feature/partial-platesolve`). `process/` deliberately survives a failed run
  (it is the only copy of the registered sequence), and Siril **will not rebuild
  a sequence file that already exists** — `seqfile 'pp_lights_.seq' already
  exists, not overwriting`. So a re-run inherited the previous run's *derived*
  sequences: `unselect` applied to `lights_` and to nothing downstream of it.
  Reproduced on six synthetic frames with `unselect lights_ 4 6` — Siril reports
  `3 images are selected in the sequence` and then `Sequence found: pp_lights_
  1->6`, and every later command sees six. Clearing `process/` first gives
  `pp_lights_ 1->3`.

  The result was a **silently wrong stack**: the proposal printed "stacking 114
  of 221 frames, excluding 107" while Siril stacked 221. Worse in combination
  with the partial-solve fix above, whose whole point is to print
  `--exclude-night <date>` as the suggested next step — advice given immediately
  after a failed run, which is exactly when it would have done nothing.

  Fix: `clear_scratch` removes `process/` at the start of any run that isn't
  `--restack`, and says how much it freed. `--restack` is the documented way to
  reuse the scratch on purpose and is the only exemption; the calibrate and
  background pass this costs is minutes, against a wrong stack that looks right.

- [ ] **No way to resume from a completed registration — only from registered
  *frames*.** `--restack` reuses `process/` by looking for `r_<seq>*` files, so it
  only helps once `seqapplyreg` has run. But the state a stopped run actually
  leaves behind is the *other* one: `seqplatesolve` writes the astrometric
  registration into the `.seq` and materialises nothing, so a run stopped between
  the two phases has minutes of solve on disk that no flag can reach. M81/LP is
  sitting in exactly that state right now — `bkg_pp_lights_.seq` with 113 of 114
  registered, zero `r_` frames — and `--restack` would find nothing to stack.

  Reachable three ways after the partial-solve work: `--min-solved` stopped the
  run, phase 2 itself failed, or a scratch predating the three-phase split. The
  first is the awkward one, because the stop message *tells* the user to re-run
  with a lower `--min-solved`, and that re-run pays for the solve again. Correct,
  just wasteful — minutes on a small target, longer on a 2000-frame mosaic where
  calibrate and background extraction dominate.

  Not fixed with the split because it wants a third resume mode
  (`--from-registration`?) interacting with `clear_scratch`, and the path is now
  rare enough that the surface may not earn its keep. Worth revisiting if the
  `--min-solved` stop turns out to be common in practice.

- [x] **A failed stack's log is destroyed by the next attempt.** ([#243](https://github.com/mjm1138/m110/issues/243)) `run_siril` writes
  to a fixed path per working dir (`siril_stack.log`, and now
  `siril_stack_register.log` / `siril_stack_stack.log` too) and truncates on each
  run, so the evidence for *why* a run failed survives only until someone retries —
  which is the first thing anyone does. Nearly cost the partial-solve diagnosis
  above: the M81/LP log was overwritten mid-investigation and only survived because
  the retry happened to reproduce the same failure. The sandbox already has an
  `archive/<ts>/` convention that could hold a failed run's logs; the open question
  is retention (keeping every log forever on a target that is re-stacked often is
  its own mess) and whether a *successful* run's log is worth keeping at all.
  *(done 2026-12-08)* A run that doesn't succeed (non-zero exit, an exception or
  Ctrl-C, or a kill noticed through its stale run marker at the next start)
  copies the logs it wrote into `<job>/failed-logs/<ts>/` (`roundtrip.
  keep_failed_logs`); keep-5 per job dir, name-parsed pruning; successful runs
  keep nothing extra. Not `archive/`: that is authored output, backed up and
  pruned on the import setting. `failed-logs/` is excluded from every backup
  tier and left in place by the import sweep. Both engines.

- [x] **Siril's converted-sequence cube is backed up as authored work.**
  *(done 2026-10-20, `feature/scratch-out-of-archives`)* The structural signal
  turned up: `lights.fit` sits in `archive/<ts>/process/`, not loose beside the
  output — the archive sweep had filed Siril's whole `process/` scratch with each
  run. `archive_run` now leaves `process/` at the job root, and `backup.scope`
  skips it live and archived at every tier (`config.SANDBOX_SCRATCH`; measured
  27 GB live + 14 GB archived). Original report: The
  narrowed scope above keeps everything in a sandbox that isn't a declared link
  tree, which sweeps in `lights.fit` — Siril's single-file conversion of the
  sequence, pure scratch, fully regenerable from frames the backup already has.
  **5.9 GB of the 39 GB** on the developer's library (45 files, one per archived
  run). Deliberately not special-cased: it would take a filename rule, and Siril's
  sequence prefixes vary by version and preset, which is exactly the per-tool
  filename-convention trap `scan_sessions` already learned to avoid. Worth
  revisiting only if a cheap structural signal turns up — the file sits *inside*
  `archive/<ts>/` beside genuine output, so place doesn't distinguish it.

- [x] **StackingWizard's field map and frames-deep map were offered as a finish**
  (done — `fix/sw-side-files`). StackingWizard 1.1 (2026.11.28) saves
  `<master>_field_map.jpg` beside every mosaic master (`wizard_fieldmap.path_for`:
  the master's name with `_field_map.jpg` in place of `.fits`), and 1.0's optional
  Workbench switch saves `<master>_depth.png` (votes per pixel). Both are loose
  rasters in `astrowizard/`, which is a deliverable by default there, so Import
  finished work offered them ticked and as hero candidates — reproduced on a scratch
  root against the shipped names. Fix: `astrowizard.is_master_aside` (master token
  in front of one of the two suffixes, so a user's `M31 depth.png` is still theirs)
  joins `skip_file` and `archive_keep`, so the maps are never offered and stay
  beside their master through the sweep. They are not filed into `stacks/` with the
  master: that tier is FITS for the status read. The 1.1 HDR stack,
  `<obj>_HDR_wizardstack_<n>f.fits`, already matched `is_master`. Regression test in
  `tests/test_astrowizard.py`; the corpus's M81 carries the case.

- [x] **An AstroWizard export that kept the `_AW<n>_` token was invisible to
  import** (done — `fix/astrowizard-export-autosave`). `astrowizard.is_autosave`
  matched `_AW\d+_` anywhere in the name, and `SANDBOX.skip_file` runs *before*
  `classify`, so nothing downstream — not the raster-is-a-render default, not the
  finished-hint vocabulary, not the `finished/` tier rule — ever saw the file.
  Real case (M27, 2026-09-18): AstroWizard's save dialog defaults to the current
  step's name, the user appended `_final`, and `…_1440_og_AW23_final.png` sat in
  the sandbox while Import finished work offered nothing. Fix: only the **step
  suffix** after the last token is consulted; a suffix carrying a finished hint
  (`hints.is_finished_name`) is the user's export, since AstroWizard's step names
  (`init`, `crop`, `str_dee`, `rescreen`, …) never do. The stem before the token
  is deliberately *not* consulted — the chain inherits it from the master, and a
  master imported from Siril as `…_finished.fit` would otherwise make all of its
  autosaves look finished. `is_master` now excludes the chain by the raw token
  rather than via `is_autosave`, so `…_wizardstack_AW3_final.fits` is neither
  autosave nor master and is offered as a render. Three regression tests in
  `tests/test_astrowizard.py`.

- [x] **A second processing workflow's sandbox would have been claimed, re-imported
  and backed up** (done — `feature/astrowizard-groundwork`). Three walks each
  hardcoded the string `"siril"` as *the* sandbox: `siril._ROOT_SKIP_DIRS`,
  `ingest._SKIP_DIRS`, and `backup.scope.is_excluded`. The moment any second
  workflow directory existed under `Images/<target>/`, all three failed **silently
  and differently** — Siril's object-root fallback walk claimed the other tool's
  exports as its own finished work (flipping `has_unimported_output` true, so
  `autoprep` began skipping the target and the Siril import dialog offered to copy
  files that were never Siril's); ingest re-imported the working area when
  importing from another store; and backup, which excludes sandboxes precisely
  because they are regenerable hardlink trees, copied the whole thing into every
  snapshot. Verified pre-fix: a `my final render.png` dropped in
  `Images/M51/astrowizard/` was offered as Siril's deliverable. Fix: one authority,
  **`config.SANDBOX_DIRNAMES`**, read by all three — a new workflow adds its name
  there and nowhere else. Guarded by `tests/test_sandbox_dirs.py`, which asserts
  the policy directly (every name honoured by every walk) as well as each
  consequence, because none of the three failures raises anything.

- [ ] **Processing shows what to open, not what to do next.** `build_processing`
  models one relationship (lights → stack → frames since), which was complete while
  one tool did the whole job. Split across a stacker and a finisher, a target has
  two independent states — *needs stacking* and *needs finishing* — and
  `ready_for_import` is a single Siril-only boolean that answers neither. Design
  recorded in [`DATA_MODEL.md`](DATA_MODEL.md) → Future directions; ROADMAP item
  **14c**. Note mtime can't supply the provenance ("which stack produced this
  render?") — ingest and import both copy bytes — so it needs the recorded `.src`
  link, the same identity-not-mtime pattern that fixed #17.

- [ ] **StackingWizard's folder picker could open on the right folder — via its
  config file, since it still takes no arguments.** *Stack in StackingWizard…*
  launches the app and reveals `Images/<target>/astrowizard/` in the file manager,
  leaving the user to steer the app's own folder chooser there. Re-verified against
  the **2026.08.27** build (installed 2026-08-26), because a new release landed with
  nothing in the changelog about it: still no argument handling of any kind. The
  bundle's `Info.plist` declares no `CFBundleDocumentTypes` and no `CFBundleURLTypes`,
  and the app's two code units — `stacking_wizard_app` (the customtkinter GUI entry)
  and `wizard_stack` (its engine) — contain **zero** occurrences of `argv`,
  `OpenDocument`, `tk::mac` or any Apple-event handling. So `launch._TOOLS`'
  `workdir_args=[]` and the reveal-the-folder affordance both remain correct.

  **Re-verified against 2026.10.20** (bundle dated 2026-10-19; changelog again silent
  on it): still no folder hand-off. `Info.plist` is unchanged on this point, and none
  of the four code units now shipped — `stacking_wizard_app`, `wizard_stack`, plus
  the new `wizard_canvas` and `wizard_lang` — reads `argv`. The "zero `tk::mac`"
  finding above **no longer holds**: `__init__` now registers `::tk::mac::Quit`
  (beside `WM_DELETE_WINDOW`) and `::tk::mac::ReopenApplication` (Dock click
  re-shows the window). Neither carries a path, and there is still no
  `::tk::mac::OpenDocument`, so this changes nothing for us. `pick_folder` still
  seeds `initialdir` from `last_folder`. Checked by extracting the PyInstaller
  archive (`PyInstaller.archive.readers`) and string-scanning the marshalled code —
  the bundle's Python is 3.11, so it can't be unmarshalled on our 3.14 venv.

  **Re-verified against 2026.10.25** (bundle dated 2026-10-24; release notes not
  updated since 2026.10.20): no change. `Info.plist` still declares no document or URL
  types; no code unit reads `argv`; the only Apple-event hooks are still
  `::tk::mac::Quit` and `::tk::mac::ReopenApplication`; `pick_folder` still seeds
  `initialdir` from `last_folder`. The developer's site now says feedback is read but
  not answered, so don't count on the upstream argument arriving.

  **Re-verified against 2026.10.31** (bundle dated 2026-10-30; nothing in the app, but
  the *site* changelog documents it fully as Beta 4.8.5 "Broad Sweep" — the in-app
  notes lag the website, which is the authoritative source). This is a large release
  (entry script 260 KB → 921 KB, engine 77 KB → 356 KB, new `wizard_canvas` /
  `wizard_engine_room` modules, `rawpy` + `psutil` + 13 `lang_*` locales) and the
  answer is still no: `Info.plist` declares no document or URL types, **none of the
  five code units reads `argv`**, and the Apple-event hooks are still only
  `::tk::mac::Quit` and `::tk::mac::ReopenApplication` — no `::tk::mac::OpenDocument`.
  `pick_folder` still seeds `initialdir` from `last_folder`, and `settings.json` keeps
  the same shape, so everything below still applies unchanged.

  Three features we had been waiting on *did* land, which matters because our user
  docs asserted the opposite: **mono/filter sets** (Beta 2.4, 2026-08-31 — one canvas
  and one stack per filter, `filter_family()` classifying SHO / LRGB / LRGB+Ha /
  HaRGB / mixed, the set going to AstroWizard's *Combine Mono Channels*), **Drizzle
  2x** (Beta 4.5, off by default, pixel fraction derived from the night's measured
  star size: 0.6 px at FWHM ≤2.0, 1.0 px at ≥3.5, 0.80 unmeasured), and **camera RAW**
  via LibRaw (Beta 4.5; X-Trans still unread). Two consequences for us, both now
  recorded where they belong: a night can produce **several** masters, not one
  (`<object>_wizardstack.fits` per filter, plus `_mosaic_wizardstack_<n>f.fits` and
  `_combined_wizardstack.fits` — `astrowizard.is_master` matches all of them, since
  `MASTER_TOKEN` is a substring test, and the new `<master>_receipts.txt` is in
  neither `_RASTER_EXTS` nor `_FIT_EXTS` so it stays out of the import preview), and a
  **drizzled stack carries no usable WCS** (see ROADMAP item 13's gotchas). Beware
  their site's summary "Not yet supported" lists — they go stale and contradicted the
  dated beta notes on camera RAW for over a month; trust the dated notes.

  **Re-verified against 2026.11.28** (SW 1.1 (beta) "Light and Shade", bundle dated
  2026-11-27; 1.0 "The Spellbook" 2026-11-14 and 1.0.1 2026-11-18 in between, all
  in the site changelog, none touching folder hand-off): still no. `Info.plist`
  declares no document or URL types; none of the ten code units (new:
  `wizard_core`, `wizard_fieldmap`, `wizard_merge`, `wizard_selftest`,
  `wizard_update`) reads `argv`; the Apple-event hooks are still only
  `::tk::mac::Quit` and `::tk::mac::ReopenApplication`; `pick_folder` still seeds
  `initialdir` from `last_folder`, and `settings.json` keeps the same four keys.
  The site's "Not built yet" list still carries the parent-folder line.
  **One new environment variable, and it is not a hand-off:** 1.0 added
  `wizard_selftest`, imported by the frozen entry, which reads
  `STACKINGWIZARD_SELFTEST=<night folder>` (plus `_OUT` for a JSON result file and
  `_LIMIT` for a timeout). Set, the app holds its settings in memory (the user's
  saved Workbench is neither read nor written), answers every question box itself,
  parks its window off-screen and translucent, drives pick-folder → Looking Glass →
  Begin the Stack, writes the result and quits. Its own docstring says nobody but
  their build bench is expected to set it. That makes it an unattended stacking run
  on default settings, not "open on this folder", and a private test seam besides —
  not a route for us. The env-var row of the table below is amended accordingly.

  **The whole input surface, swept on the 2026.10.31 build — one folder picker and
  nothing else.** Earlier passes only ruled out arguments and the `odoc`/URL routes,
  which left "is there some *other* stable hook?" open; it is now closed, so don't
  re-derive it:

  | Candidate | Result |
  |---|---|
  | CLI arguments | no `argv`/`sys.argv` in any of the five code units |
  | argparse / getopt | only `wizard_stack.main()`, unreachable when frozen |
  | Finder "Open With" / Dock drop | no `CFBundleDocumentTypes`, no `::tk::mac::OpenDocument` |
  | URL scheme | no `CFBundleURLTypes` |
  | AppleScript / `osascript` / `.sdef` | zero hits — no scripting support |
  | Environment variables | all 7 `environ` reads accounted for, none an input (below); 2026.11.28 adds `STACKINGWIZARD_SELFTEST`, a bench-only unattended run (above) |
  | IPC / socket / single-instance | none; `psutil` only reports RAM + core count |
  | Watch / drop folder | none; `watch` is the UI label "watch the night build" |
  | Recent-folders list | none; `recent` is a section header in the Fellowship file |
  | stdin | a `Popen` kwarg, not an input channel |

  The env-var negative is the load-bearing one, since it was the most plausible
  remaining hook. All seven reads: four in the PyInstaller `*_ORIG` child-env
  sanitizer (our `launch._child_env()`'s counterpart), one in the Linux `xdg-open`
  helper, one in `wizard_stack.cache_candidates` for `LOCALAPPDATA`/`XDG_CACHE_HOME`,
  one in `wizard_lang.computer_language` for `LANG`/`LC_ALL`. The `SW_*` tokens
  (`SW_BETA`, `SW_BUILD_DATE`, `SW_DEV_ASTROWIZARD`, `SW_PAGE_URL`) are module
  constants, not lookups, and `CACHE_OVERRIDE`/`BAYER_OVERRIDE` are Engine Room UI
  settings placing the scratch cache and forcing a Bayer pattern — neither selects
  the night's folder. On-disk state agrees: the app keeps only `settings.json`,
  `fellowship_cache.txt` (fetched from their site) and `crash.log`, and nothing else
  is read at startup.

  So the "wait for the upstream argument" decision in ROADMAP item 14 is not a choice
  between routes — the `last_folder` pre-seed is the *only* alternative to it. Weigh
  it on that basis rather than looking for a side door again.

  One red herring worth recording so it isn't re-investigated: `wizard_stack` *does*
  carry an argparse `main()` with `--out` / `--progressive` / `--trim`. It is
  unreachable in the frozen app — PyInstaller's entry is `stacking_wizard_app`, which
  imports `wizard_stack` as a module, so its `__main__` block never runs, and the
  bundle ships only one executable.

  **The seam that does exist is a config file.** `pick_folder` calls
  `filedialog.askdirectory(initialdir=<last_folder>)`, and `last_folder` is persisted
  as plain JSON in `~/Library/Application Support/StackingWizard/settings.json`
  (`last_folder` / `last_save_dir` / `autosave_cleanup`; `APPDATA` on Windows).
  `_load_cfg` runs from `__init__`, so writing `last_folder` to the sandbox
  immediately *before* a cold launch would land the picker on the right folder —
  the whole of the seamless handoff, without the app changing at all.

  **Deliberately not done yet.** It is another app's private config: undocumented,
  free to change shape between releases, and rewritten by StackingWizard itself on
  every folder pick and save. It also inherits exactly the cold-start caveat Siril's
  `-d` has — `_load_cfg` runs once at startup, so if the app is already open our
  write does nothing *and* is liable to be clobbered on its next save. If we take it,
  it is best-effort polish wrapped in a `try/except` that can never block or fail the
  launch, with reveal-the-folder staying the primary affordance.

  **The outreach has happened, and it did not land.** The feature request went to
  `wizard@lukomatico.com` on **2026-10-05** and was **unanswered as of 2026-11-03**,
  across four further builds; their site says feedback is read but not answered, so
  the silence is not a refusal and not a queue position. That retires the "asking
  costs one email" argument this entry used to rest on — it was asked, and the answer
  is no information.

  So this stays **shelved rather than blocked**: the pre-seed is still the only
  alternative (see the swept surface above), the reveal-the-folder step works, and
  nothing downstream is waiting on it. Reopen if a build gains an argument or an
  `odoc` route — ROADMAP item 14 lists the triggers — or if the hand-off becomes
  load-bearing for something new, at which point the pre-seed's trade-off is worth
  re-weighing on its own merits rather than as a stopgap for an expected upstream fix.

- [x] **Import misses output saved outside the sandbox** (done — `feature/reimport-object-root`).
  If Siril's working directory was set to `Images/<target>/` instead of its `siril/`
  sub-folder, the run's renders/stacks landed loose in the object dir and *Import finished
  work* never saw them (`siril._sandbox_outputs` only walked `siril/`). Fix:
  `siril._root_outputs` also scans the object dir (skipping the managed tiers, raw inputs,
  and the sandbox itself), and `has_unimported_output`/`scan_finished` draw from both via
  `_finished_outputs`. Paired with a **"Reveal working folder"** button on the object
  detail pane (opens `Images/<target>/siril/` so Siril's working dir is set to the right
  place) and a bolder callout in the sandbox `next-steps.md`. A lightweight down-payment on
  the object-side "Process in…" of **#19**; the full launcher is still open.

- [x] **#85 — Import ignores stacks/renders the user sorted into folders themselves**
  (done — `feature/import-tier-classify`). *Import finished work* only recognized a `.fit`
  as a stack/deliverable when its **filename** carried a "finished" hint
  (`processed`/`final`/…), so output the user (or Siril) saved into `siril/stacks/` and
  `siril/finished/` subfolders with plain names (`M_27_…_og.fit`, `M_27_…_2026-07-21.fit`)
  was dropped — only the `.jpg` came through. Fix: **directory wins** — `siril._classify`
  now takes the managed tier a file sits under (at any depth, sandbox *or* object root) and
  classifies by it (`stacks/` → stack, `finished/` → deliverable; no filename hint, and the
  intermediate/star-layer veto is not applied — the user filed it there on purpose),
  falling back to the filename vocabulary only for *loose* files. The `stacks/`/`finished/`
  tiers are now scanned too, with a `p == dest` guard in `_finished_outputs` so files
  already correctly in place don't flood the preview. (Thanks to @devonjones.)

- [ ] **A misfiled stack (disjoint `OBJECT`) is still read as the target's.** Sibling of the
  partial-stack rule shipped in `feature/stack-object-match` (see DONE.md). That rule demotes
  a stack whose `OBJECT` names a *strict subset* of a combined target's objects; a stack
  whose `OBJECT` is **unrelated** to the target (an M51 stack sitting in the M71 folder) is
  deliberately left alone, because a disjoint name is more likely to mean "we can't resolve
  this name" than "this file is misfiled" — demoting on it risks discarding a perfectly good
  stack whose OBJECT is spelled in a form `folder_to_slugs` doesn't recognize. Worth
  revisiting alongside a **general "this file doesn't belong here" surface**: the same signal
  would catch the misfiled *lights* case too (the `M81 M82` folder's 2026-06-03/04 sessions
  are M81-only captures by header, which is how the stray stack arose in the first place).
  Related: `Images/M81/` has 327 lights and no `stacks/` tier at all, so it reads
  `not_processed` while its stack lives in the combined folder. Needs a user-facing
  reconcile/"move to the right target" flow, not a silent rule.
  *Reconciled by hand 2026-10-21 (from the Astronomy session).* By **pointing**, the
  `OBJECT = 'M 81'` LP subs in both folders are the combined framing (Dec 69.15–69.18°), so
  "M81-only by header" holds for `OBJECT` only. Pointing is the signal a reconcile flow
  should use. All 221 LP subs in `Images/M81/lights` were combined framing: the 111 that
  duplicated `M81 M82/lights` byte-for-byte were trashed, and the other 110 were moved into
  `M81 M82/lights` (hardlinked into `siril/LP/lights` and `astrowizard/lights`). `M81/`
  now holds only its 106 genuinely M81-centred IRCUT subs (Dec 68.95°). Left behind:
  `M81/siril/LP/` (a stale job whose `lights/` still hardlinks the moved frames, plus an
  `M_81_120x10sec…_og.fit` stack built from them). The duplicates show that `m81`'s
  object rollup had been counting those 111 frames twice.

- [ ] **Directory precedence outranks the stack `DATE` — should it?** Follow-up to the
  mtime→`DATE` selection fix (`feature/stack-date-selection`, see DONE.md).
  `read_latest_stack_metadata` still sorts root/`stacks/` ahead of `working_files/`
  *unconditionally*, so a genuinely newer stack that only exists in `working_files/` loses
  to an older canonical one. Live case **M106**: `stacks/` holds a 748-frame stack
  (`DATE` 2026-06-01) while `working_files/` holds a 945-frame one (`DATE` 2026-06-19) —
  the page reads **In stack 748, "+ new" 225, out_of_date**, where letting DATE win would
  read **945, "+ new" 0, up_to_date**. Both are defensible: the precedence encodes "a
  canonical stack is more trustworthy than a processing product the lights-guard diverted",
  and there's already a separate **Ready to import** flag for un-imported work — so "In
  stack" arguably means *integrated*, not *newest that exists anywhere*. But M106's
  `ready_for_import` is `False`, so today nothing tells the user the 945-frame stack exists.
  Decide: (a) keep precedence, and surface un-imported stacks some other way; (b) let DATE
  win outright and demote directory to a tiebreak; (c) keep precedence only when the
  canonical stack is *not older* than the working_files one. Needs a call on what "In stack"
  means before changing behavior.

- [x] **Existing sandboxes never picked up new calibration; re-prep left stale links**
  (found 2026-11-19 while measuring #206, done). `prepare_missing` skips an existing
  sandbox, and `apply_prep` was add-only. New library darks/flats, or a rule change,
  never reached a prepped object, and an ingest re-prep left the old dark *beside* the
  new one: `darks/` and the manifest disagreed, and m110-stack read the mixture as a raw
  set. Live: `M110/siril/IRCUT_30s` kept a 23.1 °C app master on 14.75 °C lights while
  32 raw darks at 16 °C sat in the library. Fixed: every manifest stamps
  `calibration_key` (the rules, `calibration.MATCH_RULES`; the device library's
  fingerprint; the target's own calibration). Each sync re-matches a stale sandbox
  (`processing.rematch_calibration` → `siril.plan_rematch` / `apply_rematch`), and
  `apply_prep` now retires the links its plan no longer wants (`_retire_stale_links`).
  A preset's darks/flats/biases switches follow what is linked. Manual: Processing →
  right-click → **Re-match Calibration…** (preview, then confirm); since 2026-11-21 also
  Deep Sky's right-click menu and **Object › Re-match Calibration** (one entry per
  capture target with a Siril folder, `widgets.rematch_targets_for_slug`), so objects
  outside the Processing queue are reachable.
  The preview against the live store found a second bug: the 2026-11-13 N.I.N.A. flats
  (RGGB) would have gone to ~70 Seestar-app objects (GRBG, one column off). Fixed with a
  colour-pattern check on every tier, plus a note on flats more than 30 days from the
  lights. After both fixes the live preview is 11 sandboxes changed and 62 stamped only.
- [ ] **#28 — Siril prep is confusing (per-filter layout + stale dirs).** (Bug D from the
  M27 investigation.) The single↔multi-filter sandbox layout is hard to follow: a target
  that becomes "multi-filter" grows `siril/<FILTER>/lights/` job dirs, but an earlier
  single-filter prep's `siril/lights/` (and any orphaned filter dir) is **not cleaned up**,
  so the user can open a stale folder with a partial sub set (exactly what happened on M27:
  stale `siril/lights/` had 461 while the live `siril/LP/lights/` had all 1223). Improvements:
  (a) reconcile/clean orphan job dirs when the filter composition changes (carefully —
  never nuke an in-progress run); (b) surface which sandbox dir is current (next-steps.md
  already names it, but the stale dir shouldn't linger); (c) reconsider whether per-filter
  split should be **opt-in** — a Seestar user is effectively single-filter (LP or none), so
  the split mostly adds confusion. Edge case today (one object shot with mixed filter
  settings), but the stale-dir cleanup is the generally-useful piece.
  **(a) done 2026-11-20:** prep now retires a job's `lights/` links that its plan no
  longer puts there (only links whose sub is still in the target's `lights/`), and
  removes the emptied `lights/`, so the stale folder stops being offered. A sandbox
  already split by filter stays split when one filter is left. (b) and (c) are open.

- [ ] **#17 — Intermediate / finished file hinting.** The naming patterns for
  intermediate and finished images are built on Mike's particular habits, and are
  probably not generalizable. Two enhancements can help:
  - ✅ **Preference pane hint set (done — `feature/finished-hints`).** The
    finished/intermediate vocabulary is now a single user-editable keyword set in
    `m110/hints.py` (defaults `processed/final/finished` + `starless/starmask`),
    edited in Preferences → "Finished-image hints", persisted in `settings.json`
    (`finished_hints`), read live. The three former hardcoded copies
    (`siril._classify`, `ingest._is_finished_raster`, `build_images._is_intermediate_fit`)
    now draw from it — a stranger can add their own keywords instead of silently
    misclassifying.
  - ✅ **Gallery + curation done** (`feature/finished-gallery`). The detail pane splits
    into **Finished** / **Working files** groups with right-click **Set as hero** /
    **Mark as finished** / **Mark as working**. Per-image overrides persist in journal
    frontmatter (`finished_extra`/`working_extra`; `objects.get_curation`/`set_curation`);
    galleries derive from tier + overrides. Terminology settled on "finished"/"working".
  - ✅ **Hero-render cache fixed** (shipped with the above). `build_images._render_hero`
    now keys on source **identity** (a `renders/hero/<slug>.src` sidecar = source
    rel-path + `img_hash`), not mtime — so picking an **older** image as hero re-renders
    instead of leaving a stale hero. `rebuild_hero(slug)` re-renders one hero
    synchronously for the interactive action.
  - *Open question (deferred):* a "favorites" designation alongside "hero" (multiple
    favorites display) — not needed for beta.
- [ ] **#18 — Advanced processing prep (custom workspaces).** Create Siril (and other
  workflow) working directories populated with lights from **disparate sources** (see #16)
  and **disparate objects** (e.g. combine m81 + m82 + "m81 m82" as a mosaic), via hardlinks
  (only processing/intermediate files cost disk). Custom workspaces must be easily
  discoverable by name on the filesystem. Also support custom **split** workflow
  directories, like the LP / no-filter splits created automatically today.

  **The blocker is that everything is target-scoped.** `siril.plan_prep(target)` derives
  its whole world from `Images/<target>/`, and the sandbox lives at
  `Images/<target>/siril/`. A workspace spanning M81 + M82 + "M81 M82" has no honest home
  there — parking it under one member lies about provenance and breaks the archive/import
  logic. But the shape underneath already generalises: `PrepPlan` is "N `PrepJob`s, each a
  dir with `lights/` + a preset", and `apply_prep` just executes hardlink ops. So the hinge
  is small — **`plan_prep(frames, dest)` with a thin target-scoped wrapper** preserving
  today's behaviour. A user-defined split (by device, exposure, or hand-picked) is then just
  a different grouping key producing the same `PrepJob` list as the automatic per-filter split.

  **On disk — a new *visible* axis** (satisfies "discoverable by name"), parallel to
  `Images/` and `Plans/`:

  ```
  Workspaces/<name>/
    workspace.toml        manifest: member objects, per-frame provenance, grouping rule,
                          compat verdict — makes the sandbox reproducible and routable
    lights/               hardlinks (per-job subdirs when split)
    darks/ flats/ biases/ hardlinked calibration
    presets/ next-steps.md
    finished/ stacks/     results
    archive/<ts>/         past runs (same never-delete posture as the target sandbox)
  ```

  Additive like `Plans/` was, so `ensure_data_root` creates it idempotently with **no
  `.store_version` bump** — but `workspace.toml` is a new file format and needs a
  [`DATA_MODEL.md`](DATA_MODEL.md) entry. *Open:* where results land for a multi-object
  workspace. The store already models objects↔targets many-to-many across two axes, and a
  workspace is a third (*processing*) axis with the same property — long term, outputs live
  in the workspace and each member's gallery joins them via the manifest. First cut: import
  into a designated primary target's `finished/` and record the association, with the
  manifest shaped so the join is a later addition, not a migration.

  **"Can these lights actually be combined?" — grade, don't gate.** Define a `FrameProfile`
  fingerprint (geometry, bayer pattern, pixel scale, filter, exposure, gain, temp, device,
  mount mode, pointing) and classify the set:
  - *Hard blockers* (one sequence is impossible): differing `NAXIS1/2`, differing
    `BAYERPAT`, incompatible bit depth. Siril needs identical frame geometry, and
    demosaicing with the wrong pattern silently wrecks colour.
  - *Split, don't block:* different filter (today's per-filter jobs), different device or
    pixel scale — separate jobs, combine at the stack level.
  - *Warn but allow:* mixed exposure/gain, wide temperature spread, EQ vs Alt-Az. All
    stackable; all change the noise model.
  - *Pointing decides the **mode**, not pass/fail.* Derive FOV from
    `FOCALLEN`/`XPIXSZ`/`NAXIS` and compare frame centres: within ~½ FOV → **single stack**;
    separated but adjacent → **mosaic** (exactly the M81 + M82 + "M81 M82" case this item
    names); unrelated → incompatible. The engine should return "these are a mosaic", not
    "these failed".

  Verified against real headers (live store + the Dwarf test dump): S50 = 1080×1920, GRBG,
  2.9 µm @ 250 mm → **2.39 ″/px, 0.72°×1.28°** (matches the S50's published FOV, so the
  derivation is sound); Dwarf 3 wide = 1920×1080, RGGB, 2.9 µm @ 6.7 mm → **89 ″/px**. Those
  two can never share a sequence, and the fingerprint says so from headers alone.

  **Don't re-read thousands of headers.** `scan_sessions` already does **one header read per
  session segment** for `EQMODE` — extend that same read to capture the profile and persist
  it in `sessions.jsonl`, so compatibility computes instantly from derived data. Composes
  with **6d**: `TELESCOP` carries the per-unit id (`S50_15e7e390`) device attribution needs.

  **Two traps to design against.**
  - *Calibration matching is a correctness bug, not a warning.* The sandbox hardlinks one
    shared `darks/` at the root (#57 part B); that's quietly wrong once frames span
    different gain/exposure/temp. A mixed workspace must match calibration per job or refuse it.
  - *Dwarf frames report `RA`/`DEC` as `0.0`* when pointing is unset (and omit `CCD-TEMP`).
    Treat as **unknown**, never as "pointing at the origin", or the overlap math will
    confidently place them in Cetus.

  **Fix first: `siril.filter_of` is a filename regex** (`_(LP|IRCUT|UV|DARK)_<timestamp>.fit`;
  everything else → `OTHER`). It works for a Seestar-only target and breaks the moment a
  workspace mixes sources — the Dwarf's `FILTER` is an empty string and its filenames don't
  match at all. Per the house rule (header truth > filenames) it should read `FILTER` like
  `scan_sessions._session_key` does, with the filename as fast path only. This decides job
  splits, so it lands before workspaces.

  **Phasing.** (1) `FrameProfile` + classifier in the engine off an extended
  `sessions.jsonl` — Qt-free, testable, and useful alone (it can flag mixed-source targets
  that already exist). (2) Generalise `plan_prep` to a frame list. (3) `Workspaces/<name>/`
  + manifest + create/edit flow, with a **preflight report** in the dialog (contributing
  sources, a verdict chip per group, the resulting job split, blockers that can't be checked
  past) — same preview-then-confirm posture as ingest. (4) Import-back to member objects,
  then the many-to-many gallery join. Unblocks **#19(c)**.
- [~] **#19 — Open In… / Process in…** (cross-platform launch is the main risk.)
  **Core shipped** (`feature/reimport-object-root`). Right-click an **object** (Library,
  Processing page, or the detail-pane button) → **"Process in Siril"** launches Siril with
  the object's working directory set (`siril -d <sandbox>`; a split sandbox lists its job
  folders in a **Process in Siril ▸** submenu / the button's drop-down). Right-click a gallery **image** → **"Open in default app"** /
  **"Reveal in file manager"**. Pure **guide**, not control — M110 starts the tool and gets
  out of the way. Cross-platform launch lives in the Qt-free `m110/launch.py`: settings
  override (`external_app_paths`) → OS-standard locations (macOS `/Applications/Siril.app`,
  Linux `siril`/`siril-cli` in PATH, Windows Program Files) → graceful reveal-folder
  fallback; the path is settable in *Preferences → Processing tools*. **macOS must launch
  via `open`** (`_launch_macos`), not a direct `Popen`: Siril's bundled Python is
  hardened-runtime + library-validated, so it only spawns when Siril is its own *responsible
  process* — a child-process launch left M110 responsible and Siril SIGKILLed its own Python
  ("unable to spawn python" / "version check failed"). Trade-off: `open --args -d` sets the
  working dir only on a **cold start** (ignored if Siril is already open — a small UX gap; a
  future `open -n` new-instance option could close it if Siril tolerates concurrent
  instances). **Open:** (a) a
  configurable multi-app list for the image "Open In…" submenu (only default-app + reveal
  today); (b) PixInsight/DSS/APP as launchable targets (registered in `processing.WORKFLOWS`
  but not yet in `launch._TOOLS`); (c) custom/combined workspaces per #18. **Verify on real
  Linux/Windows** — auto-detect paths are coded but only exercised on macOS + in tests.

- [ ] **Every re-stack re-solves frames it has already solved.** Measured
  2026-09-17 on 200 M27 subs (Siril 1.4.4, local Gaia DR3, 8 threads): a **cold**
  plate solve costs **359 ms/frame**. The M27 re-stack that day solved all 3301
  frames even though 2312 of them had already been solved for the 2026-08-20
  stack — roughly **14 minutes of repeated work** in a solve phase of about 20.

  **`-force` is not the fix, though it looks like it.** Re-running `seqplatesolve`
  without `-force` over an already-solved sequence takes **0.56 s against 71.81 s**
  for 200 frames (128x), because Siril skips solved images. But `clear_scratch`
  rebuilds `process/` from `lights/` on every non-`--restack` run, so no solution
  survives to be skipped. Realising the saving needs solutions *persisted* across
  runs — a per-light WCS sidecar, or a solved sequence kept and keyed to its frame
  set — plus invalidation when pointing, sampling or the distortion model changes.

  **What was ruled out.** Same 200 frames, sequence rebuilt cold before each
  variant so none inherits a previous solution:

  | variant | solve | ms/frame |
  |---|---|---|
  | current (`-nocache -force -disto=ps_distortion -order=4`) | 71.81 s | 359.1 |
  | without `-nocache` | 71.67 s | 358.4 |
  | `-order=2` | 71.52 s | 357.6 |
  | no distortion fit at all | 71.79 s | 358.9 |

  `-nocache` is **inert against a local catalogue** — identical timing and an
  identical 401 catalogue fetches with and without it. Siril's help ties the
  shared per-sequence extraction to *online* catalogues, which fits. Distortion
  order costs nothing measurable either. So the catalogue traffic in the log (one
  "Fetched ~2800 stars" line per solved image, 3309 of them on the M27 run) is a
  symptom of per-image solving, not a cost worth attacking on its own. An earlier
  measurement suggested otherwise and was wrong: every variant after the first ran
  against frames already carrying a solution, making all solves the easy case
  (18 ms/frame warm vs 359 cold).

  Origin note: `-nocache` came from the Naztronomy script by way of the Astronomy
  repo's `siril_stack.py`, and sits at `m110/stacking.py:950` with no comment. It
  is harmless, but it should either carry one or go.

  Caveat: one target, one rig. 23 of the 200 test frames failed to solve, in line
  with the full run's 281/3301 (8.5%) — that rate may deserve its own look, since
  M52 solved 296/296 and NGC 7000 lost only 2.8%.

---

## Sync & refresh

- [ ] **Sync's remaining per-sync reads (P2–P6)** *(found 2026-12-02; proposal in
  [`docs-archive/sync-perf-2026-12/REPORT.md`](docs-archive/sync-perf-2026-12/REPORT.md) §3–4)*.
  After `feature/sync-perf`, an unchanged sync still byte-compares imported
  leftovers in `working_files/`
  against their copies (P2, ≈ 0.9 GB per sync on the live store; slow from a NAS),
  ~~opens every stack header (P3)~~ *(fixed 2026-12-10, `feature/import-refresh`:
  `derived/stack_headers.json`, budget lowered to 0)*, hashes every library master (P4), stats every
  sampled sub and light (P5), and lists every target's lights to find its device
  (P6). The recommended fix is one stat-keyed file-facts index with per-target dirty
  tracking in `derived/`, after 1.0-rc. `tests/test_sync_perf.py`'s read budget
  names each remaining read, so the budget has to be lowered as each one is fixed.
- [ ] **The session header cache keeps a failed read as all-`None` facts** (P7,
  pre-existing). `scan_sessions._HeaderCache.facts` stores the defaults when a
  header can't be read. A sub that was unreadable during one sync (an SMB hiccup)
  then keeps an unknown device and gain until its size changes, against "unreadable
  ≠ absent". The fields added in `feature/sync-perf` already follow the rule: don't
  keep the failed read.

## Import

- [ ] **Scanning a network share is slow: header reads are serial, one round trip
  chain per file** (found 2026-12-17, Astronomy session). Source: the Pi's read-only
  SMB share `smb://skywalker.local/nina` (PINS output, 8,250 FITS, 34 GB, 4.15 MB
  subs), mounted in Finder on the Mac over Wi-Fi (5 GHz, −48 dBm, ~7 ms RTT).
  Measured on the Pi's `smbd` for the session:
  - A plain Finder copy of a ~511 MB file ran at **21–23 MB/s**, so the link and
    Samba are fine.
  - During M110's import scan, `smbd` served **~2 MB/s**, opening one sub at a time,
    with the Pi's CPU 97% idle and no disk wait. The scan was the slow part, not
    the transfer.

  Why (from `ingest.py`): `frame_info()` does one `fits.getheader()` per file, and
  the classifiers call it in a plain loop (`_classify_seestar_dir` / `_classify_raw_dir`
  / `_classify_dwarf_dir` …). Header-only is right, but each call over SMB is an
  open + attribute/stream queries + several small block reads + close, all waiting
  on the network in turn, so per-file latency, not bandwidth, sets the pace.
  Ideas, cheapest first (none measured yet):
  1. **Read headers concurrently** when the source is on a network volume (a small
     thread pool, e.g. 8–16; the work is I/O-bound). This hides the round trips.
  2. **One bounded read per file**: read e.g. the first 16 × 2880 bytes in one call
     and parse with `fits.Header.fromstring`, falling back to `getheader` only when
     `END` isn't in that block. Fewer SMB read requests per file.
  3. **Skip files already imported** (path + size + mtime against what the store
     already holds), so rescanning a share only costs the new nights.
  4. Make sure no file's header is read twice in one scan (`frame_info` callers,
     `_sniff_capture`, `annotate_pointing` → `frame_radec`).

  Note: the Mac held ~100 `.fits` handles open on the share after the scan. That is
  most likely macOS's SMB client caching handles under leases, not M110 leaking
  them; don't chase it without evidence. Samba-side tuning (`vfs_fruit`, no
  signing) is a separate, smaller lever; it was deliberately left off for this test.
  Timings, same day (Mike): importing 2,138 lights (8.3 GB) took 6:39, about
  **21 MB/s**, the same as the Finder copy, so the copy phase is link-bound and
  fine. A re-scan of the share afterwards took **2:22** for ~8,250 FITS, about
  **17 ms per file** (~58 files/s), which is roughly two to three round trips per
  header at ~7 ms. That re-scan is the number to beat: ideas 1 and 3 should cut it
  the most.

### NINA output (found 2026-11-07; umbrella issue #203)

Source: a Seestar S50 run by PINS (NINA 3.3.0.1058) over Alpaca on 2026-11-06,
1,364 frames. Found by reading `ingest.py` / `devices.py` / `calibration.py` against
the real headers. NINA identifies itself in `SWCREATE` (`'PI N Stars (N.I.N.A. 3.3.0.1058 (arm64))'`).

Fixed in `feature/nina-import` on a **capture-profile seam** (`m110/capture_profiles.py`:
built-in profiles for N.I.N.A., the Seestar app, the Dwarf app and generic FITS, matched
on header cards only; the user-editable profiles of #203 part 2 load the same shape).
Verified against the real night: a read-only scan of all 1,364 frames gives M110, M74,
`M45_mosaic`, `NGC 2024 IC 434` and 60 darks into `Calibration/S50_15e7e390/darks/`, and
nothing named after a folder. A real `m110-stack --run` of M74 (30 subs) built the master
dark from the 20 matching raw 30 s darks and calibrated with it.

- [x] **NINA mosaic panels import as one new object per panel** (done). The N.I.N.A.
  profile folds `<target> <panel word> <n>` onto `<target>_mosaic` (Panel, Panneau,
  Pannello, Paneel, Painel, Панель, 面板, パネル, Tile …), so `M 45 Panel 1/2/3` →
  one `M45_mosaic`. `tests/test_capture_profiles.py`, `tests/test_ingest_nina.py`.
- [x] **NINA darks become an object named "DARK"** (done). A dark/flat/bias with no
  usable `OBJECT` goes to the device library under `capture_profiles.device_key`; with
  no device either, to the holding area. Folder names are never consulted, which also
  fixes the same fall-back for generic raw FITS (`test_raw_fits_pile_sorts_by_header`
  updated: a nameless, deviceless bias is now held, not filed under `Images/dump/`).
  The library learned **raw frames** (`calibration._is_raw`, `raw_sets`): grouped by
  exposure/gain/binning/night and temperature, matched like a master, and built into a
  master by the consumer (Siril prep links the set; `m110-stack` stacks it first).
- [x] **S50 frames taken through NINA/Alpaca are treated as already dark-subtracted**
  (done). "Already dark-subtracted" is now a per-frame fact,
  `capture_profiles.darks_applied`: the Seestar-app profile keeps the model rule, the
  N.I.N.A. profile says no. Every reader carries it: `calibration.frame_facts` /
  `facts_from_frames` / `match_masters`, `scan_sessions` (no applied-dark inference for
  N.I.N.A. subs), `stacking` (`Frame.darks_applied`, geometry), `siril.plan_prep`.
- [x] **Same scope, two device keys; and the NINA one has no serial** (done for the
  identity). The N.I.N.A. profile reads the serial from `INSTRUME` (`Seestar
  S50_15e7e390 Telephoto Camera` → `S50_15e7e390`), so NINA frames join the app's
  device, library and Devices entry. Sessions record the path (`capture`). Evidence it
  is one sensor: the app's 20 s master and the NINA 20 s darks share a pedestal
  (476 vs 480 ADU) and their hot pixels coincide (85 of the top 200; 0 under any flip).
- [x] **A target mixing Seestar-app subs and NINA subs stacked without darks** (done;
  m110-stack). Every 11-06 NINA target already has Seestar-app subs: M110 (20 s), M74
  (20 s) and IC 434 (20 s), against NINA's 30 s and 20 s. With one device key, a target
  folder holds both. `stacking.calibration_subsets` now groups the selected frames by
  (dark-subtracted on the telescope, exposure, gain, binning) and matches each group
  on its own (`calibration_for_stack`). Groups with the same result are rejoined.
  When more than one calibration remains, the solve script picks each subset out of
  `lights_` (`unselect` all, then `select` its positions), runs
  `calibrate … -prefix=ppN_` with that subset's masters (built by a suffixed prelude,
  `master_darks_N.fit`), and `merge`s them into `pp_lights_`. So everything after is
  unchanged. Merge renumbers in subset order, and `seq_order` maps solve failures back
  to frames. Verified with a real Siril 1.4.5 run on a mixed M74: 30 live-store app
  subs (20 s, no dark) plus 30 NINA subs (30 s, master built from 20 raw darks) →
  merged, solved, stacked (34 frames). This also calibrates a **mixed-exposure** target
  per exposure; it used to be refused.
  **The GUI path (Naztronomy) too:** `siril.plan_prep` matches each filter on its own
  frames. When a filter's frames need different calibration
  (`_calibration_subsets`), it makes one job folder per subset. The subset needing no
  calibration keeps the plain filter name and never gets a `darks/`; the others are
  suffixed (`IRCUT_30s`). The split is recorded in `siril/.m110_jobs.json`, and
  m110-stack pointed at any member stacks the whole group together
  (`siril.job_group`, staged into `process/stack_lights/`, calibrated per subset from
  the library). Verified on the mixed M74: prep made `IRCUT/` (30 app subs, no darks)
  and `IRCUT_30s/` (30 NINA subs + 20 raw darks), and `m110-stack M74/IRCUT_30s --run`
  stacked both in one pass. Agreed with Stackhammer's calibration spike (PR
  mjm1138/stackhammer#22): subsets come from the headers, Naztronomy gets split
  folders, and the app folder never has a `darks/`.
  The app rule was aligned with that spike at the same time: an app frame is
  `CREATOR ~ ^ZWO Seestar`, or a `BIAS` card with no `SWCREATE`. There is no `TELESCOP`
  fallback. A Seestar-named frame with none of the three cards has an unknown capture
  path and is refused with a note. Rule: read the lights, never Siril's `process/`
  output, because Siril drops `SWCREATE`.
  Needed with it: N.I.N.A.'s Seestar filter `IR` is the app's `IRCUT` (the ZWO Alpaca
  name for the same UV/IR-cut slot). `capture_profiles.filter_name` renames it, so
  the two populations share a job folder instead of splitting by filter.
- [x] **The Seestar app's own master darks are matched to N.I.N.A. lights** (#206;
  found 2026-11-10 on M74; measured 2026-11-19, **not a bug in M110**). The worry:
  `match_masters` ranks every dark by temperature, so an app `MasterDark_…` can serve
  N.I.N.A. lights, and Stackhammer refuses it (no `BAYERPAT`) and stacks with no dark.
  Measured on M74's N.I.N.A. 20 s lights (two sets of 20 lights, at 13.5 and 11.9 °C;
  all 14 library darks; DONE.md has the table): at matched temperature the app master
  removes hot pixels as well as a N.I.N.A. set (36 % vs 34 % left; no dark = 100 %), at
  the same level (480 ADU), with a matching hot-pixel pattern (correlation 0.72 vs
  0.74). Its 5 frames add a little noise (background 25.0 vs 23.7 ADU). The issue's
  521-vs-480 ADU level gap came from temperature: dark level rises from 476 to 512 ADU
  between 7.7 and 24.9 °C. So the suggested exclusion was **not** taken: it would have
  forced the issue's own `IRCUT_20s` job from the 0.4 °C-off app master (36 % left) to
  a 5–8 °C-off raw set (58–63 % left). The Stackhammer refusal is Stackhammer's to
  revisit (mjm1138/stackhammer#27).
  What the measurement did find: **a dark much warmer than the lights is worse than
  none.** It crosses 100 % left at about +8 °C (+9.7 °C → 126 %, +12.6 °C → 204 %),
  whichever program made it, while 8 °C cooler still leaves only 58 %. Fixed:
  `calibration.DARK_WARM_LIMIT_C` = 7 — `match_masters` never links a dark more than
  that much warmer, prefers a cooler one, and notes it.
- [ ] **A mixed-exposure stack is named for one exposure** (found 2026-11-07, not
  fixed). The mixed M74 stack (25 × 20 s app subs + 9 × 30 s NINA subs, 13 min) was
  named `M_74_034x30sec_…`. The integration in the report is right, but the name's
  `<n>x<exp>sec` reads as 34 × 30 s. Stackhammer names a mix with `+`
  (`docs/design/result-name.md` there).
- [x] **The failures-by-night report undercounts** (found 2026-11-07; [#242](https://github.com/mjm1138/m110/issues/242)). **Done 2026-12-08.**
  `parse_solve_log` collected only `Image … did not solve` lines, but Siril reports
  most failures as `Image N: no stars found`. On the mixed M74 run the tally said
  "34 of 60 solved", while the per-night table listed 5 + 6 = 11 failures, not 26.
  The `--exclude-night` advice built on it was too optimistic. Now it reads every
  per-frame failure Siril's solve hook logs (by name: "did not solve", "platesolved
  but could not be saved"; by index: "no stars found"), and the report says how many
  failures it could not place on a night. `test_the_m74_shaped_run_reports_every_failure_by_night`.
- [x] **"Remember alias?" after a retarget stores the folder name** (done). Ops and
  groups carry `source_name`, the name `canonical_target` resolved from (the `OBJECT`
  header after the panel fold). `IngestGroup.alias_key` is what both the Import page and
  the legacy `IngestDialog` store. `test_the_alias_key_is_the_header_name_not_the_folder`,
  plus a UI test that drives the combo.
- [x] **No retarget dropdown for a new, off-catalog object** (done; it was real).
  `annotate_pointing` sets `IngestGroup.candidates` for an off-catalog light group: the
  catalog designations in its name, then the nearest object by pointing within 1°. The
  combo shows when there are candidates. That needed `scan_sessions.folder_to_slugs` to
  resolve each part as a designation (`NGC2024` → `ngc-2024`, never found by a bare
  slugify). So a combined `NGC 2024 IC 434` target now also counts toward both objects.
- [x] **m110-stack's calibrate line failed in Siril 1.4.5** (found here; done). Siril
  keeps the quotes in `-dark="<path>"` as part of the file name (`"…".[any_allowed_extension]
  not found`), absolute path or not, so every calibrated stack died at phase 1. Only
  whole-token quoting works, spaces included: `"-dark=<path>"` (`stacking._siril_opt`;
  `test_calibrate_options_quote_the_whole_token`). Also found: Siril persists
  `setcompress` across runs, so the master prelude sets `setcompress 0` first, or the
  master is written `.fit.fz` (quantised, and not the name calibrate is given).
- [x] **Header-only sessions were dated by UTC** (found here; done). The
  `_session_key` header fall-back used `DATE-OBS`, which puts a western-hemisphere
  evening on the next day. It now prefers `DATE-LOC` (N.I.N.A. writes it), the same
  local-date convention as the Seestar filename clock.

- [x] **Launch crashed on the first run after upgrading to the Devices page**
  (done — `fix/devices-page-old-rollup`). `MainWindow` builds the Devices page —
  which reads `derived/devices.json` — before the launch Sync regenerates it, so the
  first launch read the *previous* version's rollup (no `totals` key, from #169) and
  `d["totals"]` raised `KeyError`. Every test built its fixture with the new schema.
  Fix: `derived.load_devices` passes each entry through `normalize_device` (defaults
  for every key readers use; entries with no device key dropped), and the page
  normalizes injected data the same way. The rule this records: **a derived file is
  read before the launch Sync rewrites it, so its readers must tolerate an older
  schema.** `tests/test_ui_devices.py::test_a_rollup_from_an_older_version_does_not_crash_launch`
  builds the real `MainWindow` over a #169-shaped rollup (fails without the fix).

- [x] **The Import page never offered the Seestar's dark library** (done —
  `fix/import-page-darklibrary`, found on a real S50 the day after #169 merged). #169
  taught `ingest.scan_seestar_plan` to scan the `darklibrary/` beside `MyWorks`, but
  the Import page — the path users actually take — called `scan_directory_plan` on the
  chosen folder (`MyWorks`), so the darks never appeared and `Calibration/` stayed
  empty. The tests and corpus `verify()` exercised the engine helper and a
  volume-root scan, never the page. Fix: `ingest.source_scan_roots` /
  `scan_source_plan` (a `MyWorks` root also covers its sibling `darklibrary/`), used
  by the page and by `scan_seestar_plan`.
  `tests/test_ui_import.py::test_picking_the_seestar_brings_its_dark_library` drives
  the page's own source combo (fails without the fix).

- [x] **Holding-area groups collided on the leaf folder name** (done —
  `feature/calibration-library`, ported from `feature/draco`). `scan_directory_plan`
  passed only `d.name` to the sweep, so two unclassifiable dirs sharing a leaf
  (DwarfLab's `CALI_FRAME/dark/cam_0` + `flat/cam_0` + `bias/cam_0`) merged into one
  `Inbox/cam_0/` group, and a same-named file in the second dir was skipped as
  "already held" — dropped without a log line. Fix: the walk is collected first,
  `_hold_names` qualifies only the colliding dirs with their parent (`dark_cam_0`),
  and `_classify_dir` takes that as a separate `hold_name` so layout detection and
  object resolution still key on the bare name.
  `tests/test_ingest.py::test_holding_groups_do_not_collide_on_leaf_name`.

- [x] **#161 — an NFS data root crashed startup and failed import: AppleDouble
  `._` sidecars were enumerated as content** (done — `fix/nfs-appledouble-sidecars`).
  Reported by ddb from a Synology NFSv3 export on macOS 27. On a filesystem without
  xattr support macOS writes `._<name>` beside every file, and macOS 26+ stamps
  `com.apple.provenance` on every file it creates, so the store grows one sidecar
  per sub/profile/guide with no mount option to stop it. Four consumers bit:
  `planning_config.list_profiles` globbed `._default.toml` and `tomllib` died on the
  binary header (the reported startup trace); `siril._lights` admitted
  `._Light_x.fit` (`is_light_frame` only checked the suffix) and the sandbox
  hardlink failed (the reported import trace); `scan_sessions`' Seestar fast path is
  a `re.search`, so every sidecar counted as a second sub; and `fieldguide.list_guides`
  would have crashed the same way once a guide existed (`_title_of` caught only
  `OSError`). Fix: one predicate, `config.is_hidden_name`, folded into `is_fits_file`
  (the documented single authority), the three direct `FIT_EXTS` suffix checks routed
  through it, explicit guards at `roundtrip._walk_files`, profiles, guides, gallery,
  outbox and `migrate._drop_legacy`, and `backup.scope` excludes `._*`/`.DS_Store`.
  `tests/test_nfs_sidecars.py` plants the real AppleDouble bytes next to every kind of
  file (32 of 33 cases fail on the old engine); the synthetic corpus ships five of them.

- [x] **`canonical_target` ignores catalog designations — a Caldwell-named capture forks
  its own folder** (done — `fix/canonical-target-designations`). Reported 2026-08-01 from
  the live store. The Seestar writes the folder
  name from whichever catalog the target was picked out of in the app, so the 2026-08-01
  Veil session landed as `C 34` while the same object's five earlier sessions are under
  `NGC 6960`. Result: two sibling `Images/` folders for one object, and processing-prep
  offers a *choice* between the two light sets instead of one 696-frame target.
  **Root cause:** `ingest.canonical_target` resolves alias → existing `Images/<dir>` casing
  → catalog `id`/slug casing → normalized name. It never asks catalog membership, so a
  designation from a non-primary catalog can't fold onto the primary id.
  **The resolution already exists and is already used elsewhere** —
  `scan_sessions.folder_to_slugs` calls `catalog.designation_index()` /
  `_normalize_designation()` for exactly this case ("A folder named by a *catalog number*
  (`C 6`) names an object the reference keys by its primary designation (ngc-6543)").
  That's why the derived layer is *already correct*: `sessions.jsonl` maps `C 34` →
  `ngc-6960` and `C 22` → `ngc-7662` today. Only the on-disk folder is forked, which is
  why the symptom is invisible in totals and only bites at prep time.
  **Fix:** insert a designation-index lookup into `canonical_target`, between the existing-
  `Images/`-dir check and the catalog id/slug check — resolve the incoming name to a slug
  via `designation_index()`, then return that slug's primary `id` (its folder, if one
  exists). Ordering matters: the existing-dir check must stay first so an established
  folder keeps its spelling; the designation lookup then catches the *new* alternate
  designation before it can mint a second folder.
  Shipped as `catalog.slug_for_designation()` — now the single entry point for "what
  object is this name?", used by both `canonical_target` and `folder_to_slugs` (which had
  its own inline copy) so the two axes can't drift apart again.
  **The fix is prospective only** — it stops new forks, it doesn't heal existing ones. All
  three live cases were repaired by hand on 2026-08-02: `C 34` merged into `NGC 6960`
  (182 + 514 lights), and `C 6` / `C 22` renamed to `NGC 6543` / `NGC 7662` (folder rename
  + sandbox `next-steps.md` paths + folding the orphan `Objects/C 6/journal.md`'s `hero:`
  pin into the live `Objects/NGC 6543/` one). Frame **filenames** were deliberately left as
  captured (`Light_C 6_…`): sessions key off the folder, and the `hero:` pin matches a raw
  filename, so renaming files would have churned ~1,400 of them and broken the pin for
  nothing. The store is clean; what's missing is the tooling to do this without a shell —
  next item.

- [x] **No user-facing way to merge or rename a capture target.** ([#241](https://github.com/mjm1138/m110/issues/241)) **Done
  2026-12-07:** `m110/targets.py` (read-only `plan` → gated `apply`) behind
  **Object › Merge or Rename Capture Target…** (`ui/target_dialog.py`); each requirement
  below has a test in `tests/test_targets.py`, and the corpus ships `C 6` / `NGC 6543` /
  `C 22` for the manual run (TESTING.md §2.3). Fallout from the
  designation fix above: repairing an already-forked or misnamed `Images/<target>/` is a
  hand `mv` today. Two shapes, one surface: **merge** two targets (move `lights/` +
  `seestar-stacks/`, fold the journal + hero frontmatter, drop the stale `siril/` sandbox,
  re-scan) and **rename** one onto its primary designation (`C 6` → `NGC 6543`, absorbing
  the orphan journal stub). Same surface the misfiled-stack item under *Processing &
  curation UX* wants for "this file doesn't belong here" — worth designing once.
  Requirements learned from doing all three by hand (2026-08-02):
  - **Merge** must tolerate a `siril/` sandbox whose `lights/` are **hardlinks** into the
    folder being emptied — dropping the sandbox is safe, the inodes survive via the
    destination, but a naive "delete source dir" ordering *looks* like it destroys frames.
  - **Rename** must rewrite the absolute paths baked into `siril/next-steps.md`, and must
    not blow away in-progress per-filter sandboxes (`siril/IRCUT`, `siril/LP`) or the
    `siril/archive/` — re-running prep to regenerate the file is not an acceptable
    substitute when a Siril job is mid-flight.
  - Both must **fold the journal**, not just pick one: the orphan carried the `hero:` pin
    while the live stub carried the proper `name:`.
  - Both should refuse (or warn hard) when Siril's current working directory is inside the
    folder being moved.
  - Not done, on purpose: frame **filenames** stay as captured (see the entry above), and
    a `processing_overrides.toml` entry for the old name is flagged in the preview, not
    rewritten (the file has no app writer). The per-file "this file doesn't belong here"
    surface for the misfiled-stack item is still open; it can reuse `targets`' move and
    keep-both helpers.

- [~] **#16 — Robust, layout-flexible, multi-source import.** **6a–6c shipped**
  (any-directory recursive scan, FITS-header classification + layout registry,
  holding-area manual assign — see [`ROADMAP.md`](ROADMAP.md) item 6 / [`DONE.md`](DONE.md)).
  **Open: 6d — lazy device-under-target** — record device/source per session; introduce
  the optional `Images/<target>/<device>/` path level (+ a `.store_version` bump + a
  `migrate.py` step) **only when a 2nd device appears** (flat = default device). A device
  registry keyed to planning device-profiles (`planning_config.load_device`). Deferred
  until a real 2nd telescope exists. **Note (verified 2026-07-07):** the per-unit scope id
  is in **FITS only** — `TELESCOP = S50_<8hex>` (e.g. `S50_15e7e390`); the S50 `.jpg` EXIF
  carries model/firmware but **no** unit id. So device attribution must key off FITS
  `TELESCOP`; a JPEG-only import can't tell two same-model scopes apart. See
  [`DATA_MODEL.md`](DATA_MODEL.md) → "Import & multi-source / multi-telescope".
- [x] **#57 part B3 — preserve an imported Naztronomy preset** (`feature/import-siril-preset`).
  Completes #57: `ingest._claim_siril_preset` detects a `naztronomy_smart_scope_presets.json`
  in an imported Siril project (project root or a `presets/` subdir; object gated on naming a
  known catalog object) and routes it into that object's `siril/presets/` (new `siril-preset`
  kind), so autoprep **preserves** the user's preset instead of generating a fresh default (a
  non-default preset already survives `apply_prep`). With #57 part A (`feature/import-siril-projects`)
  and part B (`feature/import-siril-sandbox`), an existing Siril project imports its frames,
  reproduces in the `siril/` sandbox with calibration hardlinked, and keeps the user's preset.
- [~] **#57 part B — calibration-aware Siril sandbox** (`feature/import-siril-sandbox`).
  Prep was lights-only, so an imported Siril project's darks/flats/biases never reached the
  `siril/` sandbox and couldn't be used. Now `siril.plan_prep`/`apply_prep` **hardlink**
  `darks/`/`flats/`/`biases/` into the sandbox root (shared across filters; free, like lights)
  and flip the Naztronomy preset's matching toggles when present; `is_default_preset` reads the
  toggles back so a calibration-on default is still re-tunable; the calibration tiers join
  `_ARCHIVE_KEEP` so an import doesn't sweep them away. **Still open (B3):** detect a
  `naztronomy_smart_scope_presets.json` in the imported project and carry it into
  `siril/presets/` (preserved instead of regenerated) — that half is ingest-coupled and belongs
  with #57 part A (`feature/import-siril-projects`, PR #88).
- [~] **#57 — Import folders already set up for Siril.** Point import at existing Siril
  project folders and have the frames pulled in without reorganizing the source. **(A)
  recognition landed** (`feature/import-siril-projects`): the scanner recognizes a Siril/M110
  **project root** (a folder that *contains* lights/darks/flats/biases) and routes the loose
  files Siril left beside those folders — a stacked `.fit` → `stacks/`, another
  processing-product `.fit` → `working_files/`, a finished render → `finished/` — instead of
  stranding them in the holding area; a `<obj>_sub` folder imports under the object's real id
  (`M63`, not `M63_sub`); and a folder of loose subs with no `lights/` subdir routes by the
  folder name **when it names a known catalog object** (a generic/session-named folder still
  goes to holding). **(B) follow-up (open):** reproduce the project in the
  `Images/<target>/siril/` sandbox — hardlink darks/flats/biases alongside the lights (prep is
  lights-only today) and preserve an imported `naztronomy_smart_scope_presets.json` rather than
  regenerating it.
- [ ] **Full import triage toolkit**  *(→ ROADMAP item 9).* Deeper tools for files the
  classifier can't place — FITS header inspector, in-app viewer/annotator, **plate-solving**
  to recover pointing. Extends the #26 holding area; pulls in a plate-solver dependency,
  so deferred until real-world messy imports demand more than manual assign.

- [x] **#40d — Restore has no store-version gate** (done 2026-11-23, `feature/pre-1.0-beta`). `backup.restore_into_store` refuses a newer-store snapshot and re-runs every migration step (`migrate.migrate_restored`) after restoring from an older or unversioned one; the dialog routes store restores through it. v6 made it bite: a partially restored `seestar-stacks/` file was stranded. Original report: `backup` records `store_version` in each
  snapshot manifest and `.store_version` isn't denylisted, so a **full** restore brings back the
  old stamp and `migrate` re-runs on next launch (self-healing ✓). But `restore_dialog` offers a
  **per-file checkable tree** and neither dialog reads `store_version` — so a **partial** restore
  can put a pre-v4 `library.toml` back under a v4 stamp, where migration won't re-run. The #40c
  splitter hardening means this no longer causes an under-count (the pair still splits), but the
  stale pseudo-object rows would linger until manually removed. Worth a version-mismatch warning
  on restore (and/or forcing `.store_version` to be restored with `library.toml`).

## Library & metadata enrichment

- [x] **A control character in an integration-goal reason lost every goal** (done —
  readability audit R-LIBRARY-01, 2026-11-29). `integration_goals._q` (and five
  identical copies: `goals._q`, `catalog._q`, `pins._quote`, `devices._q`,
  `planning_config._toml_str`) escaped only `\` and `"`, so a newline wrote TOML that
  `tomllib` rejects; the tolerant `load()` read it as `{}` and the next whole-file
  `_write` kept only the new goal. The assistant's goal reason reaches `set_goal`
  unsanitized. Fix: one encoder, `m110/tomlstr.basic_string` (short escapes, other C0
  + DEL as `\uXXXX`), behind every copy; `set_goal`/`clear_goal` load through
  `_load_for_write`, which raises `GoalsFileUnreadable` for a file that exists but
  won't parse (the detail pane warns, the assistant apply reports it), and `_write`
  is atomic (`.tmp` + `os.replace`). Tests: `tests/test_tomlstr.py`,
  `test_integration_goals.py::test_control_characters_in_a_reason_round_trip`,
  `::test_a_malformed_file_is_never_overwritten`. Follow-up for goals, pins, library
  and `settings.json`: done in the entries below.

- [x] **A torn or corrupt `settings.json` wiped every preference on the next save**
  (done — readability audit R-X-1, 2026-11-29). `config._read_settings` turned any
  failure into `{}` and `save_setting` was an unlocked read-modify-`write_text`
  (truncate, then write), called from the GUI thread and the backup/update QThreads
  while the m110-mcp process reads the same file. A reader in the truncate window, or
  a hand-edit typo, read as `{}`, and the next save wrote back only its own key
  (`data_root` gone → the next launch opens the default store). Fix: `save_setting`
  reads through `_read_settings_strict` (absent → `{}`; unreadable/not-JSON/not-an-object
  → `SettingsUnreadable`, writing nothing), holds the reentrant `config.SETTINGS_LOCK`
  across the read-modify-write, and lands by `mkstemp` + `os.replace`;
  `backup.slots.save_slot`/`update_slot` hold the same lock across their own read.
  `get_setting` stays tolerant but logs. Cross-process writers are not serialized
  (only the GUI process writes). The refusal notice says removing the file resets
  every preference (incl. a custom data root) and offers Reveal: `SettingsUnreadable`
  / `StoreFileUnreadable` carry `.path`, `error_report.store_file_path` (library →
  `LIBRARY_TOML`) feeds `store_error_box`, which the undo refusal shares
  (`test_error_report.py::test_the_store_notice_reveals_the_file_it_names`,
  `::test_every_store_file_error_knows_its_file`). Tests:
  `test_config.py::test_concurrent_saves_keep_every_key`,
  `::test_save_refuses_to_overwrite_an_unparseable_file`,
  `::test_save_replaces_the_file_rather_than_truncating_it`,
  `test_backup_slots.py::test_concurrent_slot_updates_from_two_threads_both_land`.

- [x] **The goals, pins, devices and site-profile stores rewrote a file they
  couldn't parse** (done — readability audit R-X-5 / R-X-9 follow-up, 2026-11-29).
  `goals._load`, `pins.load` and `devices.load_registry` read a malformed file as
  empty and their whole-file writers (`goals._write`, `pins._write`,
  `devices._write_registry`) then replaced it with only the new entry; a site profile
  that failed to load left the editor showing the previous profile, which Save then
  wrote over the broken one. Fix: one gated writer, `tomlstr.write_store` —
  `check_rewritable` raises `tomlstr.StoreFileUnreadable` (writing nothing) for a file
  that exists but won't parse, then temp file + `os.replace`, keeping the file's mode
  — behind those three plus `planning_config.save_site` and `catalog._write_library`
  (already strict via `load_library`; now atomic). The tolerant readers log.
  `integration_goals.GoalsFileUnreadable` now subclasses `StoreFileUnreadable`, and
  `apply.apply_proposal` turns any `StoreFileUnreadable` into an `ApplyError` (the item
  stays queued). R-X-9: since `tomlstr`, a newline in a pin slug round-trips instead of
  erasing every pin, but `propose_pins` still staged any string. It now rejects a slug
  outside the Library ∪ bundled reference (clearing may also name an existing pin), and
  `_apply_set_pins` re-checks every slug and type before writing any; `_apply_append_journal`
  refuses a slug that isn't in the Library. Tests:
  `test_tomlstr.py::test_a_malformed_store_file_is_never_overwritten`,
  `::test_store_writes_land_by_replace_and_keep_permissions`,
  `test_assistant_apply.py::test_apply_does_not_trust_a_pin_envelope`,
  `::test_an_unreadable_pins_file_refuses_a_pin_proposal`,
  `::test_apply_does_not_trust_a_journal_envelope`,
  `test_assistant_tools.py::test_propose_pins_rejects_slugs_that_name_no_object`.
  **Still open:** `_apply_set_weights` splats unknown weight keys into a `TypeError`
  (fails closed, wrong message).

- [x] **A malformed `library.toml` read as an empty Library at ~12 sites, and the UI
  handled it three ways** (done — readability audit R-X-5 + R-UI-SHELL-5, 2026-11-29).
  `except Exception: lib = {}` around `catalog.load_library` let ingest file frames
  without the Library (wrong `Images/<target>/`), `objects.object_folder_name` fall back
  to the raw slug (journal reads/writes in `Objects/<slug>/`, not `Objects/<id>/`),
  and `prioritize.build_contexts` rank without it and cache that in `prioritized.json`;
  in the UI, `CatalogPage`/`JournalPage` construction raised out of `MainWindow()`
  while Overview/Planning/Import silently showed nothing. Fix: one display reader,
  `catalog.library_or_empty()` (absent or malformed → `{}`, malformed logged), for
  read-only views only (Overview, Planning, Journal, Library page build/reload, Import
  pickers, sky map, field-guide names, `load_coords`, ingest's identification hints).
  Everything that files, writes or caches reads strictly and lets `LibraryParseError`
  through: ingest's routing (`ingest._library()`: `canonical_target`, the raw-FITS
  folder fallback, the Siril-preset claim), `object_folder_name`/`journal_path`/
  `read_journal_text`/`has_notes`, `build_contexts` (`refresh_prioritized` logs and
  writes nothing). `objects.read_journal` — display — returns `({}, "")` (logged)
  instead. The user is told once, by the shell: the sync fails with the file and line
  in the status bar. Undo's `SetPinCommand`/`RemoveFromLibraryCommand` catch
  `LibraryParseError`/`StoreFileUnreadable`, mark themselves obsolete (so the stack
  doesn't record a change that never happened) and show "Couldn't save the change".
  Store-file errors that reach the excepthook (`SettingsUnreadable`,
  `StoreFileUnreadable`, `LibraryParseError`) show a plain warning, once per message,
  not the crash dialog. Tests: `tests/test_library_unreadable.py`,
  `test_ui_shell.py::test_the_window_builds_and_reloads_with_a_malformed_library`,
  `::test_a_refused_pin_is_not_recorded_and_says_why`,
  `::test_a_refused_library_removal_is_not_recorded`,
  `test_ui_error_report.py::test_a_store_file_error_is_a_warning_once_not_a_crash`.

- [ ] **Metadata enrichment: discoverability + smarter sources.** Today the offline
  reference fill is effectively automatic (a capture → `add_captured_objects` pulls full
  reference metadata), and online (Simbad) enrichment is a deliberate **explicit** action —
  it makes external network calls, so it's kept off the deterministic offline refresh path
  (also: many faint targets genuinely have no Simbad mag/size, so an auto-on-refresh pass
  would re-query them forever without a "tried, got nothing" cache). Grew out of the #64
  discussion. **No behavior change wanted now** — backlog of improvements:
  - **Surface objects that need enrichment.** You currently discover gaps only by
    right-clicking one object at a time (the greyed-out-menu confusion was a symptom — now
    fixed to always-selectable). Make it first-class: a Library filter / badge / count for
    "has metadata gaps," so a user can see *which* objects to enrich and enrich them in bulk
    without hunting object-by-object.
  - **Prefer a common name over the bare catalog id.** When a well-known common name exists
    (e.g. "Hercules Cluster" for M13, "Ring Nebula" for M57), surface it alongside/instead of
    the Library id in labels — sourced from the reference/Simbad during enrichment.
  - **Plate-solve as a last resort.** When name/designation lookup can't identify or position
    an object, plate-solve a frame to recover identity/coordinates — a tier below reference →
    Simbad. Overlaps the import-triage plate-solver (see "Full import triage toolkit" under
    **Import**); share the dependency.
  - *(Optional, low-risk):* also run the offline `fill_all_missing_metadata()` on refresh so
    pre-existing / off-catalog entries self-heal from the bundled reference without a manual
    step (network still stays explicit). Reference-data quality itself is tracked separately
    under **Planning / prioritization** (the Simbad-magnitude item).

## Planning / prioritization

- [~] **#21 — Auto-prioritizer / target scoring.** The scoring engine **shipped**
  as ROADMAP item 1 Checkpoint A (`m110/prioritize.py`: goals + season urgency +
  completion×strategy + per-type weights + tonight feasibility + pins; strategy
  toggle + weight spinboxes on the Planning pane — see [`DONE.md`](DONE.md), incl.
  the archived scoring-model design + Astronomy-prototype findings). *Still open:*
  the **session-time controls + night presets** (the second tuning tier) and the
  other refinements listed under ROADMAP → "Session-planning follow-ups".
  - ✅ **Priority-list tuning (2026-07-17 in-app review, `feature/prioritizer-tuning`).**
    Three fixes surfaced planning a real July night — detail in [`DONE.md`](DONE.md):
    - **"Visible tonight" toggle** (default on) filters the ranking to targets actually
      up tonight (`prioritize.filter_visible_tonight` — hides `observable is False`, keeps
      unknown/degraded). Fixes out-of-season Messiers (M44/M97/M3/M35/M36…) floating into
      the top on goal+completion while the scorer only *softly* graded observability.
    - **Sequencer honors `count`.** `sequence_plan` no longer trims a primary to hit its
      deep-stack target (each chosen object runs its **full slot** — overshoot beats
      seeding a marginal one) and **drops any slot < `MIN_SLOT_MIN` (30 min)** — no
      10-minute stubs. The `deep_remaining` duration cap was removed.
    - **Per-type weight controls** — Planning → *Tuning weights* exposes Galaxies /
      Globular / Open clusters / Nebulae multipliers (`prioritize.TYPE_GROUPS`; the engine
      already applied `type_weights`).
*Session-planner items (#40–44) are phased in [`PLANNING_ROADMAP.md`](docs-archive/PLANNING_ROADMAP.md).*

- [x] **#44 — LLM session-planner skill foundation** *(done — `feature/assistant-mcp`,
  ROADMAP item 4 M0).* Shipped as a Qt-free tool registry + a `plan-a-night` skill over
  the deterministic engine, served through a stdio MCP server. The engine remained the
  source of truth: the skill forbids hand-assembling a schedule, because the sequencer
  handles slot packing, setting times, the start-altitude ceiling and moon impact
  together. Not seeded from the `astro-session-planner` skill in ~/Astronomy — that
  corpus needs the same PII/staleness review that got `m110/guidance/` withdrawn
  (see #45); the M110 skill was written fresh against the shipped tools.

- [ ] **#45 — Author replacement processing guidance.** The bundled
  `m110/guidance/*.md` playbooks were **removed** (`chore/remove-stale-guidance`)
  rather than patched: two opened with `**Observer:** Mike | **Boulder, CO**`, three
  cross-referenced `CLAUDE.md` (a document users don't ship and a model can't read),
  `seestar_s50_imaging_guide.md` was a *dated March 2026 Boulder weather forecast*
  rather than a guide, and Boulder-specific seeing (2–3″) was baked unlabelled into
  the drizzle and PSF recommendations. They were also **already invisible** —
  `PrepPlan.guidance` was computed but never rendered anywhere, so nothing user-facing
  changed. Replacements should be written against citable Siril 1.4.x sources, carry no
  personal identifiers, label any site-specific number as an example, and contain no
  dated forecasts. **Prerequisite for** the assistant's deferred *processing-coach*
  skill (ROADMAP item 4) and for any future in-app guidance surface.

- [x] **Priority computation took ~23 s on a Messier-sized list** *(done — `perf/twilight-cache`)*.
  Profiled, not guessed: **91% of the runtime was `planning.twilight`**, recomputed per
  target. `observability` calls `_clear_hours` up to 22× per target (tonight + the
  `nights_to_close` forward grid, `SEASON_GRID_DAYS=7` out to `SEASON_HORIZON_DAYS=150`),
  and *each* call recomputed twilight — **535 calls for 22 distinct nights, 24× redundant**,
  with tonight's alone computed 110 times (once per target, identical every time). Twilight
  depends only on (site, date); it has nothing to do with the target, so the cost was
  O(targets × nights) for no reason — and got worse the more goal lists you activate.
  Fixes: (a) **memoize** — `_twilight_cached`, keyed on the four `Site` fields the math
  reads (lat/lon/elev/tz) + date + step, with the cached function taking *only* those so it
  can't grow a dependency outside the key; a profile edit changes the key, so a stale hit
  isn't possible. (b) **batch the `Time` construction** — `Time([to_utc(t) for t in times])`
  built one astropy `Time` per 5-minute step (204,664 `Time.__init__` calls, ~10 s a run);
  `_utc_times` does the identical conversion in one. (c) the second `get_sun` transform over
  the post-dusk tail was **redundant** — those samples are a slice of the ones already
  transformed, so dawn is read out of the existing array. **23 s → 2.4 s cold (9.5×),
  1.4 s warm.** Verified byte-identical against the old implementation over **488 nights ×
  4 sites** (incl. 49 no-astro-dark nights at 64°N and a southern site): zero mismatches;
  the existing June/December twilight goldens still pass. Guarded by five tests in
  `test_planning.py`, incl. one asserting that ranking *more* targets adds **zero**
  twilight computation. Remaining ~1.4 s is thin — ERFA `epv00`/`pnm06a` for the per-target
  transforms plus a one-time IERS table parse; vectorizing the target transform across
  targets or astropy's `ErfaAstromInterpolator` would chip at it, judged not worth the
  complexity.

*Findings from the 2026-07-13 prioritizer/planner review below — reasoning in
[`prioritizer-review.md`](docs-archive/prioritizer-review.md).*

- [ ] **#38b — Reference magnitude audit (B-mag leakage) + coverage backfill.** Some
  SB-floored entries are **data errors**, not faint targets: `seed/objects.toml` lists the
  **Helix (NGC 7293) at mag 13.5** (real V ≈ 7.3) and NGC 4945 at 14.4 (real ≈ 9.3) — Simbad
  B-mag/photographic leakage from the build-time fetch. `SB_FLOOR = 0.3` keeps bad data from
  burying a showpiece, but the fix is in `tools/gen_catalogs.py`: prefer V-mag explicitly,
  flag suspect rows, and re-run the backfill (coverage gaps today: 145 missing magnitudes,
  41 missing sizes of 450). Build-time only; runtime stays offline.
- [ ] **#40b — Combined-folder rollup in the *engine* (processing queue + Library).**
  `build_totals`/`build_processing` still key on `by_folder`, so genuinely-separate on-disk
  folders (`M81`, `M82`, **and** `M81 M82`) surface as **three rows** in the Processing queue
  and three objects in the Library — the small solo captures (M81 126 min, M82 13 min) read as
  "not processed / new". #39 fixed only the prioritizer; extending the family rollup into
  `build_totals`/`build_processing` (a combined folder subsumes its members' solo folders)
  would collapse the queue + Library to one target family. Needs a rule for how a solo folder
  folds into a combined one. *(Superseded in framing by #40c — see there: the queue showing one
  row per capture **target** is correct; the real defect is upstream.)*

## Session analytics / capture diagnostics

- [ ] **Flag sessions captured on the wrong filter for the object.** Compare each
  session's filter (already parsed from the Seestar filename / `FILTER` header) with
  the object's `recommended_filter`, and warn on a mismatch. **Surface it at ingest**
  (the preview dialog, before confirm) and keep it visible on the object detail /
  processing state, because at ingest is when it can still change the *next* session.

  **Why — found 2026-09-24 by hand, two months late.** NGC 6543's
  `recommended_filter` is LP and every M110 plan that scheduled it said LP, yet 8 of
  its 9 nights (8.4 of 10.6 h) are IRCUT. Same for NGC 7662 (6 of 7 nights IRCUT)
  and NGC 7009 (3 of 3). The Seestar app sets the filter itself per object, and the
  pattern tracks the **catalog the target was picked from**: Messier planetaries
  (M27, M57, M76, M97) were LP on every one of ~50 nights, while the Caldwell-picked
  ones (object names `C 6`, `C 22`, `C 55` in the filenames) defaulted to IRCUT. The
  user did not override anything; the plan's filter column simply never reaches the
  scope. Nothing in M110 noticed, so the error repeated for eight sessions.

  **Design notes:**
  - A warning, not an error, and dismissable per object: IRCUT on a planetary *can*
    be deliberate (a broadband layer for star colour, as NGC 6543's re-stack now uses
    it). Dismissal should stick, so a deliberate broadband campaign doesn't re-nag
    every ingest.
  - Say the consequence, not just the fact: "3rd IRCUT session on an LP target;
    LP now 2.2 h of 10.6 h". The share is what tells the user whether it matters.
  - Worth one line in the generated plan too, when a nebula is picked under a
    Caldwell/NGC designation: "check the LP toggle in the Seestar app, it defaults
    to IRCUT for these". Cheap, and it is the preventive half of the same fix.
  - Scope to objects whose recommended filter is unambiguous (emission, planetary,
    SNR → LP; galaxy/cluster → IRCUT). A galaxy shot on LP is the same check
    reversed and worth the same warning.

- [ ] **#45 — Per-session capture diagnostics (why is rejection high?).** Analyse an
  incoming session's sub timestamps to explain the yield the app already shows. Grounded in
  a read-only proof of concept over real data (4,799 subs parsed in ~20 ms) + the
  2026-07-18 discussion; corrected framing below (an earlier draft had two facts wrong).

  **The signal is nearly free.** `scan_sessions` already parses the Seestar filename's
  `…-<YYYYMMDD>-<HHMMSS>.fit` and *discards the time*. Keeping it gives per-sub timestamps
  with zero new I/O for Seestar; the Dwarf/header path already reads `DATE-OBS`.

  **Two acceptance gates, not one** — name them distinctly:
  1. **Capture gate** — the Seestar/Dwarf reject frames *in real time* and **don't save
     them** ("Save Every Frame" does **not** save the rejected ones — community-confirmed).
     So gaps in the *saved* cadence are the real-time-drop signal, and **number-of-saved-FITS
     vs altitude/declination is a valid metric** (a community experiment used exactly this).
     This is the altitude-sensitive gate and the one M110 doesn't measure yet.
  2. **Stack gate** — `STACKCNT`/`LIVETIME` rejection at integration. **Already computed**
     by `build_processing`.
     The prize is the **loss ledger** joining both: `expected (cadence×window) → saved
     (capture gate) → stacked (stack gate)`.

  **Metrics (Tier 1, cheap, filename-only for Seestar):** first/last light; real cadence &
  per-frame overhead (median inter-frame Δ − exposure); **capture acceptance = saved ÷
  expected**; duty cycle (integration ÷ wall-clock span); gap-size histogram (**small
  single-frame drops** = per-frame quality rejection, attributable to a precise altitude;
  **large gaps** = interruptions — meridian/azimuth flip, refocus, clouds — *not* per-frame
  rejections); contiguous capture blocks; largest-gap clock times.

  **Altitude / declination correlation (Tier 2, astropy, lazy):** for each *saved* sub we
  know its exact altitude (timestamp + coords + observer), so compute **acceptance per
  altitude band** directly — no need to guess a dropped frame's time (that earlier
  "can't know the altitude of a rejected frame" claim was wrong: the gap is bounded by the
  saved frames on either side and altitude varies <~0.25°/min, so drops *are* attributable
  to well within any band). **Self-contained on Seestar** — its header carries `SITELAT`/
  `SITELONG` alongside `RA`/`DEC`/`DATE-OBS`, so altitude needs no site profile; **Dwarf
  headers lack `SITELAT`/`SITELONG`**, so Dwarf altitude falls back to the active site
  profile. Expect a **mount-mode-dependent shape**: alt-az field rotation ∝ 1/cos(alt) →
  worst near zenith (users report 90–95% rejection >75°); EQ mode nulls that, leaving
  declination-drift + low-altitude airmass. **`mount_mode` now comes from the header
  `EQMODE` card** (the `fix/mount-mode-eqmode` change), so the analysis can split on it
  honestly.

  **Gotchas:** (a) analyse per **observing night**, not calendar date — the PoC's date
  bucketing fused two nights into a bogus 1,149-min "gap"; split on any multi-hour gap.
  (b) Dwarf `DATE-OBS` is *"end of exposure"* vs Seestar's start — offset by one exposure
  when computing cadence. (c) Tier-3 header-only extras (`FOCUSPOS` focus drift, `CCD-TEMP`/
  `DET-TEMP`, gain) need a per-sub header read → opt-in.

  **Home:** fold `session_stats` into `scan_sessions` (Tier 1, on refresh; store the summary,
  not raw timestamps); surface in the `DetailPane` Sessions table; reuse `NightTimeline` for
  the Tier-2 altitude-vs-time chart with gaps overlaid. Companion to the `build_processing`
  rejection number.

## Publishing  *(→ ROADMAP item 8)*

- [x] **Publish assumed it owned the user-chosen output folder** (done — readability
  audit R-BACKUP-PUBLISH-2, 2026-11-29). `site._sweep_stale` unlinked every file under
  `<out>/img/**` and `<out>/objects/**` the render didn't emit, and `ghpages.deploy`
  staged with `add -A`, so unrelated files in the folder were deleted or force-pushed
  to the Pages repo. Fix: `.m110-site.json` manifest (`site.read_manifest` /
  `write_manifest`), sweep = previous manifest − emitted (paths escaping the folder
  dropped), deploy stages only manifest files + `.nojekyll`, `_claim_output_dir`
  refuses a non-empty folder with no manifest unless its `index.html` carries the
  "Built with M110" footer (pre-manifest folders keep working, sweep nothing once).
  Tests: `test_publish_site.py` (ownership block), `test_publish_ghpages.py::
  test_deploy_pushes_only_what_m110_rendered`, `::test_deploy_refuses_a_folder_m110_has_no_record_of`.

- [~] **#27 — Publishing follow-ups** (8a landed — local static-site export). Targets/
  refinements that build on the `publish/` engine + registry: (a) ✅ **GitHub Pages
  deploy** *(done 2026-07-15, `feature/publish-ghpages` — see DONE.md)*: system-git
  force-push of the rendered site to `gh-pages` (`m110/publish/ghpages.py`), repo from
  the dialog/settings; (b) **Netlify /
  S3·CloudFront / WordPress·Ghost** targets; (c) **per-list (goal) publish flags** (8a
  ships per-object `publish` + per-journal `private` only); (d) **cross-publish image-cache
  reuse** (8a regenerates web derivatives each run; the publish analogue of #14); (e)
  optional **auto-publish on refresh**. `publish.PUBLISHERS` + `PublishOptions` are the
  stable seams; each target is an adapter.
- [ ] Publishing: User should have the option to add a copyright notice to published images
- *(2026-07-15 live-library test findings, rounds 1+2 — deploy progress bar,
  no-save-without-publish, push timeout, cancel→beach-ball/orphaned push,
  working-files upload bloat, stale-output-never-torn-down, three-level gallery
  selection, GitHub-setup docs, processing-page/app alignment — all fixed on
  `feature/publish-ghpages` before merge; see DONE.md.)*
**Other Publishing Targets**: Astrobin, Cloudynights, Other fora?

## Backup & restore  *(→ ROADMAP item 10)*

- [x] **Cloud backup failed on Windows: OverflowError storing `st_dev`** ([#234](https://github.com/mjm1138/m110/issues/234),
  1.0 blocker, done 2026-12-04). `hashcache.HashCache` binds `st_ino`/`st_dev` into signed 64-bit
  SQLite INTEGER columns. On Windows (Python 3.12+) `st_dev` is the volume's 64-bit
  serial, about half of which are >= 2**63, and ReFS's `st_ino` is a 128-bit file
  ID; the bind raised `OverflowError`, which `_lookup`/`remember` didn't catch, so
  every pooled (S3/cloud) run aborted. Mirrored backups don't use the cache. Fix:
  `_i64` masks to 64 bits and reinterprets as signed (identity below 2**63, so
  existing rows still hit; no schema change), and both methods also catch
  `OverflowError`, keeping the "degrades to plain hashing" promise. Tests:
  `test_backup_hashcache.py::test_windows_sized_dev_and_inode_are_cached_not_fatal`,
  `::test_posix_sized_ids_are_stored_unchanged`.

- [x] **Restore joined manifest paths to the target with no containment check** (done
  — readability audit R-BACKUP-PUBLISH-8, 2026-12-03). `pooled.restore` and
  `mirrored.restore` did `dst = dest_dir / rel` for every selected manifest key, and
  the stdlib `restore.py` did `os.path.join(out_dir, *rel.split("/"))`. A manifest is
  read from the destination (a shared folder, a bucket), so an absolute key replaced
  the target and `../` climbed out of it: the zip-slip shape. `restore_into_store`
  passes `config.DATA_ROOT`. Fix: `backup/contain.py` (`unsafe_rel`, `split_safe`,
  `is_sha256`), applied before any join in both `restore`s and both
  `preview_restore`s; refused keys come back as `refused`, the rest restores, and the
  dialog reports the count. `restore.py` carries its own copy and exits non-zero.
  Found alongside: `mirrored` used the same key as the *source* path (a read outside
  the snapshot), and `pooled` joined the manifest's object name into the object key;
  a non-SHA-256 name is now `missing`. The check is textual, not `resolve()`, so a
  store with `Images/` behind a symlink still restores. Tests:
  `test_backup_restore_containment.py`. SECURITY_ASSESSMENT §2.5 rewritten, §8 C8
  closed. **Not changed:** a `restore.py` already at a destination is the old script
  until the next backup there rewrites it.

- [x] **Stopping a hung destination probe froze the GUI** (done — readability audit
  R-UI-DIALOGS-01, 2026-11-29). `_SlotPanel._stop_probe` was `drain_worker(...)`, an
  untimed `QThread.wait()`, and `_ProbeWorker` had no cancel; it ran from
  `_refresh_status` (retyping), `SettingsWindow.show_pane` (leaving Backup),
  `hideEvent` and `closeEvent`, so a probe stuck on a dead SMB mount hung the app — the
  #92 freeze again. Fix: `_ProbeWorker` runs on a daemon `threading.Thread` (a running
  QThread can be neither waited on nor destroyed); `abandon_probe` disconnects it and
  parks it unparented in `_ABANDONED_PROBES` until its thread ends; a late result from
  an abandoned probe is cached but never drains the current one. Drain-on-finish still
  goes through `drain_worker`. Test:
  `test_ui_settings_window.py::test_switching_panes_or_hiding_never_waits_on_a_hung_probe`.

- [x] **Backup reads treated "unreadable" as "absent"** (done — readability audit
  R-BACKUP-PUBLISH-5 + -6, 2026-11-29). S3 `_read_error` mapped any exception named
  `ClientError` to `KeyError` — botocore uses that one class for AccessDenied,
  ExpiredToken and SlowDown too — and `pooled.restore` counted `(OSError, KeyError)`
  as `skipped`, the same counter as "file already exists", so a restore with revoked
  credentials "completed" with 0 written and "skipped N existing". In `pooled`,
  `read_manifest` (→ `None`), `_read_state` (→ `{}`) and `_verify_deep` (→ "missing")
  swallowed every error: verify blamed a missing manifest or objects for a network
  blip, and restore of an unreadable manifest returned a normal `{written: 0, ...}`.
  Fix: `_read_error` maps only NoSuchKey/404/NotFound (or the `NoSuchKey` class) to
  `KeyError`. `pooled._get_or_none` is the one read: `KeyError`/`FileNotFoundError` →
  absent, anything else → `BackupDestinationError`. `read_manifest` returns `None`
  only for absent and raises for damaged; `verify`, `_verify_deep` and `restore` let
  failures through, and `restore` reports objects the backup lacks in a new `missing`
  list (the restore dialog says so) instead of `skipped`. `state.json` stays a cache:
  damaged content reads as `{}` (logged); a failed read makes `list_snapshots` fall
  back to manifests, and `_write_state`/`forget_snapshots`/`_stamp_gc` skip rather
  than rebuild it from nothing. Mirrored restore unchanged. Tests:
  `test_backup_cloud.py::test_only_not_found_maps_to_a_missing_key`,
  `::test_a_restore_with_revoked_credentials_fails_instead_of_skipping`,
  `::test_verify_with_an_expired_token_does_not_blame_a_missing_manifest`,
  `test_backup_pooled.py::test_verify_reports_an_unreadable_manifest_as_unreadable`,
  `::test_a_deep_verify_does_not_call_an_unreadable_object_missing`,
  `::test_restore_of_an_unreadable_manifest_fails`,
  `::test_restore_aborts_on_an_unreadable_object`,
  `::test_restore_counts_a_missing_object_apart_from_an_existing_file`,
  `::test_an_unreadable_state_cache_is_not_rebuilt_from_nothing`.

- [x] **The pooled object sweep failed open on an unreadable manifest** (done —
  readability audit R-BACKUP-PUBLISH-1, 2026-11-29). `retention.sweep_objects` marked
  through `pooled.snapshot_files`, which reads via `read_manifest` — and that swallows
  every error into `None` → `{}`. `list_snapshots` lists a snapshot from the LIST plus
  the `state.json` cache without reading its manifest, so a snapshot whose manifest GET
  failed (S3 error after retries, flaky SMB, corrupt gzip) stayed listed, marked
  nothing, and every object only it referenced (older than the 24 h grace) was deleted.
  Fix: the mark phase reads through `pooled.manifest_files_strict` (raises), and any
  failure aborts the sweep with an `error` and no `last_gc` stamp, so it retries.
  Tests: `test_backup_pooled.py::test_sweep_refuses_when_a_manifest_*`,
  `test_backup_cloud.py::test_a_failed_manifest_get_does_not_sweep_its_objects`.

- [x] **Surface the destination's hardlink capability in the backup UI**
  *(done 2026-08-02, `fix/backup-destination-probe`)*. `create_snapshot` probed the
  destination filesystem and silently byte-copied *every* file when links weren't
  supported — so on an exFAT/appliance/rclone-mounted destination each nightly snapshot
  was a **full copy** of the library and the user had no way to know. The old status line
  could only warn *after* a snapshot existed (it read `hardlinks` back out of the newest
  manifest), which is the wrong moment. Now: a public, Qt-free
  `backup.probe_destination(path) → DestinationInfo` (exists / writable / hardlinks /
  free bytes / snapshot count + newest) answers the question **before the first backup**,
  creating nothing and leaving no probe files behind; `backup_dialog._ProbeWorker` runs it
  on a QThread and the status line says "Unchanged files are shared between backups" vs
  "⚠ This destination can't share files between backups — every backup stores a full
  copy." The restore picker labels each snapshot `· full copy` when its manifest says so
  (mixed histories happen — a share remounted with different capabilities). Also fixed the
  latent freeze this replaced: `_refresh_status` ran `list_snapshots()` **on the GUI
  thread on every `textChanged` keystroke**; it now fires on `editingFinished`/Browse and
  memoizes per path. First thing to check on a #92-style report — SMB2/3 *does* support
  hardlinks and most Samba-based NASes (Synology, TrueNAS) honor `os.link`, so a given NAS
  user may already be fine.

- [x] **#92 — pooled (content-addressed) backups for destinations that can't hardlink**
  *(done 2026-08-02, `feature/backup-pooled-storage`)*. @devonjones backs up to a NAS,
  where "the linking approach doesn't necessarily work across a network" — and where
  mirrored snapshots therefore stored a **full copy of the library every night**, silently.
  Shipped as a *second* format rather than a replacement: **mirrored stays the default
  wherever hardlinks work**, because a snapshot that restores in Finder with no software
  at all is worth keeping for everyone it works for. A destination that fails the link
  probe resolves to **pooled** and the app persists that (`backup_format`); both formats
  stay listable/verifiable/restorable at the same destination — provably disjoint
  namespaces (mirrored dirs parse as timestamps, `objects/`/`snapshots/`/`latest/` never
  will), so no flag day and no conversion. What landed:
  `backup/backends/` (put/get/exists/list/delete seam + `LocalBackend`/`MemoryBackend`,
  registry-shaped like `publish.PUBLISHERS`), `pooled.py` (objects addressed by sha256,
  self-contained gzipped manifests, **written last** so *a manifest exists ⇒ every object
  it names exists* — which is also why a cancelled first sync resumes for free),
  `hashcache.py` (sqlite in `~/.m110`, keyed `(path,size,mtime_ns,inode,dev)`; a miss is
  always safe, and a stale hit is caught by cross-checking the stored object's size),
  `recovery.py` (the browsable `latest/` hardlink tree, `INDEX.tsv`, a mirrored
  `latest-manifest.json.gz`, and a stdlib-only `restore.py` written *into* the backup root
  — `objects/` alone is a bag of hash-named blobs, and the way back has to travel with the
  data), object GC with a 24h grace window (safe against a concurrent run without a lock)
  + a process-wide run lock. **Also fixed a pre-existing retention bug**: the min-free loop
  read free space inside a loop that deleted nothing until afterwards, so the reading never
  moved and one pass queued every survivor but one.

- [x] **#93 — offsite backup destinations (S3 / B2 / R2 / Wasabi)** *(adapter + scope
  done 2026-09-01, `feature/backup-s3`; the multi-destination list remains, below)*.
  @devonjones wanted offsite: a key pair, a bucket, and optionally an API URL so the
  cheaper S3-compatible services work.

  **The prerequisite nobody had written down.** #92 shipped the `backends/` seam, but
  only for *writing objects*: `destination` was a `Path` throughout, and pooled snapshot
  references were filesystem paths. `pooled.list_snapshots` walked `snapshots/` with
  `iterdir`, `read_manifest` did `Path.read_bytes`, `verify` stat'd objects directly,
  `restore` hardcoded `LocalBackend`, and `restore_dialog` carried `snap.path` as its
  handle. The adapter had nothing to plug into until that was fixed, and no test would
  have caught it — every pooled test passes a `Path`, and would have kept passing with
  the destination being stat'd behind the seam. `tests/test_backup_cloud.py` exists to
  close exactly that gap.

  What landed:

  - **`destination.Destination` + `parse_destination`.** Only a known scheme makes a
    destination remote, so a Windows drive letter can't parse as one; `__fspath__`
    *raises* for a bucket rather than inventing `s3:/bucket/prefix`, so a call site still
    reaching for a filesystem fails loudly. `pooled._resolve(ref)` adapts SnapshotInfo /
    SnapshotRef / a bare path, and the path form behaves exactly as before — which is how
    this landed without an API break.
  - **`S3Backend`** — `endpoint_url` (the point, not a nicety), `object_sizes()` as one
    paginated LIST, `delete_objects` batching, `parallel_puts` uploads drained before the
    manifest write so the *manifest ⇒ objects* invariant survives concurrency. Optional
    `s3` extra, build-aware `BackupDepsMissing`, bundled in packaged builds; the specs
    also collect **boto3/botocore DATA** — botocore loads a service model at client
    creation, so modules-without-data fails only in the frozen app (the astropy parsetab
    shape, #75). Secret in keyring, access key id in settings.
  - **Provider quirks, pinned:** `request_checksum_calculation="when_required"` (botocore
    ≥1.36 attaches `x-amz-checksum-crc32` to every PUT and several S3-compatible services
    reject it) and **path-style addressing whenever a custom endpoint is set** — both
    guarded so an older botocore degrades rather than raises. R2 users type
    `region_name=auto` in the Region field.
  - **Verify has a depth.** `cheap_list=False` sends a bucket down a presence-and-size
    check from the one enumeration, because a deep verify over the internet is a full
    download of the backup with the egress bill to match. The result reports which check
    ran, and callers must say so rather than claim one they didn't make.
  - **Scope tiers** (`scope.SCOPE_ESSENTIALS`) — drops the frame tiers *and* sandbox
    `archive/<ts>/` runs. Archives are authored output, but they're bounded and disposable
    by the app's own keep-N policy and one real library hit 42 GB of them, which would
    have swamped the tier's whole purpose.
  - **Narrowing turned out not to need the estimate first.** The write-up below assumed
    the next GC would delete ~400 GB of raws; it doesn't. `sweep_objects` marks from
    *every surviving manifest*, so the frames stay referenced until retention prunes the
    older, wider snapshots. Real but deferred — which is the window the dialog's plain
    warning uses. The byte estimate is still worth having; it is no longer a gate.

  **Don't build full/incremental chains** (the reasoning that shaped #92 and still applies):
  the tape-era model buys restores that need an intact chain, retention that can't drop a
  full until its dependents expire, and a corruption blast radius spanning days.

- [x] **Two backup slots — Local + Cloud** *(landed 2026-09-25; the two-slot cut of the
  item below)*. Users who knew cloud backup existed weren't finding it: the only way in
  was typing `s3://` into the one destination field, and the guide recommended
  "Everything local, Essentials to the cloud", which one saved destination couldn't
  automate. Now `backup/slots.py` holds `backup_destinations = {"local", "cloud"}`, each
  with its own destination, scope (cloud defaults to Essentials), schedule and retention
  (cloud: keep-N only, no min-free). The legacy flat keys are read when the dict is
  absent (the destination goes to the slot its kind names) and are never deleted. The
  dialog is a both-slot summary over Local drive / Cloud tabs. Auto-backup queues the
  due slots and runs them one at a time (`_RUN_LOCK`). Restore gains a "From:" picker.
  The format preference moved onto the local slot, so a bucket can no longer leak
  `pooled` into it.

- [ ] **Destinations become a list — N destinations** *(what's left of #93 after the two
  slots above; defer until someone needs a third destination)*. `backup_destination`
  was a single setting; offsite implies plurality (local NAS nightly + S3 weekly, different
  retention each). This — not the storage format — is the real UI change: destination rows
  with per-row scope, schedule, retention. Format stays *derived from the probed
  destination*, never a user-facing mode for the cases where there's no real choice; same
  instinct as `launch.find_app`.

  Now unblocked, and smaller than it was: `Destination` is a value type, `backup_scope` is
  a single setting that becomes a per-row field, and `probe_destination` already answers
  per-destination. Also wanted here:

  - A **byte estimate** on the scope-narrowing warning (see above — deferred, not dropped).
  - `Capabilities.free_bytes is None` on an object store, so `min_free_gb` is meaningless
    there (the engine skips it and the dialog disables it); its analogue is a
    per-destination `max_store_gb` budget from `state.json`. Default a new offsite
    destination to keep-N only — never surprise-delete an offsite copy.
  - Document a lifecycle rule to abort incomplete multipart uploads (orphaned parts bill
    silently — the classic S3 backup cost leak), and that egress on *restore* is the
    expensive direction on AWS but cheap or free on B2/R2.
  - `ChecksumSHA256` on PutObject: since the key *is* the sha256, this buys server-side
    rejection of a corrupted upload for free where supported.

  **Alternative considered — shell out to `restic`.** Precedent exists (`publish/ghpages.py`
  drives the system git), and restic is already CAS + dedup + prune + S3-with-custom-endpoint.
  Costs: bundling/notarizing a ~25 MB Go binary per platform, a hard external dependency on
  the *data-safety* feature, and an opaque repo the user can't browse without restic. Built
  natively instead — and with #92 landed the remaining delta really was just the adapter.

  Note **#40d** (restore has no store-version gate) is orthogonal and still open either way.

## Security  *(→ [`docs-archive/SECURITY_ASSESSMENT.md`](docs-archive/SECURITY_ASSESSMENT.md))*

Open findings from the 2026-07-30 assessment refresh. Nothing rated above Low; none
is a release blocker for 0.3.0-beta.1 except F8, which is one line.

- [x] **The assistant's direct-save path had none of the outbox's guarantees, and
  the disclosure denied it existed** (done — readability audit
  R-ASSISTANT-PLANNING-4, 2026-12-03). With `assistant_direct_save` on,
  `save_field_guide` called `fieldguide.save` with no size cap, no count cap and a
  check-then-write instead of an exclusive create, while `client_config.DISCLOSURE`
  and the outbox README said the staging folder was the only place the assistant
  could write. Fix (`assistant/tools/saving.py`): a guide over
  `outbox.MAX_BYTES_PER_FILE` is a `ToolError` on either path; direct save adds to
  `Plans/` only while `fieldguide.plans_usage()` is under `saving.PLANS_MAX_FILES` /
  `PLANS_MAX_TOTAL_BYTES` (2000 files / 512 MB), and stages in the outbox past that; `fieldguide.save` opens
  with `"x"`. Disclosure, README, the registry's write contract, `SECURITY.md` and
  `docs/assistant.md` now state the opt-in and its limits. Already true, now tested:
  a hostile title cannot leave `Plans/` (`_slugify`). Tests:
  `test_assistant_direct_save.py`. SECURITY_ASSESSMENT §8 C5 closed.

- [x] **`plan_stack` / `plan_stackhammer` joined the model-supplied target into a
  path** (done — readability audit R-X-3, 2026-12-03). `_resolve_dir` passed `target`
  to `config.siril_dir` / `lights_dir` / `target_dir`, plain `IMAGES_DIR / name`
  joins: an absolute name replaced the store root and `..` walked out, so any folder
  holding `lights/` or `siril/` was measured and its header facts returned to the
  model (and `plan_stackhammer` ran the binary's read-only commands on it), against
  SECURITY_ASSESSMENT §2.4's "read tools resolve by enumeration". Fix:
  `config.capture_folders()` (the folders directly under `Images/`) and
  `tools/stacking.capture_folder`, called first in `_resolve_dir`, which covers both
  plan tools and `stackhammer.job_dir` (so `propose_stackhammer_preset`). No existing
  validator fitted: `a9335b2`'s check is slug-in-Library, and a capture target is a
  folder, not a slug. The apply side's `_preset_job_dir` name check let a bare `..`
  through (`Path("..").name == ".."`); it now enumerates too, and refuses `.`/`..` as
  a filter, which closes R-ASSISTANT-PLANNING-9 (Low) as well. Tests:
  `test_assistant_tools.py::test_plan_stack_resolves_the_target_by_enumeration`,
  `::test_plan_stack_refuses_names_that_are_not_a_capture_folder`,
  `test_assistant_stackhammer.py::test_the_target_is_a_capture_folder_name_never_a_path`,
  two new `test_apply_does_not_trust_the_envelope` cases.

- [x] **F8 — `uranometria` is installed from an unpinned git URL** (done 2026-11-23, `feature/pre-1.0-beta`: pinned to `3257dbc` everywhere it is installed). `.github/workflows/ci.yml:64`
  runs `pip install "uranometria @ git+https://github.com/devonjones/uranometria"`, which
  resolves to whatever is on the default branch at install time — no tag, no SHA, no hash.
  Because it isn't a registry package it is **invisible to Dependabot** and `pip-audit`
  **skips it outright**, so both supply-chain controls have a blind spot exactly here. CI-only
  today (Low); the `pyproject.toml` note says packaged builds will install it the same way,
  and baking an unreviewed upstream state into downloadable artifacts is Medium. **Fix:** pin
  to a commit SHA or tag (`…/uranometria@<sha>`) and treat bumps as reviewed changes; revisit
  when it reaches PyPI and becomes a normal extra. Do this *before* packaging adopts the line.

- [x] **F9 — `objects.write_journal` trusts a slug validated upstream.** (done 2026-12-08: `objects._contained_journal_path` refuses any folder that isn't one non-dot name directly under `Objects/` — `UnsafeJournalPath`, nothing written; `tests/test_objects.py`) ([#244](https://github.com/mjm1138/m110/issues/244)) `journal_path` →
  `object_folder_name` falls back to the raw slug and neutralizes only `/`, so `..` survives
  (verified: `Objects/../journal.md`) and on Windows `..\..\x` survives verbatim — `\` is a
  separator there. Not currently reachable: `propose_journal_entry` checks the slug against
  the Library first, and Library slugs derive from folder names already reduced by
  `ingest._safe_segment`. So it's latent — but it's the same shape as the fixed F1 traversal
  (validation upstream, no guard at the writer), and F1's lesson was that the guard belongs at
  the writer. **Fix:** reduce `object_folder_name` via `_safe_segment` and/or assert
  containment under `config.OBJECTS_DIR` in `write_journal`, with a test mirroring
  `test_apply_ops_refuses_writes_outside_the_store`.

- [ ] **F7 — Indirect prompt injection via library content** (accepted design property, track
  don't "fix"). Object names and filenames reaching the assistant originate in FITS `OBJECT`
  headers and on-device filenames — attacker-controlled in a crafted capture file, same source
  as F1. A model can't distinguish those from M110's own prose. Ceiling is **user deception**
  (a plausible proposal the user accepts), not access: `apply.py` is unreachable from the
  server, the outbox is inert and quota'd, and every change is user-accepted against a
  recomputed preview. **Reduce, don't solve:** label/delimit untrusted-derived fields as data
  in tool output; never add an auto-apply mode; teach the skills to treat library text as data.

- [ ] **Verify the repo Settings security toggles are actually on** — Dependabot alerts +
  security updates, CodeQL default setup, secret scanning + push protection. Not visible from
  the working tree, so the assessment can't confirm them. CodeQL would be the standing check
  for F9-shaped bugs. Pairs with adding a **`pip-audit` CI job** (fails on a known-vuln dep at
  PR time; won't cover F8 — pinning is the control there).

## Packaging & release

- [x] **No Arm64 Linux build.** Done 2026-12-26: `release.yml`'s Linux job is a matrix
  (x86_64 on `ubuntu-22.04`, aarch64 on `ubuntu-24.04-arm`), and each AppImage is
  started headless before upload. Arm64 stays on 24.04 because PySide6's Arm64 wheels
  need glibc 2.39 since 6.8.1; on 22.04 pip silently resolves to 6.8.0.x instead of
  failing. `release.py verify` requires both files.

- [x] **`tools/release.py` macos phase dies if the Mac sleeps during notarization.** ([#246](https://github.com/mjm1138/m110/issues/246))
  v0.2.0-beta.8: the .app notarized, but the DMG's `notarytool submit --wait` was cut
  off by sleep and the DMG was never submitted. **Fixed 2026-12-08:** the whole macos
  phase (build + both notarizations + staple) runs inside `release.stay_awake()`, which
  holds `caffeinate -i -s -w <release.py pid>` and releases it on exit, failure
  included; `-w` drops it if the script dies. Closing a laptop lid still sleeps it.
  Tested on the command line built and its span (`tests/test_release_awake.py`); CI
  can't notarize. Recovery if a DMG notarization is still cut off: RELEASING.md →
  "If the macOS phase dies mid-notarization" (`--resume-from upload`/`verify`, never
  `--resume-from macos`, which rebuilds).

- [x] **The macOS .app launched as a background app — no menu bar, no Dock icon, absent
  from Force Quit** (done — `fix/macos-background-only`). `BUNDLE` inherits `console`
  from the `COLLECT`, which inherits it from its EXE args **last-one-wins** — and ours is
  the `console=True` MCP server (which must stay console=True: the Windows GUI subsystem
  has no stdio). PyInstaller then stamps `LSBackgroundOnly=True`
  ("console=True implies…", `building/osx.py`), and LaunchServices registers the app as
  `type="BackgroundOnly"`. Fix: set `"LSBackgroundOnly": False` explicitly in the spec's
  `info_plist`, which is merged **over** PyInstaller's defaults. Latent since the MCP
  binary landed (`3e79691`), so it shipped in 0.3.0-beta.1 too — invisible only because
  that build crashed before a window appeared. Verified on a real build: the fresh
  bundle's plist reads `LSBackgroundOnly => false` and the running process registers
  `type="Foreground"` where the installed b2 registers `type="BackgroundOnly"`. Guarded
  by `tests/test_packaging_deps.py::test_macos_bundle_is_not_background_only`.
  ⚠️ Any future spec that adds a console EXE to the same bundle inherits this trap.

- [x] **0.3.0-beta.1 crashed on launch — uranometria's package data wasn't bundled**
  (done — `fix/uranometria-bundle`). The frozen app died with
  `FileNotFoundError: …/Frameworks/uranometria/data/constellations.json` before the window
  appeared: PyInstaller followed `m110.skymap`'s lazy `import uranometria` and froze the
  *modules*, but package **data** is collected for nobody by default — and
  `uranometria.catalog` loads its constellation JSON **at import**. Fatal rather than
  cosmetic because the Library builds its Map view during `CatalogPage.__init__`, so any
  user whose saved `library_view_mode` was `map` (i.e. anyone who'd tried it) hit it at
  launch. ROADMAP item 12 had flagged the `collect_data_files("uranometria")` requirement;
  it never made it into the three specs. Fixed there (data only — `uranometria.annotate`
  imports the excluded matplotlib), plus two follow-ons: `skymap._uranometria` now converts
  **any** import-time failure into `SkymapDepsMissing` (the degrade path every caller
  already handles) so a broken chart library can never again take the app down, and
  `release.yml` installs uranometria for the Linux + Windows jobs — 0.3.0-beta.1 had it in
  the macOS build env only, so those two installers shipped with no Map view at all.
  Verified against a real PyInstaller build, not a source run: data present under
  `Contents/Resources/uranometria/data`, and the rebuilt `.app` launches with
  `library_view_mode = "map"`. Guarded by `tests/test_packaging_deps.py`
  (spec + workflow) and `tests/test_skymap.py` (the degrade path).

- [x] **`hdiutil create` is deprecated (macOS 27)** (done — `fix/packaging-build-warnings`).
  `packaging/macos/make_dmg.sh` built the DMG with `hdiutil create -volname … -srcfolder …`;
  macOS 27 warns *"'hdiutil create -volname -format …' is deprecated. Please use 'diskutil
  image create from/blank --volumeName --format …' instead."* Taken as prescribed here —
  a **capability guard**, not a hard switch: `diskutil image create from --help` decides,
  and anything older falls back to `hdiutil`, so the GitHub macOS runners (which lag OS
  versions, and which `release.yml` documents building on later) can't be broken by this.
  Verified equivalent on the real 0.3.0-beta.4 payload rather than a toy folder: identical
  format (UDZO), partition scheme (GUID), filesystem (APFS), volume name, and contents with
  the `/Applications` symlink intact — and, mounted from the new DMG, the app inside still
  reports `valid on disk` + `satisfies its Designated Requirement`, its **stapled ticket
  validates**, and `spctl` returns `accepted / source=Notarized Developer ID`.
  ⚠️ One real difference: `diskutil` compresses harder — same payload, 110.6 MB vs
  hdiutil's 126.3 MB (the shipped b4 DMG is 125.7 MB, matching hdiutil). Smaller is welcome,
  but it means **a build machine on an older macOS produces a ~12% larger DMG** than a
  current one. Not a correctness problem; worth knowing before comparing artifact sizes
  across machines and concluding something is wrong.
  *(Not verified here: `spctl` on the DMG **itself**, which only passes once the DMG is
  notarized — that happens in `release.py`'s macos phase. The app-inside check above is
  the strongest signal available without submitting a throwaway DMG to Apple.)*

- [x] **The macOS build printed astropy-branded deprecation warnings that weren't astropy's**
  (done — `fix/packaging-build-warnings`). Every build scrolled several
  `WARNING: AstropyDeprecationWarning: …` lines past, which read as "our astropy usage is
  deprecated" and prompted an investigation that found nothing wrong with astropy. They came
  from **astroquery**: the three specs `collect_submodules("astroquery")`, which imports each
  submodule to enumerate it, and `vamdc`, `exoplanet_orbit_database` and `cds` each warn at
  import. Two things made them misleading — astroquery raises them with *astropy's*
  `AstropyDeprecationWarning` class, so astropy's name leads the line; and that class
  subclasses `Warning`, **not** `DeprecationWarning`, so Python's default filters don't
  suppress it the way they suppress ordinary deprecations (which is also why a
  `-W always::DeprecationWarning` test run showed nothing). A fourth,
  `astroquery.dace`, was removed upstream and raises `ImportError`, which PyInstaller
  reported as a failed collection. M110 uses `astroquery.simbad` only, so all four are now
  filtered out of the walk — same move as the `astropy.visualization` filter in
  `pyinstaller-hooks/hook-astropy.py`, and a filtered subtree is never recursed into, hence
  never imported. A rebuild confirms zero `AstropyDeprecationWarning` and no failed
  collection. **Still printed, deliberately:** `PrototypeWarning: pyvo.discover's API is
  still under design` — that's an API-stability notice, not a deprecation, and `pyvo` is a
  live astroquery dependency, so filtering it would be excluding a subtree we might actually
  reach. Lesson for the next one of these: a warning naming a library is not necessarily
  *from* it.

- [x] **`release.py` smoke phase can watch the wrong run.** ([#245](https://github.com/mjm1138/m110/issues/245)) `tools/release.py`'s `smoke`
  sleeps 12s after `gh workflow run`, then takes the newest `workflow_dispatch` run —
  falling back to a **completed** one if the new dispatch hasn't registered yet. With
  older successful `workflow_dispatch` runs in the list (there are some on
  `deps/artifact-actions`), a slow dispatch would make the script report "smoke build
  green" without having smoke-tested anything — defeating the phase's whole purpose
  (catching a broken pipeline *before* the tag exists). It picked correctly during
  0.2.0-beta.2, so this is latent, not observed. Fix: pin the run by `createdAt` after
  the dispatch (or match `headBranch == main` + a not-completed status), rather than
  "newest of that event".
  *(done 2026-12-08)* `smoke` snapshots the existing dispatch run IDs, dispatches,
  then polls (`_await_run`) for a run on `main` not in that snapshot: IDs, not
  `createdAt`, so a skewed local clock can't misfire. `wait` had the same shape for
  the tag's `push` run and now matches `headBranch == <tag>` (preflight proved the
  tag new). Neither falls back to an older run; both fail closed after
  `RUN_APPEAR_TIMEOUT` (300 s). `tests/test_release_runs.py`.

## UI niceties (backlog)

- [x] **A thumbnail decode crashed into a deleted `CatalogBoard`** *(found
  2026-12-10 in 1.0.0b2; done — `feature/thumb-lifetime-merge`)*. The Overview
  shares one `ThumbnailLoader` across rebuilds, so a decode queued by a board that a
  sync tore down called `self.update()` on the deleted board: `RuntimeError:
  Internal C++ object (CatalogBoard) already deleted`. The loader now notes the Qt
  objects each callback is bound to or captured (`widgets._qt_owners`: `__self__`,
  closure cells, default args) and drops the callback once any is deleted
  (`shiboken6.isValid`), for every caller (board, tile models, Media rows, the
  Devices dark-library items); `RowThumbnails._apply` skips deleted items too.
  `test_ui_overview_board.py` deletes a board mid-decode;
  `test_ui_widgets.py` covers each callback shape.

- [x] **A combined capture target shows as one tile per object** *(reported
  2026-12-10; closed as by design)*. Merging `IC 434` into `NGC 2024 IC 434`
  worked (frames moved, nothing retired, nothing stale), but the Deep Sky grid
  still shows IC 434 and NGC 2024. Both are catalog objects, and the combined
  folder feeds both (`scan_sessions.folder_to_slugs`, many-to-many), so each has
  its own tile with identical totals and the same hero. **Decision (user,
  2026-12-10): keep two tiles.** The grid shows one tile per catalog object, and a
  combined target counts toward each object it names. Considered and not taken:
  one tile for objects that share every capture; marking one object as the
  primary of a combined target and hiding the other from the grid; an inspector
  "captured with …" line; renaming the target to one object, which drops the
  other's capture credit.

- [x] **The inspector hero cropped the picture** *(done — `feature/hero-aspect-fit`)*.
  The 1.0 inspector's hero filled the pane's width and center-cropped the height to
  ¾ of it (at most 460 px), so a portrait Seestar stack lost most of its top and
  bottom and looked wrong. The hero is now aspect-fitted (`ScalableImage(fit=
  "contain")`) in a full-width slot at most square and 460 px, pillarboxed on the
  image well; grid tiles still crop. `tests/test_ui_grid_inspector.py` renders it
  and checks the image's top and bottom rows and the well-coloured pillarbox.

- [ ] **Media lists a stacked result twice when it is saved as `.jpg` and `.fit`.**
  E.g. `Video_Stacked_Lunar_*` — both files are real, so this is correct but noisy;
  collapse a same-stem image/FITS pair into one entry (FITS as the detail, JPEG as the
  tile). Low priority.

- [x] **Media-view polish: a detached segment and no clearance at the splitter**
  *(done — `fix/media-ui-polish`)*. Three cosmetic reports off the new Media view,
  two of them one bug:
  1. **"List | Grid" drew as two detached buttons.** The Deep-sky and Media view
     segments share one slot via a `QStackedWidget`, which reports `max(page
     sizeHint)` and stretches the current page to it — so the 2-button Media
     segment (97px) was laid out at the 4-button Deep-sky width (200px). Its
     buttons are **Fixed**-width, and a QBoxLayout with surplus and nothing that
     can absorb it spreads the difference *between* the items: 34px before, 34px
     between, 34px after. A `Maximum` size policy doesn't help — that caps growth
     past the hint, and the hint was already the wrong one.
     Fix: `widgets.SegmentStack` overrides `sizeHint`/`minimumSizeHint` to the
     **current** page. `tests/test_ui_pages.py` asserts the buttons *touch*
     (`a.right() + 1 == b.x()`) rather than checking the stack's hint — the gap is
     what the user sees, and it needs a laid-out `show()`n page to appear.
  2. **Nothing between the panes and the splitter handle**, in Media and Deep sky
     alike, so the tile grid ran straight into the divider. Both left panes now
     carry a `SPACE["sm"]` right margin (the deep-sky `DetailPane` already had its
     own `md` content margin inside its scroll area).
  3. **The pane's ✕ rendered as an empty box.** `MediaDetailPane` used a bordered
     `QPushButton` pinned to `setFixedWidth(28)` — narrower than the QSS button
     padding, so the glyph elided away entirely. Now the flat auto-raise
     `QToolButton` `detail.DetailPane` already uses, unconstrained and
     `AlignTop`, so the two panes close the same way.
  4. **Play · Reveal · Export hard against the left edge** of the media detail
     pane — the same missing margin, seen on the other side of the handle:
     `MediaDetailPane`'s layout had zero contents margins, so the ✕ crowded the
     window edge too. Now `sm` on both sides, top/bottom left at 0 so the title
     still lines up with the list's first row.

- [x] **Media was a second-class citizen: squashed thumbnails, duplicated photos,
  no video previews, no views** *(done — `feature/media-first-class`)*. Reported as
  "lunar photos are scaled improperly and the layout is weird". Four distinct causes,
  only one of which was the layout:
  1. **Aspect distortion.** The page built `QIcon(str(path))` against
     `setIconSize(160, 160)`. Measured on a real capture: the Moon's bounding box is
     `749x745` (aspect **1.005**) in the source and `111x62` (aspect **1.790**)
     through QIcon — vertically compressed by exactly 1920/1080. **It is
     format-dependent**, which is why it survived so long: the JPEG handler
     advertises `ScaledSize`, so Qt has it decode straight to the requested size and
     it obeys literally, ignoring aspect; PNG advertises no such support, so Qt loads
     full-size and scales with `KeepAspectRatio`. The identical call is correct for a
     PNG and wrong for a JPEG — and the Seestar writes JPEG. Now routed through
     `widgets.ThumbnailLoader` (off-thread, center-crop-then-scale, cached), with
     `tests/test_thumbnail_aspect.py` measuring the *subject's* roundness (asserting
     the pixmap is 160x160 would have **passed** on the broken code) and an AST scan
     banning `QIcon(<path>)` across `m110/ui`.
  2. **Every photo listed twice.** `ingest`'s media branch copied `_all_files()`,
     bypassing the `_thn.` filter every other path applies, and `media.scan()` had no
     filter either — so each shot appeared once full-size and once as its 296x532
     sidecar. Import now takes content files **plus** a video's `<stem>_thn.jpg`;
     that exception is load-bearing, since a blanket `_content_files()` switch would
     silently leave every future video with no thumbnail.
  3. **Ragged layout.** No `setGridSize`/`setUniformItemSizes`, so cells were sized
     by unelided 35-char filenames. Now the shared `image_grid` tile grid.
  4. **Hidden work.** The scan was shallow and gated each folder on its `_photo`/
     `_video` suffix, so `Video_Stacked_*.jpg`/`.fit` and an entire
     `ASIVideoStack_Output/` subtree were invisible. `media.list_media()` walks
     recursively and decides kind per file — the same lesson
     `ingest.scan_directory_plan` already learned.
  Media also gained List/Grid views (swapped into the Library's own view segment
  rather than parked elsewhere), a detail pane, video posters from the device
  sidecar (tiered resolver, so a frame-grab tier can slot in later), and
  **Tools → Clean up imported sidecars** (preview-then-confirm; `media.discard`
  recomputes the candidate set so a stale selection can never delete a live poster).

- [x] **Closing the Backup dialog mid-probe aborted the process (SIGABRT)**
  *(done — `fix/backup-destination`)*. Reported from a real run: hitting the exit
  button crashed with `Termination Reason: SIGNAL 6, Abort trap`. The stack named it
  exactly — `QThread::~QThread()` → `QObjectPrivate::deleteChildren()` →
  `QWidget::~QWidget()` → `QDialogWrapper::~QDialogWrapper()` — with thread 18
  (`_ProbeWorker`) still live. That is Qt's qFatal *"QThread: Destroyed while thread
  is still running"*, which calls `abort()`; it is **not** a catchable exception.
  **Mechanism:** `_ProbeWorker.probed` is emitted from *inside* `run()`, so the
  GUI-thread slot (`_on_probed`) executes while the worker is still finishing.
  `_finish_probe` dropped the reference there with a bare `deleteLater()` and no
  wait — leaving a **running QThread parented to the dialog with nobody holding it**.
  Closing the dialog then destroyed it mid-run. Worse, it defeated the guard:
  `_stop_probe` checks `is not None`, and the reference had already been cleared, so
  the teardown *looked* protected and did nothing. Reproduced deterministically with
  a slowed probe, then verified fixed.
  **The same bug was in three of four worker dialogs.** `export_dialog` had found and
  fixed it locally — its comment even spells out "fires from run() *as it returns*" —
  and `backup_dialog`, `restore_dialog` and `publish_dialog` all kept the unsafe copy.
  Now one `widgets.drain_worker(worker)` (wait → `deleteLater` → return None) is the
  single way any of them drops a worker, guarded by a test that greps every
  `_finish_*`/`_stop_*` method in all four for it — because the failure aborts the
  interpreter rather than failing an assertion, so the *shape* is what has to be
  asserted. Aggravated by `/Volumes/...` destinations, where the probe is slow enough
  for the race to be routine rather than rare.


- [x] **Controls were too heavy — a density pass measured against native macOS**
  *(done — `fix/ui-density`)*. Reported as "buttons and selectors have unnecessary
  padding… reduce the padding and/or the text size". Measured first, in a real cocoa
  app with the stylesheet toggled on and off (offscreen is Fusion and proves nothing),
  and **two thirds of the report turned out to be mis-aimed** — which is why measuring
  first mattered:
  - **Buttons and combos were already at or below native** — `QPushButton` 30px vs the
    platform's 32, `QComboBox` 30 vs 32, and 4–18px *narrower*. Shrinking them would
    have undershot macOS. **Left alone.**
  - **The body font is exactly the macOS system font** — 13.0pt, byte-identical to
    `QFontDatabase.systemFont(GeneralFont)`. **Not touched.** But the blanket
    `QWidget { font-size: 13px }` *was* overriding the two classes macOS deliberately
    draws smaller (`QToolButton` 10pt→13pt, `QHeaderView` 11pt→13pt) — so the text
    that really was oversized is in table headers and segmented controls, now
    restated at 11px.
  - The bloat was in four places, all now trimmed (styled → native): **text inputs**
    30→26 (21), **nav rail rows** 36→28 (17), **table rows** 27→23 (19), **headers**
    33→29 (21), **segmented buttons** 27→25 (22).

  The input `min-height` was **kept at 20px** and only the padding cut: `min-height`
  sizes the *content* box, so it is the anti-clipping guarantee itself, and trimming
  padding cannot narrow the text band. Both floors are now literals rather than
  `SPACE['xl'] - SPACE['xs']` — that expression let an unrelated spacing tweak move a
  clipping floor silently. `QComboBox` gets its own 24px floor so it stays button-height
  (a pop-up button is not a text field: macOS draws it at 32, not 21).
  Verified: **0 clipped controls** across the main window and all three dialogs.
  ⚠️ **The input change is a no-op under Fusion**, so the "more native" win is macOS-only;
  the table/header/rail changes apply everywhere but are unvalidated on Linux/Windows.

- [x] **Styled spin boxes had no stepper** *(done — same branch)*. Styling a spin box at
  all hands its whole rendering to the stylesheet, so the macOS chevrons degraded into
  two ~2px dots — and adding `::up-button`/`::down-button` rules without
  `::up-arrow`/`::down-arrow` made it *worse*, an empty compartment. Both halves now
  ship together (`theme/icons/chevron-{up,down}.svg`), guarded by a test. The colours are
  why the input rule exists at all (see the QDateEdit note in `qss.py`) — we can't have
  themed colours *and* the native stepper, since setting any property switches the widget
  over. One neutral grey serves both themes: QSS has no `currentColor`.

- [x] **The Backup dialog opened shorter than its own layout minimum** *(done — same
  branch)*. This, not the control padding, is what still looked broken after the
  clipping fix. `self.resize(560, 0)` ran at the *top* of `__init__`, before any widget
  existed, so the zero height clamped to the layout minimum *as it stood at that moment*
  — nothing. Measured: dialog 478px against a `heightForWidth(560)` of 536, leaving the
  group box 58px short and the three spin boxes **physically overlapping by 3px each**
  (6px once the async destination probe wrapped the status line to two lines). Now sized
  at the *end* of `__init__` from `max(sizeHint, heightForWidth)`. Row gaps measured
  −3/−3 → +4/+4.
  Also in that dialog: the three retention rows were independent `QHBoxLayout`s, so the
  fields sat at three different x with three different widths (48px spread) — now one
  `QGridLayout` with a shared label column, measured spread **0px**; and `min_free`'s
  hardcoded `setFixedWidth(90)` was 18px *below* its own sizeHint (it clipped at large
  values), replaced by one width derived from the widest of the three.

- [x] **Spin-box values clipped top-and-bottom in the Backup dialog**
  *(done — `fix/spinbox-text-crop`)*. Reported from the packaged app: the interval,
  keep-newest and min-free fields rendered "11 h" / "all" / "100" with the glyph tops
  and bottoms shaved off. **Root cause is the same asymmetry the buttons already
  fixed:** the QSS styles inputs with `padding: 4px 8px`, which sits *inside* the
  widget — and `QPushButton` and `QCheckBox` each carry an explicit `min-height`
  (the button rule's own comment says why: "a styled QPushButton in a tight layout
  (esp. on macOS) otherwise clips its text top-and-bottom"), while the inputs rule
  declared none. So when a layout squeezed, the inputs were the only thing that
  collapsed. Measured under the real macOS style: `sizeHint` **28**, actual height
  **16**, leaving the inner line edit **6px for a 16px font**.
  The trigger in this dialog is `self.resize(560, 0)` — asking for zero height before
  the layout exists, so Qt clamps against an incomplete minimum. Either fix alone
  resolves it (verified both ways); the **`min-height` on the inputs is the durable
  one**, because it protects every dialog rather than the one that happened to be
  squeezed. `publish_dialog.py` uses the same `resize(w, 0)` idiom and is worth
  keeping in mind. An app-wide sweep of every page + dialog found **3 clipped inputs
  before, 0 after**.

- [x] **"Automation & retention" rendered as "Automation  retention"**
  *(done — same branch)*. Qt reads a single `&` in a `QGroupBox` title as a **mnemonic
  marker**: it's consumed and the next character underlined. A literal ampersand must
  be written `&&`. Guarded by a source scan over `m110/ui/**` for lone ampersands in
  widget labels (`QGroupBox`/`QCheckBox`/`QPushButton`/`QLabel`/`QAction`/`setTitle`/
  `setText`), which also covers `&amp;`-style entities correctly — a widget walk would
  have missed labels behind dialogs a test doesn't construct.

- [ ] **The Backup dialog's retention fields don't line up.** Noticed while fixing the
  clipping above, not part of it. "…at most once every", "Keep newest" and "Keep at
  least" are three independent `QHBoxLayout`s, so their labels have different widths
  and the three input boxes start at three different x positions with three different
  widths. A `QFormLayout`/`QGridLayout` would align them. Cosmetic, uncontroversial,
  but a layout change rather than a fix — left for a deliberate pass.

- [x] **Buttons in table rows were clipped in both directions**
  *(done — `fix/table-row-buttons`)*. Reported against **Saved field guides**, where the
  row read `View | Revea | Delete` with the button tops shaved off, at every window size.
  **Root cause:** the app QSS pads table items (`QTableView::item { padding: 4px 8px }`),
  and Qt lays a cell **widget** out inside that padded rect — but `resizeColumnsToContents`
  measures *items* and skips cell widgets entirely, and the row height is sized for one line
  of text. Measured under the real macOS style: the column was 195px where the buttons
  needed 194 + 17 of inset, and the row 33px where they needed 30 + 9.
  **Fix:** `widgets.fit_cell_widgets(table, *cols)` — a sibling to `fit_table_height` —
  measures the cell widgets themselves and adds the padding, in the *same* `SPACE` tokens
  the stylesheet uses so the two can't drift (a test fails the build if they do). Two
  traps found while fixing it: the grid line eats another pixel, and the row height must be
  a **minimum section size**, because `fit_table_height` calls `resizeRowsToContents`, which
  re-measures from the items and silently undid a per-row height (the first attempt fixed
  the width and left the vertical clipping in place).
  **This was app-wide, not one page.** The Import holding area had hit the same bug
  earlier (#65, *Assign* clipped to *ssig*) and papered over it with hand-tuned widths
  150/130/210 — which fixed that one row, never addressed the row *height*, and was itself
  **3px short** (the cluster needs 213). Both preview tables' remap combos (`ingest_dialog`,
  `import_page`) were vertically clipped too and are now measured. The two holding pickers
  keep an explicit **minimum** width, since the Object combo is editable and wants typing
  room the content can't imply — the intent the old magic numbers carried silently.
  *Open follow-up:* whether a three-button cluster is the right affordance for the guides
  list at all — see the next item.

- [x] **Per-row action buttons → a context menu, for the guides list**
  *(done — same branch)*. The **Saved field guides** row carried `View · Reveal · Delete`
  as three equal buttons. **View duplicated** the row's existing double-click; **Delete was
  styled identically to the benign actions** a few pixels away (there *is* a confirm
  dialog, so the cost was annoyance, not data loss); and it was the odd one out — the
  Library, Processing queue and detail gallery all expose per-row actions through
  `widgets.connect_context_menu`, while the cluster spent ~210px of every row on actions
  that apply to one row at a time (the minimal-chrome rule in [`UI_ROADMAP.md`](UI_ROADMAP.md)).
  Now: double-click opens, right-click gives View / Reveal / Delete… with the destructive
  one behind a separator, and a one-line caption under the table says so — the pane is
  visited rarely enough that relying on right-click-by-convention would have hidden it.
  Split into `_guide_row_at` + an exec-free `_guide_menu` builder, mirroring
  `pages/catalog._object_menu`, because a modal exec can't run headless and PySide6's
  `QMenu.exec` can't be monkeypatched — so the row resolution and the menu contents are
  testable. **Deliberately not applied to the Import holding area:** `Assign` is the
  *primary* action performed on row after row in a triage pass, and burying it in a menu
  would make that flow slower. If anything changes there, `Discard` is the one to demote.

## Open questions

- *(None open.* The royalty-free-images question is **answered** — the decision
  (CDS hips2fits survey cutouts + curated CC-BY heroes; 8-bit sRGB JPEG specs; a
  reference-image tier + attribution) is captured in [`DATA_MODEL.md`](DATA_MODEL.md)
  "Reference images for uncaptured objects" and scheduled as a **UI Phase 2** item in
  [`UI_ROADMAP.md`](UI_ROADMAP.md).)*
