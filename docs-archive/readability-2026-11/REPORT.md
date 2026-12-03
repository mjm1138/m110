# M110 — Readability Audit

*Point-in-time review, **2026-11-28**, against `main` at `914dae4` (just after
v1.0.0-beta.1). Rubric: [`RUBRIC.md`](RUBRIC.md) (copied verbatim from the
operator's `readability-audit-rubric.md`). Findings are for **after beta**: the 1.0
code freeze is on and nothing here was changed. Machine-readable copy:
[`findings.json`](findings.json). Companion to
[`../SECURITY_ASSESSMENT.md`](../SECURITY_ASSESSMENT.md), which this audit
cross-references and found to have drifted (R-X-12).*

**Totals:** 130 findings: 1 Critical · 4 High ·
58 Medium · 65 Low · 2 Info (severities after verification).

---

## 7.1 Summary

M110 is readable code at the line level. Rationale comments sit next to what they
explain, the one writer per subsystem is named and gated, and the riskiest engine
logic has broad tests named as specifications. The main readability risk is
**prose that has drifted from the code and is trusted because it is usually
right**. Docstrings, guard comments, DATA_MODEL.md and SECURITY_ASSESSMENT.md now
promise containment, cancellation, atomicity or "read-only" in places where the code
no longer delivers it (D8 scored 1 in five of seven slices).

The second risk is a recurring **fail-open tolerance idiom**: readers that turn
"unreadable" into "empty/absent" sit in front of writers and deleters. Its worst
cases are verified and destructive. The backup GC sweeps objects whenever a
manifest read fails (Critical). A newline in a goal reason makes `integration_goals.toml`
parse as empty, and the next save makes that permanent (High). A torn
`settings.json` read becomes `{}`, and the next save wipes every setting (Medium,
cross-cutting). Three more verified Highs are a cleanup `rmtree` that skips the
containment rule its sibling documents (`m110-stack` on a loose folder), publish
treating any user-chosen folder as its own to sweep and force-push, and a
`stop_probes()` that blocks the GUI instead of stopping anything.

**Single highest-value improvement:** make *unreadable* distinct from *absent* in
every reader whose result feeds a writer or a delete. The GC mark phase, the TOML
stores (goals, pins, integration goals, library), `settings.json` and the S3 read
path would read strictly and refuse to proceed, instead of starting from `{}`.
Pair it with one shared TOML string encoder. That one idiom change closes the
Critical, one High and about six Mediums, and removes the pattern LLM editors keep
copying.

Several findings are behaviour bugs surfaced through misleading names or docs,
not just comprehension costs: the Critical, the Highs, the sexagesimal sign error
(R-INGEST-3) and the 60″ formatter (R-UI-SHELL-3). Triage them as bugs.

## How this audit was run

Rubric §6, fanned out as a 10-agent workflow (≈2.35M subagent tokens, ~31 min):

1. **Map + unit review (Passes 1, 2, 4).** Seven independent reviewers, one slice
   each, read the rubric, CLAUDE.md, DONE.md's engineering reference (grep by module
   before calling a design a misread), SECURITY_ASSESSMENT.md, and the slice's
   tests. Each reviewer tried to refute its own High/Critical candidates before
   reporting.
2. **Cross-cutting (Pass 3).** One reviewer got the seven summaries, maps, leads and
   finding titles. It then read code across `m110/` for D9 (dialect), D11 (the MCP
   surface) and D12 (security visibility, against SECURITY_ASSESSMENT.md).
3. **Fresh verification (§0 "Verify before acting").** Two new reviewers, who had not
   seen the report, re-checked every High/Critical claim at its cited location and
   looked for the guard, test or documented convention that would refute it.
   Results: **14 checked → 5 confirmed, 9 downgraded to Medium, 0 refuted.**

Medium/Low/Info findings are single-reviewer (self-refuted only); treat them as
hypotheses with the confidence each states. IDs are the reviewers' own (prefix =
slice) and are kept stable so they trace to the workflow journal. Coverage: every
reviewer read its slice **in full**. Exceptions: `publish/templates/*` was not read,
and the UI slices skimmed a few small modules (see each slice's map).

### Verification of High/Critical claims

| ID | Reviewer | Verified | Verdict |
|---|---|---|---|
| R-BACKUP-PUBLISH-1 | Critical | **Critical** | confirmed |
| R-BACKUP-PUBLISH-2 | High | **High** | confirmed |
| R-LIBRARY-01 | High | **High** | confirmed |
| R-PROCESSING-1 | High | **High** | confirmed |
| R-UI-DIALOGS-01 | High | **High** | confirmed |
| R-BACKUP-PUBLISH-3 | High | **Medium** | downgraded |
| R-BACKUP-PUBLISH-4 | High | **Medium** | downgraded |
| R-INGEST-1 | High | **Medium** | downgraded |
| R-INGEST-2 | High | **Medium** | downgraded |
| R-LIBRARY-02 | High | **Medium** | downgraded |
| R-UI-DIALOGS-02 | High | **Medium** | downgraded |
| R-UI-SHELL-1 | High | **Medium** | downgraded |
| R-X-1 | High | **Medium** | downgraded |
| R-X-2 | High | **Medium** | downgraded |

---

## 7.3 Scorecard

Overall scores are per dimension across all slices. D9, D11 and D12 come from the cross-cutting pass; the rest are the median of the slice scores, adjusted where noted in the reason.

| Dimension | Score | Key reason |
|---|---|---|
| D1 Locality | **2** | Rich in-code rationale. But key invariants (the device key, the `_safe_segment` rule, the drain-worker rule) are spread across modules or live only in DONE.md. |
| D2 Explicit state | **1** | Fail-open readers in front of writers (backup GC, TOML stores, settings.json). Hidden I/O behind query-like names (`rederive` 'instant', the cloud due-check, the `load_library` self-heal from 'read-only' MCP tools). Worker teardown that doesn't stop anything. |
| D3 Naming | **2** | Mostly honest. Misleading cases are concentrated: `stop_probes` (blocks), `img_hash` (mtime+size), `PrepJob.filt` (two meanings), session `date` read as a night label, `telescop` params carrying device keys. |
| D4 Types and contracts | **2** | Dataclasses at the backup/plan seams, validation at the ingest path boundary. But header facts, op kinds, statuses and proposal payloads are untyped dicts and strings, and MCP schema bounds are declared but not enforced (engine slices scored 1). |
| D5 Verification surface | **2** | ~2200 behaviour-named tests cover the risky core. Gaps sit exactly at the confirmed defects: an unreadable GC manifest, control characters in TOML, `m110-stack` on a loose folder, sexagesimal boundaries. Rule-guard tests scan hard-coded file lists. |
| D6 Modularity | **2** | Real layering (Qt-free engine; the MCP server and UI share one domain layer). Private helpers (`_safe_segment`, `_child_env`, `_open_image`) are imported across modules as security choke points. `IngestDialog` is dead but still tested. |
| D7 Control flow | **2** | Linear dispatch and guard clauses dominate. `_classify_raw_dir` and the stacking phases are dense but traceable. |
| D8 Comment accuracy | **1** | Abundant 'why' prose, but confidently false in recurring places: containment, cancellation, 'instant', 'content-based', 'destination-first', port-era module headers, and SECURITY_ASSESSMENT.md (10+ contradictions). |
| D9 Consistency | **1** | Six identical TOML quoters, five name sanitizers, four containment idioms, four worker-teardown variants, three cancel conventions, three MCP error shapes, `LibraryParseError` handled ~4 ways, `print()` vs logging. |
| D10 Opaque code | **2** | Astronomy math and thresholds are named, sourced and tested (planning, calibration). But the coordinate parsing/formatting is duplicated and wrong at the edges (Dec sign, 60″), and author-store constants ship unexplained. |
| D11 LLM-facing interfaces | **2** | Strong base: enumeration-resolved IDs, path scrubbing, a create-only outbox, honest side-effect wording. Gaps: unenforced schema bounds, inconsistent proposal validation, a model `target` joined into a path, three error shapes, a `how_to_run` that resolves differently from the tool. |
| D12 Security visibility | **1** | Code-level choke points are visible (the F1 guard, outbox resolve-then-check, keyring, argv-only subprocess). But the main reading artifact (SECURITY_ASSESSMENT.md) contradicts the code, publish owns no folder it deletes from, and restore joins manifest paths without containment. |

**Per-slice scores** (slice reviewers; D9/D11/D12 per slice are informational)

| Slice | D1 | D2 | D3 | D4 | D5 | D6 | D7 | D8 | D10 |
|---|---|---|---|---|---|---|---|---|---|
| ingest | 2 | 2 | 2 | 1 | 2 | 2 | 2 | 1 | 2 |
| processing | 2 | 1 | 2 | 2 | 2 | 2 | 2 | 1 | 2 |
| library | 2 | 1 | 2 | 1 | 2 | 2 | 2 | 1 | 2 |
| assistant-planning | 2 | 2 | 2 | 1 | 2 | 3 | 2 | 1 | 3 |
| backup-publish | 2 | 1 | 2 | 2 | 2 | 2 | 2 | 1 | 3 |
| ui-shell | 2 | 1 | 2 | 2 | 2 | 2 | 2 | 2 | 3 |
| ui-dialogs | 2 | 1 | 2 | 2 | 2 | 2 | 3 | 2 | 3 |

## Themes (for triage)

1. **Fail-open readers feeding writers.** `read_manifest` → GC (R-BACKUP-PUBLISH-1).
   The tolerant TOML loads plus whole-file rewrites (R-LIBRARY-01, R-X-9, R-X-10).
   `settings.json` (R-X-1). `LibraryParseError` downgraded to an empty library
   (R-X-5, R-UI-SHELL-5). S3 `_read_error` → `KeyError` → "skipped" (R-BACKUP-PUBLISH-5/6).
   *One fix pattern:* strict readers in write paths, plus one TOML encoder.
2. **Containment promised in prose, not enforced in code.** The final `process/`
   rmtree (R-PROCESSING-1), the publish output folder (R-BACKUP-PUBLISH-2), restore
   paths (R-BACKUP-PUBLISH-8), the model `target` in the stacking tools (R-X-3), and
   cwd-first name resolution in `m110-stack` (R-X-2).
3. **Project rules enforced on hard-coded subsets.** The drain-worker,
   `_child_env`, Qt-free and assistant read-only guard tests each scan a fixed list,
   and the code outside each list already breaks the rule (R-X-6, R-UI-SHELL-1,
   R-UI-DIALOGS-02). *Fix:* make the guards discover files.
4. **Drifted docs of record.** SECURITY_ASSESSMENT.md (R-X-12, R-PROCESSING-6),
   DATA_MODEL.md's session date (R-INGEST-1), port-era module headers (R-LIBRARY-07),
   and the assistant write contract described five ways (R-ASSISTANT-PLANNING-3).
   *Fix:* a SECURITY_ASSESSMENT refresh after beta, before 1.0.
5. **Copy-drift duplicates.** Sexagesimal formatters (R-UI-SHELL-3, R-UI-DIALOGS-07),
   two `drizzle_for` functions (R-PROCESSING-4), two designation indexes
   (R-LIBRARY-03), and per-dialog worker boilerplate.

---

## 7.2 Module map

### Ingest, capture facts, calibration, store config (`ingest`)

*Files:* m110/ingest.py, m110/scan_sessions.py, m110/capture_profiles.py, m110/devices.py, m110/calibration.py, m110/config.py, m110/migrate.py

*Reviewer summary:* This slice is mostly readable. The comments are dense and the design notes are honest, the security backstop is visible (`_safe_segment` plus the `apply_ops` containment guard), and the risky code has broad fixture tests. The main risk is prose that is now false and gets heavy weight. Four places (a scan_sessions comment, DATA_MODEL.md, a build_derived docstring and a test docstring) say a session's `date` is an "observing night label". The code actually stores the local calendar date, or the UTC date on the DATE-OBS fallback. Similarly, `apply_ops` is documented as content-aware on collisions, but the planner has already dropped every file whose name exists in the store. Docstrings in devices.py and config.py also still say the device key is TELESCOP, which stopped being true with the capture profiles. Two untested pieces of logic are wrong or surprising: `_parse_sexagesimal` returns negative declinations wrong by up to 1 degree, and a light with IMAGETYP but no OBJECT creates a target named after any folder, despite a docstring saying this only happens for catalog-named folders. Header-fact dicts are untyped and parsed three different ways. The highest-value fix is cheap: make the session-date and collision docs match the code, adding a test that pins each actual behaviour. Then fix the sexagesimal sign and add a size check at plan time.

- **Purpose:** Bring captures into the store and record what they are. ingest.py plans read-only imports from any folder, a Seestar or the Inbox, then writes through one gated writer (apply_ops). scan_sessions.py turns Images/<target>/lights/ into sessions.jsonl. capture_profiles.py/devices.py answer which software and which telescope from header cards. calibration.py matches device-library masters to lights, infers on-device Seestar darks, and builds derived/devices.json. config.py resolves the data root and holds the path helpers and the sandbox registry. migrate.py reshapes older stores in place.
- **Entry points:** ingest: scan_directory_plan / scan_source_plan / scan_seestar_plan / scan_staging_plan, group_ops, annotate_pointing, retarget, assign, scan_holding, identify_holding/annotate_holding, discard_holding (destructive), apply_ops (the only writer), plan_lights_cleanup, add_alias. scan_sessions: scan(checkpoint), write_jsonl, folder_to_slugs, undecorated_name. calibration: match_for_target / match_for_facts / match_masters, library, library_fingerprint, calibration_key, target_facts, applied_dark(s), split_runs, device_rollup. capture_profiles: profile_for, device_key, darks_applied, filter_name, object_name, facts. devices: folder_name, preset_key, darks_applied_on_device, load_registry/save_device, label. config: ensure_data_root, set_data_root, get/save_setting, the *_dir helpers, find_seestar_myworks. migrate: migrate_store, migrate_restored.
- **State and owners:** config module globals (DATA_ROOT, IMAGES_DIR, ... rebound by _apply/set_data_root; owned by config). ~/.m110/settings.json (config.save_setting, not atomic). Per-store files: ingest_aliases.toml (ingest.add_alias), devices.toml (devices._write_registry), library.toml (migrate._remove_library_blocks edits it line by line), .store_version (written by both migrate._run_steps and config.ensure_data_root), derived/session_headers.json (scan_sessions._HeaderCache), derived/master_stats.json (calibration.device_rollup). Process-lifetime caches: calibration._FACTS_CACHE/_LIBRARY_CACHE (keyed on stat), ingest._sniff_capture lru_cache (keyed on path only).
- **Trust boundaries:** FITS headers from device or user files: OBJECT, TELESCOP, INSTRUME, IMAGETYP, FILTER, RA/DEC/OBJCTRA/OBJCTDEC, DATE-*, read via astropy fits.getheader in at least 7 places (ingest.frame_info, ingest._sniff_capture, calibration._read_frame_facts, scan_sessions._session_key/_read_date_obs/_read_eqmode/_read_capture_facts). Folder and file names from mounted volumes or any chosen folder. User-editable TOML (aliases, devices, library). OBJECT/TELESCOP/folder names become path segments through ingest._safe_segment, with apply_ops' resolve()-containment check as the backstop (SECURITY_ASSESSMENT F1). calibration.library re-applies _safe_segment on read. discard_holding has its own Inbox containment check.
- **Dependencies:** Outward: catalog (load_library/load_reference/load_coords/slug_for_designation), hints, media, roundtrip (migrate._merge_keep_both), build_derived.session_device (calibration.device_rollup), processing (config._seed_archive_retention), planning_config.DEVICE_PRESETS (devices), astropy, numpy. Inward: refresh (scan), siril/stacking (calibration, _safe_segment), ui import pages (ingest), build_derived (calibration rollup). Notable edges: calibration -> ingest private helpers (_normalize_imagetyp, _safe_segment); siril -> ingest._safe_segment; ingest <-> scan_sessions via local imports; migrate -> catalog/scan_sessions/roundtrip via local imports (config imports migrate).
- **Could not determine:** Whether Seestar sub filenames carry a per-sub timestamp. I inferred they do from calibration.applied_darks/split_runs and scan_sessions._session_bounds, but did not confirm it against device files. Which real devices write OBJCTRA/OBJCTDEC without numeric RA/DEC; that sets how far the sexagesimal bug reaches. Whether a QThread worker hit by SystemExit leaves the UI hung. How often non-Seestar devices reuse sub filenames across sessions.
- **Coverage:** Read fully: m110/ingest.py (all 1828 lines), m110/calibration.py (all), m110/capture_profiles.py, m110/devices.py, m110/config.py, m110/scan_sessions.py, m110/migrate.py. Context checked: the RUBRIC; DONE.md sections on 6a/6b, raw calibration frames, sessions/DATE-LOC and pre_new_start; DATA_MODEL.md's session-date note; SECURITY_ASSESSMENT F1 and the latent-path note; tests/test_ingest.py (collision tests, folder-routing tests), tests/test_ingest_nina.py names, tests/test_calibration.py raw-set test, tests/test_build_derived.py night-label test; ui/pages/import_page.py retarget guard; ui/main.py RefreshWorker except clauses; refresh.py's call to scan. I ran two read-only Python checks (_parse_sexagesimal outputs, _hold_names edge case). I did not read siril.py/stacking.py consumers of calibration facts, build_derived beyond grep hits, or catalog.py internals.

### Processing round-trips and stacking (`processing`)

*Files:* m110/stacking.py, m110/siril.py, m110/stackhammer.py, m110/roundtrip.py, m110/processing.py, m110/astrowizard.py, m110/launch.py

*Reviewer summary:* The processing slice is unusually well explained. Almost every non-obvious rule carries its reason and the measurement behind it in the code (the run marker, prune containment, the three-phase solve, directory-first classification), writers are labelled "THE WRITER", and the risky logic is mostly well tested. The main risk is prose that has drifted from the code. The worst case: `clear_scratch` documents a containment rule for deleting `process/`, but `_execute`'s cleanup after a successful run calls rmtree on `process/` with no guard. On a folder outside the store, `resolve_layout` makes the *parent* of the user's folder the working directory, so a user-owned `<parent>/process/` can be deleted. Four more defects are confirmed by running the code or tracing it. (1) The stack script in a "read-only" plan can unselect frames based on an earlier run's scratch. (2) `PrepJob.filt` means two things, so every single-job `next-steps.md` claims the filter was split. (3) Two `drizzle_for` functions disagree (pixfrac 0.7 vs 0.75), so a false "mosaic" warning fires for depths 300-500. (4) `calibration_for_stack`'s docstring says raw calibration sets are skipped, but the code builds masters from them. Several smaller docstrings are stale too (AstroWizard backup scope, the processing registry, the `--compress-quant` default). Highest-value fixes: guard the final `process/` delete the way `clear_scratch` does (or refuse folders outside the store), and always rebuild the stack script after phase 2.

- **Purpose:** The processing round-trips. Prepare per-tool sandboxes under Images/<target>/ (Siril: hardlinked lights, matched calibration, Naztronomy preset, job split, calibration manifest; AstroWizard/StackingWizard: a lights link tree plus the handed-off master). Detect and import finished output back into stacks/ and finished/, archiving and pruning the sandbox. Launch external tools. Run headless stacking with Siril (m110-stack) or Stackhammer.
- **Entry points:** processing.run_autoprep/prepare_missing/rematch_calibration/reconcile_rejected (refresh and ingest hooks). siril.plan_prep/apply_prep/apply_preset_choices/plan_rematch/apply_rematch/prune_rejected/scan_finished/apply_import/working_dirs. astrowizard.autoprep/scan_finished/apply_import/working_dirs. roundtrip.* (shared import/archive/run guard). launch.launch_processing/launch_with_file/find_app. stacking.main (m110-stack console script), build_plan (also used by the assistant's plan_stack), handoff_candidates/apply_handoff. stackhammer.cli/build_plan/execute/write_preset.
- **State and owners:** All state is on disk under the store. Sandboxes: siril/[<job>/]{lights,darks,flats,biases,presets,process,archive}, plus .m110_jobs.json, .m110_calibration.json, next-steps.md and .m110_declined_preset.json. astrowizard/{lights,archive}, the handoff plus its .src.json sidecar. The run marker .m110-stack.running is written by m110-stack in the job dir (pid/host/phase) and removed by readers when stale. Settings (processing_workflows map, processing_archive_keep, external_app_paths) live via config.get_setting in ~/.m110/settings.json. The registry of sandbox names and linked inputs is config.SANDBOX_LINKED_INPUTS/SANDBOX_SCRATCH. No in-memory shared state beyond the module-level WORKFLOWS/_TOOLS registries.
- **Trust boundaries:** FITS headers (FILTER, used as a job folder name and validated by _FILTER_TOKEN_RE; EXPTIME/GAIN/etc. via calibration.frame_facts; HISTORY for _is_stretched). Light and calibration filenames (Seestar filter regex, formatted into Siril scripts). Siril stdout and logs (heuristic parsing: solve tally, error lines, FWHM). Stackhammer --json output (schema-gated, .get everywhere). Paths read from Siril's support dir (STACKHAMMER_BINARY line in a script, stackhammer_script.json) and the external_app_paths override, which choose which binary is executed. User and CLI input to resolve_input/--set. JSON sidecars (.m110_jobs.json tokens validated; manifest version-gated).
- **Dependencies:** Outward: config (paths, registries, settings), calibration (header facts, master matching, Seestar dark rule), capture_profiles, devices, hints (finished/intermediate vocabulary), objects (hero frontmatter), ingest._safe_segment, numpy, astropy (lazy), subprocess. Inward: UI (import dialog, Processing page, detail pane, widgets.target_working_dirs), refresh/ingest (autoprep, rematch, prune), build_derived (has_unimported_output), assistant tools (plan_stack, plan_stackhammer, presets), backup.scope (via the config registries). Internal: astrowizard and siril are thin roundtrip consumers; stacking imports siril; stackhammer imports stacking, siril, launch and roundtrip lazily.
- **Could not determine:** Whether any GUI path invokes m110-stack on a folder outside the store (only the CLI accepts arbitrary paths, as far as I saw). How calibration.frame_facts and target_facts cache, and whether they write (outside the slice). The exact contents of hints' default vocabulary, which decides whether raw calibration frames inside siril/darks could ever classify as output. Whether the Windows _pid_alive branch has ever run.
- **Coverage:** Read fully, every line: m110/roundtrip.py (752), m110/processing.py (235), m110/astrowizard.py (272), m110/launch.py (375), m110/siril.py (1386), m110/stackhammer.py (974), m110/stacking.py (2670). Context consulted: RUBRIC.md in full. DONE.md engineering-reference rows for roundtrip and stacking (grep). config.py SANDBOX_LINKED_INPUTS/SANDBOX_SCRATCH/is_fits_file. SECURITY_ASSESSMENT.md header and §2.2/§2.4 headings. assistant/tools/stacking.py _resolve_dir. Targeted greps of tests/ for coverage of each risky symbol (test_stacking, test_mixed_capture, test_siril, test_rematch, test_stackhammer, test_stack_in_progress). Reproduced read-only in a scratch data root by calling pure functions: siril._next_steps_md on a one-job plan (R-PROCESSING-3) and stacking.check_preset against siril.default_preset(400) (R-PROCESSING-4). No repo files were modified. Not read: calibration.py, hints.py, the UI callers beyond greps, tests in full.

### Library, derived rollups, goals, images, misc engine (`library`)

*Files:* m110/catalog.py, m110/build_derived.py, m110/derived.py, m110/integration_goals.py, m110/goals.py, m110/pins.py, m110/objects.py, m110/refresh.py, m110/build_images.py, m110/media.py, m110/hints.py, m110/webexport.py, m110/updates.py, m110/running_app.py, m110/logsetup.py

*Reviewer summary:* This slice is mostly readable. Its long docstrings carry real rationale next to the code, and the riskiest logic (stack-metadata selection, the capture-date split, processing status, goal resolution, Simbad fallback) has good behavioural tests. The biggest risks come from TOML persistence and claims that are no longer true. integration_goals.toml (and goals/pins) is written by hand-rolled `_q` quoters that do not escape newlines, but read by loaders that treat a malformed file as empty. A goal reason containing a newline, which the MCP `propose_integration_goal` path allows, therefore silently drops every goal, and the next save makes the loss permanent. Several docstrings are false in ways callers rely on. `refresh.rederive()` says "instant" yet runs the full ~6 s derive (sandbox byte-compares) on the UI thread. `img_hash` is called "content-based" but hashes only mtime and size. The refresh, derived and build_derived module headers still describe the port era. Two near-identically named designation indexes normalise differently, so typing "M 31" in Add object makes a stub "m-31" while the scanner resolves it to m31. The highest-value fix is one shared TOML-string encoder that escapes control characters, plus writers that refuse to overwrite a file they could not parse.

- **Purpose:** The Library and its derived state. catalog.py reads and writes library.toml, reads the bundled reference and catalogs, resolves designations and does Simbad enrichment. build_derived.py joins the Library with sessions into totals/summary/processing/goals/devices JSON, and derived.py reads those back. integration_goals, goals and pins hold per-store preference TOMLs. objects.py handles journal markdown and frontmatter. build_images.py makes thumbnails, heroes and images.json. Smaller pieces: refresh orchestration (refresh.py), the Media/ listing (media.py), filename hints (hints.py), export for sharing (webexport.py), the update check (updates.py), the running-app record (running_app.py) and logging (logsetup.py).
- **Entry points:** refresh.run_refresh / rederive (the UI RefreshWorker; rederive is also called directly on the UI thread from detail.py:658, overview.py:634 and devices.py:571), build_derived.compute/write/main (also assistant/apply.py:220). Catalog writers: add_captured_objects, prune_superseded_stubs, add_library_entry, remove_*, set_publish_flag, fill_*/enrich_online, resolve_new_object (Add-object dialog). integration_goals.set_goal/clear_goal (UI + assistant apply). goals.set_active_goals/create/edit/delete/set_goal_scope. pins.set_state. objects.write_journal/set_frontmatter_*/set_curation. build_images.render_images/rebuild_hero. media.list_media/poster_for/discard. webexport.export_for_sharing. updates.check. running_app.record/stacker/shell_command. logsetup.setup_logging.
- **State and owners:** Per-store files under .m110_internal_data: library.toml (catalog.py owns it: _append_library_entries for appends, _write_library for whole-file rewrites, and load_library also writes when it self-heals). integration_goals.toml, goals.toml and pins.toml are each owned by their module's `_write`, as whole-file rewrites built on tolerant loads. derived/*.json is written by build_derived.write and build_images.render_images. renders/ and renders/hero/*.jpg + .src sidecars are owned by build_images; renders/media by media. Objects/<id>/journal.md is owned by objects.write_journal. Outside the store: ~/.m110/settings.json (hints, updates prefs via config), running.json, logs/. Module-level caches: catalog._designations (never invalidated; bundled data). Process-global mutations: socket.setdefaulttimeout (catalog), PIL Image.MAX_IMAGE_PIXELS (build_images), PIL ImageFile.MAXBLOCK (webexport).
- **Trust boundaries:** Files with FITS headers (build_derived.read_latest_stack_metadata, build_images._open_image), raster/TIFF decode (Pillow/tifffile, with a decompression-bomb cap), user-editable library.toml and the other preference TOMLs, journal markdown, folder names under Images/ (they become slugs, library ids and network lookup strings), Simbad/Sesame responses (catalog._simbad_row_to_entry, _simbad_coords), the GitHub releases JSON (updates._parse_releases), running.json (pid/argv read back and shown to the assistant), and assistant-proposed payloads that reach integration_goals.set_goal via apply.py.
- **Dependencies:** Inward (callers): ui/* (detail, overview, devices, catalog page, media page, export dialog), assistant tools + apply, publish/, prioritize. Outward: config (paths, settings, is_fits_file/is_hidden_name), scan_sessions (slugify, folder_to_slugs, undecorated_name), devices, planning_config.DEVICE_PRESETS, processing.workflows_with_output → roundtrip byte-compares, calibration.device_rollup, astropy (fits, SkyCoord.from_name), astroquery (optional), Pillow, tifffile, numpy, packaging, urllib. logsetup imports m110.ui.about_dialog (engine→UI).
- **Could not determine:** I did not measure rederive's real cost; the ~6 s figure comes from DONE.md's measurement of the full derive on a 340 GB store. I did not check whether QLineEdit-based UI paths (custom goal names, hero captions, device nicknames) can carry a newline into the TOML writers, or whether the proposal card shows control characters in an assistant-proposed reason before apply. I also did not check how the UI opens the update URL taken from the network.
- **Coverage:** Read fully: m110/build_derived.py, m110/catalog.py, m110/refresh.py, m110/derived.py, m110/integration_goals.py, m110/goals.py, m110/pins.py, m110/objects.py, m110/build_images.py, m110/media.py, m110/hints.py, m110/webexport.py, m110/updates.py, m110/running_app.py, m110/logsetup.py (all 15 files, every line). Read supporting code: processing.workflows_with_output, roundtrip.has_unimported_output, scan_sessions.slugify, assistant/apply.py goal paths, assistant/tools/proposing.py propose_integration_goal, ui/detail.py, ui/pages/overview.py and ui/pages/devices.py rederive call sites, ui/about_dialog.py imports, ui/add_object_dialog.py resolve calls, and config RENDERS_DIR/MEDIA_RENDERS_DIR. Checked DONE.md (engineering reference rows for catalog, build_images, refresh, assistant; the Library/refresh and quit-cancel sections), SECURITY_ASSESSMENT.md (§2.1, F1-F9 headings, F9) and DATA_MODEL.md (goals row). Tests: grep-level coverage census for the risky symbols, plus test_add_object.py resolve tests and test_build_derived.py test names. Verified dynamically (read-only, in-memory): the TOML newline failure of the `_q` output, and resolve_new_object vs slug_for_designation on spaced designations against the bundled seed (no writes, online=False). No pytest runs, no file changes.

### MCP assistant and the planning engine it exposes (`assistant-planning`)

*Files:* m110/assistant/** (all files), m110/planning.py, m110/planning_config.py, m110/prioritize.py, m110/fieldguide.py, m110/horizon.py, m110/glow.py, m110/skymap.py

*Reviewer summary:* This slice reads well overall. The MCP layer has a clean shape: registry (provider-neutral), mcp_server (the only module that imports MCP), outbox (the one writer, create-only), and apply (app-side only and unreachable from the server). The planning engine documents its own rationale: named, sourced constants, measured performance notes and bug references, and it is well tested. The main risk is contracts stated in prose that the code no longer honours. (1) Tool input schemas declare bounds that `registry._validate` never enforces: number min/max, exclusiveMinimum, nested additionalProperties. As a result a proposal can preview one thing and apply another. (2) The "the assistant only writes to the outbox / tools are read-only" story is told about five different ways, and the opt-in direct-save path contradicts the user-facing disclosure and skips the outbox quotas. (3) Several docstrings contradict the code: `observability` returns the sentinel `nights_to_close` = horizon_days, not None, when a target never closes in the look-ahead; `night_track` measures moon separation at the start time, not at transit. (4) Proposal drift detection keys on the `totals.json` mtime, which every window-focus auto-sync rewrites, so nearly every proposal reports drift. The single most valuable fix is to make `_validate` enforce the keywords the schemas already use, or have a test reject any schema keyword it does not implement, with a regression test for `propose_integration_goal(minutes=0)`.

- **Purpose:** m110/assistant/: a provider-neutral tool registry over the engine, served over stdio MCP, for an external LLM client. Tools are read/plan-only, plus create-only staging in an outbox. App-side `apply.py` turns staged proposals and artifacts into real writes after the user confirms. planning/prioritize/fieldguide/horizon/glow/skymap: the planning engine the tools expose. It covers twilight, moon and observability (astropy, imported lazily), a deterministic ranker over cached contexts, a pure night sequencer, Markdown field guides, horizon and light-dome masks, and sky-chart config for uranometria.
- **Entry points:** MCP: `mcp_server.main` (console script m110-mcp; frozen launcher packaging/common/m110_mcp_launch.py) → `registry.call_with_media` → the 19 `@register` tools in assistant/tools/*.py. Prompts/resources come from assistant/skills/*/SKILL.md. App side: `ui/assistant_review.py` calls `apply.repreview`, `check_drift`, `apply_proposal` and `accept_artifact`. `ui/preferences.py` calls client_config (writes Claude Desktop config). Engine: `planning.plan_night`, `sequence_plan`, `observability` and `night_track`; `prioritize.rank`, `rank_for_active`, `build_contexts` and `refresh_prioritized` (Planning page worker); `fieldguide.render_markdown`, `save` and `list_guides`; `glow.compute_site_glow` and `write_glow_masks`; `skymap.render`.
- **State and owners:** The registry `_TOOLS` is a module-global dict filled by importing assistant.tools as a side effect. The outbox lives at config.ASSISTANT_OUTBOX: proposal JSON envelopes plus .md artifacts, owned by outbox.py and read back by apply.py and the UI. Ranking contexts are cached in derived/prioritized.json (written by prioritize.write_contexts on the Planning page, read by every tool). Weights, strategy, active site, active device and assistant_direct_save live in ~/.m110/settings.json via config.get_setting. Site profiles are .m110_internal_data/profiles/*.toml plus .hrz masks. `_twilight_cached` is an lru_cache. mcp_server swaps sys.stdout for stderr at import time.
- **Trust boundaries:** (1) Model-supplied tool arguments go through registry._validate, a hand-rolled JSON-Schema subset, then into the tool bodies. Identifiers resolve by enumeration (gallery, list_guides, siril.working_dirs, list_profiles). (2) Proposal envelopes in the outbox are re-read by apply.py. `_preset_job_dir` treats them as untrusted; journal and pin payloads are trusted. (3) Library text, journal notes, FITS-derived values and Stackhammer reports go back to the model; serialize strips paths, and stacking._scrub cleans error strings. (4) User-edited TOML site profiles and .hrz masks are parsed by planning_config.load_site and horizon.load_mask. (5) A Nominatim HTTP response is parsed in geocode. (6) Claude Desktop's config JSON is read, merged and written by client_config.
- **Dependencies:** Outward: config, catalog, derived, objects, pins, goals, integration_goals, devices, build_images, webexport, stacking, stackhammer, siril, roundtrip, running_app, launch, build_derived, astropy (lazy), numpy, mcp/anyio (only in mcp_server), and uranometria (optional, skymap). Inward: ui/pages/planning.py, ui/assistant_review.py, ui/preferences.py, refresh.py (indirectly), and the skymap UI.
- **Could not determine:** Whether the UI caller handles `refresh_prioritized` returning [] differently from 'no targets'. The exact content of the SKILL.md procedures: not read, only the loader. Whether `objects.read_journal_text` handles a slug containing '/' (it is called with a capture-folder name via check_drift) without raising a non-OSError. Whether Siril or the Stackhammer window would ever read a preset written to Images/<t>/presets/ (the '..' case).
- **Coverage:** Read fully: every file under m110/assistant/ (__init__, registry, store, serialize, proposals, outbox, apply, mcp_server, vision, skills, client_config, and tools/: __init__, planning, ranking, guides, docs, proposing, saving, stacking, stackhammer, images, objects, library, overview, processing), plus m110/planning.py, m110/prioritize.py, m110/planning_config.py, m110/fieldguide.py, m110/horizon.py, m110/glow.py and m110/skymap.py. Context checked by targeted reads or greps: docs-archive/SECURITY_ASSESSMENT.md §2.4 and F9; DONE.md (planning.py module reference line 3499, sequencer tuning notes around 210-221, direct_save mention); integration_goals.set_goal, clear_goal, fraction and state; config.siril_dir and siril_job_dir; stackhammer.preset_path and write_preset; roundtrip.require_idle; build_derived.write; ui/main.py changeEvent; ui/assistant_review.py (apply flow); ui/pages/planning.py (nights_to_close display). Tests: test_assistant_registry.py (validation, read-only layers, sanctioned writes), test_assistant_apply.py (drift), test_assistant_stackhammer.py (envelope distrust), test_planning.py (observability), and test_planning_night.py (marginal, moon separation). I did not read the SKILL.md bodies, m110/objects.py, m110/stacking.py or m110/stackhammer.py beyond the cited functions, or the remaining planning/prioritize tests beyond grep hits.

### Backup and publishing (`backup-publish`)

*Files:* m110/backup/** and m110/publish/** (all files)

*Reviewer summary:* The backup and publishing engine is some of the best-documented code in M110. Module docstrings state the design invariants ("a manifest exists ⇒ every object it names exists", the 24h GC grace window, the two-format coexistence), and the tests are broad and named as specifications. The main readability risk is a recurring pattern of broad error swallowing in the pooled read and delete paths. `read_manifest`, `_verify_deep`, `delete_snapshot`, `LocalBackend.delete` and S3 `_read_error` all turn "unreadable" into "absent", "missing" or "skipped", so callers that read as fail-closed actually fail open. The worst case is `sweep_objects`: it marks from manifests through `read_manifest`, so a transient read failure deletes objects that only that snapshot references. Several docstrings describe a rule the code does not implement: `resolve_format` is preference-first, not destination-first; the cloud due-check does do network I/O; a damaged object is detected but not repaired. In publish, the output folder is assumed to belong to M110 but nothing checks that, even though the stale-file sweep deletes from it and the GitHub deploy pushes all of it. The single highest-value fix is to make the GC mark phase fail closed: read manifests with a strict reader and abort the sweep if any listed manifest cannot be parsed, with a test that injects one unreadable manifest.

- **Purpose:** backup/: dated snapshots of the data store to a user-chosen local folder or s3:// bucket, in two formats. Mirrored is hardlink-deduped full trees and the default. Pooled is content-addressed objects plus gzipped manifests. Also covers retention and object GC, restore (to a folder or into the store with a store-version gate), pre-flight probe, two settings slots (local/cloud) and the auto-backup schedule. publish/: renders a static website from derived rollups, Library and journals with selection and privacy filters, and optionally deploys the folder to a GitHub Pages branch via the system git.
- **Entry points:** m110.backup façade (__init__): create_snapshot (process-wide _RUN_LOCK), list_snapshots, verify, restore/preview_restore, restore_into_store, apply_retention, sweep_objects, probe_destination, load/save/update_slot, options_from_settings, due_for_auto_backup/due_for_scheduled_backup. Called from ui/backup_pane.py, ui/restore_dialog.py and ui/main.py (_maybe_auto_backup on a QTimer on the GUI thread). m110.publish.run_publish runs registered publishers (site.render, ghpages.render) in order; called from ui/publish_dialog.py. recovery.RESTORE_SCRIPT is a standalone stdlib script written into every pooled backup.
- **State and owners:** Settings in ~/.m110/settings.json: slots.SETTING_DESTINATIONS dict (whole-dict read-modify-write via update_slot), plus legacy flat keys that are read but never deleted. formats.create_snapshot writes the local slot's format as a side effect when a destination can't hardlink. The S3 secret is in the OS keyring (backends/s3.py). Hash cache is sqlite at APP_CONFIG_DIR/backup-hashes.sqlite3. On the destination: mirrored .m110-backup-manifest.json per snapshot plus .m110-backup-state.json; pooled objects/, snapshots/*.json.gz, state.json (summary cache, also carrying retention's last_gc), latest/ and the recovery files. Publish writes into options.output_dir (sweeps img/ and objects/, writes .nojekyll) and a temp git dir per deploy. The process-wide _RUN_LOCK lives in backup/__init__.
- **Trust boundaries:** 1) Snapshot manifests read back from a destination (local drive, SMB share, S3 bucket): their `files` keys become restore paths and their sha256s drive GC. 2) S3 responses and errors (botocore exceptions mapped in s3._read_error/_reason). 3) User-typed destination strings (parse_destination; the s3:/ mangling guard). 4) User-typed GitHub repo and branch passed to git argv (no shell, no `--` separator). 5) The publish output folder: user-chosen, then swept and pushed wholesale. 6) Journal markdown rendered into HTML (Jinja2 autoescape for templates; markdown output inserted as HTML).
- **Dependencies:** Inward: config (DATA_ROOT, APP_CONFIG_DIR, INTERNAL_DIRNAME, SANDBOX_* registries, get/save_setting, HERO_DIR, device-stack labels), migrate (STORE_VERSION, VERSION_FILE, migrate_restored), roundtrip.ARCHIVE_TS_RE, catalog, derived, objects, build_images, build_derived. Optional: boto3/botocore/keyring (s3 extra), jinja2/markdown (publish extra), system git. Outward: ui/backup_pane, ui/restore_dialog, ui/main (auto-backup), ui/publish_dialog; the assistant registry explicitly excludes these writers.
- **Could not determine:** Whether the threat model intends snapshot manifests on a shared or cloud destination to be trusted (SECURITY_ASSESSMENT's Restore row treats 'the snapshot manifest the user chose' as trusted, but §2.5 still describes the pre-package backup.py). Whether ui/main.py line 1392's call to _maybe_auto_backup is also on the GUI thread (the QTimer one at 364-368 is). The Jinja templates (templates/*.html/.css/.js) were not reviewed.
- **Coverage:** Read fully: every file in m110/backup/ (__init__, errors, options, destination, scope, hashcache, mirrored, pooled, recovery, retention, formats, storegate, probe, slots, schedule) and m110/backup/backends/ (__init__, base, local, memory, s3). Read fully in m110/publish/: __init__, errors, options, select, images, site, ghpages. Not read: publish/templates/* (HTML/CSS/JS). Context read selectively: ui/backup_pane.py 530-610, ui/restore_dialog.py 285-300, ui/publish_dialog.py 200-345, ui/main.py 355-372 and 1040-1090. Tests: tests/test_backup_pooled.py (resolve_format, lying-cache and verify tests plus the test list), tests/_fake_s3.py error shape, selected tests in test_backup_backends.py, test_backup_s3_client.py and test_backup_slots.py, plus test lists for test_backup_cloud/test_publish_*. Also grepped DONE.md's engineering reference for the backup/ and publish/ rows and read SECURITY_ASSESSMENT §2.1, §2.2 and §2.5. No code was executed.

### UI shell, pages, shared widgets, detail pane (`ui-shell`)

*Files:* m110/ui/main.py, m110/ui/sidebar.py, m110/ui/toolbar.py, m110/ui/undo.py, m110/ui/macos_chrome.py, m110/ui/widgets.py, m110/ui/detail.py, m110/ui/image_grid.py, m110/ui/catalog_board.py, m110/ui/pages/** (all files)

*Reviewer summary:* The UI shell slice reads well: rationale comments sit next to the code they explain, routing goes through one `PLACES` list, and the nested-event-loop rules (`defer`, `connect_context_menu`, `modal_loop_active`) are applied and tested. The worst risk is worker teardown. `widgets.drain_worker` exists because of a known SIGABRT, but main.py, import_page.py, planning.py and catalog.py still drop QThread references the unsafe way. The two Simbad enrichment workers have no quit guard at all. The source-scan test that enforces the rule only covers four dialogs, none of them in this slice. Smaller problems: a sidebar badge that double-counts, a sexagesimal formatter that can print 60″, a dead second copy of code after a `return` in `dark_gap_item`, and LibraryParseError handled three different ways. The most valuable fix is to send every worker drop in the slice through `drain_worker`, add the enrich workers to the quit guards, and widen the source-scan test to every file under m110/ui.

- **Purpose:** The PySide6 desktop shell: the main window (sidebar, header bar, page stack, menus, background sync/backup/update/enrich workers), eight place pages, shared table/thumbnail/launch helpers (widgets.py), the per-object inspector (detail.py), the justified tile grid and the catalog board.
- **Entry points:** main.main() builds QApplication and MainWindow. The user reaches pages through the Sidebar (page_selected), View menu Ctrl+1..8 and MainWindow.open_object(slug). Menu actions run MainWindow handlers. Page signals (open_object, dirty, pins_changed, goals_changed, devices_changed, imported, subtitle_changed) are wired centrally in MainWindow.__init__. Window focus (changeEvent) starts RefreshWorker. Hourly QTimer runs auto backup. Context menus go through widgets.connect_context_menu.
- **State and owners:** MainWindow owns the worker references (_worker, _backup_worker/_backup_queue, _update_worker, _enrich_worker, _pending_refresh) and the settings window. Each page owns caches it reloads from disk (CatalogPage._cat/_totals, DevicesPage._devices, ImportPage._groups/_holding_groups, PlanningPage plan state). Module-level globals: undo._STACK (installed by MainWindow) and widgets._thumb_cache (512-entry decode cache). Persistent prefs go through config.get_setting/save_setting (~/.m110/settings.json). Store writes happen through engine calls (catalog, pins, goals, devices, objects, integration_goals, ingest.apply_ops via workers, fieldguide.save, Path.unlink on guides).
- **Trust boundaries:** Import page: user-chosen source folder goes to ingest.scan_source_plan, then gated _ApplyWorker; holding-area free-text object names go to ingest.assign; Discard calls ingest.discard_holding. Data from derived/*.json (header-derived TELESCOP labels, filenames, rel paths) is joined to DATA_ROOT for reveal/open and put into RichText QLabels. Journal markdown is rendered in QTextBrowser with external links. Goal description/source_url go into RichText with setOpenExternalLinks. Subprocesses: widgets.reveal_in_manager runs /usr/bin/open -R or explorer /select,; launch.* is called via widgets. Network: UpdateCheckWorker and the Simbad enrich workers.
- **Dependencies:** Outward: nearly every engine module (config, derived, catalog, objects, processing, siril, ingest, devices, integration_goals, goals, pins, prioritize, planning_config, planning, fieldguide, refresh, backup, updates, media, skymap, calibration, build_images, launch) plus sibling UI dialogs (ingest_dialog workers, import_dialog, handoff_dialog, export_dialog, image_viewer, rematch_dialog, goal_dialog, preferences, assistant_review, update_notice, error_report). Inward: pages depend on widgets.py, theme, image_grid and catalog_board. main.py depends on the private members of CatalogPage and DetailPane.
- **Could not determine:** What error_report.install_excepthook does when an exception escapes MainWindow construction (decides whether a malformed library.toml is a dialog or a hard exit). Whether derived build_processing ever marks a ready_for_import target 'up_to_date' (it decides how often the Processing badge double-counts). Whether QComboBox wheel events change the remap combo's index on macOS in this style (they do on Fusion and Windows).
- **Coverage:** Read in full: m110/ui/main.py, widgets.py, detail.py, image_grid.py, catalog_board.py, undo.py, sidebar.py, toolbar.py, macos_chrome.py, and m110/ui/pages/catalog.py, import_page.py, devices.py, planning.py, overview.py, media.py, processing.py, sessions.py, journal.py (pages/__init__.py is one line). Cross-checked outside the slice: ingest_dialog.py (worker classes), update_notice.UpdateCheckWorker, holding_inspect_dialog.py (the duplicate sexagesimal code), build_derived.build_processing (counts semantics), catalog.load_library/_write_library/enrich_online, planning_config.Device and DEVICE_PRESETS, siril.working_dirs, webexport.suggested_name, export_dialog/image_viewer stem handling, DONE.md (drain_worker gotcha and widgets entry), SECURITY_ASSESSMENT §2.2 and its headings, tests/test_ui_modal_safety.py (drain-rule scan), and the test_ui_pages sexagesimal tests. Grepped tests/ for coverage of key symbols. The sexagesimal rounding was confirmed by running a standalone copy of the functions. Not run: pytest and the app.

### UI dialogs, settings, theme, remaining UI modules (`ui-dialogs`)

*Files:* every m110/ui/*.py NOT in the ui-shell slice (main, sidebar, toolbar, undo, macos_chrome, widgets, detail, image_grid, catalog_board are excluded), plus m110/ui/theme/**

*Reviewer summary:* This slice reads well line by line. Most dialogs follow one recognisable preview-then-confirm and QThread-plus-ProgressDialog shape, and the docstrings carry a lot of real rationale. The main risks are places where a name or comment promises behaviour the code does not deliver. `BackupPane.stop_probes()` / `_SlotPanel._stop_probe()`, and the "probes stop when the window hides" comment, describe a cancellation that is really a blocking `QThread.wait()`. That brings back the GUI freeze on a dead SMB mount which `_ProbeWorker` exists to prevent. The site-profile editor says mask files are "persisted on Save", but it overwrites them on disk at once. The drain_worker rule says "every" worker drop goes through it, and a guard test is named that way, yet both live in a world where import_dialog and ingest_dialog still use the unsafe bare `deleteLater()`: the test only checks a hard-coded list of four files. The worker, progress and teardown boilerplate is hand-copied in about eight dialogs, and the drift between copies is where the defects sit. The most valuable fix is to rename or split `_stop_probe` and to make the drain-worker guard test discover dialogs instead of naming them. After that, a single shared worker-lifecycle helper would remove the copy drift.

- **Purpose:** The PySide6 dialogs, settings window and supporting widgets around the main shell. Covers: Settings (General/Processing/Tools/Backup/Assistant/Appearance), backup and restore, ingest (legacy dialog plus workers shared with the Import page), import of finished work, handoff, re-match, preset conflicts, publish, export, media cleanup, assistant review, site-profile editor, sky map, image viewer, night timeline, crash/update/about/first-run, and the theme design system (tokens, QSS generation, night-vision image filter, icons, manager).
- **Entry points:** Public dialog classes opened from main.py menus and pages: SettingsWindow, BackupPane, RestoreDialog, IngestDialog (tests only), ImportDialog (pages/catalog.py), HandoffDialog/can_hand_off, open_rematch, resolve_preset_conflicts (ingest done-slot and import_page), PublishDialog, ExportShareDialog, MediaCleanupDialog, AddObjectDialog, AssistantBanner/AssistantReviewDialog, SiteProfileEditor (pages/planning.py), FieldGuideDialog, SkyMapView, ImageViewer/ScalableImage, NightTimeline, MediaDetailPane, ErrorReportDialog/install_excepthook, UpdateBanner/UpdateCheckWorker, AboutDialog, run_first_run_if_needed. theme: install(app), manager(), active_tokens(), display_pixmap/display_image, build_qss, icons.icon.
- **State and owners:** Persistent state lives in the engine: config settings (~/.m110/settings.json) through config.save_setting, called directly from many widgets (preferences, publish, export, backup cloud fields); backup slots through backup.update_slot; the keyring through s3backend.set_secret; profiles/*.toml and *.hrz through planning_config/glow; the outbox through assistant.apply. Process-global UI state: theme.tokens._active (set by ThemeManager.apply), theme._MANAGER singleton, error_report._dispatcher/_showing. Per-dialog: _worker/_progress/_cancel_event triplets, _probe_cache (per destination string, lives as long as the Settings window). Side-channel disk state: theme.qss writes tinted SVGs to tempfile.gettempdir()/m110-qss-glyphs.
- **Trust boundaries:** Untrusted input enters through: FITS headers from Inbox/holding files (holding_inspect: OBJECT text flows into the 'reason' rich-text label); filenames (media_detail title, image_viewer metadata); assistant outbox files written by the model-driven MCP server (assistant_review renders markdown and json.loads proposals; FieldGuideDialog renders Plans/ markdown with external links enabled, and the assistant can save there directly when the setting is on); backup destinations and S3 (restore/backup probe); GitHub release JSON (update URL, fixed host); Nominatim geocode (site editor); user-chosen paths (data root, tool overrides, horizon files). Subprocess: _open_folder ('open'/'xdg-open'/os.startfile) in backup_pane and publish_dialog.
- **Dependencies:** Outward: m110 engine modules (backup, config, ingest, processing, roundtrip, siril, stacking, launch, media, planning_config, glow, publish, webexport, catalog, objects, assistant.apply/outbox/client_config, updates, skymap, build_images private _open_image) plus widgets.py (drain_worker, ProgressDialog, make_table, reveal_in_manager, open_in_default, defer). Inward: main.py, pages/* (import_page imports ingest_dialog's private _ScanWorker/_ApplyWorker/_fmt_size), detail.py. theme is imported by nearly every UI module.
- **Could not determine:** Whether Qt processes the DeferredDelete of a still-finishing QThread soon enough to hit the qFatal race in import_dialog/ingest_dialog (it depends on scheduling; not reproduced). Whether night_timeline's samples and dusk/dawn share tz-awareness (planning slice). Whether proposal payloads are schema-validated tightly enough that repreview's Weights(**payload) cannot raise (assistant slice). theme/brand.py and theme/fonts.py were not read in detail. pages/* was treated as outside this slice.
- **Coverage:** Read in full: backup_pane.py, preferences.py, restore_dialog.py, import_dialog.py, ingest_dialog.py, handoff_dialog.py, media_cleanup_dialog.py, assistant_review.py, rematch_dialog.py, preset_conflict_dialog.py, holding_inspect_dialog.py, publish_dialog.py, export_dialog.py, error_report.py, update_notice.py, add_object_dialog.py, goal_dialog.py, field_guide_dialog.py, site_profile_editor.py, sky_map.py, image_viewer.py, night_timeline.py, media_detail.py, first_run_dialog.py, mcp_details_dialog.py, theme/__init__.py, theme/manager.py, theme/night.py, theme/contrast.py, theme/tokens.py. Partly read: about_dialog.py (lines 1-60 and 130-173), theme/qss.py (lines 1-80 and 150-170, plus a grep for helper functions and hardcoded colours; the rest is CSS templating), theme/icons.py (lines 40-74). Signatures only: theme/brand.py, theme/fonts.py. For context I also read: widgets.drain_worker/reveal_in_manager, detail._ra_hms/_dec_dms, backup/probe.py, backup formats/mirrored readers, glow.write_glow_masks, planning_config.import_horizon_mask/geocode, ingest.IngestOp, apply.repreview, the relevant tests (test_ui_modal_safety guard, test_ui_pages site editor and sexagesimal, test_ui_exit_audit night palette), the DONE.md/BUGS.md entries on the probe and drain_worker, and SECURITY_ASSESSMENT §2.4-2.5 and F5/F7. I treated pages/*.py as outside this slice (the slice glob was m110/ui/*.py plus theme/**). Nothing was run and no files were modified.

### Cross-cutting pass

Cross-cutting pass (D9, D11, D12) over m110/, the assistant/MCP layer and the security posture. The MCP design reads well: the transport is a thin layer (mcp_server), the tool registry doesn't depend on any provider, tools call the same engine functions the UI calls (one domain layer, apart from the before/after merge logic that apply.py duplicates), most model-facing identifiers resolve by enumeration, and absolute paths are scrubbed before they reach the model. The main risks are in the dialect between modules and in prose about security that no longer matches the code. (1) ~/.m110/settings.json is read-modify-written without atomicity or a lock, from the GUI thread, from QThread workers (backup record_backup, the update check) and alongside a second process. A torn read silently returns {}, and the next save then wipes every setting, including data_root. (2) The assistant hands the user a `how_to_run` command naming a target. The CLI resolves that name relative to the working directory first, and against its own data root, so the command can stack a folder other than the one measured. Combined with R-PROCESSING-1, that can delete a `process/` folder outside the store. (3) plan_stack and plan_stackhammer join the model-supplied `target` under Images/ with no single-segment check, which contradicts the 'resolve by enumeration' invariant in SECURITY_ASSESSMENT §2.4. (4) Project-wide rules (Qt-free engine, `_child_env` on every spawn, drain_worker, the assistant's read-only proof) are enforced by tests scoped to hard-coded subsets. In each case the code outside that subset already violates the rule. Smaller dialect splits: six byte-identical TOML string quoters, LibraryParseError caught by name in only two places, print() versus logging, and security choke points (`_safe_segment`, `_child_env`, `_open_image`) that are private names imported across modules. SECURITY_ASSESSMENT has drifted in at least ten places, and its F3 'ceiling' actually loosens Pillow's default limit. Highest-value fix: make save_setting atomic and locked, and have it refuse to overwrite a settings file it could not parse. Next priorities: validate `target` by enumeration in the stacking tools, and make `m110-stack` resolve an assistant-issued name only against the store.

- **D9 = 1:** Recurring duplicated idioms across modules: six identical TOML quoters with no control-character escaping, five name sanitizers and four containment idioms, four worker-teardown variants, print() vs logging for failure reports, LibraryParseError swallowed by `except Exception` in about 12 places and caught by name in 2, three cancellation conventions, and guard tests that enforce project rules only on hard-coded file lists. Each copy is readable alone, but readers and LLM editors have to relearn the convention per file, and the defects sit in the drift between copies.
- **D11 = 2:** Strong base: narrow per-proposal schemas, enumeration-based identifiers for most tools, path scrubbing in serialize/_scrub, explicit cost and side-effect wording, and a create-only outbox. Weaknesses: the validator ignores schema bounds (R-ASSISTANT-PLANNING-1); three error wire shapes, with LibraryParseError collapsed into 'failed unexpectedly, see the server log' (no such log file); the stacking tools join a model `target` into a path; propose_pins does not validate slugs while its sibling tools do; summaries hand-write UI paths that have drifted; and `how_to_run` names a target the CLI may resolve differently.
- **D12 = 1:** The code-level boundaries that matter most are visible: the F1 guard in apply_ops, the outbox's resolve-then-check, secrets kept in the keyring in one module, and argv-only subprocess calls. But the main security reading artifact (SECURITY_ASSESSMENT.md) contradicts the code in at least ten places, including 'no secrets at rest', 'read tools resolve by enumeration', the subprocess inventory, the F3 limit, F7's impact ceiling and F9's reachability premise. The security choke points are private helpers imported across modules, and several writers and readers have no containment. A reviewer relying on the document would form a wrong model.

---

## 7.4 Findings

The findings run in descending severity (after verification), then by ID. Each one notes its slice and its verification status.

### Critical (1)

#### [R-BACKUP-PUBLISH-1] GC mark phase fails open: an unreadable manifest marks nothing, so its unique objects are swept

- **Dimension:** D2
- **Severity:** Critical
- **Confidence:** High
- **Slice:** Backup and publishing
- **Location:** `m110/backup/retention.py`:139-180 (mark at 156-159); m110/backup/pooled.py 110-116, 160-161 (sweep_objects / pooled.read_manifest / pooled.snapshot_files)
- **Evidence:** sweep_objects builds `referenced` with `for snap in pooled.list_snapshots(...): for meta in pooled.snapshot_files(snap).values(): referenced.add(...)`. snapshot_files is `(read_manifest(ref) or {}).get("files", {})`, and read_manifest wraps `recovery.read_gzip_json(backend.get_bytes(key))` in `except Exception: return None`. list_snapshots needs no manifest read when state.json caches the entry, so a snapshot stays listed while its manifest read fails: an S3 GET failing after retries (s3.get_bytes raises BackupDestinationError/KeyError), an SMB hiccup, or a corrupt gzip. That snapshot then contributes no shas. Every object only it references and older than GC_GRACE_SECONDS is passed to backend.delete_many. sweep_objects runs automatically from apply_retention after any backup that pruned, and weekly otherwise (_sweep_due). No test injects an unreadable manifest (tests/test_backup_pooled.py 247-293 and test_backup_cloud.py 151-163 only cover readable ones).
- **Misread:** The docstring says 'Mark: union the sha256s of every remaining pooled manifest', and the pooled module docstring promises 'a manifest exists ⇒ every object it names exists'. A reader concludes the sweep can only delete truly unreferenced objects. The swallow that breaks this sits two hops away inside read_manifest.
- **Consequence:** Permanent, silent loss of backup data: exactly the files that exist only in older snapshots, such as frames since deleted from the library, which is what a backup history is for. The snapshot remains listed but restores with gaps. The 24h grace window does not protect old objects.
- **Recommended fix:** Give the mark phase a strict reader, for example `pooled.read_manifest_strict(ref)` that raises, or have read_manifest raise on anything except a confirmed-absent key. In sweep_objects, abort (return without deleting, with an 'error' field) if any listed snapshot's manifest cannot be read and parsed.
- **How to verify the fix:** New test: pooled backup with two snapshots where an object is unique to the older one. Monkeypatch backend.get_bytes to raise for that manifest's key, then run sweep_objects(grace_seconds=0) and assert swept == 0 and the object still exists. Repeat with the S3 fake raising a 500-shaped error.
- **Independent verification:** *confirmed* → Critical. Read m110/backup/retention.py sweep_objects (mark at 156-159) and m110/backup/pooled.py. snapshot_files is `(read_manifest(ref) or {}).get("files", {})`, and read_manifest catches every exception (`except Exception: return None`), so an unreadable manifest marks nothing. list_snapshots builds its entries from the backend LIST plus the state.json cache. That means a snapshot whose manifest GET then fails (S3Backend.get_bytes re-raises via _read_error; LocalBackend on a flaky share; a corrupt gzip) is still iterated but adds no shas. Any object only that snapshot references, older than the 24h grace window, goes to backend.delete_many. The sweep runs automatically from apply_retention via _sweep_due (after any prune, and weekly otherwise). Nothing guards against this: no check that every listed snapshot's manifest loaded, and no abort on None. DONE.md and BUGS.md:1352 present 'marks from every surviving manifest' as the safety property: scope narrowing relies on older, wider snapshots keeping dropped raws referenced. One failed manifest read would delete exactly those, which is the case BUGS.md says 'doesn't' happen. Tests (test_backup_pooled.py ~270-293, test_backup_cloud.py ~153-160) only use readable manifests. SECURITY_ASSESSMENT does not cover this. The docstring and the pooled invariant make the misread likely, and the consequence is silent, permanent loss of backup history. Critical holds.

### High (4)

#### [R-BACKUP-PUBLISH-2] Publish assumes it owns the output folder: the sweep deletes from it and the deploy pushes all of it

- **Dimension:** D12
- **Severity:** High
- **Confidence:** High
- **Slice:** Backup and publishing
- **Location:** `m110/publish/site.py`:29-50, 110-119, 214-216; m110/publish/ghpages.py 199-205, 243 (_sweep_stale / render / deploy)
- **Evidence:** _sweep_stale unlinks every file under `<out>/img/**` and `<out>/objects/**` that this render did not emit, plus the known top-level pages. Its docstring justifies this as 'Only renderer-owned locations are touched: everything under `img/` and `objects/` (fully generated)'. deploy uses `--work-tree site_dir` and `git add -A`, so every file in the folder is committed and force-pushed. DONE.md: 'the commit tree mirror[s] the folder exactly'. Nothing checks that output_dir is dedicated to M110: no marker file, no emptiness check. ui/publish_dialog.py 206-210 accepts any folder from getExistingDirectory, and the default is only a suggestion (~/Documents/M110 Site). SECURITY_ASSESSMENT §2.1 frames the ghpages risk as over-sharing 'mitigated by the publish dialog's section toggles', which does not cover unrelated files in the folder.
- **Misread:** A maintainer or security reviewer reading 'renderer-owned locations' and 'deploy the rendered static site' believes only M110-generated files are deleted or published. That holds only by convention about which folder the user picks.
- **Consequence:** A user who points the output at an existing folder (Documents, a personal site repo) loses files under its img/ and objects/ subtrees (plain unlink, no trash). With GitHub Pages enabled, everything in that folder, including private documents, is pushed to a possibly public repository.
- **Recommended fix:** Make ownership explicit and checkable. Write a marker (e.g. `.m110-site`) on first render, and refuse to sweep or deploy a non-empty folder that lacks it unless the user confirms. Alternatively deploy only the emitted set by staging `emitted` paths instead of `add -A`. Update SA §2.1.
- **How to verify the fix:** Tests: render into a folder pre-seeded with `img/mine.jpg` and `notes.txt` and no marker; assert render refuses or leaves both untouched, and that deploy (against the local bare repo used in test_publish_ghpages.py) does not include notes.txt.
- **Independent verification:** *confirmed* → High. I read _sweep_stale (m110/publish/site.py 29-50). It unlinks every file under <out>/img/** and <out>/objects/** that the current render did not emit, and its docstring calls these 'renderer-owned locations ... (fully generated)'. render (110-119, 214-216) sweeps whenever the render was not cancelled. ghpages.deploy (190-250) uses --work-tree site_dir with `add -A`, and DONE.md ('update-ref + an empty index + add -A makes the commit tree mirror the folder exactly') confirms that everything in the folder is committed and pushed. The only precondition is that index.html exists. No marker file, emptiness check or ownership check exists anywhere. publish_dialog._browse (206-210) accepts any folder from getExistingDirectory. SECURITY_ASSESSMENT §2.1 only covers over-sharing of M110's own content (section toggles, finished-only default, private:true). It does not cover unrelated files in a folder the user picked, so this gap is not documented anywhere. Pointing the output at an existing site repo with an img/ folder is plausible. The result is silent unlink of the user's files, and with Pages enabled, a public push of everything in the folder. The 'renderer-owned' wording is exactly what makes a maintainer think this is safe. High stands.

#### [R-LIBRARY-01] Goal TOML writer does not escape newlines, and the tolerant loader plus whole-file rewrite turn that into silent loss of every goal

- **Dimension:** D4
- **Severity:** High
- **Confidence:** High
- **Slice:** Library, derived rollups, goals, images, misc engine
- **Location:** `m110/integration_goals.py`:39-73, 76-87, 100-125 (load / set_goal / _q / _write)
- **Evidence:** `_q(s)` escapes only backslash and double quote: `'"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'`. `_write` emits `reason = {_q(item['reason'])}` inside an inline table. `load()` returns `{}` on `tomllib.TOMLDecodeError` (by design: 'a malformed file reads as empty'). `set_goal`/`clear_goal` do `goals = load()` and then rewrite the whole file. Verified: a reason of 'line one\nline two' makes `_write` produce text that tomllib rejects ('Illegal character \n'). The reason reaches set_goal unvalidated from assistant/apply.py:214, and assistant/tools/proposing.py:307 only *describes* it as 'One line' (it is only stripped at the ends). The non-atomic `path.write_text` is a second way to produce a truncated file. goals.py:_write/_q and pins.py:_quote share both the quoting and the tolerant-load/rewrite shape.
- **Misread:** A reader believes `_q` turns any string into a valid TOML string, and that 'a malformed file reads as empty' is harmless tolerance. In fact the two combine: one bad write makes every goal disappear, and the next save writes the file back with only the new goal.
- **Consequence:** Approving an assistant goal proposal whose reason has a newline silently resets every user goal to its default; status badges and the prioritizer move. The next Set Goal… from the UI permanently overwrites all the other overrides. No error appears anywhere.
- **Recommended fix:** Add one shared TOML basic-string encoder (escape \b \t \n \f \r, other C0 controls and DEL as \uXXXX). Use it in integration_goals, goals, pins and catalog. Also reject or flatten multi-line reasons in set_goal. And make writers refuse to rewrite a file that exists but fails to parse: have load distinguish 'absent' from 'malformed' and raise from the writer path instead of starting from {}.
- **How to verify the fix:** Test: set_goal('m1','seestar_s50',60,'a\nb') then load() returns the reason intact. Test: write garbage to INTEGRATION_GOALS_TOML, call set_goal, and assert it raises and the original bytes are unchanged.
- **Independent verification:** *confirmed* → High. I checked integration_goals._q: it escapes only backslash and double quote. I ran it read-only: a reason of 'line one\nline two' rendered by _q makes tomllib raise 'Illegal character \n'. load() maps TOMLDecodeError to {} by design ('a malformed file reads as empty'), and set_goal/clear_goal do load() and then a whole-file _write. So the bad write hides every goal at once, and the next set_goal rewrites the file with only the new goal, which loses the rest permanently. The assistant path does not sanitize: proposing.py only .strip()s the reason and its schema merely describes it as 'One line'; apply._apply_set_integration_goal passes payload['reason'] straight to set_goal. The UI path uses a QLineEdit (goal_dialog.py:43), which lowers the risk there but does not remove it. No test covers quoting, newlines or control characters (the only reason test is test_ui_detail.py:475 with 'a reason'). The trigger needs an LLM to put a newline in a free-text field, which is uncommon but plausible. The result is silent loss of user configuration with no error, and _q/_write read as a general-purpose TOML writer. High is right. Critical would overstate it: the data is small and user-recreatable, and it is in the store's backups.

#### [R-PROCESSING-1] Final process/ cleanup is an unguarded rmtree, and outside the store process/ is the parent folder's

- **Dimension:** D2
- **Severity:** High
- **Confidence:** High
- **Slice:** Processing round-trips and stacking
- **Location:** `m110/stacking.py`:2655-2664 (also 132-147, 920-950) (_execute / resolve_layout / clear_scratch)
- **Evidence:** clear_scratch (920-950) promises containment: 'Only ever removes a directory that holds at least one Siril .seq. That is the containment check on a recursive delete … resolve_layout also accepts a bare folder of subs, where a process/ sibling could be someone's own work.' resolve_layout returns `root.parent, root` for a loose folder of FITS (line 146; tested in test_stacking.py:411), so working = the PARENT of the folder the user named. After a successful stack, _execute does `scratch = working / "process"; if scratch.is_dir(): … shutil.rmtree(scratch)` (2657-2663) with no guard. In the bare-folder case, a pre-existing user folder <parent>/process/ has no .seq, so clear_scratch spares it at the start of the run. Siril then writes its sequences into it, and the success path removes the whole tree, the user's files included. The same layout also writes result*.fit, siril_stack*.log and the run marker into the parent.
- **Misread:** A reader (or an editor of the cleanup) trusts clear_scratch's docstring as the policy for deleting process/ and believes every delete of it is containment-checked. They also believe m110-stack works 'in' the folder it was given (the module docstring says '<dir> may be … a folder of .fit subs directly') when it actually works in that folder's parent.
- **Consequence:** Data loss. Example: running `m110-stack ~/Astro/M42/raw` where ~/Astro/M42/process/ holds the user's own processing work (a common folder name for astrophotographers) deletes that folder after a successful stack. The success path is exactly the one users don't watch.
- **Recommended fix:** Smallest: before the run, record whether process/ existed and had no .seq (i.e. is not ours). Refuse the run (or use a uniquely named scratch, e.g. process_m110/) in that case, and gate the final rmtree on the same .seq check clear_scratch uses. Alternatively, in resolve_layout's loose-folder branch, keep working inside the given folder (stage a lights/ link tree) rather than using its parent.
- **How to verify the fix:** Test: tmp/parent/raw/*.fit plus tmp/parent/process/mine.txt, run _execute with a fake Siril that writes a result. Assert mine.txt still exists (or that the run refuses up front). Existing tests monkeypatch around cleanup, so add this one explicitly.
- **Independent verification:** *confirmed* → High. I checked the whole path. resolve_layout (m110/stacking.py 132-147) returns (root.parent, root) for a loose folder of FITS, so `working` is the parent of the folder the user named. clear_scratch (920-950) is guarded: it only removes process/ if it contains a .seq, and its docstring names this exact bare-folder case ('a process/ sibling could be someone's own work'). The success path of _execute (2655-2664) skips that guard: `scratch = working / "process"; if scratch.is_dir(): ... shutil.rmtree(scratch)` unless --keep-process. Siril's intermediates go into working/process (line 1763 and others). A user's own <parent>/process/ with no .seq therefore survives clear_scratch at the start of the run, receives Siril's sequences, and is then removed in full after a successful stack. No other guard checks that process/ was created by this run. The module docstring ('<dir> may be ... a folder of .fit subs directly') and resolve_layout's 'so the CLI works on a directory that was never in a store' both lead a reader to think the CLI works inside the given folder. Data loss behind a docstring that presents itself as the containment policy fits High. I did not raise it to Critical because it needs CLI or assistant use on a loose folder whose parent already holds a non-M110 process/ directory.

#### [R-UI-DIALOGS-01] stop_probes()/_stop_probe() block the GUI thread on a hung probe; they do not stop it

- **Dimension:** D3
- **Severity:** High
- **Confidence:** High
- **Slice:** UI dialogs, settings, theme, remaining UI modules
- **Location:** `m110/ui/backup_pane.py`:757-761, 505-514, 919-921; m110/ui/preferences.py 158-162, 209-212 (_SlotPanel._stop_probe / _finish_probe, BackupPane.stop_probes, SettingsWindow.show_pane / hideEvent)
- **Evidence:** `_stop_probe` and `_finish_probe` have identical bodies: `self._probe_worker = drain_worker(self._probe_worker)`. `drain_worker` calls `worker.wait()` with no timeout, and `_ProbeWorker` has no cancel flag. `_refresh_status` calls `self._stop_probe()` before starting a new probe. SettingsWindow calls `self._backup.stop_probes()` when switching away from the Backup pane and in `hideEvent`, where the comment reads `# A probe of a slow share mustn't keep running for a window nobody sees.` DONE.md says 'probes stop when the window hides'. `_ProbeWorker`'s own docstring says probe_destination is 'indefinite on a dead SMB mount', and probe.py has no timeout.
- **Misread:** A reader trusts the name and the comment: hiding the window or switching panes cancels the probe and returns at once. In fact the GUI thread waits until the in-flight `probe_destination` returns, and on a dead share that may be never.
- **Consequence:** Committing destination A on a dead SMB mount, then retyping the destination, switching Settings panes, or closing/minimising the Settings window freezes the whole app. That is the exact freeze `_ProbeWorker` was introduced to remove (issue #92). Future edits will keep calling `stop_probes()` in places that assume it is non-blocking.
- **Recommended fix:** Make the names tell the truth, and avoid waiting where the wait can hang. Rename the existing helper to `_drain_probe` and use it only on the finish path. For stop and hide, disconnect `probed` and drop the worker into a module-level 'orphans' list that is drained when the thread finishes (`finished` -> `deleteLater`), instead of calling `wait()`. Alternatively, run the probe in a non-parented worker that `_on_probed` ignores when stale. At minimum, rename `stop_probes` to `wait_for_probes` so callers can see that it blocks.
- **How to verify the fix:** In a pytest-qt test, monkeypatch `backup.probe_destination` to block on a `threading.Event`, commit a destination, then call `win.show_pane('general')` and `win.hide()`. Assert each returns within about 100 ms. Release the event and assert no thread is left running.
- **Independent verification:** *confirmed* → High. I checked m110/ui/backup_pane.py. _stop_probe and _finish_probe (757-761) are both `self._probe_worker = drain_worker(self._probe_worker)`. drain_worker (ui/widgets.py 738ff) calls worker.wait() with no timeout. _ProbeWorker (87-107) has no cancel flag, and its own docstring says probe_destination is 'indefinite on a dead SMB mount'. stop_probes (919-921) is called from SettingsWindow.show_pane when leaving the Backup pane (preferences.py 158-162) and from hideEvent (209-212), whose comment says 'A probe of a slow share mustn't keep running for a window nobody sees'. That comment implies cancellation, but the code is a blocking join on the GUI thread. _refresh_status (505-514) also calls _stop_probe before starting a new probe, so retyping a destination while a probe hangs freezes the app too. I found no guard, timeout or cancellation path. The name 'stop' and the comment both promise non-blocking teardown, while the behavior can be an unbounded hang of the whole app: the #92 freeze that _ProbeWorker was written to remove. Future callers will add stop_probes() wherever they assume it is cheap. The precondition (a dead mount) is narrow, but the misread is likely and the failure is an app hang, so High stands.

### Medium (58)

#### [R-ASSISTANT-PLANNING-1] Tool schemas declare bounds the validator never enforces, so a proposal can preview one change and apply another

- **Dimension:** D4
- **Severity:** Medium
- **Confidence:** High
- **Slice:** MCP assistant and the planning engine it exposes
- **Location:** `m110/assistant/registry.py`:82-122 (_validate)
- **Evidence:** `_validate` checks only top-level `additionalProperties`, `required`, `type`, `enum`, and `minimum`/`maximum` when `want == "integer"`. The authored schemas rely on more than that. `propose_integration_goal.minutes` is `{"type": "number", "exclusiveMinimum": 0}` (tools/proposing.py:298). The `propose_weights` `factors`/`type_groups` properties are `{"type": "number", "minimum": 0, "maximum": 5}` inside nested objects marked `additionalProperties: False` (proposing.py:53-80). None of this is checked. Concrete paths: (a) minutes=0 or -5 passes. propose_integration_goal builds `{"min": float(minutes)}` and its summary says the goal becomes 0 (or -5) min (proposing.py:344-377). On apply, `_apply_set_integration_goal` takes `if payload.get("minutes")` (falsy for 0 → clear_goal), and `integration_goals.set_goal` clears on `minutes <= 0`, so the goal is reset to the default instead (apply.py:213-219; integration_goals.py:79-81). `_goals_after` repeats the same truthiness split (apply.py:199). (b) `type_groups={"galaxies": 2}` (typo) passes. `merged_groups` includes it, `type_weights_from_groups` ignores unknown group ids, but the summary loop at proposing.py:118-121 still lists 'Object types → galaxies: 1.0 → 2' as a change that the payload does not contain. (c) Negative or >5 factor weights are accepted and later saved by `prioritize.save_weights`. SECURITY_ASSESSMENT §2.4 calls the subset gap 'Not a finding today'; that is no longer true.
- **Misread:** A reader of a tool's `params`, and the model consuming it, believes the declared constraints hold server-side: minutes is strictly positive, factor weights lie in 0..5, unknown keys are rejected. The `_validate` docstring ('enough for the shapes we author') reinforces that.
- **Consequence:** The user reviews an envelope whose summary and preview describe a change that apply will not make: a 0-minute goal becomes 'back to default', and a typo'd group is shown as a change. Out-of-range weights can also be persisted. Anyone adding a schema keyword assumes it is enforced.
- **Recommended fix:** Smallest: in `_validate`, apply `minimum`/`maximum`/`exclusiveMinimum` to `number` as well as `integer`, and recurse into `object` properties that carry `properties`/`additionalProperties`. Add a registry test that walks every tool schema and fails on any keyword `_validate` does not implement, which turns the SECURITY_ASSESSMENT caveat into a checked claim. In apply, test `payload.get("minutes") is not None` to match the proposal side.
- **How to verify the fix:** New tests: `registry.call("propose_integration_goal", {..., "minutes": 0})` raises ToolInputError; `propose_weights(type_groups={"galaxies": 2})` raises ToolInputError; `propose_weights(factors={"goal": -1})` raises ToolInputError; the schema-keyword coverage test passes.

#### [R-ASSISTANT-PLANNING-2] Proposal drift keys on totals.json mtime, which every window-focus sync rewrites, so nearly every proposal reads as 'library changed'

- **Dimension:** D2
- **Severity:** Medium
- **Confidence:** Medium
- **Slice:** MCP assistant and the planning engine it exposes
- **Location:** `m110/assistant/apply.py`:73-84 (check_drift)
- **Evidence:** `check_drift` reports drift when `was.get("totals_mtime") != now.get("totals_mtime")`, with the reason 'your capture data has changed (a refresh or new imports)'. `proposals.store_fingerprint` records `totals_mtime` from `derived/totals.json` (proposals.py:67-77). `build_derived.write` rewrites totals.json unconditionally on every refresh (build_derived.py:928-936). `MainWindow.changeEvent` runs `_do_refresh()` on every window activation more than 2 s after the last refresh (ui/main.py:1278-1287). The normal flow is: chat in another app while M110 is inactive, the server stages a proposal, the user switches to M110 to review it, focus triggers a sync, and totals mtime changes. Only `set_stackhammer_preset` is exempt (apply.py:61-71). Inference: weights, pins, journal and goal proposals all show '⚠ Your library has changed' and need 'Apply anyway?' (ui/assistant_review.py:174-200). No test covers drift after a no-op refresh (test_no_drift_when_nothing_changed does not refresh).
- **Misread:** A maintainer reading `check_drift` believes a drift report means the store's capture data actually changed since drafting, which is the module docstring's 'four-hour session' scenario. In practice it means 'the app was focused once'.
- **Consequence:** The drift guard, which the module docstring calls the defence against 'exactly the silent-damage failure the whole design exists to prevent', becomes a warning that is nearly always on. Users learn to click through it, so a real drift goes unnoticed.
- **Recommended fix:** Fingerprint content, not mtime: hash totals.json (as is already done for integration_goals and the journal), or compare the per-slug totals the proposal depends on. Optionally make the checks per action, as the Stackhammer branch already is; a journal append does not depend on the ranking.
- **How to verify the fix:** Test: stage a set_pins proposal, run `build_derived.main()` with no new data, and assert `check_drift(env).drifted is False`. Adding a session must still make it drift.

#### [R-ASSISTANT-PLANNING-3] The assistant's write contract is described five different ways, and several descriptions predate the outbox

- **Dimension:** D8
- **Severity:** Medium
- **Confidence:** High
- **Slice:** MCP assistant and the planning engine it exposes
- **Location:** `m110/assistant/registry.py`:7-10 (module docstring)
- **Evidence:** registry.py:7-10 says 'Every registered tool is READ-ONLY or PLAN-ONLY. Nothing here may write to the data store or the content tree'. But `save_field_guide` with direct save writes into Plans/ (tools/saving.py:72-73), and every propose_* tool writes an outbox file via `proposals.emit`. proposals.py:3-4 says 'v1 is read-only: a proposal is returned as tool *output* and nothing is staged to disk', which `emit` (proposals.py:134-159) contradicts. Model-facing descriptions disagree with the code too. `propose_journal_entry`: 'Does NOT write: it returns the markdown for the user to paste into M110's Object Notes … Read-only' (proposing.py:225-227), yet it stages an `append_journal` proposal the app applies in one click, and its summary still says to paste by hand. `plan_night`: 'Read-only: this does NOT save the field guide; offer the markdown to the user, who can save it from M110's Planning page' (tools/planning.py:148-149), while `save_field_guide`'s own description tells the model to pass plan_night's markdown to it. `propose_weights`/`propose_pins`/`propose_stackhammer_preset` all end in 'Read-only.' although they create a file. The tests encode the true contract precisely: test_layer2 allows writes under ASSISTANT_DIR, and SANCTIONED_WRITES allows `saving.py → save`.
- **Misread:** A maintainer trusting registry.py thinks no tool writes at all. The model is told both to paste field guides and journal entries by hand and to use save_field_guide or the review banner, and must guess which applies.
- **Consequence:** A future tool author follows the stale 'nothing writes' rule (or ignores it, since it is visibly false). The model gives users wrong instructions ('paste into Object Notes', 'save it from the Planning page') instead of pointing at the banner or save_field_guide.
- **Recommended fix:** State the contract once in registry.py: 'no tool modifies or deletes; tools may create files only via outbox.write or, with assistant_direct_save, fieldguide.save', and point the other docstrings at it. Change the trailing 'Read-only.' on propose_* to 'Stages a proposal for the user to review; changes nothing.' Drop the 'does NOT save' sentence from plan_night in favour of 'use save_field_guide to keep it'. Fix the propose_journal_entry description and summary.
- **How to verify the fix:** A test that every tool description ending in 'Read-only' belongs to a tool that never reaches outbox.write or fieldguide.save, by extending the existing AST scan to look for `proposals.emit` / `outbox.write` callers.

#### [R-ASSISTANT-PLANNING-4] Direct-save path bypasses the outbox's quota and containment guarantees and contradicts the user-facing disclosure

- **Dimension:** D12
- **Severity:** Medium
- **Confidence:** High
- **Slice:** MCP assistant and the planning engine it exposes
- **Location:** `m110/assistant/tools/saving.py`:72-81 (save_field_guide)
- **Evidence:** With `assistant_direct_save` on, `save_field_guide` calls `fieldguide.save(day, title, markdown)` directly (saving.py:72-73). That writer has no size cap and no file-count cap, and it checks `while path.exists()` and then `write_text` rather than opening with exclusive create (fieldguide.py:235-246). The outbox path enforces all three: MAX_BYTES_PER_FILE, MAX_FILES and MAX_TOTAL_BYTES, plus `open(dest, "x")` (outbox.py:142-186). The outbox docstring promises 'Quotas. A model in a loop can waste disk; it can't fill it' (outbox.py:26). The README written into the store says 'This is the only folder the assistant can write to' (outbox.py:52-53). `client_config.DISCLOSURE`, shown in the connect confirmation, says 'M110 can only ever hand that client new files in its own staging folder' (client_config.py:35-41). SECURITY_ASSESSMENT §2.4 never mentions assistant_direct_save; it states that 'a tool may create a file only inside .m110_internal_data/assistant/outbox'.
- **Misread:** A reviewer, or a user reading the disclosure, believes every assistant write is quota-bounded and confined to the staging folder. The opt-in setting quietly gives a second, unbounded writer into the visible Plans/ content axis.
- **Consequence:** A looping model with direct save on can create an unbounded number of files of any size in Plans/. The security review and the user-facing disclosure both understate what was enabled.
- **Recommended fix:** Route direct save through the same quota helper (check `len(markdown.encode())` against MAX_BYTES_PER_FILE and cap the count of assistant-created guides, or apply outbox._check_quota). Update DISCLOSURE/README to say '…or, if you allow it, straight into Plans/'. Add assistant_direct_save to SECURITY_ASSESSMENT §2.4.
- **How to verify the fix:** Test: with direct save enabled, a 3 MB markdown raises ToolError. A string test asserts DISCLOSURE mentions Plans when the setting exists.

#### [R-ASSISTANT-PLANNING-5] observability() returns the horizon length as an in-band 'never closes' sentinel while its docstring promises None

- **Dimension:** D8
- **Severity:** Medium
- **Confidence:** High
- **Slice:** MCP assistant and the planning engine it exposes
- **Location:** `m110/planning.py`:291-293, 316-324 (observability)
- **Evidence:** The docstring says ``nights_to_close`` is '``None`` if it isn't observable now or never closes within the look-ahead horizon.' The code sets `nights_to_close = horizon_days` (150 by default) before the scan and keeps it when no grid night fails. Only the not-observable case yields None. Because the grid steps by 7 (7…147), 150 can never be a real result, but nothing says so. The value reaches the model unchanged: `object_observability(include_season_scan=True)` returns `planning_engine.observability(...)` (tools/planning.py:126-127), and `prioritize.score_target` copies it into every ranked row (prioritize.py:370). test_planning.py:65 only asserts `is not None`, with horizon_days=14, so it cannot tell the sentinel from a real closing date.
- **Misread:** A consumer reading the docstring treats None as 'never closes' and a number as a real closing night. The assistant tells the user a target 'closes in 150 nights'. A UI or skill author who checks `is None` for an all-season target gets it wrong.
- **Consequence:** Wrong statements to users about how long a target stays available. Future code branching on None misclassifies every target that never closes. Scoring is unaffected (urgency is 0 either way), which is why nothing has caught it.
- **Recommended fix:** Choose one: return None when the scan finds no closing night (urgency_score already maps None to 0), or keep the number and add an explicit `closes_within_horizon: bool`. Then make the docstring match.
- **How to verify the fix:** Test: a circumpolar target with horizon_days=14, grid_days=7 asserts the chosen representation (None, or closes_within_horizon False) rather than `is not None`.

#### [R-ASSISTANT-PLANNING-6] The marginal-slot flag can only fire at exactly one duration because MIN_SLOT_MIN and MARGINAL_SLOT_MIN are both 30

- **Dimension:** D7
- **Severity:** Medium
- **Confidence:** High
- **Slice:** MCP assistant and the planning engine it exposes
- **Location:** `m110/planning.py`:54-64, 603, 649-660 (MARGINAL_SLOT_MIN / MIN_SLOT_MIN / sequence_plan)
- **Evidence:** `floor_min = max(tick_min, int(min_slot_min))` = 30. Any `dur < floor_min` is dropped (lines 652-654). `marginal` requires `dur <= MARGINAL_SLOT_MIN` (= 30). Since dur is a multiple of tick_min (10), marginal can only be true for `dur == 30`. The MARGINAL_SLOT_MIN comment still motivates the flag with 'a 20–30 min token slot may yield ≤10 usable minutes', but 20-minute slots are now dropped. test_sequence_flags_marginal_last_chance_slot passes because its slot happens to be exactly 30 min. Its docstring still contrasts a 'deep-cap short slot', a cap DONE.md records as removed. DONE.md's module reference (line 3499) still lists 'deep-remaining duration caps' for sequence_plan.
- **Misread:** A reader takes the two constants as independent thresholds: drop under 30, flag anything up to 30. They do not see that raising MIN_SLOT_MIN to 40 would silently disable the marginal flag, and that lowering MARGINAL_SLOT_MIN below 30 would do the same.
- **Consequence:** A tuning change to either constant turns off the ⚠ last-chance warning in the schedule and field guide with no test failure, since only the 30-min case is exercised.
- **Recommended fix:** Express the dependency in code: either `assert MARGINAL_SLOT_MIN >= MIN_SLOT_MIN` at module level with the intent named, or define marginal relative to the floor (e.g. `dur < floor_min + tick_min`). Update the constant comment, the test docstring and the DONE.md line.
- **How to verify the fix:** A parametrized test over (min_slot_min=30/40) that a window-cut descending slot at the floor is still flagged marginal.

#### [R-BACKUP-PUBLISH-10] free_bytes returns 0 for 'unknown', and the local min-free loop reads that as a full disk; the loop is untested

- **Dimension:** D4
- **Severity:** Medium
- **Confidence:** Medium
- **Slice:** Backup and publishing
- **Location:** `m110/backup/destination.py`:153-163; m110/backup/retention.py 74-92 (free_bytes / apply_retention)
- **Evidence:** free_bytes: 'Free space on the destination volume. 0 when unknown' (`except OSError: return 0`). apply_retention: `while len(remaining) > 1 and free_bytes(destination) < need: oldest = remaining.pop(); _delete(oldest)`. The comment at 74-76 names this exact hazard for buckets ('stops a meaningless 0-free reading from pruning a cloud history down to one snapshot') and disables the policy there, but a local destination whose disk_usage raises gets the same 0. LocalBackend.capabilities shows the sentinel's meaning with `free_bytes(probe_dir) or None`. No test drives the local min-free loop (tests only cover keep-N and the cloud skip); the comment at 82-84 records a previous bug in this same loop.
- **Misread:** The function's int return and name read as 'bytes free'. A caller comparing it against a threshold reasonably treats 0 as 'disk full', not 'couldn't tell'.
- **Consequence:** If the share drops or disk_usage fails right after a backup, retention deletes every snapshot but the newest. That is irreversible loss of backup history, unlikely but silent.
- **Recommended fix:** Return `int | None` (None = unknown) as Capabilities.free_bytes already does. In apply_retention, stop the min-free loop when the reading is None.
- **How to verify the fix:** Tests: monkeypatch shutil.disk_usage to raise and run apply_retention(min_free_gb=100) on three snapshots; assert none are pruned. Add a positive test with disk_usage returning a decreasing value.

#### [R-BACKUP-PUBLISH-11] site.render keeps writing pages after Cancel and returns a normal-looking result; three cancel conventions in the slice

- **Dimension:** D9
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Backup and publishing
- **Location:** `m110/publish/site.py`:129-132, 163-218 (render)
- **Evidence:** On cancel the per-object loop `break`s, then render still writes index.html (rows for every slug, linking object pages that this run did not regenerate), summary, sessions, processing and journal pages, and the object pages processed so far. Only the stale sweep is skipped. It returns `{pages, objects, images, output_dir}` with no cancelled marker. By contrast, backup formats return `{"cancelled": True}` and ghpages raises `PublishError("Cancelled.")`. The UI works around this by checking its own cancel Event (ui/publish_dialog.py 298, 329).
- **Misread:** Readers expect Cancel to stop writes, and expect the return value to say whether the render completed, as it does in backup.
- **Consequence:** The output folder is left as a mix of new top-level pages and old object pages. Any non-UI caller (CLI, a future assistant tool, tests) cannot tell a partial render from a full one.
- **Recommended fix:** After the loop, `if cancelled(): return {"cancelled": True, ...}` before writing any page. Pick one cancellation convention for engine functions and use it in publish too.
- **How to verify the fix:** Test: should_cancel flips after the first object; assert index.html is unchanged from a prior render and the result has cancelled=True.

#### [R-BACKUP-PUBLISH-3] resolve_format is preference-first, but its docs and a test name say destination-first; existing format also skips the hardlink probe

- **Dimension:** D8
- **Severity:** Medium (reviewer rated High)
- **Confidence:** High
- **Slice:** Backup and publishing
- **Location:** `m110/backup/formats.py`:13-21, 85-112 (96-101) (resolve_format)
- **Evidence:** The module docstring lists the resolution order as '1. What the destination already holds ... a second machine reaches the same answer ... 2. The preference. 3. Unless the filesystem can't hardlink'. DONE.md (engineering reference, backup/ row) repeats 'resolution is destination-first'. The code is `existing = detect_format(...); if existing is not None: preferred = preferred_format(); return (preferred, False) if preferred != existing else (existing, False)`. Both branches return `preferred`, so `existing` only decides whether the hardlink probe (lines 106-111) is skipped. tests/test_backup_pooled.py 338-350 is named `test_format_defaults_to_mirrored_and_follows_the_destination` and its comment says 'the destination's own state is the first answer'. It passes only because the default preference is also mirrored. No test covers existing=pooled with preference=mirrored.
- **Misread:** Readers believe a destination that already holds pooled backups keeps getting pooled, for example on a second machine whose local slot is still the mirrored default. They also expect forced=True whenever the filesystem can't hardlink.
- **Consequence:** On a link-less share that already holds pooled backups, a machine with the default mirrored preference returns (mirrored, False) without probing. Each backup then becomes a full copy, the #92 problem. format_forced=False leaves the format combo enabled; the UI only shows a passive warning line. Anyone changing this code from the docstring will reason about the wrong rule.
- **Recommended fix:** Decide the rule and make code, docstring and DONE.md agree. If destination-first is intended, return (existing, False) and drop the ternary. If preference-first is intended, write `return preferred, False` plainly, still run the hardlink check when preferred is mirrored, and fix the docstring and test name.
- **How to verify the fix:** Add a test: a destination holding a pooled snapshot, os.link monkeypatched to fail, preference left at mirrored; assert resolve_format returns pooled (or forced=True), whichever rule is chosen.
- **Independent verification:** *downgraded* → Medium. Confirmed that the code contradicts the docs. In formats.resolve_format, when `existing` is set it returns `preferred` either way. So the module docstring's 'resolution order 1. What the destination already holds ... a second machine reaches the same answer' and DONE.md's 'resolution is destination-first' are wrong, and the in-code comment shows the preference wins deliberately. test_format_defaults_to_mirrored_and_follows_the_destination passes only because the default preference is also mirrored, and no test covers existing=pooled with preference=mirrored. The hardlink probe is skipped whenever `existing` is set, so a second machine (default mirrored) on a link-less share that holds pooled backups gets mirrored, unforced. The consequence is contained, however. A machine that hit the #92 case itself persists format=pooled on its local slot (formats.create_snapshot calls update_slot when forced), so only a second machine or an explicit re-choice is affected. probe.probe_destination still measures hardlinks, and backup_pane shows '⚠ ... every backup stores a full copy'. Retention min-free bounds the disk use. The result is wasted space with a visible warning, not data loss or silent misbehaviour: Medium.

#### [R-BACKUP-PUBLISH-4] Cloud auto-backup due-check says it does no network I/O, then LISTs the bucket (and runs on the GUI thread)

- **Dimension:** D2
- **Severity:** Medium (reviewer rated High)
- **Confidence:** High
- **Slice:** Backup and publishing
- **Location:** `m110/backup/schedule.py`:28-60, 63-90 (_auto_enabled_and_reachable / due_for_auto_backup / due_for_scheduled_backup)
- **Evidence:** The _auto_enabled_and_reachable docstring says: 'A cloud destination is taken on trust rather than probed: reachability there costs a network round-trip, and this runs at launch and on every hourly tick — on a laptop that is offline it would be a timeout, not an answer.' Both callers then immediately call `list_snapshots(dest)`. For s3 that is retention.list_snapshots → pooled.list_snapshots → backend_for → S3 `get_bytes(state.json)` plus a paginated `list_objects_v2`, plus a manifest GET per snapshot missing from the cache. That means CONNECT_TIMEOUT=10s × MAX_ATTEMPTS=3 per call when offline. ui/main.py 364-368 fires `_maybe_auto_backup(scheduled=True)` from a QTimer, and 1054-1067 calls `check(slot)` inline on the GUI thread, wrapped in `except Exception: continue`. tests/test_backup_slots.py 152-172 monkeypatches list_snapshots, so the network call never shows in tests. DONE.md notes that `last_backup_at` exists precisely so a cloud slot can be summarised 'without a network LIST'.
- **Misread:** Callers trust the docstring: the due-check is cheap and offline-safe, so it can run on the UI thread at launch and hourly, contrary to the 'slow ops on a QThread' convention.
- **Consequence:** With a cloud slot on auto, an offline or flaky network freezes the main window for tens of seconds at launch and on every hourly tick. The swallow then makes it look like 'not due'.
- **Recommended fix:** For non-local destinations, compute due-ness from `SlotSettings.last_backup` (already stamped by the façade's create_snapshot) instead of list_snapshots. Then the docstring becomes true. Alternatively, keep the LIST and move the check onto the background worker, and fix the docstring.
- **How to verify the fix:** Test: configure a cloud slot with auto on, make backend_for/list_snapshots raise if called, set last_backup_at to 49h ago with interval 48h, and assert due_for_auto_backup(CLOUD) is True with no backend call.
- **Independent verification:** *downgraded* → Medium. The evidence holds. _auto_enabled_and_reachable (m110/backup/schedule.py 28-45) skips the probe for a cloud destination, with the reasoning that a round-trip 'would be a timeout, not an answer' when offline. Both callers then call list_snapshots(dest) anyway. For S3 that goes through retention.list_snapshots → pooled.list_snapshots (pooled.py 119-145): a backend_for state.json GET plus a list_keys LIST, with connect_timeout 10 s and 3 attempts (s3.py 51-97). _maybe_auto_backup (ui/main.py 1054-1067) runs check(slot) inline on the GUI thread, both from the hourly QTimer (364-368) and at launch (1392), wrapped in `except Exception: continue`. The comment above it ('Two triggers, both off the UI thread') is false for the due-check, which is a clearer misread than the schedule.py docstring itself. Taken alone, that docstring is accurate about the function it documents. Mitigations: due_for_scheduled_backup returns early before the daily hour, and a truly offline machine usually fails fast on DNS or no-route. The long stall needs packets to be silently dropped (captive portal, flaky Wi-Fi). The consequence is a GUI freeze, at worst tens of seconds, and a 'not due' result. No data is affected. Real and misleading, but contained: Medium.

#### [R-BACKUP-PUBLISH-5] S3 _read_error turns every ClientError (AccessDenied, expired token, throttling) into KeyError, which restore reports as 'skipped existing'

- **Dimension:** D3
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Backup and publishing
- **Location:** `m110/backup/backends/s3.py`:357-368; m110/backup/pooled.py 517-533; m110/ui/restore_dialog.py 292-298 (_read_error / pooled.restore)
- **Evidence:** Docstring: 'Missing keys surface as `KeyError`'. Code: `if code in ("NoSuchKey", "404", "NotFound") or name in ("NoSuchKey", "ClientError"): return KeyError(key)`. botocore raises the generic ClientError class for 403 AccessDenied, ExpiredToken, SlowDown and others, so all of them become KeyError. pooled.restore then does `except (OSError, KeyError): skipped += 1` and increments the same counter used for 'destination file exists and overwrite is False'. restore_dialog shows `skipped N existing`. Tests use FakeClientError (class name not 'ClientError') with 404/NoSuchKey codes only (tests/_fake_s3.py 28-35), so the broad branch is untested.
- **Misread:** Readers believe only absent objects degrade to a skipped file, and that 'skipped' in a restore result means 'already present'.
- **Consequence:** A restore with revoked or expired credentials 'completes' with 0 written and 'skipped N existing'. The user believes the files are already in place when nothing was restored.
- **Recommended fix:** Map to KeyError only for the not-found codes, not for the class name. Let other ClientErrors become BackupDestinationError and abort the restore. In pooled.restore, count unreadable objects separately (e.g. `failed: [rel...]`) so the result distinguishes 'existed' from 'could not fetch'.
- **How to verify the fix:** Test with the S3 fake raising a ClientError-named exception with code 'AccessDenied' from download_file: assert restore raises (or returns failed=[...]) and skipped == 0.

#### [R-BACKUP-PUBLISH-6] pooled read paths collapse 'unreadable' into 'absent': verify blames a missing manifest or object, and restore of an unreadable manifest returns success

- **Dimension:** D2
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Backup and publishing
- **Location:** `m110/backup/pooled.py`:103-116, 432-436, 464-470, 508-516 (_read_state / read_manifest / verify / _verify_deep / restore)
- **Evidence:** read_manifest: `except Exception: return None`. verify then raises `BackupError(f"No manifest at: {ref}")` for what may be a network or permission error. _verify_deep: `except Exception: return "missing"`, so a timeout during deep verify lists files as missing from the backup. restore: `manifest = read_manifest(ref) or {}` and `_expand_relpaths` re-reads it through snapshot_files, which is also swallowing. An unreadable manifest yields `{written: 0, skipped: 0, total: 0}`, a normal success. list_snapshots shows such a snapshot with file_count=0, total_bytes=0.
- **Misread:** A reader of verify and restore assumes failures raise, as mirrored.verify does for a missing manifest, and that 'missing' in a verify result means the object is gone.
- **Consequence:** Users are told a backup is damaged (objects missing) when the network blipped, or are told a restore succeeded when nothing was read. Diagnostics point at the wrong layer.
- **Recommended fix:** Split read_manifest into 'absent → None' and 'unreadable → raise BackupDestinationError'. In _verify_deep, return 'missing' only for KeyError/FileNotFoundError and re-raise other errors. Have restore raise when the manifest can't be read.
- **How to verify the fix:** Tests with MemoryBackend/fake S3 whose get_bytes raises a non-KeyError: verify raises BackupDestinationError (not 'No manifest'), deep verify does not report missing, and restore raises.

#### [R-BACKUP-PUBLISH-7] A damaged stored object is detected but never repaired; the comment implies it is handled

- **Dimension:** D8
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Backup and publishing
- **Location:** `m110/backup/pooled.py`:221-230; m110/backup/backends/local.py 85-88 (create_snapshot / LocalBackend.put_file)
- **Evidence:** `if stored is not None and stored != st.st_size:` has the comment 'this can only mean our cached hash is stale (or the stored object is damaged). Rehash from source'. After rehashing, `stored = known.get(sha)`. If the cache was right and the object is damaged, sha is unchanged, `stored` is still the wrong non-None size, and no upload happens. Even if one were attempted, LocalBackend.put_file returns early with `if dst.is_file(): return  # content-addressed: already the right bytes`. The new manifest then references the known-bad object. The only test (test_a_lying_hash_cache_is_caught_by_the_stored_size) covers the stale-cache branch.
- **Misread:** The parenthetical and the 'a cache that lies must not survive contact' framing make readers believe the size mismatch triggers recovery in both cases.
- **Consequence:** Every subsequent snapshot silently re-references a damaged object even though the run proved the mismatch. Verify flags it, but backups never heal while the good source file is right there.
- **Recommended fix:** After the rehash, if `known.get(sha)` still mismatches st.st_size, treat the object as damaged and re-upload it: a put that overwrites (e.g. `put_file(..., replace=True)` or delete then put). Or say in code (raise/log/report) that the object is damaged instead of continuing quietly.
- **How to verify the fix:** Test: pooled snapshot, then overwrite one object with wrong-length bytes (chmod first), run a second snapshot, and assert the object's bytes hash back to its name and verify(deep=True) is ok.

#### [R-BACKUP-PUBLISH-8] Restore joins manifest-supplied relative paths to the target without containment; SECURITY_ASSESSMENT §2.5 no longer describes the code

- **Dimension:** D12
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Backup and publishing
- **Location:** `m110/backup/pooled.py`:487-545; m110/backup/mirrored.py 294-344; m110/backup/recovery.py 80-90 (_expand_relpaths / restore / RESTORE_SCRIPT.main)
- **Evidence:** Both formats compute `dst = dest_dir / rel`, where `rel` is a key from the manifest's `files` map, and write there (copy_bytes or backend.get_file). There is no check that the result stays under dest_dir: `Path(d) / "/abs/x"` discards d, and `../` escapes it. restore_into_store passes `config.DATA_ROOT` as dest_dir. The embedded restore.py does `os.path.join(out_dir, *rel.split('/'))` with the same gap. SA §2.5 says '`backup.py` reads a per-snapshot JSON manifest and byte-copies files from the snapshot dir ... zip-slip extraction traversal doesn't apply'. The package now also fetches from S3 buckets and shared folders, and the manifest-key path is the zip-slip shape. No test exercises a hostile key.
- **Misread:** A security reviewer relying on SA §2.5 believes restore has no traversal surface. The F1/F9 lesson (containment at the writer) has not been applied here.
- **Consequence:** Anyone who can write a manifest to the destination (a shared NAS, or a bucket with shared credentials) can make a restore into the Library write outside the store. Under the current threat model (manifest trusted) this is latent, but the documented reasoning is wrong.
- **Recommended fix:** In both restores, resolve `dst` and require `dst.resolve().is_relative_to(dest_dir.resolve())`. Skip or report otherwise, and reject absolute keys. Apply the same check in RESTORE_SCRIPT. Update SA §2.5 to describe the package and cross-reference F1/F9.
- **How to verify the fix:** Test: craft a pooled manifest with keys '../escape.txt' and '/tmp/abs.txt' (MemoryBackend or local), restore into a tmp dir, and assert nothing is written outside it and the keys are reported.

#### [R-BACKUP-PUBLISH-9] `destination: Path` annotations invite the Path('s3://…') mangling bug the code warns about

- **Dimension:** D4
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Backup and publishing
- **Location:** `m110/backup/options.py`:44-47; m110/backup/pooled.py 398; m110/backup/mirrored.py 62, 75 (BackupOptions.destination / forget_snapshots / sweep_incomplete / list_snapshots)
- **Evidence:** `class BackupOptions: destination: Path`, but options_from_settings passes the raw slot string, which may be 's3://bucket/prefix'. pooled.forget_snapshots(destination: Path, ...) is called with a cloud Destination from apply_retention. destination.py 34-41 records that wrapping the destination in Path() 'bit `ui.main`'s scheduled-backup path' and added _S3_MANGLED to turn it into an error. mirrored.py 118-121 and schedule.py 38-39 repeat the warning.
- **Misread:** The type tells callers and LLM editors that a destination is a filesystem path, so wrapping it in Path(...) or doing path arithmetic looks correct. The code base has to defend against this in three comments.
- **Consequence:** Reintroduction of the documented bug class. It now fails loudly thanks to _S3_MANGLED, but only at runtime and only for cloud users, which tests may not exercise.
- **Recommended fix:** Annotate as `str | Destination` (or a `DestinationLike` alias) on BackupOptions and the format/retention entry points. Have BackupOptions.__post_init__ normalise via parse_destination.
- **How to verify the fix:** A type checker (mypy/pyright) over m110/backup flags any Path(...) construction from a BackupOptions.destination. A test builds BackupOptions(destination='s3://b/p') and asserts it round-trips.

#### [R-INGEST-1] Session `date` is documented as an 'observing night label' but is the local (or UTC) calendar date of each sub

- **Dimension:** D8
- **Severity:** Medium (reviewer rated High)
- **Confidence:** High
- **Slice:** Ingest, capture facts, calibration, store config
- **Location:** `m110/scan_sessions.py`:52-78, 490-501 (_session_key / scan)
- **Evidence:** _session_key takes the date straight from the filename clock (`d = m.group(4); iso = f"{d[:4]}-..."`) or from `DATE-LOC or DATE-OBS` split at 'T'. Neither path shifts after-midnight frames back to the evening. The calibration code (device_clock, applied_darks per frame, split_runs) and _session_bounds ('their device filenames are timestamped, so name order is capture order') treat Seestar filenames as per-sub stamps. Yet the comment at L497-501 says `date` is the 'observing night's label ... subs shot after local midnight carry the previous evening's label'. The same claim appears in DATA_MODEL.md L389-392, build_derived.py L610-612 and the docstring of tests/test_build_derived.py L590-592. The worked example (`_20260816-221509` = 2026-08-17T04:14Z) is actually a 22:15-local evening frame: the label differs from the UTC day because of the timezone, not because of a night convention. The comment at L67-68 also admits the DATE-OBS fallback labels a western evening with tomorrow's date. calibration._night uses a different convention (minus 12 h).
- **Misread:** A reader trusts the canonical DATA_MODEL statement and believes one row per night: a run that crosses local midnight stays under one date, and `date` can be compared with calibration's `night`.
- **Consequence:** Logic built on that belief is wrong. A midnight-spanning run yields two rows with different dates, so night counts (e.g. device_rollup's `nights: len(dates)`) double-count. Any join of sessions to calibration nights is off by one around midnight. Dwarf/generic (DATE-OBS) sessions in the Americas are labelled with the next day. The earlier freshness bug came from exactly this kind of label confusion.
- **Recommended fix:** Choose one: (a) make the code match the docs by applying the same minus-12 h shift calibration._night uses (one helper shared by both modules), or (b) fix the four texts to say 'the sub's local calendar date (UTC on the DATE-OBS fallback)'. Either way, add a test that pins the chosen behaviour for a 00:30-local Seestar sub.
- **How to verify the fix:** A test with two subs named ..._20260816-233000.fit and ..._20260817-003000.fit asserts either one row (night label) or two rows (calendar date), matching whatever DATA_MODEL.md then says.
- **Independent verification:** *downgraded* → Medium. The evidence holds up. _session_key (m110/scan_sessions.py 52-78) takes the date as-is from the Seestar filename's local clock, or from DATE-LOC/DATE-OBS split at 'T'. Neither path shifts after-midnight frames back to the evening. So a 01:00 sub named _20260818-010000 gets date 2026-08-18, not the 17th. Four places still describe `date` as the 'observing night's label' where 'subs shot after local midnight carry the previous evening's label': the comment at 497-501, DATA_MODEL.md (the 'night label, not a calendar day' paragraph), build_derived._split_session's docstring at 607-612, and the docstring of tests/test_build_derived.py 590-592. The worked examples (labelled 08-16 with DATE-OBS 08-17T04:14Z) are evening frames in a UTC-6 zone, so the gap is the timezone, not a night convention. calibration._night (147-159) does use a real minus-12h night rule, so the same word means two things. A reader trusting DATA_MODEL would believe 'one row per night' and that the value matches calibration's `night`. Why it is not High: what these docs actually tell the reader to do ('compare on first_obs/last_obs, never the label') is correct, and both shipped consumers follow it. The only current effect I found is display counts: device_rollup 'nights': len(dates) at calibration.py 1006 double-counts a run that crosses local midnight. The misread is plausible and the doc is wrong in four places, including the canonical model, but the consequences today are contained, which is Medium on the §5 scale.

#### [R-INGEST-10] Author-store constants (SKIP_DIRS, NEW_START, EQ_FROM) ship to every user; SKIP_DIRS has no rationale anywhere

- **Dimension:** D10
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Ingest, capture facts, calibration, store config
- **Location:** `m110/scan_sessions.py`:39-43, 463, 512 (SKIP_DIRS / NEW_START / EQ_FROM)
- **Evidence:** `SKIP_DIRS = {"M42 copy", "M81 M82 orig", "Template"}` silently excludes these target folders from sessions, and it is duplicated verbatim at build_derived.py L67. `NEW_START = date(2026, 4, 4)` sets `pre_new_start` on every row. DONE.md L2475 calls it 'a store-specific guess — noted, not fixed'. EQ_FROM is acknowledged in the module docstring as 'would mislabel anyone else'.
- **Misread:** A reader can't tell that SKIP_DIRS lists the original author's personal folder names. They assume it is a generic skip list and that `pre_new_start` means something for any store.
- **Consequence:** A user's target named 'Template' (or 'M42 copy') has its captures silently omitted from totals. Downstream features may give `pre_new_start`/`has_pre_new_start` a meaning that holds only for one store.
- **Recommended fix:** Remove SKIP_DIRS (or move it to a per-store setting that defaults empty) and share one definition with build_derived. Rename `pre_new_start` to something like `before_store_reset_marker` or drop it. Keep EQ_FROM as the documented last resort.
- **How to verify the fix:** A test with an Images/Template/lights/ target asserts its sessions are emitted.

#### [R-INGEST-2] apply_ops advertises content-aware collision handling, but the planner silently drops any file whose name already exists in the store

- **Dimension:** D8
- **Severity:** Medium (reviewer rated High)
- **Confidence:** High
- **Slice:** Ingest, capture facts, calibration, store config
- **Location:** `m110/ingest.py`:679-695, 1736-1746 (_emit_one_kind / apply_ops)
- **Evidence:** _emit_one_kind builds `existing` from destination names only (`_light_tier_names(obj)` or `_all_files(dst_dir)`) and does `if f in existing: continue`. The classifiers have already put those files in `handled` (e.g. L762, L1133), so they are not held either. The apply_ops docstring says 'Collision handling is content-aware (replaces the old skip-by-name-only) ... a same-name but distinct file is written under a disambiguating _N suffix', and DONE.md 6a repeats it. The only tests (test_apply_collision_distinct_gets_suffix / _identical_is_skipped) put both same-name files in one plan, the one case where the writer's check is reached.
- **Misread:** A reader of apply_ops or DONE.md believes a different frame that reuses an existing filename (another night, another camera) is imported as name_1.fit.
- **Consequence:** The frame is never planned: no op, no holding entry, and the preview shows nothing new. With copy it stays on the device. With an Inbox move it sits in Inbox, where it shows up only as an unexplained held file. Captured data silently goes missing from the library for any device that numbers subs per session.
- **Recommended fix:** Cheapest: in _emit_one_kind, compare the source size (already stat'd by `_size`) with the existing destination's size, and emit the op when they differ. apply_ops then hashes and suffixes as documented. Keep the name-only skip for equal sizes (that is what keeps re-scans cheap over SMB). Then reword the apply_ops docstring to describe the two-stage rule.
- **How to verify the fix:** A test imports Light_a.fit (content 'A'), applies it, then scans a second source with Light_a.fit (content 'BB'). It asserts one planned op and Light_a_1.fit after apply.
- **Independent verification:** *downgraded* → Medium. The mechanism is accurate. _emit_one_kind (ingest.py 679-695) skips by name against the destination tier (`if f in existing: continue`). Classifiers add those files to `handled`, so they are not held. apply_ops' docstring 'replaces the old skip-by-name-only' is therefore misleading about the pipeline as a whole, DONE.md 6a repeats it, and the two collision tests only exercise two same-name files within one plan. The consequence is overstated, though. The name skip is deliberate and documented at the call site: the '(skip already-present)' docstring, the _LIGHT_TIERS comment (#110: a sub moved to rejected/ must not come back), and the 'a re-scan lists whatever's still missing' idempotency. Supported devices timestamp their subs: real Dwarf data checked (e.g. 'M 86_30s60_Astro_20260323-020852621_12C.fits'), Seestar and N.I.N.A. defaults likewise. So raw-sub collisions mostly need a generic camera that numbers frames per session. The one concrete supported-device case I found is minor: every Dwarf session has a `stacked.jpg`, so a second session's preview for the same object is skipped from device-stacks/. Import always copies by default (source untouched), so frames are not lost, just not imported. This is a real D8 doc/behaviour mismatch with a contained consequence: Medium.

#### [R-INGEST-3] Sexagesimal Dec parser gets the sign wrong in the magnitude: '-05 23 28' parses as -4.61 deg

- **Dimension:** D10
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Ingest, capture facts, calibration, store config
- **Location:** `m110/ingest.py`:348-360 (_parse_sexagesimal)
- **Evidence:** `v = parts[0] + parts[1]/60 + parts[2]/3600` with parts[0] negative, then `sign * abs(dec_v)`. Ran it: `_parse_sexagesimal('05 35 17','-05 23 28')` returns (83.82, -4.6089); the correct Dec is -5.391. '-00 30 00' happens to come out right because the parser checks the leading '-' itself. No test references _parse_sexagesimal or OBJCTDEC. `dec_first` is computed and unused, which suggests the sign handling was half-finished.
- **Misread:** The code looks right: it explicitly handles the sign. A reader assumes frame_info's ra_deg/dec_deg are correct for OBJCTRA/OBJCTDEC-only headers.
- **Consequence:** For southern-sky frames without numeric RA/DEC cards, annotate_pointing (0.15 deg tolerance) raises false 'points X deg from' warnings and suggests the wrong object. Holding-area identification (_suggest_slug, 1 deg radius) proposes wrong or no objects. The user is misled when retargeting.
- **Recommended fix:** Compute the magnitude from abs(parts) and apply the sign once: `deg = abs(p0) + p1/60 + p2/3600; return sign*deg`. Parametrized tests for '+22 00 52', '-05 23 28', '-00 30 00' and colon-separated input.
- **How to verify the fix:** New unit test asserts -5.3911 for '-05 23 28', within 1e-4.

#### [R-INGEST-4] _classify_raw_dir docstring says the folder name is used only when it names a catalog object, but a typed light without OBJECT creates a target from any folder

- **Dimension:** D8
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Ingest, capture facts, calibration, store config
- **Location:** `m110/ingest.py`:1076-1132 (_classify_raw_dir)
- **Evidence:** Docstring: 'the object comes from ... OBJECT ..., else the containing folder name when that names a catalog object'. The leading comment adds 'only if that resolves to a known catalog object, so a date/session-named folder ... isn't turned into a junk target'. But the branch `elif kind == "light" or obj_hdr:` with no obj_hdr does `kind, obj, source = "light", canonical_target(name), name` whenever the folder name is not itself an IMAGETYP word. folder_is_object gates only the headerless branches (L1118, L1129). test_loose_subs_in_named_folder_route_by_folder_name covers only headerless subs.
- **Misread:** A reader believes a session-named folder (e.g. '2026-10-15' or 'session_07') can never become a capture target.
- **Consequence:** IMAGETYP=Light frames with an empty OBJECT, as written by many capture tools, inside date-named folders create junk targets ('Images/2026-10-15/'). Those targets then feed add_captured_objects and the Library. Whoever edits this branch works from the wrong rule.
- **Recommended fix:** Decide the intended rule. Either gate this branch on folder_is_object too (holding otherwise, as for headerless subs), or state the asymmetry in the docstring. Add a test for IMAGETYP=Light, no OBJECT, generic folder name.
- **How to verify the fix:** The new test asserts the frame is held (or deliberately routed) and the docstring states the same.

#### [R-INGEST-5] Device key is described as 'the TELESCOP string' in devices.py and config.py, but it is the capture-profile key (INSTRUME-derived for N.I.N.A.)

- **Dimension:** D8
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Ingest, capture facts, calibration, store config
- **Location:** `m110/devices.py`:1-18, 52-55, 71-80, 215-218 (module docstring / darks_applied_on_device / preset_key / _write_registry)
- **Evidence:** The devices.py docstring says 'Telescope identity, from the one header card every device writes: TELESCOP' and 'folder_name — the store-visible name ... the TELESCOP string verbatim', and it says a registry is future work, though it exists below. config.py L368: '`<device>` is the FITS TELESCOP string (devices.py)'. _write_registry writes '# Keyed by the FITS TELESCOP value' into the user's devices.toml. In fact capture_profiles.device_key maps N.I.N.A.'s TELESCOP='S50 Prime' plus INSTRUME='Seestar S50_15e7e390 ...' to 'S50_15e7e390', and the generic profile falls back to INSTRUME. Parameters named `telescop` (darks_applied_on_device, preset_key, display_name) are called with device keys. ingest._device_from_volume_lights shows the pattern in code: it builds the Calibration/<dev>/ path from raw TELESCOP. That is safe only because MyWorks subs are app frames.
- **Misread:** A reader building a Calibration/<device>/ path or a devices.toml key uses TELESCOP, as the docs say.
- **Consequence:** For N.I.N.A./Alpaca frames that path is a different folder ('S50 Prime') from the one ingest and calibration use ('S50_15e7e390'). The library splits, matches fail, and the Devices page shows duplicate telescopes.
- **Recommended fix:** Update the devices.py/config.py docstrings and the devices.toml header to say 'the device key (capture_profiles.device_key)'. Rename the `telescop` parameters to `device_key` where they receive keys. Have _device_from_volume_lights return frame_info()['device'] rather than 'telescop'.
- **How to verify the fix:** grep finds no 'TELESCOP string' claims for the device key. A test with a N.I.N.A. S50 frame asserts the same Calibration folder from ingest and from calibration.device_for_target.

#### [R-INGEST-6] device_rollup reads every master's full bytes on each refresh while its docstring says a refresh reads only unseen masters

- **Dimension:** D2
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Ingest, capture facts, calibration, store config
- **Location:** `m110/calibration.py`:859-865, 882-891, 923-930 (device_rollup / _content_key)
- **Evidence:** For each candidate master, `key = _content_key(m.path)` SHA-256s the whole file, with no stat-keyed memo. Only then is `cache.get(key)` consulted. Docstring: 'Pixel stats are cached by content hash ..., so a refresh only reads masters it has never seen.' The same module memoizes header reads on (size, mtime_ns, inode) precisely to avoid re-reading (L172-187).
- **Misread:** A reader believes the rollup is cheap on an unchanged library and that adding masters costs only one read each.
- **Consequence:** Every Sync re-reads every master in full: tens of MB per S50 master, more for raw-set first frames on N.I.N.A. libraries, and over NFS/SMB stores that is slow. Someone tuning refresh time looks elsewhere, and someone adding similar caching copies a pattern they think is cheap.
- **Recommended fix:** Key the stats cache on the existing `_stat_key` (name, size, mtime_ns, inode), falling back to the content hash only on a stat miss. Or fix the docstring to say 'parses pixels only for unseen masters; hashes all of them'.
- **How to verify the fix:** Monkeypatch `_content_key` to count calls. A second device_rollup over an unchanged library makes 0 calls (after the fix).

#### [R-INGEST-7] Header facts are untyped dicts parsed three different ways, with diverging fallbacks

- **Dimension:** D4
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Ingest, capture facts, calibration, store config
- **Location:** `m110/calibration.py`:263-291, 452-455, 580-630 (_read_frame_facts / match_masters / facts_from_frames)
- **Evidence:** calibration._read_frame_facts reads exposure as `EXPTIME` else `EXPOSURE`. scan_sessions._session_key uses `float(hdr.get("EXPTIME"))` with no EXPOSURE fallback, so the sub is dropped silently by `except Exception`. scan_sessions._read_capture_facts defaults darks_applied to False when unreadable. ingest.frame_info carries no gain or temperature. facts_from_frames returns about 17 keys. match_masters' docstring lists 5 (exptime, gain, binning, temp_c, filter) but it also reads bayerpat, darks_applied and nights. Consumers in siril/stacking rely on these keys by string.
- **Misread:** A reader assumes 'the header facts' mean one thing, and that a frame calibration accepts is also counted in sessions, or that match_masters needs only the five documented keys.
- **Consequence:** A frame with EXPOSURE but no EXPTIME is calibrated and stacked yet never appears in sessions or integration totals. A new caller passing only the documented keys gets no colour-grid check, and darks_applied falls back to the telescope model, which CLAUDE.md warns never to key on.
- **Recommended fix:** Add one `read_header_facts(hdr)` (or a TypedDict/dataclass `FrameFacts`) used by all three readers. Give match_masters a typed `LightFacts` parameter whose fields name every key it reads.
- **How to verify the fix:** A test feeds an EXPOSURE-only header through scan_sessions and calibration and asserts both see the exposure. A type check flags a missing key at a call site.

#### [R-INGEST-8] IngestOp/IngestGroup `kind` is a free string whose documented value list is stale (7 of 16)

- **Dimension:** D4
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Ingest, capture facts, calibration, store config
- **Location:** `m110/ingest.py`:47-62, 65-83, 479-480, 533-547, 1736-1737 (IngestOp.kind / annotate_pointing / retarget / apply_ops)
- **Evidence:** The comment lists 'light'|'stack'|'media'|'dark'|'flat'|'bias'|'finished'. Emitted kinds also include cal-dark/cal-flat/cal-bias, siril-stack, working, preview, rejected, siril-preset and unassigned (_KIND_DIR, _emit_unassigned). Branches enumerate kinds by hand: annotate_pointing's exclusion tuple, scan_summary, group_ops' frame count. retarget's docstring says 'Media groups don't retarget', but it has no guard: `_KIND_DIR.get(group.kind, config.lights_dir)` would send a media or unassigned group into lights/. Only the UI (import_page L861-865) prevents that. The apply_ops docstring says 'THIS WRITES INTO Images/' though it also writes Media/, Calibration/, Inbox/ and siril/presets.
- **Misread:** A reader adding a kind-dependent branch trusts the 7-value list, and believes retarget refuses media groups.
- **Consequence:** New code misses kinds (e.g. treats 'rejected' or 'working' as unknown). A new caller of retarget can route photos and videos into a target's lights/.
- **Recommended fix:** Add a `Kind` enum/Literal shared by both dataclasses and _KIND_DIR. In retarget, raise ValueError for media/unassigned/cal-* (as `assign` effectively specialises). Correct the apply_ops docstring.
- **How to verify the fix:** A test asserts retarget(media_group, 'M31') raises. A type checker accepts only known kinds.

#### [R-INGEST-9] scan_sessions.scan() calls sys.exit(1) from inside the in-process refresh

- **Dimension:** D2
- **Severity:** Medium
- **Confidence:** Medium
- **Slice:** Ingest, capture facts, calibration, store config
- **Location:** `m110/scan_sessions.py`:447-453 (scan)
- **Evidence:** `if not images.is_dir(): print(...); sys.exit(1)`. scan() is called from refresh.run_refresh (refresh.py L52), which ui/main.py's RefreshWorker.run wraps in `except RefreshCancelled` / `except Exception`. SystemExit is a BaseException, so it is not caught. This is a leftover from the CLI script this was ported from (the `#!/usr/bin/env python3` and main()).
- **Misread:** A reader of the engine API assumes scan() returns rows or raises an ordinary error, the convention for every other engine function.
- **Consequence:** If Images/ disappears (an unmounted external store, a deleted folder), the worker thread dies on SystemExit with neither a result nor a failure signal, so the progress UI can hang with no error surfaced. A CLI-style exit hides inside a library call.
- **Recommended fix:** Return [] (or raise a FileNotFoundError subclass) from scan(), and keep the exit in main() only. Replace the print-to-stderr warnings with the `m110` logger.
- **How to verify the fix:** A test calls scan() with IMAGES_DIR pointing at a missing dir and asserts it returns [] or raises a non-SystemExit error.

#### [R-LIBRARY-02] `rederive()` is documented as 'instant' but runs the full derive, including sandbox byte-compares, and three UI callers run it on the main thread

- **Dimension:** D8
- **Severity:** Medium (reviewer rated High)
- **Confidence:** Medium
- **Slice:** Library, derived rollups, goals, images, misc engine
- **Location:** `m110/refresh.py`:16-20 (rederive)
- **Evidence:** The docstring reads: 'Rebuild only the derived rollups … No FITS scan, no rendering: instant.' The body is `build_derived.main()` → `write(compute())`, and compute runs `build_processing`, which per folder reads every stack's FITS header (`read_latest_stack_metadata`) and calls `processing.workflows_with_output` (→ `roundtrip.has_unimported_output` byte-compares) twice (see R-LIBRARY-05). DONE.md ('Quit must cancel the sync') measures this derive at ~6 s, 'almost all of it build_processing byte-comparing sandbox outputs'. Callers run it synchronously on the UI thread: ui/detail.py:658 (_goals_saved), ui/pages/overview.py:634, ui/pages/devices.py:571.
- **Misread:** Callers took 'instant' at its word and skipped the QThread + ProgressDialog that CLAUDE.md requires for slow work.
- **Consequence:** Setting a goal, changing a goal's telescope or editing optics freezes the window for seconds on a large library, with no Cancel. A goal change cannot alter processing status anyway, so most of that work is wasted.
- **Recommended fix:** Smallest fix: give rederive a goals-only path. Recompute totals/summary/goals/devices and reuse the existing processing.json, since build_processing does not read integration goals. Then the 'instant' claim becomes true. Otherwise, rename it (e.g. `rederive_blocking`), fix the docstring, and move the callers onto a worker.
- **How to verify the fix:** Test that rederive() does not call processing.workflows_with_output or read_latest_stack_metadata (monkeypatch both to raise). Time it on the test corpus before and after.
- **Independent verification:** *downgraded* → Medium. The evidence is correct. rederive's docstring (m110/refresh.py 16-20) says 'No FITS scan, no rendering: instant.', yet it calls build_derived.main() → compute(), which runs build_processing (build_derived.py 919). That reads stack headers and byte-compares sandbox outputs through roundtrip.has_unimported_output → resolve_import_dest → same_bytes, a full chunked compare for every same-size, already-imported file. DONE.md 4056-4060 measures the derive at about 6 s on a 340 GB library, 'almost all of it build_processing byte-comparing'. All three callers (ui/detail.py 658 _goals_saved, ui/pages/overview.py 634, ui/pages/devices.py 571) run it synchronously on the GUI thread, with no worker and no ProgressDialog, against CLAUDE.md's slow-ops rule. So the word 'instant' did mislead the callers. The consequence is a multi-second UI freeze after saving a goal or optics. It does not corrupt data or produce wrong behavior. That is a real, contained defect: Medium, not High.

#### [R-LIBRARY-03] Two designation indexes with nearly identical names normalise differently, so Add object resolves 'M 31' and 'C 6' to new stubs

- **Dimension:** D9
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Library, derived rollups, goals, images, misc engine
- **Location:** `m110/catalog.py`:794-802, 805-841 (line 818), 864-895 (_designation_index vs designation_index / slug_for_designation; resolve_new_object)
- **Evidence:** `_designation_index()` keys on `scan_sessions.slugify(desig)` (last catalog wins, uncached). It is used only by `resolve_new_object`, where `norm = slugify(ident)`. `designation_index()` keys on `_normalize_designation` (letters and digits only, first catalog wins, cached). The scanner and ingest use it via `slug_for_designation`. Verified in-process (offline, no writes): resolve_new_object('M 31') returns slug 'm-31' with empty source, while slug_for_designation('M 31') returns 'm31'. Likewise 'C 6' gives 'c-6' vs 'ngc-6543', and 'C 20' gives 'c-20' vs 'ngc-7000'. Only the no-space forms agree. tests/test_add_object.py:61 covers only 'C20'.
- **Misread:** A reader (or LLM editor) assumes the private and public index are the same mapping and that Add object resolves names exactly as capture folders do. designation_index's docstring even says 'C 6', 'C6' and 'c-6' all land on the same key.
- **Consequence:** Typing a spaced designation in Add object offers an 'unknown' stub ('m-31', id 'M 31') rather than the catalog object. Committing it creates a duplicate of the kind prune_superseded_stubs later has to clean up, and it is only pruned once the real object is in the Library and the stub has no notes.
- **Recommended fix:** Delete `_designation_index`. In resolve_new_object use `slug_for_designation(ident)`, falling back to slugify(ident), the same order folder_to_slugs uses.
- **How to verify the fix:** Add tests: resolve_new_object('M 31')['slug'] == 'm31' and resolve_new_object('C 6')['slug'] == 'ngc-6543'.

#### [R-LIBRARY-04] Every sync makes network name lookups and changes the process-wide socket timeout, hidden behind `_simbad_coords`

- **Dimension:** D2
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Library, derived rollups, goals, images, misc engine
- **Location:** `m110/catalog.py`:569-579, 674-675, 898-955; m110/refresh.py:45 (_simbad_coords / resolve_object_online / add_captured_objects)
- **Evidence:** `run_refresh` calls `catalog.add_captured_objects()` with the default `resolve_coords=True`. For each new off-catalog capture folder it calls `_simbad_coords(base)`, which runs `socket.setdefaulttimeout(10)` and then `SkyCoord.from_name(name)`: astropy's CDS Sesame resolver, which works without the astroquery `online` extra. The timeout is never restored. `resolve_object_online` likewise sets 15. The section banner a few lines below reads 'online (Simbad) enrichment — optional `online` extra, explicit-use only'. SECURITY_ASSESSMENT.md §2.1 states 'All user-initiated except the update check'. DONE.md documents 'best-effort Simbad coords' on refresh but says nothing about the global timeout.
- **Misread:** From catalog.py and the security assessment, a reader believes network access happens only on explicit 'Enrich online' / Add-object actions and touches nothing global. In fact a launch or focus sync sends capture folder names to CDS and leaves every later socket created without an explicit timeout on a 10 s or 15 s default.
- **Consequence:** Threat-model and privacy reviews miss an automatic outbound channel. Unrelated network code that relies on the default timeout behaves differently depending on whether a sync or enrichment has run. A refresh can block on DNS/HTTP per new folder.
- **Recommended fix:** Rename to `_resolve_coords_sesame`, or pass `resolve_coords` explicitly from run_refresh so the network call shows at the orchestration site. Use the resolver's own timeout (astropy `conf.remote_timeout` or a context manager) instead of `socket.setdefaulttimeout`. Correct SECURITY_ASSESSMENT §2.1.
- **How to verify the fix:** Test: after add_captured_objects(resolve_coords=True) with a stubbed resolver, socket.getdefaulttimeout() is unchanged. Re-review §2.1 against a grep for network calls.

#### [R-LIBRARY-05] build_processing calls the byte-comparing `workflows_with_output` twice per folder

- **Dimension:** D2
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Library, derived rollups, goals, images, misc engine
- **Location:** `m110/build_derived.py`:803-805 (build_processing)
- **Evidence:** `"ready_for_import": bool(processing.workflows_with_output(fname)), "ready_workflows": [w.id for w in processing.workflows_with_output(fname)]`. workflows_with_output → `w.importer.has_unimported_output(target)` → `roundtrip.has_unimported_output`, which calls `resolve_import_dest` over every finished output (byte comparison). DONE.md attributes almost all of the ~6 s derive to exactly this byte-compare.
- **Misread:** The name reads like a cheap registry lookup, so calling it twice for two fields looks free.
- **Consequence:** Roughly doubles the dominant cost of every sync's derive pass, and of every rederive on the UI thread (R-LIBRARY-02).
- **Recommended fix:** Call it once into a local list: `ready = processing.workflows_with_output(fname)`, then derive both fields from it. Optionally rename the function to signal I/O (e.g. `scan_workflows_with_output`).
- **How to verify the fix:** Test that monkeypatches processing.workflows_with_output with a counter and asserts one call per folder in build_processing.

#### [R-LIBRARY-06] `img_hash` is described as a content hash but hashes only mtime + size

- **Dimension:** D3
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Library, derived rollups, goals, images, misc engine
- **Location:** `m110/build_images.py`:7, 46-53, 234-243; m110/media.py:185-188 (img_hash / _hero_identity / media._render_path)
- **Evidence:** Docstring: 'Content-based cache key (mtime + size), move-stable.' The body hashes only `str(st.st_mtime)`, `str(st.st_size)` and `_IMG_CACHE_VER`, with no path and no bytes. The module docstring says 'cached by content hash (mtime+size)'. `_hero_identity` says changing the source's 'content … change[s] this string'. media.py calls the poster path 'content-hashed'. DONE.md:1471 acknowledges it is mtime+size.
- **Misread:** Readers believe distinct content always gives a distinct key, and that rewritten content always invalidates the cache.
- **Consequence:** Two different files with equal size and mtime (common for same-dimension FITS stacks; plausible on 1-2 s-resolution SMB/exFAT mtimes) share one thumbnail or poster, so the gallery shows the wrong image. A content change that preserves size and mtime (the code elsewhere relies on import preserving source mtime) leaves a stale thumbnail and hero. Either way, future code may reuse img_hash as a content identity.
- **Recommended fix:** Rename to `stat_cache_key` and fix the three docstrings. Or add the resolved path (losing move-stability) or a cheap partial-content digest if collisions matter.
- **How to verify the fix:** Test: two different files with the same size and an os.utime-forced equal mtime get different thumbnails (or, after a rename-only fix, a test documenting the stat-key semantics).

#### [R-LIBRARY-07] Module headers of the refresh/derive path still describe the port-era design

- **Dimension:** D8
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Library, derived rollups, goals, images, misc engine
- **Location:** `m110/refresh.py`:1-8; m110/derived.py:1-8; m110/build_derived.py:2-7 (module docstrings)
- **Evidence:** refresh.py: 'output is byte-identical. Image rendering (build_site) is NOT ported yet — hero/gallery thumbnails still come from the live generated `site/`', yet run_refresh calls build_images.render_images 60 lines later, and CLAUDE.md says byte-compat was retired. derived.py: 'These JSONs … are produced by the Astronomy `build_derived.py` via `rebuild.sh`. In parallel-run mode M110 *reads* them; recomputing them in-process is a later step', but m110/build_derived.py computes them in-process. build_derived.py lists outputs totals/summary/processing, but write() also writes goals.json and devices.json.
- **Misread:** A reader, especially an LLM that weights module docstrings heavily, concludes that derived data and images come from an external Astronomy pipeline, or that goals.json/devices.json are written elsewhere.
- **Consequence:** Changes get aimed at the wrong producer, readers look for non-existent external jobs, and the outputs added later (goals.json, devices.json) can be overlooked when the schema changes.
- **Recommended fix:** Rewrite the three headers to describe today's flow: run_refresh = add_captured_objects → prune → scan → compute (in memory) → write sessions+derived → render_images. derived.py just reads build_derived/build_images output. List all five derived files plus images.json.
- **How to verify the fix:** Review: each header names only functions that exist in this repo. Optionally a grep test for 'rebuild.sh'/'NOT ported' in m110/.

#### [R-PROCESSING-2] The plan's stack script can carry unselect lines from a previous run's scratch; _execute rebuilds it only when the new check finds something

- **Dimension:** D2
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Processing round-trips and stacking
- **Location:** `m110/stacking.py`:2088-2094, 2600-2606 (build_plan / _execute)
- **Evidence:** build_plan computes `stack_ssf=build_ssf_stack(lights.name, p, find_degenerate(working / "process", seq_names(lights.name, p)[1]))`, i.e. from whatever an earlier run left in process/ (a failed run or --keep-process keeps it). _execute without --restack then clear_scratch()es process/, re-runs phases 1-2, and does `drop = find_degenerate(...); if drop: ssf_stack = build_ssf_stack(lights.name, p, drop)`. When the fresh registration has no degenerate frames, the plan-time script, with its stale `unselect r_… N N` lines, is what Siril runs. Tests monkeypatch find_degenerate to `[]` (test_stacking.py:829, 903), so this path is never exercised.
- **Misread:** StackPlan is documented as 'the exact Siril scripts those settings produce. Read-only'. A reader believes stack_ssf is a pure function of the settings. The `if drop:` rebuild reads as 'refresh the script', but it refreshes only in one direction.
- **Consequence:** A good frame (at a position that was degenerate in an older run, possibly with a different frame selection) is silently excluded from the stack. The --json/assistant output also shows unselect lines that describe a previous run, not this one.
- **Recommended fix:** In _execute, always rebuild ssf_stack after phase 2 (remove the `if drop:` guard). In build_plan, compute the degenerate list only for --restack (or omit it, and say the check runs between phases).
- **How to verify the fix:** Test: seed process/ with a registered sequence holding one undersized frame, build the plan, run _execute with a fake Siril that writes healthy frames. Assert the phase-3 script contains no `unselect` line.

#### [R-PROCESSING-3] PrepJob.filt means 'job folder token, or "" for the single-job root', and its own module compares it to the label; every single-job next-steps.md claims a calibration split

- **Dimension:** D3
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Processing round-trips and stacking
- **Location:** `m110/siril.py`:214-228, 478-501, 714-724 (PrepJob.filt / plan_prep / _next_steps_md)
- **Evidence:** PrepJob.filt is commented 'job folder token ("IRCUT", "IRCUT_30s"), or "" for the single-job sandbox root'. plan_prep sets `filt=token if multi else ""` but `label=label`, and for an unsplit filter the label is the filter name (planned tuple `(filt, filt, filt, …)`). _next_steps_md detects a split with `split = [j for j in plan.jobs if j.label and j.label != j.filt]`, which is true for every single-job sandbox ("IRCUT" != ""). Confirmed by building a one-job PrepPlan and calling _next_steps_md: it emits 'Some of one filter's subs need different calibration … so they are separate job folders … The folder with no darks/ must stay that way.' test_an_unmixed_target_is_still_one_job_and_no_group_file never reads next-steps.md.
- **Misread:** The name `filt` reads as 'the filter', so `label != filt` reads as 'the label adds a split suffix'. The field actually holds a folder token that is empty in the most common case.
- **Consequence:** Every ordinary (unsplit) Siril sandbox gets user-facing guidance telling the user their filter was split by calibration and to combine stacks. The same overload invites further wrong comparisons (PresetConflict.job carries the same value).
- **Recommended fix:** Rename the field to `folder` (or `job_token`), keep the real filter as its own field, and detect a split from plan.job_groups (or `len(plan.jobs) > 1 and label != folder`).
- **How to verify the fix:** Test: plan_prep plus apply_prep on an unmixed target. Assert 'need different calibration' is not in next-steps.md, and stays in the mixed-capture test.

#### [R-PROCESSING-4] Two drizzle_for functions share a name and tiers but disagree on pixfrac, so a false 'mosaic' warning fires

- **Dimension:** D9
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Processing round-trips and stacking
- **Location:** `m110/siril.py`:75-87 (drizzle_for (prep) vs stacking.drizzle_for (524-537) and stacking.check_preset (867-886))
- **Evidence:** siril.drizzle_for(usable_frames): for 300-500 returns (True, 1.5, 0.7). stacking.drizzle_for(depth): for 300-500 returns (True, 1.5, 0.75), with a 'why' saying 0.75 measured better. The filter thresholds are explicitly one shared table ('the one table prep's preset and this stacker share (#174)'), but drizzle is not, and no doc records the divergence. check_preset compares the preset's (drizzle_amount, pixel_fraction) with the proposal's and warns '… The preset is keyed on total frame count, which overstates depth on a mosaic.' Reproduced: default_preset(400) against a 400-deep single target produces that warning.
- **Misread:** A reader sees the same name, the same band edges and the explicit sharing of the filter table, and assumes prep and stacker propose the same drizzle. Then they trust check_preset's warning as a real depth-vs-count discrepancy.
- **Consequence:** Every single-target stack at depth 300-500 gets a spurious, wrongly explained warning. A maintainer tuning one table silently leaves the other behind.
- **Recommended fix:** Have both read one table (e.g. siril.DRIZZLE_TIERS, keyed on a count), with stacking passing coverage depth. Or, if the preset's 0.7 is intentional, rename one function (e.g. preset_drizzle_for) and compare only scale in check_preset.
- **How to verify the fix:** Test: for n in (150, 400, 600), siril.drizzle_for(n)[:3] == stacking.drizzle_for(n)[:3]. And check_preset(default_preset(400), single-target survey of depth 400) yields no drizzle warning.

#### [R-PROCESSING-5] calibration_for_stack's docstring says raw calibration sets are skipped; the code builds masters from them

- **Dimension:** D8
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Processing round-trips and stacking
- **Location:** `m110/stacking.py`:1881-1916 (calibration_for_stack)
- **Evidence:** Docstring: 'a folder of raw calibration subs is reported and skipped — this stacker consumes masters, it does not build them (Siril's GUI script does)' and the return is '({tier: abs path} | None, …)'. The body sets `found[tier] = [str(f.resolve()) for f in fs]` with the note 'a master is built from them first', and the run builds it via stage_calibration_sets plus build_master_prelude. The return values are str or list[str]. CLAUDE.md's module map also says 'masters built from raw sets'.
- **Misread:** A reader trusts the docstring: a job folder with N raw darks yields no calibration, and every tier value is a path string.
- **Consequence:** Wrong reasoning when changing calibration selection. For example, code written against the documented `dict[str, str]` breaks on list values (`_calibrate_flags` and `_cal_mark` already special-case lists), or someone 'fixes' a raw set being used because the doc says it should not be.
- **Recommended fix:** Rewrite point 1 to say a single FITS is a master, and several matching raw frames are a raw set built into a master by build_master_prelude (else reported). Type the return as dict[str, str | list[str]] | None, ideally with a small alias such as `TierSource = str | list[str]`.
- **How to verify the fix:** Docstring and type annotation match the existing tests that stage raw sets (stage_calibration_sets/build_master_prelude tests); a type checker accepts the list branch.

#### [R-PROCESSING-6] Security assessment's subprocess inventory predates m110-stack and Stackhammer, which run binaries found via user-writable config

- **Dimension:** D12
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Processing round-trips and stacking
- **Location:** `m110/stackhammer.py`:99-169, 193-220, 716-787 (find_binary / _from_siril_script / _from_script_config / _json_call / run_stack)
- **Evidence:** SECURITY_ASSESSMENT.md (refreshed 2026-07-30) §2.2 says the engine spawns processes 'in three places': launch.py, publish/ghpages.py and assistant/client_config.py. Since then stacking.py runs siril-cli (run_siril, gaia_catalogue, measure_fwhm_by_exposure), and stackhammer.py runs a binary whose path can come from a regex-matched `STACKHAMMER_BINARY = "…"` line in Siril's scripts/Stackhammer.py or from `binary` in stackhammer_script.json under ~/Library/Application Support/org.siril.Siril. Both are argv-form with launch._child_env(), but the binary-selection sources are new trust inputs. Siril scripts are generated with filenames and paths formatted in (`load "{f}"`, `cd "{process}"`, _siril_opt).
- **Misread:** A security reviewer reading the assessment believes the subprocess surface is the three listed launchers and misses that the stackers pick their executable from files another program writes.
- **Consequence:** Not a vulnerability as such (the files are writable only by the same user), but a reviewer cannot see from the assessment where M110 decides what to execute, or that Siril-script generation interpolates filenames.
- **Recommended fix:** Add a §2.2 entry for stacking.py and stackhammer.py: binary discovery order (settings override, then Siril script/config, then standard paths, then PATH), argv-only, sanitized env, and Siril-script quoting via _siril_opt. Note filenames containing a double quote as an accepted limitation, or reject them in read_frames and measure_fwhm_by_exposure.
- **How to verify the fix:** Assessment lists every subprocess.run/Popen call site, checked with `grep -rn "subprocess\." m110` against the doc.

#### [R-UI-DIALOGS-02] Two worker dialogs still drop QThreads with a bare deleteLater, and the 'every dialog' guard test checks a hard-coded list of four

- **Dimension:** D9
- **Severity:** Medium (reviewer rated High)
- **Confidence:** Medium
- **Slice:** UI dialogs, settings, theme, remaining UI modules
- **Location:** `m110/ui/import_dialog.py`:330-342; m110/ui/ingest_dialog.py 456-471; tests/test_ui_modal_safety.py 250-275; m110/ui/about_dialog.py 167-173; m110/ui/add_object_dialog.py 117-143 (ImportDialog._finish_worker, IngestDialog._finish_worker, test_every_worker_dialog_drains_instead_of_bare_deletelater, AboutDialog.done, AddObjectDialog)
- **Evidence:** `ImportDialog._finish_worker` is `if self._worker is not None: self._worker.deleteLater(); self._worker = None`. It is called from `_on_scan_done` and `_on_import_done`, which are slots for signals emitted inside `run()`. `IngestDialog._finish_worker` is identical, with the docstring 'Detach a finished worker (called from its own terminal slot)'. `widgets.drain_worker` explains that exactly this shape leaves a running QThread with nobody holding it, which hits qFatal and SIGABRT, and says 'Every drop of a worker reference should go through here'. The guard test is named 'every worker dialog' but loops over `("backup_pane", "export_dialog", "restore_dialog", "publish_dialog")` only. pages/import_page.py (the live ingest path) imports these workers and repeats the same bare pattern at 1055-1072. Related drift: `AboutDialog.done` calls `self._worker.wait(3000)` and then drops the reference even if the thread is still running (urllib timeout is 6 s per operation), under a comment promising to 'Drain before teardown'. `AddObjectDialog` has no reject/closeEvent teardown for `_OnlineWorker` at all.
- **Misread:** The docstring and the test name together tell a reader that the drain policy is enforced across the UI, so import, ingest and import_page are safe. They are not, and copying ingest_dialog's 'same pattern' (which publish_dialog's and export_dialog's docstrings point to) spreads the unsafe version.
- **Consequence:** There is a scheduling-dependent window in which the GUI processes the done-slot and the deferred delete before the worker thread leaves `run()`, which aborts the process. The same applies to closing the app during a slow Simbad lookup or update check. Any new dialog built by copying a neighbour inherits whichever variant it happened to copy.
- **Recommended fix:** Route import_dialog's and ingest_dialog's `_finish_worker`/`_stop_worker` (and import_page's) through `drain_worker`. Make AboutDialog use `drain_worker`, and give AddObjectDialog a reject/closeEvent that drains. Change the guard test to discover files with `glob('m110/ui/**/*.py')` and check any class that defines `_finish_worker`/`_stop_worker`, instead of a fixed tuple.
- **How to verify the fix:** Make the guard test discover files and confirm it fails on the current tree (import_dialog, ingest_dialog, pages/import_page), then passes after the fix. Add a pytest-qt test that closes ImportDialog immediately after a slowed scan's done signal and asserts the process survives.
- **Independent verification:** *downgraded* → Medium. Confirmed: ImportDialog._finish_worker (import_dialog.py ~330) and IngestDialog._finish_worker (ingest_dialog.py ~456) are the bare `deleteLater(); self._worker = None` shape that widgets.drain_worker names as unsafe. test_every_worker_dialog_drains_instead_of_bare_deletelater hard-codes ('backup_pane','export_dialog','restore_dialog','publish_dialog'), so its name over-promises: a real D8/D9 misread for anyone trusting the guard or copying ingest_dialog. The consequence is overstated. In both workers' run(), done/failed.emit is the final statement, so the thread exits almost immediately after the emit. The abort needs the queued slot plus the deferred delete to be processed before run() returns, a rare GIL/scheduling race. The DONE.md incident involved a slow probe still mid-flight, not a terminal-signal drop. AboutDialog.done waiting 3s and then dropping is low-risk: AboutDialog(self).exec() is parented to the main window and not deleted on close, so the worker finishes (6s timeout) long before teardown, except at quit. AddObjectDialog clears on `finished`, which is safe for the drop race and exposed only at quit. The misleading test name and the spreading pattern are real and worth fixing (extend the scan to all ui/ files), but the realistic harm is a rare abort, not a likely one: Medium.

#### [R-UI-DIALOGS-03] Site editor's Compute/Import overwrite the saved profile's mask files immediately, though the code says 'persisted on Save'

- **Dimension:** D2
- **Severity:** Medium
- **Confidence:** High
- **Slice:** UI dialogs, settings, theme, remaining UI modules
- **Location:** `m110/ui/site_profile_editor.py`:47-49, 253-307 (SiteProfileEditor._compute_glow / _import_horizon / _clear_glow / _clear_horizon)
- **Evidence:** Field comments: `self._horizon_mask = ""     # stored filename (persisted on Save)` and `self._glow_mask = ""        # computed light-dome floors (persisted on Save)`. The `_compute_glow` docstring says '...write it beside the profile, and remember it (persisted on Save)', and the user message says 'Save the profile to keep it. It's hand-editable afterward'. But `glow.write_glow_masks(self._stem, ...)` writes `<stem>.glow.hrz`/`<stem>.glow-nb.hrz` at once, and `pc.import_horizon_mask(path, self._stem)` copies over `<stem>.horizon.hrz` at once. These are the same filenames the saved profile already references. Clear only changes the in-memory reference. The only test (`test_site_editor_computes_and_saves_glow`) covers compute-then-save.
- **Misread:** A reader, and the user, believe Compute/Import are previews and that leaving without Save discards them. In fact the saved profile's mask content is replaced on disk at click time.
- **Consequence:** A profile that already has a mask silently starts using the new mask without Save, so 'discard' does not discard. Compute also overwrites a mask the user hand-edited (an editing workflow the dialog invites) with no confirmation. That breaks the project's preview-then-confirm write rule. A maintainer adding 'revert on cancel' logic at the reference level would not fix it.
- **Recommended fix:** Write computed or imported masks to a pending name (for example `<stem>.glow.pending.hrz`, or a temp dir) and rename them into place in `_save`; delete the pending files on `load()`/discard. Or ask before overwriting an existing mask file. Either way, update the field comments to match.
- **How to verify the fix:** Test: load a profile that has a glow mask, call `_compute_glow()`, then `load(stem)` without saving. Assert `<stem>.glow.hrz` bytes are unchanged. Assert the bytes change only after `_save()`.

#### [R-UI-DIALOGS-04] Ingest apply worker works out which targets to auto-prep by indexing a display-only path field

- **Dimension:** D4
- **Severity:** Medium
- **Confidence:** High
- **Slice:** UI dialogs, settings, theme, remaining UI modules
- **Location:** `m110/ui/ingest_dialog.py`:94-117 (_ApplyWorker.run)
- **Evidence:** `targets = sorted({Path(op.dest_rel).parts[1] for op in self._ops if op.kind == "light" and len(Path(op.dest_rel).parts) > 1})`, then `processing.run_autoprep(targets, ...)`. `IngestOp.dest_rel` is declared in ingest.py:53 as `# destination relative to the data root (for display)`. This worker is the live path: pages/import_page.py uses `_ApplyWorker` for every ingest.
- **Misread:** A maintainer reads `dest_rel` as display text, free to reformat (shorten it, prefix it, change separators), and does not realise that the target name for processing-prep is parsed out of its second path component inside a UI module.
- **Consequence:** A display tweak, or a store-layout change (lights no longer at Images/<target>/...), silently stops sandboxes being prepared after ingest, with no error. The project's own rule (header/data truth over strings meant for display) is broken in a place no engine test covers.
- **Recommended fix:** Move this into the engine, for example `ingest.targets_gaining_lights(ops)`, derived from `op.dest` relative to `config.IMAGES_DIR` or from a real `target` field on IngestOp. Better still, have `ingest.apply_ops` return the touched targets. The worker then just calls it.
- **How to verify the fix:** Add an engine unit test asserting `targets_gaining_lights` for mixed ops (lights, calibration, media) and for a remapped group. Check the UI worker no longer references `dest_rel`.

#### [R-UI-DIALOGS-05] IngestDialog is unreachable from the app but still tested and documented as the import flow; the live page imports its private workers

- **Dimension:** D6
- **Severity:** Medium
- **Confidence:** High
- **Slice:** UI dialogs, settings, theme, remaining UI modules
- **Location:** `m110/ui/ingest_dialog.py`:1-7, 120-481 (IngestDialog, _ScanWorker, _ApplyWorker)
- **Evidence:** Nothing under m110/ constructs `IngestDialog`; only tests/test_ui_ingest.py does. pages/import_page.py:37 does `from m110.ui.ingest_dialog import (_ScanWorker, _ApplyWorker, _fmt_size, KIND_LABEL, ASSIGNABLE_KINDS, NO_POINTING_KINDS)`. BUGS.md:853 calls it 'the legacy IngestDialog', but the module docstring presents it as the ingest dialog, and CLAUDE.md lists it in the import flow.
- **Misread:** A reader or LLM editing ingest behaviour changes IngestDialog (scan sources, the confirm text, `_finish_worker`) and sees tests pass, believing users get the change. Meanwhile the shared, live logic (the workers, including autoprep) sits behind underscore names that say 'private to this module'.
- **Consequence:** Fixes land in dead UI. test_ui_ingest gives confidence about a path users never take. The live Import page's behaviour depends on private symbols of a module that a cleanup could reasonably delete.
- **Recommended fix:** Move `_ScanWorker`/`_ApplyWorker`/the KIND maps/`_fmt_size` into a public module (for example `m110/ui/ingest_workers.py`), have import_page import from there, and either delete IngestDialog (porting its tests to the Import page) or mark it deprecated in its docstring.
- **How to verify the fix:** `grep -rn 'IngestDialog' m110/` returns nothing, or only the deprecated class. import_page imports no underscore names. The ported tests drive `pages/import_page.py`.

#### [R-UI-DIALOGS-06] RestoreDialog does destination I/O on the GUI thread, which the Backup pane says freezes on slow shares and buckets

- **Dimension:** D2
- **Severity:** Medium
- **Confidence:** High
- **Slice:** UI dialogs, settings, theme, remaining UI modules
- **Location:** `m110/ui/restore_dialog.py`:134, 137-143, 177-183, 268 (RestoreDialog.__init__ / _load_snapshots / _reload_tree / _do_restore)
- **Evidence:** The constructor calls `self._load_snapshots()`, which calls `backup.list_snapshots(self._destination)` (reads every manifest at the destination). `_reload_tree` calls `backup.snapshot_files(snap)`, and `_do_restore` calls `backup.preview_restore(...)`. All run inline in slots or the constructor, and the destination may be `s3://` or a `/Volumes` share. backup_pane's `_ProbeWorker` docstring says the same kind of reads are 'seconds on a slow share, and indefinite on a dead SMB mount. Running it inline ... froze the dialog.' Only verify and restore get a worker.
- **Misread:** A reader assumes the dialog follows the project rule ('Slow ops run on a QThread worker') like its sibling pane, since only the explicit Verify/Restore actions visibly use `_run`. The blocking reads are hidden behind query-shaped calls.
- **Consequence:** Opening Restore… from Settings with a dead share, or a bucket on a slow link, freezes the app before the dialog appears. Switching the From: combo or the snapshot freezes it again. Someone adding a new source type will not see the hazard.
- **Recommended fix:** Load the snapshot list, and the manifest for the selected snapshot, on a small worker, the way `_ProbeWorker` does, with a 'Loading…' state. Or reuse the probe's cached `DestinationInfo` (it already reads every manifest) for the snapshot list.
- **How to verify the fix:** pytest-qt: monkeypatch `backup.list_snapshots` to block on an Event and assert `RestoreDialog(...)` construction returns promptly and shows a loading state.

#### [R-UI-DIALOGS-07] Sexagesimal formatters copied into two UI modules round to '59m60.0s' / '60″'; the boundary is untested

- **Dimension:** D5
- **Severity:** Medium
- **Confidence:** High
- **Slice:** UI dialogs, settings, theme, remaining UI modules
- **Location:** `m110/ui/holding_inspect_dialog.py`:22-31 (and m110/ui/detail.py 216-233) (_ra_hms, _dec_dms)
- **Evidence:** Both modules have their own `_ra_hms`: `hh = int(h); mm = int((h - hh) * 60); ss = (h - hh - mm / 60) * 3600; return f"{hh:02d}h{mm:02d}m{ss:04.1f}s"`, and a `_dec_dms` that formats seconds with `{ss:02.0f}`. Seconds are rounded at format time with no carry into minutes. Running it with RA = 14.99999° gives '00h59m60.0s'. A Dec at xx°yy′59.6″ gives '60″'. tests/test_ui_pages.py:193-197 tests only the detail.py copy, with mid-range values. detail.py's comment says the sexagesimal form is 'for mounts that want it'.
- **Misread:** A reader trusts that two short, docstring-backed functions produce valid HMS/DMS, and does not know a second copy exists to keep in sync.
- **Consequence:** Invalid coordinates (60 seconds) appear in the inspector and in the holding inspector, which users may type into a mount. A fix applied to one copy leaves the other wrong.
- **Recommended fix:** Put one `format_ra_hms`/`format_dec_dms` in the engine (Qt-free; for example next to ingest's `_parse_sexagesimal`) that rounds total seconds first and then splits into fields. Delete both UI copies.
- **How to verify the fix:** Parametrised unit tests at boundaries: 14.99999° -> '01h00m00.0s'; 359.99999° wraps to '00h00m00.0s'; Dec 10.99999° -> '+11°00′00″'; negative small Dec keeps its sign ('-00°00′30″').

#### [R-UI-SHELL-1] Worker teardown guards are defeated or missing in the shell and pages, against the project's own drain_worker rule

- **Dimension:** D2
- **Severity:** Medium (reviewer rated High)
- **Confidence:** High
- **Slice:** UI shell, pages, shared widgets, detail pane
- **Location:** `m110/ui/main.py`:993-994, 1083-1115, 1232-1264, 1447-1472; also m110/ui/pages/import_page.py 1055-1073; m110/ui/pages/planning.py 347-348, 859-874; m110/ui/pages/catalog.py 934-958 (MainWindow._clear_backup_worker / _on_update_checked / _on_enrich_done / _stop_worker; ImportPage._finish_worker; PlanningPage._on_worker_done/_on_plan_ready; CatalogPage._enrich_one_online)
- **Evidence:** widgets.drain_worker's docstring (widgets.py:738-765) and DONE.md:3995-4006 say every drop of a worker reference must wait before deleteLater, because done/failed are emitted inside run(). A bare drop leaves a live QThread whose `_stop_worker`-style guard 'checks `is not None` after the reference has already been cleared'. In this slice: main._clear_backup_worker does `self._backup_worker.deleteLater(); self._backup_worker = None` from the done/failed slot. main._on_update_checked sets `self._update_worker = None` from `done`. ImportPage._finish_worker does a bare `self._worker.deleteLater(); self._worker = None` from every done slot. PlanningPage._on_worker_done/_on_plan_ready set the reference to None while _stop_worker iterates `(self._worker, self._planner)`. Worse, MainWindow._EnrichWorker (bulk Simbad, network per object) is parented to the window and never appears in _stop_worker. CatalogPage._EnrichOneWorker has no aboutToQuit guard at all. tests/test_ui_modal_safety.py:252-275 scans only backup_pane, export_dialog, restore_dialog and publish_dialog, so none of these sites is checked.
- **Misread:** A reader sees `_stop_worker` (connected to aboutToQuit) waiting on the refresh, backup and update workers and on the import/planning workers, and concludes that quit is safe. The guard is a no-op once the done slot has cleared the reference, and the enrich workers are not covered at all.
- **Consequence:** Quitting while 'Enrich All Online…' or the per-object 'Enrich Online' runs, or in the window between a worker's done-emit and run() returning, destroys a running QThread at interpreter teardown. That is a qFatal/SIGABRT that error_report cannot catch. If the abort lands during catalog._write_library (a non-atomic write_text), library.toml can be truncated. New code copied from these files spreads the unsafe shape.
- **Recommended fix:** Route every drop through `x = drain_worker(x)`: main._clear_backup_worker, _on_update_checked, _on_enrich_done/failed, ImportPage._finish_worker/_stop_worker, PlanningPage._on_worker_done/_on_plan_ready. Add _enrich_worker to MainWindow._stop_worker, and add an aboutToQuit drain for CatalogPage._enrich_worker. Widen the regex scan in test_every_worker_dialog_drains_instead_of_bare_deletelater to every m110/ui/**/*.py, and to slots that assign a QThread attribute to None.
- **How to verify the fix:** With the scan widened to m110/ui, it fails on today's code and passes after the fix. A pytest-qt case that starts _EnrichWorker with a blocking fake enrich_online, then calls win._stop_worker() and closes the window, finishes without 'QThread: Destroyed while thread is still running'.
- **Independent verification:** *downgraded* → Medium. The cited code is accurate. main._EnrichWorker is parented to the window and never waited in _stop_worker (1447-1472), which drains only refresh, backup and update. CatalogPage._EnrichOneWorker has no aboutToQuit/closeEvent guard (it clears on `finished`, which is safer for the bare-drop race but still leaves nothing to wait at quit). _clear_backup_worker, _on_update_checked, ImportPage._finish_worker and PlanningPage's done slots drop references without drain_worker, against the rule in widgets.drain_worker and DONE.md. The scan in test_ui_modal_safety covers only four dialogs. Severity is inflated, though. In every cited worker the done/failed emit is the last statement of run(), so the bare-drop window is microseconds and on the shell it only matters at quit. The realistic failure is an abort when quitting during a user-started Simbad bulk/single enrich, which costs a crash dialog, not data. The library.toml truncation consequence needs the abort to land inside one write_text, which is speculative. This is a genuine D9/D2 policy drift with a crash-on-quit consequence: Medium. It largely overlaps R-UI-DIALOGS-02 for import_page.

#### [R-UI-SHELL-2] Processing sidebar badge (and page subtitle) double-count targets that are both ready-to-import and out-of-date or not-processed

- **Dimension:** D3
- **Severity:** Medium
- **Confidence:** Medium
- **Slice:** UI shell, pages, shared widgets, detail pane
- **Location:** `m110/ui/main.py`:865-879 (MainWindow._update_counts)
- **Evidence:** `nav.set_count("processing", ready + counts.get("out_of_date", 0) + counts.get("not_processed", 0))`, where ready counts queue rows with ready_for_import. build_derived.build_processing (build_derived.py:829-834) computes `counts` over all folders by status, and ready_for_import is an independent boolean on the same rows (line 803). ProcessingPage.reload (processing.py:96-121) shows each ready row once (`rest` excludes ready), but its subtitle adds the same overlapping numbers. `derived.load_processing()` is also read twice.
- **Misread:** That `counts` is the tally of the non-ready groups the Processing page shows, so adding `ready` gives the number of rows needing attention. In fact `counts` covers every folder, ready ones included.
- **Consequence:** The badge and subtitle overstate the queue: a target with finished Siril output waiting that is also 'not processed' counts twice. Users see a number that does not match the rows on the page. No test asserts the badge.
- **Recommended fix:** Compute the badge from the same partition the page uses: `len(ready) + sum(1 for f in queue if not f.get('ready_for_import') and f.get('status') in ('out_of_date','not_processed'))`, ideally from one engine helper that both main and ProcessingPage call. Read load_processing once.
- **How to verify the fix:** A test seeds one folder with status not_processed and ready_for_import=True and asserts nav.count_text('processing') == '1', and that the Processing subtitle agrees with the rows shown.

#### [R-UI-SHELL-3] RA/Dec sexagesimal formatters can emit 60 seconds (e.g. '+47°59′60″', '23h59m60.0s'); edge cases untested and the code is duplicated

- **Dimension:** D5
- **Severity:** Medium
- **Confidence:** High
- **Slice:** UI shell, pages, shared widgets, detail pane
- **Location:** `m110/ui/detail.py`:216-233 (_ra_hms / _dec_dms)
- **Evidence:** Seconds are computed as a float and formatted with rounding (`{ss:04.1f}`, `{ss:02.0f}`) after the minutes were truncated, with no carry. Checked by running the same code: _dec_dms(47.99999) -> '+47°59′60″', _dec_dms(10.9999) -> '+10°59′60″', _ra_hms(359.9999) -> '23h59m60.0s'. A Dec rounds up this way for any value whose arcseconds fall in [59.5, 60), about 1 in 120. tests/test_ui_pages.py:193-197 checks only easy values. An identical copy lives in m110/ui/holding_inspect_dialog.py:22-32. details_rows labels the value as being 'for mounts that want it'.
- **Misread:** The docstring examples and the passing tests suggest a correct conversion. A reader would not expect the formatter to produce an invalid sexagesimal value.
- **Consequence:** The inspector shows invalid coordinates for some objects, and a user typing them into a mount gets an error or a wrong value. A fix applied to one copy leaves the other wrong.
- **Recommended fix:** Round the total to the display precision first (e.g. total tenths of a second, or whole arcseconds), then divmod into fields. Put one implementation in the engine (next to ingest._parse_sexagesimal) and import it in both UI modules.
- **How to verify the fix:** Parametrized tests: 47.99999 -> '+48°00′00″', 359.9999 -> '00h00m00.0s' (or the agreed wrap), 10.9999 -> '+11°00′00″', and a round trip through ingest._parse_sexagesimal within tolerance.

#### [R-UI-SHELL-4] dark_gap_item contains a second, unreachable implementation after its return

- **Dimension:** D8
- **Severity:** Medium
- **Confidence:** High
- **Slice:** UI shell, pages, shared widgets, detail pane
- **Location:** `m110/ui/widgets.py`:247-304 (dark_gap_item)
- **Evidence:** Line 282 `return it` ends the live version (labels via dark_labels). Lines 283-304 follow as a complete older implementation: it builds the text from `_dark_temp` temperatures joined with '→' and `dark_temp_c`, and lists raw filenames in the tooltip. It is plausible code and never runs. pyflakes and default ruff do not flag it.
- **Misread:** A maintainer searching for the '→' temperature format or the `dark_temp_c` use lands in the dead half and edits it, thinking that changes the Dark cell in Sessions, Devices and the inspector.
- **Consequence:** Edits that have no effect, or confusion about which format is current. The shared Dark cell is rendered in three places, so the confusion spreads.
- **Recommended fix:** Delete lines 283-304.
- **How to verify the fix:** grep shows no code after the return. The existing dark_labels and dark-cell tests still pass.

#### [R-UI-SHELL-5] A malformed library.toml (LibraryParseError) is handled three different ways across the slice

- **Dimension:** D2
- **Severity:** Medium
- **Confidence:** Medium
- **Slice:** UI shell, pages, shared widgets, detail pane
- **Location:** `m110/ui/pages/catalog.py`:91, 266 (CatalogPage.__init__ / reload (with JournalPage.reload journal.py:88, OverviewPage._priority_rows overview.py:748, undo.RemoveFromLibraryCommand undo.py:80))
- **Evidence:** Caught and shown to the user: main._fill_missing_metadata (main.py:1194-1198) and CatalogPage._fill_one (catalog.py:895-899). Swallowed as an empty Library with `except Exception: lib = {}`: OverviewPage._catalog_table (535-538), PlanningPage._render_plan (420-423) and _render_ranking (791-794), ImportPage._catalog_ids (461-467). Not caught at all: CatalogPage.__init__/reload, JournalPage.reload, OverviewPage._priority_rows and RemoveFromLibraryCommand. catalog.load_library raises LibraryParseError for any hand-edit typo (catalog.py:47-72).
- **Misread:** The explicit catch in two menu handlers suggests the UI handles a bad library.toml. In practice it can crash MainWindow construction (CatalogPage is built in __init__) or abort `for p in self.pages: p.reload()` in _apply_refresh midway. In the swallowing pages it silently shows an empty Library (for example, the holding-area object pickers list no objects).
- **Consequence:** A one-character typo in library.toml gives an unexplained launch failure or a half-reloaded window after a sync, while other pages pretend the Library is empty. Debugging needs tracing through every page.
- **Recommended fix:** Pick one policy: load the Library once per sync in the shell, catch LibraryParseError there, and show the actionable message (it already carries file and line). Pages then receive the loaded dict or a 'library unavailable' state. At minimum, replace `except Exception` with `except catalog.LibraryParseError` and make CatalogPage/JournalPage tolerate it.
- **How to verify the fix:** A pytest-qt test that writes an invalid library.toml and constructs MainWindow (with _ready=False) gets a single visible error state, no exception, and every page still constructed.

#### [R-X-1] settings.json is read-modify-written non-atomically from several threads and processes; a torn read silently becomes {} and the next save wipes all settings

- **Dimension:** D2
- **Severity:** Medium (reviewer rated High)
- **Confidence:** Medium
- **Slice:** Cross-cutting (D9/D11/D12)
- **Location:** `m110/config.py`:107-111, 124-136 (_read_settings / save_setting (callers: m110/backup/slots.py:168-195 update_slot/record_backup; m110/backup/__init__.py:69-82 create_snapshot; m110/ui/update_notice.py:34-45 UpdateCheckWorker.run -> updates.record_check; m110/ui/main.py:898-900 _on_sidebar_resized))
- **Evidence:** `_read_settings` is `try: return json.loads(SETTINGS_FILE.read_text()) except Exception: return {}`. `save_setting` does `s = _read_settings(); s[key] = value; SETTINGS_FILE.write_text(json.dumps(s))`: a truncating write with no tmp+os.replace and no lock. Writers run concurrently. `backup.create_snapshot` (on a QThread worker) calls `record_backup` -> `update_slot` -> `save_slot` -> `save_setting`. `UpdateCheckWorker.run` (a QThread) calls `updates.record_check` -> `save_setting`. The GUI thread saves on every splitter move (main.py:900), view-mode change and zoom (catalog.py:754/777, media.py:238/400). The separate m110-mcp process reads the same file (`assistant_direct_save`, weights, active site). `update_slot`'s docstring promises 'read-modify-write, so a writer that owns some fields ... never clobbers the rest'.
- **Misread:** A reader takes save_setting and update_slot as safe per-key updates from any thread, as the update_slot docstring claims. In fact two concurrent writers lose one update, and a reader that hits the truncate-then-write window gets {}. If that reader is itself a save_setting, it writes back a file holding only its own key.
- **Consequence:** Lost updates (for example last_backup_at, so the auto-backup repeats) and, in the torn-read case, loss of every preference. Losing data_root means the next launch silently opens the default store, which looks to the user like their library vanished. external_app_paths, backup slots and assistant settings go with it. Nothing is logged, because the bare except hides the parse failure.
- **Recommended fix:** Have save_setting write to a temp file and os.replace it, and hold a module-level threading.Lock around the read-modify-write. In save_setting, read with a strict reader that raises (or logs and aborts) on JSONDecodeError instead of treating an unparseable file as empty. Keep the tolerant {} fallback only for get_setting.
- **How to verify the fix:** Test 1: N threads each call save_setting with distinct keys concurrently, and every key is present afterwards. Test 2: write a truncated settings.json, call save_setting('x', 1), and assert the call refuses (or the original bytes survive) rather than producing {"x": 1}.
- **Independent verification:** *downgraded* → Medium. The code matches the claim. _read_settings (m110/config.py 107-111) turns any failure into {} through a bare except. save_setting (124-136) is read-modify-write followed by write_text, which truncates first: no temp file plus os.replace, and no lock. It is reached from QThreads (UpdateCheckWorker.run → updates.record_check at update_notice.py 34-45; the backup worker → record_backup → update_slot → save_slot at slots.py 168-195) as well as the GUI thread. update_slot's docstring ('never clobbers the rest') overstates what it guarantees. The misread is real. Discounting severity for what actually happens: the torn-read path needs a reader to land in the window between open(O_TRUNC) and a single small write(), microseconds per save. The lost-update path's realistic victims are low-value keys: splitter width, last_check, and last_backup_at, which is used for the summary only, since the due-checks use list_snapshots. That contradicts the claim's 'auto-backup repeats'. Store content is never touched, and a lost data_root is fixable by re-picking the folder. The silent {} fallback and the non-atomic write (also exposed to a crash mid-write) are worth fixing with a tmp+replace write and a lock or a single writer. But the consequence is rare and recoverable, so Medium rather than High.

#### [R-X-10] Six byte-identical hand-rolled TOML string quoters, none escaping control characters, each behind a tolerant loader

- **Dimension:** D9
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Cross-cutting (D9/D11/D12)
- **Location:** `m110/integration_goals.py`:100-101 (_q (also m110/catalog.py:314-315 _q; m110/goals.py:307-308 _q; m110/devices.py:203-204 _q; m110/planning_config.py:286-288 _toml_str; m110/pins.py:75-77 _quote; plus ingest.add_alias using json.dumps and migrate._remove_library_blocks line-stripping))
- **Evidence:** All six functions are exactly `'"' + str(s).replace('\\', '\\\\').replace('"', '\\"') + '"'`. TOML basic strings forbid raw control characters (newline, tab is allowed, U+0000-U+001F otherwise), so any value carrying one produces an unparseable file. The loaders for goals, pins and integration_goals treat a parse failure as 'empty', and their writers rewrite the whole file. ingest.add_alias uses json.dumps instead, which escapes control characters but emits \uD83D-style surrogate pairs for non-BMP characters, which TOML rejects. Inputs reach these writers from the MCP (goal reason, pin slugs per R-X-9), from QLineEdit text, and from header-derived device keys. Root cause of R-LIBRARY-01 across every per-store preference file.
- **Misread:** Each module looks self-contained and correct, so a fix to one quoter (as R-LIBRARY-01 recommends) appears to close the bug class.
- **Consequence:** Fixing integration_goals alone leaves pins, goals, devices, site profiles and library.toml with the same silent-loss path. LLM editors copy the nearest quoter, which spreads the bug.
- **Recommended fix:** One shared `toml_string(s)` in a small engine module, escaping per the TOML spec (\b \t \n \f \r \" \\ and \uXXXX/\UXXXXXXXX for other controls, never surrogates). Use it from all six writers and from ingest.add_alias.
- **How to verify the fix:** One parametrized round-trip test over every writer: values containing '\n', '\x00', '"', '\\', a tab and an emoji are written, then tomllib.loads returns the identical string.

#### [R-X-12] SECURITY_ASSESSMENT.md contradicts the code in at least ten places

- **Dimension:** D8
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Cross-cutting (D9/D11/D12)
- **Location:** `docs-archive/SECURITY_ASSESSMENT.md`:56-60, 69, 92-107, 127-142, 161-174, 183-189, 211-215, 276-282, 343-350 (§1 out of scope, §2.1, §2.2, §2.4, §2.5, F3, F7, F9)
- **Evidence:** New drift found in this pass: §1 says 'no secrets at rest ... M110 still holds no credential of any kind', but backup/backends/s3.py:27-44 and 122-151 store the S3 secret key in the OS keyring (handled well, in one place, but undocumented). §2.4 says 'Read tools resolve by enumeration', which plan_stack and plan_stackhammer do not (R-X-3). F3 misstates Pillow's default and the effect of the change (R-X-8). F7 bounds the publish impact to 'an off-site link or image reference', but journal_html is rendered with raw-HTML passthrough and `|safe` (R-X-13). F9's reachability premise is contradicted by the project's own envelope tests (R-X-9). Already reported by slices: §2.1 'all user-initiated except the update check' (R-LIBRARY-04, and the S3/Sesame network paths), §2.2 subprocess inventory and 'Open folder goes through QDesktopServices' (R-PROCESSING-6, R-UI-SHELL-13, R-UI-DIALOGS-08), §2.4 SAFE_WRITE counts, direct save and '_validate ... not a finding today' (R-ASSISTANT-PLANNING-10, -4, -1), §2.5 'backup.py byte-copies' (R-BACKUP-PUBLISH-8), §2.1 ghpages over-sharing (R-BACKUP-PUBLISH-2).
- **Misread:** A reviewer, or a model asked to review a change against the threat model, takes the assessment as the current security model. That leads to wrong conclusions about secrets, model-controlled paths, image-bomb protection and the reach of apply.
- **Consequence:** Security review is anchored on false invariants, and new code is justified by guarantees that do not hold.
- **Recommended fix:** Refresh the assessment against v1.0.0-beta.1 and list each invariant with the test that enforces it, so drift becomes a test failure rather than prose rot. Example: '§2.4 enumeration -> test_stacking_tools_refuse_paths'.
- **How to verify the fix:** Each invariant in the refreshed document names a test, and those tests exist and pass.

#### [R-X-2] Assistant's how_to_run names a target that m110-stack resolves cwd-first and against its own data root, so the run can stack, and clean, a different folder than the one planned

- **Dimension:** D2
- **Severity:** Medium (reviewer rated High)
- **Confidence:** Medium
- **Slice:** Cross-cutting (D9/D11/D12)
- **Location:** `m110/assistant/tools/stacking.py`:136-151, 318-339 (plan_stack how_to_run (also m110/assistant/tools/stackhammer.py:160-172; m110/stacking.py:150-175 resolve_input, 132-147 resolve_layout, 920-950 clear_scratch, 2655-2664 final cleanup; m110/running_app.py:159-171 stacker))
- **Evidence:** plan_stack measures `_resolve_dir(target)` = Images/<target>/siril (or the target dir) under the server's DATA_ROOT. The comment at 318-322 says the command uses the 'capture-folder name, never by path ... `m110-stack` resolves the name against the store itself', and the description tells the model to 'Give `how_to_run` VERBATIM'. The command is `shell_command(stk['argv'], name, '--run', ...)`, with no cwd and no data-root argument. stacking.resolve_input does `p = Path(spec); if p.exists(): return p`, so a cwd-relative folder is checked first, and only then the store, resolved from the CLI's own M110_DATA_ROOT/settings rather than the server's pinned M110_DATA_ROOT. resolve_layout accepts a loose folder of FITS and returns its *parent* as the working dir. clear_scratch at run start and the final rmtree then act on `<parent>/process` (R-PROCESSING-1).
- **Misread:** Reader (and model) believe the pasted command stacks exactly the folder whose proposal was just reviewed, inside the store.
- **Consequence:** If the user's shell sits in a folder that contains a same-named directory of subs (common for Siril users, e.g. ~/Astro with ~/Astro/M51), or the CLI's store differs from the server's pinned store, the run stacks other data. It also clears that folder's parent `process/`, which can be the user's own Siril project scratch since it holds .seq files. A proposal shown in good faith becomes a destructive command elsewhere.
- **Recommended fix:** Give the assistant an unambiguous, store-only form: for example `m110-stack --target NAME`, which never consults cwd, plus the data root when the server's root differs from the CLI's default. Alternatively, have resolve_input refuse a bare name that matches both a cwd path and a store folder. Make the comment state the resolution rule the code implements.
- **How to verify the fix:** Test: chdir into a tmp dir containing `M51/` with FITS files, run resolve_input on the exact argument plan_stack emits, and assert it returns the store's Images/M51/siril, or raises on the ambiguity.
- **Independent verification:** *downgraded* → Medium. Confirmed: stacking.resolve_input checks `Path(spec).exists()` relative to cwd before looking up the store name. The comment in assistant/tools/stacking.py (~318-322), 'm110-stack resolves the name against the store itself', is therefore inaccurate (D8). The command carries no cwd or data-root pin, and resolve_layout accepts a loose folder and returns its parent as the working dir. The consequence is narrower than claimed. It needs the user's shell to sit in a directory that holds a same-named folder of FITS (a fresh Terminal starts in ~). The CLI and the GUI normally share the data root through ~/.m110/settings.json, and running_app already compares data_root (running_app.py:152). The run prints 'Running Siril in <working>' before doing anything expensive. The destructive part is limited: clear_scratch only removes a process/ dir that holds a Siril .seq (an explicit containment check documented in its docstring), and the final rmtree only removes `<working>/process` after a verified stack. That is Siril scratch, regenerable intermediates, not lights or user output. A real doc/behaviour mismatch with a contained, visible consequence: Medium.

#### [R-X-3] plan_stack / plan_stackhammer join the model-supplied target into a path with no single-segment check, contradicting the 'resolve by enumeration' invariant

- **Dimension:** D12
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Cross-cutting (D9/D11/D12)
- **Location:** `m110/assistant/tools/stacking.py`:46-58, 67-103 (_filter_jobs / _resolve_dir (also m110/assistant/tools/stackhammer.py:51-60 job_dir, 128-135; m110/config.py:215-220 target_dir/lights_dir, 457-474 siril_dir/siril_job_dir))
- **Evidence:** `_resolve_dir(target, filt)` uses `config.siril_dir(target)`, `config.lights_dir(target)` and `config.target_dir(target)`, which are plain `IMAGES_DIR / name`. With pathlib, an absolute `target` replaces IMAGES_DIR entirely and `..` walks out, so any folder anywhere holding `siril/` or `lights/` is measured. Its FITS header facts (exposures, nights, temperatures, filter split, frame counts) go back to the model. plan_stackhammer also runs the external binary on that folder. The model-supplied filter is checked against enumerated job names (good), but the target is not. By contrast get_processing_state, saved_plans, get_image and get_skill all resolve by enumeration. The apply-side `_preset_job_dir` refuses '/x', and tests/test_assistant_stackhammer.py:190-207 covers only the apply side. There is no traversal test for the read tools. SECURITY_ASSESSMENT §2.4: 'Read tools resolve by enumeration, not by path ... there is no model-controlled arbitrary-file-read'. The R-PROCESSING lead also assumed this path was enumeration-only.
- **Misread:** A reviewer trusts §2.4 and the lead's note, and concludes that the assistant cannot point the stacker at a path outside the store.
- **Consequence:** Header metadata and file counts from outside the store reach a third-party model, and a binary runs on an arbitrary folder. The `how_to_run` command then carries that path, which feeds R-X-2 and R-PROCESSING-1. Reachable through F7-style injection, since a model only needs to guess a path such as ~/Pictures/....
- **Recommended fix:** At the top of _resolve_dir, require `target` to be one of `[p.name for p in IMAGES_DIR.iterdir() if p.is_dir()]` (the error message already builds this list). Do the same in job_dir.
- **How to verify the fix:** Parametrized test: plan_stack and plan_stackhammer with target='/tmp/x' (where /tmp/x/lights holds a FITS file) and target='../..' both raise ToolError, and the tmp folder is never opened.

#### [R-X-4] MCP errors reach the model in three wire shapes, and a malformed library.toml becomes 'failed unexpectedly. See the M110 server log', a log that does not exist

- **Dimension:** D11
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Cross-cutting (D9/D11/D12)
- **Location:** `m110/assistant/mcp_server.py`:138-183 (on_call_tool (also m110/assistant/store.py:14-28 require_store; m110/catalog.py:41-80 LibraryParseError; m110/derived.py:16-20 _load))
- **Evidence:** ToolInputError (schema-level bad argument) -> `CallToolResult(..., is_error=True)`. ToolError -> a successful result with text 'Error: ...' and no is_error. That includes argument errors a tool body detects ('Give exactly one of: minutes, clear.', 'date must be YYYY-MM-DD', 'Unknown telescope model'). Any other exception -> a successful result reading 'Error: <name> failed unexpectedly. See the M110 server log.' mcp_server never calls logsetup.setup_logging, and the traceback goes to stderr, which only the MCP client's own log captures. catalog.load_library raises LibraryParseError, a message written for a user to fix their file. derived._load raises a bare JSONDecodeError on a torn derived file. Neither is a ToolError, and no tool catches either, although StoreUnavailable exists precisely so 'the model can then tell the user what's actually wrong'.
- **Misread:** Reader assumes store-health failures surface to the model with an actionable message, as store.py's docstring promises, and that one class of mistake (a bad argument) gets one error shape.
- **Consequence:** The likeliest real failure, a hand-edit mistake in library.toml, leaves the model and the user with no path forward. The model cannot tell an argument error caught in a tool body from a result. The pointer to a 'server log' sends the user looking for a file that isn't there.
- **Recommended fix:** In call_with_media (or on_call_tool), map catalog.LibraryParseError and json.JSONDecodeError from derived/ to StoreUnavailable, carrying the file name. Either set is_error on ToolError too, or split a ToolArgumentError that tool bodies raise for argument problems. Make the unexpected-error text name where stderr actually goes (the MCP client's log).
- **How to verify the fix:** Test: write invalid TOML to library.toml, call get_object, and assert the payload names library.toml. Test: propose_integration_goal with both minutes and clear returns the same error shape as a missing required argument.

#### [R-X-5] LibraryParseError is a typed contract caught by name in two UI sites; about 12 engine and UI sites downgrade it to an empty library with no log

- **Dimension:** D9
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Cross-cutting (D9/D11/D12)
- **Location:** `m110/prioritize.py`:450-453 (build_contexts (also m110/objects.py:72-79 object_folder_name; m110/fieldguide.py:122-125 render_markdown; m110/catalog.py:336-344 load_coords; m110/ingest.py:317, 472, 1095, 1246, 1503, 1610, 1673; m110/ui/pages/overview.py:537; m110/ui/pages/planning.py:422, 793; m110/ui/pages/import_page.py:465; caught by name only at m110/ui/main.py:1196 and m110/ui/pages/catalog.py:897))
- **Evidence:** catalog.load_library raises LibraryParseError with a user-facing message: 'we never auto-rewrite a corrupt file'. Elsewhere the dominant idiom is `try: lib = catalog.load_library() except Exception: lib = {}`. prioritize.build_contexts then computes ranking contexts without the library and caches them in derived/prioritized.json, which every assistant ranking tool reads. objects.object_folder_name falls back to the raw slug, so journal reads and writes silently target Objects/<slug>/ (the F9 path). ingest silently loses identification in 7 places. The MCP tools let it escape as an unexpected error (R-X-4). This extends R-UI-SHELL-5 and the ingest lead to the engine and the assistant.
- **Misread:** A reader of catalog.py believes a malformed library.toml is surfaced to the user. A reader of any one call site believes `except Exception` there is a harmless best-effort fallback.
- **Consequence:** A single typo in library.toml produces quietly wrong rankings (persisted), journal writes to the wrong folder, degraded ingest, and generic assistant errors. Diagnosis then requires finding which of about 14 sites swallowed it.
- **Recommended fix:** Where degrading really is intended, catch `catalog.LibraryParseError` explicitly and log it to the 'm110' logger. Elsewhere let it propagate. In particular, build_contexts should refuse to write prioritized.json, and object_folder_name should raise, not fall back, on a parse error.
- **How to verify the fix:** Test: malformed library.toml -> refresh_prioritized does not write prioritized.json, and a warning is logged. objects.journal_path raises rather than returning Objects/<slug>/. A grep test fails on `except Exception` directly wrapping load_library.

#### [R-X-6] Project-wide rules are enforced by tests scoped to hard-coded subsets, and the code outside each subset already violates the rule

- **Dimension:** D5
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Cross-cutting (D9/D11/D12)
- **Location:** `tests/test_assistant_registry.py`:388-392 (test_assistant_package_is_qt_free (also tests/test_stacking.py:1083-1110 test_every_siril_spawn_sanitizes_the_child_environment; tests/test_ui_modal_safety.py:250-275; m110/logsetup.py:61-62; m110/publish/ghpages.py:84-87, 104-106; m110/ui/backup_pane.py:935-940; m110/ui/publish_dialog.py:343-348; m110/ui/widgets.py:475))
- **Evidence:** CLAUDE.md states three universal rules: 'Engine stays Qt-free (no PySide6 in m110/*.py)', 'Every launched tool gets launch._child_env()', and 'Drop every worker reference through widgets.drain_worker'. The only Qt-free test scans m110/assistant. No test covers m110/*.py, and logsetup imports m110.ui.about_dialog (R-LIBRARY-10). The env-sanitizer test parses only `inspect.getsource(stacking)`. ghpages' `git` (run/Popen), the UI's `open`/`xdg-open` copies and the Windows explorer branch pass no env. In a frozen Linux build, LD_LIBRARY_PATH then points the system git/ssh at the bundled libraries. The drain_worker guard lists four modules (R-UI-DIALOGS-02, R-UI-SHELL-1).
- **Misread:** A contributor sees a test named like a global guarantee ('every spawn', 'Qt-free') pass, and concludes the rule holds repo-wide.
- **Consequence:** Violations land silently. These failures by design appear only in a frozen build or at shutdown (the SIGABRT and qFatal classes CLAUDE.md warns about), so the narrow test gives false confidence exactly where manual testing can't help.
- **Recommended fix:** Make each guard discover its scope. The Qt-free test should walk m110/**/*.py excluding m110/ui and reject both `PySide6` and `m110.ui` imports. The spawn test should AST-walk every m110 module for subprocess.run/Popen (and os.startfile) and require `env=` or an allowlist entry with a reason. The drain test should glob m110/ui/**/*.py.
- **How to verify the fix:** The widened tests fail on today's tree (logsetup, ghpages, backup_pane, publish_dialog, widgets.py:475, import_dialog, ingest_dialog) and pass after the fixes or explicit allowlisting.

#### [R-X-7] 'Read-only' MCP tools reach an engine writer transitively: load_library's self-heal rewrites library.toml from the server process

- **Dimension:** D2
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Cross-cutting (D9/D11/D12)
- **Location:** `m110/catalog.py`:66-76 (load_library self-heal (reached from m110/assistant/tools/objects.py:50, library.py:36, images.py:67, proposing.py:254, 324; claim at m110/assistant/registry.py:7-10; proof at tests/test_assistant_registry.py:171-229, 241-301))
- **Evidence:** On TOMLDecodeError with duplicate blocks, load_library does `config.LIBRARY_TOML.write_text(healed)` and print()s. get_object, list_objects, get_image, propose_journal_entry and propose_integration_goal all call load_library, and their descriptions end 'Read-only'. The registry docstring says 'Nothing here may write to the data store ... see tests/test_assistant_readonly.py, which proves it three ways'. That file does not exist; the proof lives in test_assistant_registry.py. Layer 3 there is an AST scan of direct call names against ENGINE_WRITERS, so it is non-transitive. ENGINE_WRITERS also omits restore_into_store, sweep_objects, update_slot, save_slot, record_backup and set_secret. Layers 1 and 2 run only on seed fixtures that never contain duplicate blocks. This adds the transitive path and the server-process race to R-ASSISTANT-PLANNING-3 and R-LIBRARY-08.
- **Misread:** A reviewer trusts 'proves it three ways' and concludes that no tool can write outside the outbox under any store state.
- **Consequence:** The MCP server process rewrites the user's library file while the GUI may be appending to it. A GUI append that lands between the server's read_text and write_text is lost. The guarantee the security assessment's apply-path argument rests on is weaker than stated.
- **Recommended fix:** Give load_library a `heal: bool = True` parameter and pass heal=False from a read-only accessor that the assistant uses, or move the heal into the app's startup sync. Point the registry docstring at the real test. Add a layer-1 case seeded with a duplicate block.
- **How to verify the fix:** Test: seed library.toml with a duplicated [catalog.m31] block, call every registered tool, and assert library.toml is byte-identical (extend layer 1 with this fixture).

#### [R-X-8] The F3 decompression-bomb 'ceiling' raises Pillow's default limit, is set as a process-global only when _open_image runs, and does not cover FITS/TIFF

- **Dimension:** D12
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Cross-cutting (D9/D11/D12)
- **Location:** `m110/build_images.py`:56-68 (_open_image (also m110/webexport.py:201; m110/ui/export_dialog.py:36; docs-archive/SECURITY_ASSESSMENT.md:343-350 F3))
- **Evidence:** `Image.MAX_IMAGE_PIXELS = 300_000_000` is assigned inside _open_image, with a comment framing it as a 'ceiling' that 'stops the attack'. Pillow's default is 89,478,485 (confirmed in the project venv). Pillow warns above MAX and raises DecompressionBombError only above 2*MAX. So the error threshold moved from about 179 MP to 600 MP, a loosening. F3 says the default was '~178 MP warn' and that 'Pillow raises past' 300M; both numbers are wrong. Because the assignment is a side effect of the first _open_image call, webexport's and export_dialog's Image.open get whichever limit happens to be in force. The FITS branch (fits.open -> astype float32) and the tifffile path have no size check at all.
- **Misread:** A reviewer believes M110 tightened image decoding against bombs and that every decode site is covered.
- **Consequence:** A crafted raster of up to 600 MP decodes with only a warning (several GB in RGB) during refresh or assistant vision, risking memory exhaustion of the GUI or MCP server. The documented mitigation gives false assurance.
- **Recommended fix:** Set the limit once at import in a single module, named for what it is (for example `MAX_DECODE_PIXELS`, with the 2x semantics written into the code), and have all decode sites go through one opener. Add an explicit pixel-count check from the FITS NAXIS/TIFF shape before allocating. Correct F3.
- **How to verify the fix:** Test: a PNG header claiming 400 MP is refused by every decode entry point (build_images, webexport, the export dialog helper, vision). A FITS header with NAXIS1*NAXIS2 above the limit is refused before data access.

#### [R-X-9] Proposal inputs are validated inconsistently across propose tools and apply handlers; a pin slug carrying a newline silently erases every pin

- **Dimension:** D11
- **Severity:** Medium
- **Confidence:** High
- **Slice:** Cross-cutting (D9/D11/D12)
- **Location:** `m110/assistant/tools/proposing.py`:171-216 (propose_pins (also m110/assistant/apply.py:160-184 _apply_set_weights/_apply_set_pins/_apply_append_journal, 224-260 _preset_job_dir/_apply_set_stackhammer_preset; m110/pins.py:29-49, 75-87; tests/test_assistant_stackhammer.py:190-207; docs-archive/SECURITY_ASSESSMENT.md:276-282))
- **Evidence:** propose_journal_entry and propose_integration_goal reject slugs not in the library. propose_pins only does `s.strip().lower()`, so any string, including one with an embedded newline or `]`, is staged. On apply, `_apply_set_pins` passes the strings to pins.set_state, whose `_quote` escapes only `\` and `"`. The resulting pins.toml fails to parse, `pins.load()` returns {} on TOMLDecodeError, and the next set_state rewrites the file with only the new entries (the R-LIBRARY-01 shape, reachable through a model tool). Trust in the envelope also differs per handler: `_preset_job_dir` says 'a proposal is a file an assistant wrote, and it does not get to choose where M110 writes', and tests assert 'apply does not trust the envelope', but only for presets. `_apply_set_weights` splats `**payload['weights']` (TypeError on an unknown key), and `_apply_append_journal` trusts `slug` (F9). F9 calls this 'not currently reachable' because 'envelopes reach the outbox only through that tool'. That premise is the one the preset tests reject.
- **Misread:** Seeing `_preset_job_dir` and its test, a reader assumes every apply handler treats the payload as untrusted, and that every propose_* tool validates its slugs.
- **Consequence:** A model mistake or an F7 injection can stage a pin proposal whose acceptance silently wipes all pins, and the next write makes the loss permanent. A hand-edited or forged envelope reaches the journal writer and the weights constructor unvalidated.
- **Recommended fix:** Validate slugs against catalog.load_library() in propose_pins, as the sibling tools do. Add one `_require_library_slug(payload)` / type-check helper used by every handler in apply.py. Make pins._write refuse a key containing control characters (see R-X-10).
- **How to verify the fix:** Extend test_apply_does_not_trust_the_envelope to set_pins, append_journal and set_weights with crafted payloads ('a\nb', '../x', unknown weight keys): each must raise ApplyError and leave pins.toml, Objects/ and settings byte-identical. propose_pins(pin=['m31\nm33']) must raise ToolError.

### Low (65)

#### [R-ASSISTANT-PLANNING-10] Two allowlists define 'applicable' actions: SAFE_WRITE_ACTIONS (seven, with handler strings that are never dispatched) and _HANDLERS (five)

- **Dimension:** D1
- **Severity:** Low
- **Confidence:** High
- **Slice:** MCP assistant and the planning engine it exposes
- **Location:** `m110/assistant/proposals.py`:35-43 (SAFE_WRITE_ACTIONS)
- **Evidence:** SAFE_WRITE_ACTIONS maps seven actions to strings such as 'fieldguide.save' and 'prioritize.save_strategy'. Every envelope carries `apply.safe_write: action in SAFE_WRITE_ACTIONS` and `handler: <string>`. apply.py has its own `_HANDLERS` with five entries (apply.py:259-265); set_strategy and save_field_guide carry safe_write=True but no handler exists, and the handler strings are documentation only. SECURITY_ASSESSMENT §2.4 still says 'an allowlist of five … three have handlers'.
- **Misread:** A reader sees `apply.handler: "fieldguide.save"` / `safe_write: true` in an envelope and assumes it is dispatchable. A reviewer trusts the assessment's five/three count.
- **Consequence:** Adding an action means editing two lists in two modules. A forgotten _HANDLERS entry fails only at click time with 'doesn't know how to apply … yet'.
- **Recommended fix:** Derive one from the other: a test asserting `set(_HANDLERS) <= set(SAFE_WRITE_ACTIONS)` and listing the deliberately unhandled ones. Or drop the unused handler strings. Update the assessment's counts.
- **How to verify the fix:** The new set-relation test passes. SECURITY_ASSESSMENT §2.4 reflects seven/five.

#### [R-ASSISTANT-PLANNING-11] tools/guides.py holds get_skill while tools/docs.py holds the saved field-guides tool

- **Dimension:** D3
- **Severity:** Low
- **Confidence:** High
- **Slice:** MCP assistant and the planning engine it exposes
- **Location:** `m110/assistant/tools/guides.py`:1-51 (get_skill)
- **Evidence:** guides.py registers `get_skill` (procedures). docs.py registers `saved_plans`, which reads field guides via fieldguide.list_guides. Everywhere else in the codebase 'guide' means a field guide (fieldguide.py, 'Saved field guides', Plans/).
- **Misread:** A maintainer looking for the field-guide read tool opens guides.py and finds skills; one looking for skills or documentation opens docs.py and finds Plans/ access.
- **Consequence:** Wasted navigation, and edits landing in the wrong module (e.g. containment rules for Plans/ reviewed in the wrong file).
- **Recommended fix:** Rename the modules to tools/skills.py (or get_skill.py) and tools/saved_plans.py, and update tools/__init__.py.
- **How to verify the fix:** Registry tests (test_registry_is_populated, test_engine_provenance_resolves) still pass after the rename.

#### [R-ASSISTANT-PLANNING-12] A proposal's target.slug can hold a capture folder plus filter ('M51/LP'), which check_drift then reads as a journal slug

- **Dimension:** D3
- **Severity:** Low
- **Confidence:** Medium
- **Slice:** MCP assistant and the planning engine it exposes
- **Location:** `m110/assistant/tools/stackhammer.py`:247, 271 (propose_stackhammer_preset)
- **Evidence:** `name = f"{target}/{filter}" if filter else target` is followed by `target={"slug": name}`. Elsewhere target.slug is a Library slug. `apply.check_drift` always calls `proposals.store_fingerprint(journal_slug=(envelope.get("target") or {}).get("slug"))` (apply.py:58-59) before branching on the action, so it hashes `objects.read_journal_text("M51/LP")`. outbox._describe also surfaces it as `target`.
- **Misread:** A reader assumes `target.slug` is always a catalog slug, which is the convention the schema and other tools state ('Object slug, e.g. m51'). Capture folder and object slug are distinct concepts per DATA_MODEL.
- **Consequence:** A wasted, path-like journal read on every Stackhammer drift check, and a latent bug for any future code that uses target.slug as an object key.
- **Recommended fix:** Use a distinct key, e.g. `target={"capture_folder": target, "filter": filter}`, and compute journal_slug in check_drift only for actions that need it.
- **How to verify the fix:** test_assistant_stackhammer: envelope['target'] has no 'slug'. check_drift for set_stackhammer_preset does not call read_journal_text (monkeypatch spy).

#### [R-ASSISTANT-PLANNING-13] load_device's default argument is a sentinel meaning 'the active telescope', not the file the name designates

- **Dimension:** D3
- **Severity:** Low
- **Confidence:** High
- **Slice:** MCP assistant and the planning engine it exposes
- **Location:** `m110/planning_config.py`:266-281 (load_device)
- **Evidence:** `def load_device(name: str = LEGACY_DEVICE_PROFILE, path=None)`: `if path is None and name == LEGACY_DEVICE_PROFILE:` resolves via active_device_key → device_for, which reads derived/devices.json and devices.toml. Only when no device is known does it fall back to profiles/device.toml. An explicit `load_device("device")` therefore does not load device.toml. night_track and plan_night call it with no arguments whenever `device is None`.
- **Misread:** A caller passing the legacy profile name explicitly expects that profile file. A reader of night_track's 'device defaults to the store's device profile' expects a profile file, not registry plus rollup resolution.
- **Consequence:** Confusing behaviour when debugging plans ('I edited device.toml and nothing changed'), and hidden extra I/O (derived/devices.json + registry) on each defaulted call.
- **Recommended fix:** Split into `load_active_device()` (the no-argument behaviour) and `load_device_profile(name, path)`, keeping `load_device` as a thin alias. Update the night_track/plan_night docstrings to say 'the active telescope'.
- **How to verify the fix:** Existing test_planning_device tests pass. A new test shows load_device_profile('device') reads the TOML even when a device is registered.

#### [R-ASSISTANT-PLANNING-14] Site profile TOML is applied with setattr and no type check; failures surface far away and are misattributed to astropy

- **Dimension:** D4
- **Severity:** Low
- **Confidence:** Medium
- **Slice:** MCP assistant and the planning engine it exposes
- **Location:** `m110/planning_config.py`:190-207 (load_site)
- **Evidence:** `for k, v in raw.get("site", {}).items(): if hasattr(site, k) and k != "profiles_dir": setattr(site, k, v)`, with no coercion or validation of latitude_deg, longitude_deg, elevation_m or timezone. Profiles are user-editable files. A string latitude or a bad IANA name raises only inside to_utc / astropy, inside `observability`. build_contexts catches each failure and logs 'this usually means the astronomy engine (astropy) could not be loaded' (prioritize.py:562-565). In the MCP tools, `site.tz` raises from inside ToolResult serialization, giving 'failed unexpectedly'.
- **Misread:** A reader assumes a loaded Site has float coordinates and a valid timezone, since the dataclass annotations say so. The log message points the next debugger at astropy.
- **Consequence:** Hand-edited profile typos lead to a misdirected investigation and an empty or degraded ranking.
- **Recommended fix:** Validate at the boundary: coerce numeric fields with float(), check ZoneInfo(timezone) in load_site, and raise ValueError naming the profile and field. The UI already handles ValueError for masks.
- **How to verify the fix:** Test: a profile with `latitude_deg = "forty"` or `timezone = "Mars/Base"` makes load_site raise ValueError mentioning the field.

#### [R-ASSISTANT-PLANNING-15] cli_add_command builds a POSIX shell line with Windows quoting rules and a raw double-quoted data root

- **Dimension:** D9
- **Severity:** Low
- **Confidence:** Medium
- **Slice:** MCP assistant and the planning engine it exposes
- **Location:** `m110/assistant/client_config.py`:202-214 (_quoted_command / cli_add_command)
- **Evidence:** `_quoted_command` applies `subprocess.list2cmdline([c])` (MSVC quoting) only when a component contains a space. `cli_add_command` interpolates `--env M110_DATA_ROOT="{root}"` verbatim. A root containing `"`, `$` or a backtick produces a broken or expanded command when pasted into zsh/bash. `_quoted_command`'s `data_root` parameter is unused. running_app.shell_command, used for how_to_run, uses shlex.quote, a second quoting dialect for the same job.
- **Misread:** Readers assume the copyable command is shell-safe, as the how_to_run commands are.
- **Consequence:** A user with an unusual data-root path gets a command that registers the wrong M110_DATA_ROOT. The server then reports StoreUnavailable, which is hard to trace back.
- **Recommended fix:** Use shlex.quote on POSIX (keep list2cmdline only for win32) for every word including the env value. Drop the unused parameter, or reuse running_app.shell_command.
- **How to verify the fix:** Test: cli_add_command(Path('/tmp/a $b"c')) round-trips through shlex.split to the expected argv.

#### [R-ASSISTANT-PLANNING-7] refresh_prioritized swallows every exception without a log line, against the module's own 'no silent downgrade' rule

- **Dimension:** D2
- **Severity:** Low
- **Confidence:** High
- **Slice:** MCP assistant and the planning engine it exposes
- **Location:** `m110/prioritize.py`:655-663 (refresh_prioritized)
- **Evidence:** `try: contexts = build_contexts(**kwargs); write_contexts(contexts); return contexts` / `except Exception: return []`. There is no logging. Twenty lines earlier, build_contexts logs with exc_info on purpose, because 'a quietly degraded ranking' is 'exactly what hid the packaged-build astropy breakage' (prioritize.py:516-521, 557-565). load_contexts (line 633) and is_stale (line 651) also return defaults on any exception. The Planning page calls it as 'never raises' (ui/pages/planning.py:50).
- **Misread:** 'Never raises' reads as 'degrades safely and visibly'. In fact a bug in build_contexts (e.g. a derived-schema change raising KeyError) or a write failure leaves no trace. The assistant then tells the user to 'Recompute', which fails silently again.
- **Consequence:** Ranking failures in the field leave nothing in ~/.m110/logs/m110.log to diagnose from, which is the exact failure mode the neighbouring code was written to prevent.
- **Recommended fix:** Keep the non-raising contract but add `_log.warning("prioritizer: context refresh failed", exc_info=True)` in the except.
- **How to verify the fix:** Test with caplog: monkeypatch build_contexts to raise and assert a WARNING record is emitted and [] is returned.

#### [R-ASSISTANT-PLANNING-8] night_track docstring says moon separation is at transit; the code measures it at the proposed start

- **Dimension:** D8
- **Severity:** Low
- **Confidence:** High
- **Slice:** MCP assistant and the planning engine it exposes
- **Location:** `m110/planning.py`:368, 411-419 (night_track)
- **Evidence:** The docstring says '``moon_sep_deg`` is the angular separation from the moon at transit'. The body says 'Moon separation, evaluated at the proposed START' and uses `si = times.index(start_time) if start_time in times else ti`. The test is even named test_moon_separation_is_topocentric_at_the_start. sequence_plan then copies that entry-level separation into each slot (line 669) while re-evaluating only the moon altitude at the slot's start (`moon_alt_at_best` at line 670). So the schedule pairs an altitude taken at the slot start with a separation taken at night_track's pick.
- **Misread:** A reader (and the assistant's object_observability description, 'its separation from the moon') takes moon_sep_deg to be at transit. A schedule reader takes both moon columns to describe the same instant.
- **Consequence:** Small numeric differences (the moon moves about 0.5°/h against the stars), but anyone changing the anchor or the impact rule works from a wrong model.
- **Recommended fix:** Fix the docstring to say 'at the proposed start (transit when none is startable)'. Optionally rename the slot key to `moon_alt_at_start`, or re-evaluate separation per slot.
- **How to verify the fix:** Docstring-only change for the first part. If renaming, update fieldguide.moon_cell and the timeline consumers, and grep tests for `moon_alt_at_best`.

#### [R-ASSISTANT-PLANNING-9] _preset_job_dir's 'a name, never a path' check admits '..', so a crafted envelope can place a preset outside the Siril sandbox

- **Dimension:** D12
- **Severity:** Low
- **Confidence:** High
- **Slice:** MCP assistant and the planning engine it exposes
- **Location:** `m110/assistant/apply.py`:224-234 (_preset_job_dir)
- **Evidence:** The guard is `Path(str(filt)).name != str(filt)`, and the docstring says the proposal 'does not get to choose where M110 writes'. `Path("..").name == ".."`, so filter='..' passes. `config.siril_job_dir(target, "..")` = Images/<t>/siril/.., which `is_dir()`, and `stackhammer.write_preset` then writes Images/<t>/presets/stackhammer_presets.json (stackhammer.py:375-376). test_apply_does_not_trust_the_envelope covers '../..' and '../../etc' but not a bare '..'. Not reachable from a tool: propose_stackhammer_preset resolves filter against siril.working_dirs, and save_field_guide can only stage .md. This is the same latent shape as SECURITY_ASSESSMENT F9 (validation upstream, no containment at the writer).
- **Misread:** The check reads as 'the value is a single safe path segment'. It is only 'contains no separator'.
- **Consequence:** A hand-planted or corrupted outbox envelope writes into the capture folder outside the sandbox, the tree the conventions say is never written without confirmation. The impact is small and requires local file access.
- **Recommended fix:** Reject '.', '..' and empty strings explicitly, or assert `job.resolve()` is under `config.siril_dir(target).resolve()` before writing. Add '..' to the parametrized test.
- **How to verify the fix:** Add `{"target": "M51", "filter": "..", ...}` to test_apply_does_not_trust_the_envelope; it must raise ApplyError and leave no PRESET_NAME under root.

#### [R-BACKUP-PUBLISH-12] Swept and pruned counts are not what was deleted; the S3 adapter's 'accurate count' rationale is discarded

- **Dimension:** D8
- **Severity:** Low
- **Confidence:** High
- **Slice:** Backup and publishing
- **Location:** `m110/backup/retention.py`:67-70, 87-92, 175-180; m110/backup/backends/local.py 145-161; m110/backup/backends/s3.py 336-351 (sweep_objects / LocalBackend.delete_many / S3Backend._delete_batch / apply_retention)
- **Evidence:** S3Backend._delete_batch falls back to per-key deletes on error, with the comment 'rather than reporting a sweep that didn't happen — a wrong "swept N" is worse than a slow sweep'. sweep_objects ignores delete_many's return value and reports `"swept": len(doomed)` and `"bytes": freed`. LocalBackend.delete swallows every OSError, yet its delete_many counts each key as removed. With `Quiet: True`, per-key failures come back in the response's Errors and are not raised, so _delete_batch also overcounts. apply_retention counts a snapshot as pruned after pooled.delete_snapshot (which swallows all exceptions) or mirrored rmtree(ignore_errors=True).
- **Misread:** The S3 comment suggests the system keeps sweep counts truthful, and readers trust the 'swept'/'pruned' figures in results.
- **Consequence:** Reported space reclaimed and snapshots pruned can be wrong. That is minor, but it misleads anyone debugging a destination that refuses deletes (read-only share, missing s3:DeleteObject permission).
- **Recommended fix:** Use the backend's return value: `swept = backend.delete_many(doomed)`. Make LocalBackend.delete return bool (or raise on non-ENOENT) and count only successes. Read `Errors` from delete_objects.
- **How to verify the fix:** Test with a LocalBackend whose object files can't be unlinked (monkeypatch Path.unlink to raise PermissionError): assert swept == 0.

#### [R-BACKUP-PUBLISH-13] retention reads and writes pooled's state.json through private helpers and adds a field pooled doesn't declare

- **Dimension:** D6
- **Severity:** Low
- **Confidence:** High
- **Slice:** Backup and publishing
- **Location:** `m110/backup/retention.py`:119-136, 183-188 (_sweep_due / _stamp_gc)
- **Evidence:** retention calls `pooled._read_state(...)` and `pooled._json_bytes(...)` and writes `state["last_gc"]` to `pooled.STATE_KEY`. pooled._write_state and forget_snapshots also read-modify-write the same file and never mention last_gc. _stamp_gc skips the write when state is empty or unreadable, so an unreadable state.json makes _sweep_due return True every run.
- **Misread:** A reader of pooled.py believes it owns the state.json schema (its listed fields). The extra field and its effect on sweep frequency are only visible from retention.
- **Consequence:** A change to pooled's state writer (e.g. rebuilding state instead of merging) would silently drop last_gc and make every backup run a full GC listing, which is billed on S3.
- **Recommended fix:** Expose public `pooled.read_state()` / `pooled.stamp_gc()` (or a small state accessor) so the schema lives in one module.
- **How to verify the fix:** grep shows no `pooled._` references outside pooled.py; existing retention tests still pass.

#### [R-BACKUP-PUBLISH-14] Finished-tier detection matches the display label string 'Finished render' literally in three modules

- **Dimension:** D3
- **Severity:** Low
- **Confidence:** High
- **Slice:** Backup and publishing
- **Location:** `m110/publish/images.py`:27-37 (_image_tier)
- **Evidence:** `if label == "Finished render": return "finished"` while the device tier compares against `config.DEVICE_STACK_LABEL`/`LEGACY_DEVICE_STACK_LABEL`. The literal is produced in build_images.py:135 and also matched in objects.py:224. tests/test_publish_images.py hardcodes the same literal, so it would not catch a rename.
- **Misread:** The label reads as display text that is safe to reword. It is actually a semantic key for publish tiering.
- **Consequence:** Rewording the label in build_images drops every finished render from the published galleries at the default 'finished' level, with tests still green.
- **Recommended fix:** Add `config.FINISHED_RENDER_LABEL` (like DEVICE_STACK_LABEL) and use it at all three sites. Better still, have discover_images return a tier field rather than tiering by label.
- **How to verify the fix:** grep for the literal finds only the constant's definition; tests import the constant.

#### [R-BACKUP-PUBLISH-15] Façade keeps `os` and `_free_bytes` re-exports 'for callers/tests' that nothing uses, and patching them would have no effect

- **Dimension:** D1
- **Severity:** Low
- **Confidence:** High
- **Slice:** Backup and publishing
- **Location:** `m110/backup/__init__.py`:31, 35 (os / _free_bytes)
- **Evidence:** `import os  # noqa: F401  (kept for callers/tests that reach through the façade)` and `from .destination import free_bytes as _free_bytes  # noqa: F401`. Neither name is referenced anywhere in tests/ or m110/. retention imports free_bytes directly from destination.
- **Misread:** A test author sees `backup._free_bytes` and assumes monkeypatching it simulates a low disk for retention. It would silently change nothing.
- **Consequence:** Ineffective tests that pass for the wrong reason, for example around the untested min-free loop (R-BACKUP-PUBLISH-10).
- **Recommended fix:** Delete both re-exports. If a seam is needed, patch `m110.backup.retention.free_bytes`, or inject a free-space callable into apply_retention.
- **How to verify the fix:** Full test suite stays green after removal; grep confirms no references.

#### [R-INGEST-11] config.is_light_frame means 'FITS that is not a processing product' and returns True for darks and flats

- **Dimension:** D3
- **Severity:** Low
- **Confidence:** High
- **Slice:** Ingest, capture facts, calibration, store config
- **Location:** `m110/config.py`:318-344 (is_light_frame)
- **Evidence:** `return is_fits_file(name) and not is_processing_product(name)`, so 'Dark_001.fit' is a 'light frame'. ingest uses it as 'a raw sub' to route into lights/ (L791 _classify_project_root, L1129 headerless branch). The comment explains the fail-toward-light policy, but the name says 'light'.
- **Misread:** A caller uses is_light_frame to tell lights from calibration frames by name.
- **Consequence:** Headerless loose 'Dark_*.fit'/'Flat_*.fit' files in a project root or catalog-named folder are filed into lights/ and stacked as lights.
- **Recommended fix:** Rename to `is_raw_sub_name` (or `is_not_product`), keeping an alias during the freeze, and/or exclude names that start with a calibration word in the headerless branches.
- **How to verify the fix:** Rename compiles across callers. A test puts a headerless 'Dark_001.fit' in 'M51/' and asserts it is held, not routed to lights/.

#### [R-INGEST-12] calibration._night is called 'the local capture night' but on DATE-OBS (UTC) it is a UTC-minus-12h date

- **Dimension:** D3
- **Severity:** Low
- **Confidence:** Medium
- **Slice:** Ingest, capture facts, calibration, store config
- **Location:** `m110/calibration.py`:147-159 (_night)
- **Evidence:** `raw = h.get("DATE-LOC") or h.get("DATE-OBS")`, then `(t - timedelta(hours=12)).date()`, documented as 'The local capture night'. DATE-OBS is UTC. For an observer at UTC+9/+10, a dark run from 20:00 to 23:00 local straddles 12:00Z, so it splits into two 'nights' and therefore two raw sets in raw_sets. This convention also differs from scan_sessions' date (no shift; R-INGEST-1).
- **Misread:** A reader assumes raw sets are grouped by the observer's real night everywhere.
- **Consequence:** Eastern-hemisphere users with DATE-OBS-only raw calibration frames get smaller, split sets and odd flat-age notes. Two 'night' definitions in one slice invite wrong joins.
- **Recommended fix:** Name it for what it is (`_night_key`), apply the 12 h shift only to DATE-LOC, or share one night helper with scan_sessions. A test with a UTC+10 DATE-OBS-only run.
- **How to verify the fix:** A test asserts that three DATE-OBS darks at 10:30Z, 11:30Z and 12:30Z group into one set (after the fix) or that the behaviour is documented.

#### [R-INGEST-13] The cross-module path-segment sanitizer is a private ingest helper; calibration imports ingest internals to reach it

- **Dimension:** D6
- **Severity:** Low
- **Confidence:** High
- **Slice:** Ingest, capture facts, calibration, store config
- **Location:** `m110/calibration.py`:55, 225, 298-313 (import of ingest._safe_segment/_normalize_imagetyp)
- **Evidence:** `from .ingest import _normalize_imagetyp, _safe_segment`. siril.py L1038 also imports ingest._safe_segment, and devices.py L9 tells callers to use `ingest._safe_segment`. config.calibration_dir/target_dir accept unsanitized strings. Containment rests on each caller remembering, with apply_ops (SECURITY_ASSESSMENT F1) as the write backstop and no read-side backstop.
- **Misread:** A reader sees a leading underscore and treats _safe_segment as an ingest implementation detail that is free to change. Or they assume config's path helpers already contain their input.
- **Consequence:** A refactor of the 'private' helper changes calibration and siril read paths unseen. A new reader of Calibration/<device>/ built from a header may skip sanitizing.
- **Recommended fix:** Move `safe_segment` (public) and the IMAGETYP normalizer into config (or a small headers module) and import them from there. Optionally make calibration_dir/target_dir apply it, or assert a single segment.
- **How to verify the fix:** grep shows no `from .ingest import _` outside ingest. Existing F1 tests still pass.

#### [R-INGEST-14] Stale or garbled module-level prose in scan_sessions and config.ensure_data_root

- **Dimension:** D8
- **Severity:** Low
- **Confidence:** High
- **Slice:** Ingest, capture facts, calibration, store config
- **Location:** `m110/scan_sessions.py`:1-18, 117-125 (module docstring / capture-facts comment block)
- **Evidence:** The module docstring says each line is 'one (date, object, exposure, filter) tuple from the FITS filenames'. Rows are bucketed by (date, exposure, filter, device, capture) and come from headers as well. The L120-125 comment is spliced mid-sentence ('...and then never make it (≈4 min spacing ...) in derived/ — keyed on name + size'), so the sentence saying where the cache lives is lost. config.ensure_data_root (L530-535) still says it seeds 'catalog/priorities'. Priorities are no longer seeded, and the Library is seeded empty.
- **Misread:** A reader believes sessions come from filenames and ignore device and capture path, and can't parse where the header cache lives.
- **Consequence:** Small: wrong mental model when editing bucketing or seeding.
- **Recommended fix:** Rewrite the three passages to match the code (the DATA_MODEL.md sessions row already has accurate text to borrow).
- **How to verify the fix:** Review only.

#### [R-INGEST-15] _hold_names can produce an absolute holding label ('/_a_a') for nested same-named dirs

- **Dimension:** D5
- **Severity:** Low
- **Confidence:** High
- **Slice:** Ingest, capture facts, calibration, store config
- **Location:** `m110/ingest.py`:1347-1368 (_hold_names)
- **Evidence:** Depth may reach len(d.parts), which includes the root part. Ran it: `_hold_names([Path('/a/a'), Path('/a/a/a')])` returns {'/a/a': '/_a_a', ...}. _emit_unassigned then builds `config.STAGING_DIR / '/_a_a'`, which is absolute ('/_a_a').
- **Misread:** A reader believes the label is always a relative leaf-qualified name under Inbox/.
- **Consequence:** Contained: apply_ops' containment guard raises ValueError for the whole import (loud failure, not a stray write), but the user gets an opaque error for an unusual but legal tree.
- **Recommended fix:** Cap depth at len(d.parts) - 1 (exclude the anchor), or pass the label through _safe_segment.
- **How to verify the fix:** Unit test: the pair above yields 'a_a' / 'a_a_a'-style relative labels.

#### [R-INGEST-16] The v3->v4 library purge re-runs on every restore against today's folder_to_slugs, not v4's

- **Dimension:** D1
- **Severity:** Low
- **Confidence:** Medium
- **Slice:** Ingest, capture facts, calibration, store config
- **Location:** `m110/migrate.py`:148-153, 287-328 (migrate_restored / _prune_combined_target_objects)
- **Evidence:** migrate_restored runs every step regardless of the stamp. _prune_combined_target_objects removes Library blocks whose id `folder_to_slugs(...)` splits into 2+ catalog objects. folder_to_slugs has since gained designation resolution ('NGC 2024 IC 434' now splits). The docstring calls the step 'Non-destructive' (journals are kept), but it deletes user library.toml entries via line-based _remove_library_blocks.
- **Misread:** A reader treats the 'v3 -> v4' step as frozen historical behaviour, harmless to re-run.
- **Consequence:** A type-'unknown' Library entry the user kept (e.g. an off-catalog field named after two objects) can disappear on restore as folder_to_slugs evolves.
- **Recommended fix:** Gate the step on `_read_version(root) < 4` in migrate_restored too, or snapshot the v4 splitting rule. Reword 'Non-destructive' to 'keeps journals; removes Library entries'.
- **How to verify the fix:** A test restores a v6 store containing a type-unknown 'NGC 2024 IC 434' entry and asserts it survives.

#### [R-INGEST-17] CaptureProfile.darks_applied is a bool|str tri-state with magic strings, one of them unused

- **Dimension:** D4
- **Severity:** Low
- **Confidence:** High
- **Slice:** Ingest, capture facts, calibration, store config
- **Location:** `m110/capture_profiles.py`:65-69, 184-195 (CaptureProfile.darks_applied / darks_applied())
- **Evidence:** `darks_applied: bool | str = False` with the special values "model" and "unknown" handled in darks_applied(). No built-in uses "model". A typo such as "unkown" would fall into the `return None if on_device else False` path silently.
- **Misread:** A future user-profile author (Part 2 of #203 loads profiles from the store) assumes any string works, or misreads polarity.
- **Consequence:** A mistyped value silently behaves as 'unknown'.
- **Recommended fix:** Use `Literal[True, False, "model", "unknown"]` or a small enum, validated when user profiles are loaded.
- **How to verify the fix:** A type check, plus a loader test that rejects an invalid value.

#### [R-LIBRARY-08] library.toml writer contract is misstated: a loader that writes, a stale 'only writer' claim, and a rewrite that 'loses nothing' but drops comments

- **Dimension:** D2
- **Severity:** Low
- **Confidence:** High
- **Slice:** Library, derived rollups, goals, images, misc engine
- **Location:** `m110/catalog.py`:47-80, 288-293, 549-566 (load_library / _append_library_entries / _write_library)
- **Evidence:** `load_library` rewrites library.toml on a duplicate-block parse error (`config.LIBRARY_TOML.write_text(healed)`), plus a stdout print. Its docstring says so, but call sites like `object_count()` and objects.object_folder_name call it as a pure read. `_append_library_entries`' docstring calls it 'the only writer besides config seeding + add_captured_objects', yet add_captured_objects itself calls it, and `_write_library` rewrites the whole file from remove/publish/fill/enrich. `_write_library` claims 'preserving **every** key … so nothing is lost', but it regenerates the file, dropping the user's comments and formatting. It also writes `[catalog.{slug}]` unquoted, so a hand-written quoted key such as `[catalog."ngc 1"]` comes back as invalid TOML. Meanwhile LibraryParseError invites users to hand-edit the file.
- **Misread:** A reader trusts that there is one appending writer and that hand edits survive app writes. They do not expect an innocent `load_library()` to modify the store.
- **Consequence:** User annotations in library.toml vanish on the next 'Fill missing metadata' or publish toggle. A reader auditing writers to the store misses _write_library and the self-heal write.
- **Recommended fix:** Correct the two docstrings (name both writers, say comments are not preserved). Quote the slug in table headers with the shared TOML encoder (see R-LIBRARY-01). Optionally split the heal into an explicit `repair_library()` called once at startup or refresh.
- **How to verify the fix:** Test: a library.toml with a quoted key with a space survives set_publish_flag and re-parses. Doc review.

#### [R-LIBRARY-09] build_derived.compute reads library.toml with its own loader, bypassing load_library's heal and friendly error

- **Dimension:** D9
- **Severity:** Low
- **Confidence:** High
- **Slice:** Library, derived rollups, goals, images, misc engine
- **Location:** `m110/build_derived.py`:70-72, 906-910 (compute / load_toml)
- **Evidence:** `catalog = load_toml(config.LIBRARY_TOML).get("catalog", {})` instead of `catalog.load_library()`. run_refresh happens to heal first through add_captured_objects, but `rederive()` and assistant apply call build_derived.main() directly.
- **Misread:** A reader assumes all Library reads go through load_library, so fixing validation or format handling there covers derive too.
- **Consequence:** On a duplicate-block or non-UTF-8 library.toml, rederive (UI thread) raises a raw TOMLDecodeError or UnicodeDecodeError instead of self-healing or giving the explanatory LibraryParseError.
- **Recommended fix:** Use `catalog.load_library()` in compute.
- **How to verify the fix:** Test: library.toml with a duplicated block → build_derived.compute() succeeds (healed).

#### [R-LIBRARY-10] logsetup, an engine module documented as Qt-free, imports m110.ui.about_dialog (PySide6)

- **Dimension:** D6
- **Severity:** Low
- **Confidence:** High
- **Slice:** Library, derived rollups, goals, images, misc engine
- **Location:** `m110/logsetup.py`:1-7, 61-65 (setup_logging)
- **Evidence:** Docstring: 'Qt-free (stdlib `logging` + `config` only), so it can be initialized before the GUI and reused by the headless engine.' Body: `from m110.ui.about_dialog import app_version` (about_dialog imports PySide6 at module scope), wrapped in `except Exception: version = "?"`. about_dialog.app_version just delegates to `m110.updates.current_version`. This is the only engine→ui import in m110/*.py. A grep for 'PySide6' would not catch it.
- **Misread:** A reader believes setup_logging is safe and cheap in headless contexts (MCP server, m110-stack) as documented.
- **Consequence:** A headless caller would either load Qt or silently log version '?'. The layering rule erodes without any test failing.
- **Recommended fix:** Call `updates.current_version()` directly.
- **How to verify the fix:** Test: importing m110.logsetup and calling setup_logging leaves 'PySide6' absent from sys.modules (with a sealed APP_CONFIG_DIR).

#### [R-LIBRARY-11] Status values compared as string literals across three vocabularies

- **Dimension:** D4
- **Severity:** Low
- **Confidence:** High
- **Slice:** Library, derived rollups, goals, images, misc engine
- **Location:** `m110/build_derived.py`:853, 885-888; m110/goals.py:158-159 (build_summary / build_goals / goals._STATE_OF)
- **Evidence:** integration_goals defines `INITIAL, IN_PROGRESS, DEEP = "initial", "in_progress", "deep_stack"`. build_summary and build_goals compare `== "deep_stack"` as literals. goals._STATE_OF maps the literals `"deep_stack"`/`"in_progress"` to a third, board vocabulary (`"progress"`, `"deep"`).
- **Misread:** A reader renaming a state in integration_goals assumes the constants are the only spelling.
- **Consequence:** A rename silently zeroes the deep counts in summary.json and goals.json and turns every board cell 'initial', with no error.
- **Recommended fix:** Use `ig.DEEP`/`ig.IN_PROGRESS` at those sites and in `_STATE_OF`'s keys.
- **How to verify the fix:** grep for '"deep_stack"' outside integration_goals returns only tests.

#### [R-LIBRARY-12] build_processing returns two shapes; the early return lacks the 'counts' key that write() indexes

- **Dimension:** D4
- **Severity:** Low
- **Confidence:** High
- **Slice:** Library, derived rollups, goals, images, misc engine
- **Location:** `m110/build_derived.py`:672-673, 826-836, 951 (build_processing / write)
- **Evidence:** `if not config.IMAGES_DIR.is_dir(): return {"folders": {}, "queue": [], "generated_at": now_iso}` has no 'counts'. `write()` does `pc = processing["counts"]`. UI readers use `.get("counts", {})`.
- **Misread:** A reader of the normal return assumes processing.json always has counts.
- **Consequence:** If Images/ is missing (deleted by the user), a sync fails with KeyError('counts') after the derive has completed.
- **Recommended fix:** Return the same dict with zeroed counts from the early exit, or build one empty result and return it.
- **How to verify the fix:** Test: compute+write with IMAGES_DIR absent succeeds.

#### [R-LIBRARY-13] Two size parsers in one module disagree on arcseconds

- **Dimension:** D9
- **Severity:** Low
- **Confidence:** High
- **Slice:** Library, derived rollups, goals, images, misc engine
- **Location:** `m110/build_derived.py`:514-551 (parse_size_dims / parse_size_arcmin)
- **Evidence:** `_SIZE_RE = r"([\d.]+)\s*([°'])"` (used by parse_size_arcmin) ignores the arcsecond unit. `_SIZE_DIMS_RE` (parse_size_dims, used by prioritize) accepts '"' and divides by 60. So parse_size_arcmin('49"') == 0.0, while parse_size_dims gives 0.82. parse_size_arcmin's docstring does not mention that arcsec is unsupported.
- **Misread:** A reader assumes both return arcminutes for any catalog size string.
- **Consequence:** Today only the star-removal threshold uses parse_size_arcmin, and arcsec objects are below 8' either way. A new caller would get 0 for planetary-nebula sizes.
- **Recommended fix:** Implement parse_size_arcmin as `(parse_size_dims(s) or (0.0, 0.0))[0]` and drop `_SIZE_RE`.
- **How to verify the fix:** Add `parse_size_arcmin('49"') ≈ 0.82` to tests/test_build_derived.py; the existing cases still pass.

#### [R-LIBRARY-14] Port-era leftovers in build_derived: unused SKIP_DIRS and a function named after the retired priorities path

- **Dimension:** D3
- **Severity:** Low
- **Confidence:** High
- **Slice:** Library, derived rollups, goals, images, misc engine
- **Location:** `m110/build_derived.py`:22-23, 67, 97-99 (SKIP_DIRS / slug_to_priority_id)
- **Evidence:** `SKIP_DIRS = {"M42 copy", "M81 M82 orig", "Template"}` is never referenced in build_derived. It duplicates scan_sessions.SKIP_DIRS (the copy actually used) and names one user's folders. `slug_to_priority_id` produces the display id for totals.json, but its name refers to the priorities.json path the module docstring says was retired. Also the leftover '# Ported into the M110 engine.' and `# noqa: E402`.
- **Misread:** A reader editing skip behaviour may change the dead copy. The function name suggests it relates to prioritization.
- **Consequence:** Wasted effort and edits that look effective but are not.
- **Recommended fix:** Delete SKIP_DIRS here. Rename slug_to_priority_id to `display_id` (keep an alias if needed).
- **How to verify the fix:** grep shows no remaining references; tests pass.

#### [R-LIBRARY-15] goals.toml example in the docstring shows designations, but members are slugs

- **Dimension:** D8
- **Severity:** Low
- **Confidence:** High
- **Slice:** Library, derived rollups, goals, images, misc engine
- **Location:** `m110/goals.py`:12-15, 93-105 (module docstring / custom_goals)
- **Evidence:** The docstring example: `members = ["C33", "C34", "NGC6960"]`. custom_goals maps members as `{slug: slug}`, build_goals and board look them up in totals by_slug (keys like 'ngc-6960'), and DATA_MODEL.md says `members = [slugs]`.
- **Misread:** A user or developer hand-editing goals.toml following the example adds designations that never match.
- **Consequence:** A custom goal shows 0 captured forever.
- **Recommended fix:** Change the example to slugs (e.g. "ngc-6992", "ngc-6960"), or resolve members through catalog.slug_for_designation on load.
- **How to verify the fix:** Doc review; optionally a test that a designation-member goal resolves.

#### [R-LIBRARY-16] `remove_goal_members_from_library` docstring promises captured objects always stay, but it trusts whatever derived/totals.json exists

- **Dimension:** D2
- **Severity:** Low
- **Confidence:** Medium
- **Slice:** Library, derived rollups, goals, images, misc engine
- **Location:** `m110/catalog.py`:236-265 (remove_goal_members_from_library)
- **Evidence:** `captured = set(derived.load_totals().get("by_slug", {}))`. derived.load_totals returns {} when totals.json is absent (fresh store, deleted derived, before the first sync). The docstring: 'Captured or annotated objects always stay'.
- **Misread:** A reader believes captured objects are protected by a live check.
- **Consequence:** Deactivating a goal before the first sync, or with a stale totals.json, can prune captured objects without notes from library.toml. They come back on the next refresh through add_captured_objects, so the effect is temporary churn, not data loss.
- **Recommended fix:** Treat 'derived unavailable' as 'everything captured' (skip pruning when not derived.derived_available()), or check capture folders directly as prune_superseded_stubs does.
- **How to verify the fix:** Test: with no totals.json and a captured folder for a goal member, deactivating the goal keeps it.

#### [R-LIBRARY-17] set_active_goals([]) silently re-activates Messier

- **Dimension:** D2
- **Severity:** Low
- **Confidence:** Medium
- **Slice:** Library, derived rollups, goals, images, misc engine
- **Location:** `m110/goals.py`:56-61, 205-216 (set_active_goals / active_goal_ids)
- **Evidence:** `ids = [str(i) for i in ids] or list(DEFAULT)`, and active_goal_ids treats an empty list as unset, returning ['messier']. Neither docstring says that zero active goals is impossible.
- **Misread:** A caller passing an empty selection expects no active goals.
- **Consequence:** Unchecking the last goal brings Messier back. That is surprising, and if Messier was not in was_active the prune runs against a different set than the caller expected.
- **Recommended fix:** State it in the docstring or name (e.g. 'at least the default stays active'), or store an explicit empty list and let only the absence of the key mean 'default'.
- **How to verify the fix:** Test documenting set_active_goals([]) behaviour.

#### [R-LIBRARY-18] webexport control flow keyed on an exception's message string, plus duplicate private aliases

- **Dimension:** D7
- **Severity:** Low
- **Confidence:** High
- **Slice:** Library, derived rollups, goals, images, misc engine
- **Location:** `m110/webexport.py`:156-159, 239-265, 279-287, 308-315 (_fit_by_downscale / _export_lossless / _export_quality)
- **Evidence:** `_fit_by_downscale` raises `ExportError("over-budget")`, and both callers branch on `if str(e) == "over-budget"` to re-raise a user message. `_encode_jpeg = encode_jpeg; _resized = resize_long_edge` keep two names per function, and internal code uses the private ones.
- **Misread:** A reader rewording the internal message, or searching for callers of encode_jpeg, misses the coupling.
- **Consequence:** Changing the sentinel text turns the user-facing hint into the raw 'over-budget' string. Cheap to fix, but invisible.
- **Recommended fix:** Raise a dedicated `_OverBudget(ExportError)` subclass and catch it. Use the public names internally and drop the aliases once no external user remains.
- **How to verify the fix:** Existing export tests still pass; add one asserting the friendly over-budget message.

#### [R-LIBRARY-19] discover_images takes `slug` and `by_folder` but uses neither

- **Dimension:** D3
- **Severity:** Low
- **Confidence:** High
- **Slice:** Library, derived rollups, goals, images, misc engine
- **Location:** `m110/build_images.py`:131-155 (discover_images)
- **Evidence:** `def discover_images(slug, folders, by_folder)`: the body iterates only `folders`, so images are not filtered per object.
- **Misread:** In a combined folder ("M81 M82") a reader assumes the slug filters out the other object's images.
- **Consequence:** A reader misjudges the gallery semantics (both objects show every image of the shared folder) and may 'fix' or depend on filtering that does not exist.
- **Recommended fix:** Drop the unused parameters, or rename to make it clear the result is per folder.
- **How to verify the fix:** Signature change; callers in build_images and rebuild_hero updated; tests pass.

#### [R-PROCESSING-10] --compress-quant help states default 16; the proposal defaults to 64

- **Dimension:** D8
- **Severity:** Low
- **Confidence:** High
- **Slice:** Processing round-trips and stacking
- **Location:** `m110/stacking.py`:2380-2381 vs 708-711 (main / build_proposal)
- **Evidence:** Help text: 'Rice quantisation 0-256 (default 16; higher = less loss)'. build_proposal: `p.set("compress_quant", 64, …)`, and tests assert 64 (test_stacking.py:363, 639).
- **Misread:** A CLI user or maintainer believes the default is q16.
- **Consequence:** A user passes --compress-quant 64 thinking they are raising quality, or a maintainer 'restores' 16.
- **Recommended fix:** Derive the help from the same constant (e.g. DEFAULT_COMPRESS_QUANT = 64, used in both places).
- **How to verify the fix:** `m110-stack -h` shows 64; one constant referenced in both sites.

#### [R-PROCESSING-11] Query-named stack_in_progress deletes stale markers, and scan_finished calls it while documented as read-only

- **Dimension:** D2
- **Severity:** Low
- **Confidence:** High
- **Slice:** Processing round-trips and stacking
- **Location:** `m110/roundtrip.py`:212-236, 585-609 (stack_in_progress / scan_finished)
- **Evidence:** stack_in_progress unlinks the marker when its pid is dead or it is unreadable (232-235). scan_finished ('Read-only: finished outputs for one workflow') calls active_runs, which calls stack_in_progress for every run dir. sandbox_busy, used by autoprep/prune/rematch plan steps, does the same.
- **Misread:** A reader of the preview-then-confirm convention believes the import preview performs no filesystem writes.
- **Consequence:** Small: deleting a stale marker is intended. But a future change to the staleness test (e.g. a cross-host pid check) would silently make previews delete markers of live runs.
- **Recommended fix:** Split it into a pure `read_run_marker` (returns live, stale or None) and an explicit `reap_stale_marker`. Call the reaper from writers (require_idle, m110-stack start), not from scan_finished. Or rename to `live_run_reaping_stale`.
- **How to verify the fix:** Test: scan_finished on a sandbox with a dead-pid marker leaves the file in place; require_idle removes it.

#### [R-PROCESSING-12] Five different definitions of 'job dir' across roundtrip and siril

- **Dimension:** D1
- **Severity:** Low
- **Confidence:** High
- **Slice:** Processing round-trips and stacking
- **Location:** `m110/siril.py`:407-415, 908-911, 997-998, 1082-1083, 1224-1234 (and roundtrip.py 115-121, 262-275) (_already_split / _NOT_JOB_DIRS / _retire_stale_links / _on_disk / _sandbox_lights_dirs / Sandbox.job_dirs / _run_dirs)
- **Evidence:** Sandbox.job_dirs: subdirs with lights/ instead of the root. _run_dirs: the root plus every subdir except archive. _sandbox_lights_dirs: root lights/ plus any subdir with lights/. _already_split: subdirs not in _NOT_JOB_DIRS whose lights/ holds a light frame. _retire_stale_links and _on_disk: the root plus subdirs not in _NOT_JOB_DIRS. Each docstring explains why it is wider or narrower.
- **Misread:** An editor reusing the nearest helper picks the wrong scope (e.g. archive_run uses job_dirs, so output saved at the root of a split sandbox, which next-steps.md allows, is imported but never swept).
- **Consequence:** Scope bugs when a new sandbox writer is added; high reading cost to confirm which dirs a writer touches.
- **Recommended fix:** Put the variants as named functions on Sandbox (job_dirs, run_dirs, link_dirs) with one shared exclusion set, and have siril call those.
- **How to verify the fix:** Grep shows one definition per scope; existing tests (BUGS #28 stale root lights, rematch) still pass.

#### [R-PROCESSING-13] Siril's import skip set omits darks/flats/biases although its comment says it skips the hardlinked inputs

- **Dimension:** D9
- **Severity:** Low
- **Confidence:** Medium
- **Slice:** Processing round-trips and stacking
- **Location:** `m110/siril.py`:1310-1323 (_SKIP_DIRS / SANDBOX)
- **Evidence:** Comment: 'Sandbox subdirs that never hold fresh, importable output: the hardlinked inputs, Siril's scratch, the preset, and prior archived runs.' Set: {"lights", "process", "presets", "archive", "stackhammer"}. config.SANDBOX_LINKED_INPUTS["siril"] includes darks/flats/biases, and roundtrip.ROOT_SKIP_DIRS does skip them. So has_unimported_output (called per target per refresh) walks every job's calibration link trees, raw sets included, and would classify any raster or finished-hinted FITS there as output.
- **Misread:** A reader believes the calibration links are pruned from the walk, as the comment and the registry imply.
- **Consequence:** Extra per-refresh directory walking (the cost _walk_files was written to avoid), plus a small chance of offering a calibration file as output. Hand-maintained skip lists drift from the config registry.
- **Recommended fix:** Derive it: `skip_dirs = config.SANDBOX_LINKED_INPUTS["siril"] | config.SANDBOX_SCRATCH["siril"] | {"presets", "archive", stackhammer.MAPS_DIR}`.
- **How to verify the fix:** Test: a PNG placed in siril/darks/ is not offered by scan_finished; roundtrip walk tests still pass.

#### [R-PROCESSING-14] Stackhammer run tolerates a failed Siril step only when the external step is named exactly 'plate solve'

- **Dimension:** D4
- **Severity:** Low
- **Confidence:** Medium
- **Slice:** Processing round-trips and stacking
- **Location:** `m110/stackhammer.py`:839-856 (execute)
- **Evidence:** `if rc != 0: if name == "plate solve": … carrying on … else: … return 1`. The step name comes from the binary's prepare --json (`step.get("name")`). The module docstring says M110 'mirrors nothing it can read'.
- **Misread:** A reader assumes partial-solve tolerance is keyed on a stable contract field. It is a display string from another program.
- **Consequence:** If Stackhammer renames or localizes the step, every partial plate solve aborts the run (Siril fails a partial solve by design, see build_ssf_solve).
- **Recommended fix:** Key on a machine field from prepare's step (e.g. a `kind`/`id`, or an explicit `tolerateFailure` flag agreed upstream), falling back to the name. Name the constant (PLATE_SOLVE_STEP).
- **How to verify the fix:** The fake_stackhammer test emits a step with the agreed id and a different display name; the run continues past a non-zero exit.

#### [R-PROCESSING-15] Detached comment block in roundtrip with a fragmentary description and an empty issue reference

- **Dimension:** D8
- **Severity:** Low
- **Confidence:** High
- **Slice:** Processing round-trips and stacking
- **Location:** `m110/roundtrip.py`:49-59 (module-level comment after _FIT_EXTS)
- **Evidence:** 'A finished output looks "final"… …and is not a star *layer* …' and '…over-vetoing them silently dropped real finished output (#).' The comment is attached to no code; the constants it once described now live in hints.py.
- **Misread:** A reader looks for the code this describes and cannot find it, or cannot follow the broken '(#)' reference.
- **Consequence:** Reading cost; the rationale for not vetoing pipeline-step tokens cannot be traced.
- **Recommended fix:** Move the rationale into hints.py beside is_finished_name/is_intermediate_name with the real issue number, and leave a one-line pointer in classify.
- **How to verify the fix:** The comment sits next to the vocabulary it explains; no '(#)' remains.

#### [R-PROCESSING-7] apply_prep comment says calibration links go to the sandbox root, contradicting the per-job-dir rule

- **Dimension:** D8
- **Severity:** Low
- **Confidence:** High
- **Slice:** Processing round-trips and stacking
- **Location:** `m110/siril.py`:857-859 (apply_prep)
- **Evidence:** `ops += list(plan.calib_links)          # calibration → sandbox root (shared)`. plan_prep builds calib_links as `job_dir / kind / f.name` for each job (484-485). PrepPlan.calib_links's own comment and the CLAUDE.md gotcha say 'each job dir … never only the sandbox root'.
- **Misread:** An editor of apply_prep believes calibration is linked once at the root, the exact mistake the gotcha warns against.
- **Consequence:** Risk of 'simplifying' the planner back to root-only links, which breaks Naztronomy calibration for split targets.
- **Recommended fix:** Change the comment to '# calibration → each job dir's darks/flats/biases' (or delete it; the PrepPlan field already says so).
- **How to verify the fix:** Grep: no comment claims calibration goes to the sandbox root; existing mixed-capture tests keep asserting per-job darks/.

#### [R-PROCESSING-8] AstroWizard module docstring and working_dirs describe the sandbox before it gained lights/

- **Dimension:** D8
- **Severity:** Low
- **Confidence:** High
- **Slice:** Processing round-trips and stacking
- **Location:** `m110/astrowizard.py`:41-50, 267-272 (module docstring / working_dirs)
- **Evidence:** Module docstring: 'Nothing under astrowizard/ is excluded from backup (config.SANDBOX_LINKED_INPUTS gives it frozenset(), correctly — none of it is a hardlink duplicate)'. config.py:428 now has `"astrowizard": frozenset({"lights"})`, and prepare_lights' own docstring (199-201) says lights is declared there so backup skips it. working_dirs: '…or empty when no handoff has been made', but autoprep/prepare_lights now create the sandbox regardless of any handoff.
- **Misread:** A reader believes the whole AstroWizard sandbox (lights included) is backed up, and that a non-empty working_dirs implies a handoff exists.
- **Consequence:** Wrong assumptions about backup scope, or using working_dirs as a 'has a handoff' signal.
- **Recommended fix:** Update the paragraph to say only lights/ is a linked input and skipped by backup, and the rest (autosaves, exports) is backed up. Reword working_dirs as 'the sandbox root once prep or a handoff created it'.
- **How to verify the fix:** Docstring matches config.SANDBOX_LINKED_INPUTS; a test asserting backup.scope excludes astrowizard/lights already exists (cross-check).

#### [R-PROCESSING-9] processing.py module docstring still says only Siril is implemented

- **Dimension:** D8
- **Severity:** Low
- **Confidence:** High
- **Slice:** Processing round-trips and stacking
- **Location:** `m110/processing.py`:1-9 (module docstring)
- **Evidence:** 'Siril is implemented (delegates to siril.autoprep); the others are placeholders shown disabled in Preferences'. WORKFLOWS registers astrowizard as available with autoprep and importer, and DEFAULT_WORKFLOWS = ["siril", "astrowizard"].
- **Misread:** A reader thinks AstroWizard is a disabled placeholder and that auto-prep only touches siril/.
- **Consequence:** Misjudging which sandboxes a refresh writes.
- **Recommended fix:** Say Siril and AstroWizard are implemented; PixInsight/DSS/APP are placeholders.
- **How to verify the fix:** Docstring lists exactly the WORKFLOWS entries with available=True.

#### [R-UI-DIALOGS-08] Two private _open_folder copies bypass the shared reveal helpers and _child_env and swallow every error

- **Dimension:** D9
- **Severity:** Low
- **Confidence:** High
- **Slice:** UI dialogs, settings, theme, remaining UI modules
- **Location:** `m110/ui/backup_pane.py`:928-942 (and m110/ui/publish_dialog.py 337-350) (_open_folder, PublishDialog._open_folder)
- **Evidence:** Both copies do `subprocess.Popen(["open", path])` / `os.startfile` / `subprocess.Popen(["xdg-open", path])` inside `except Exception: pass`. widgets.py already provides `open_in_default` (QDesktopServices) and `reveal_in_manager` (which uses `/usr/bin/open` with `env=launch._child_env()`), and export_dialog/handoff_dialog/media_detail use those. CLAUDE.md: 'Every launched tool gets launch._child_env()'.
- **Misread:** A maintainer who hardens folder-opening in widgets.py (env sanitising, error reporting) believes every 'Open folder' button is covered. Two are not.
- **Consequence:** In a frozen Linux build, xdg-open inherits the bundled Qt variables (the documented two-Qt SIGABRT), so a Qt file manager can fail and 'Open folder' silently does nothing. Failures are invisible either way.
- **Recommended fix:** Delete both copies and call `widgets.open_in_default(path)` (or `reveal_in_manager`).
- **How to verify the fix:** `grep -rn 'xdg-open\|Popen' m110/ui` lists only widgets.py. Extend the existing `_child_env` regression test to cover it.

#### [R-UI-DIALOGS-09] Untrusted file and header text goes into rich-text labels unescaped, while sibling dialogs escape it

- **Dimension:** D12
- **Severity:** Low
- **Confidence:** High
- **Slice:** UI dialogs, settings, theme, remaining UI modules
- **Location:** `m110/ui/holding_inspect_dialog.py`:88-94 (also m110/ui/media_detail.py 129; m110/ui/image_viewer.py 410-411) (HoldingInspectDialog.__init__, MediaDetailPane.show_item, ImageViewer._refresh_info_panel)
- **Evidence:** In holding_inspect, `QLabel(f"<b>Suggested:</b> {sug_id}  <span ...>({reason})</span>" ...)` with `setTextFormat(Qt.RichText)`. `reason` comes from ingest `_suggest_slug` as `f"OBJECT header “{obj}”"`, which is raw FITS OBJECT text from an arbitrary Inbox file; `note` is interpolated the same way. media_detail does `self._title.setText(f"<b>{item.name}</b>")` with RichText. image_viewer does `"<br>".join(f"<b>{k}:</b> {v}" ...)` with RichText. By contrast rematch_dialog and import_dialog wrap the equivalent text in `html.escape`.
- **Misread:** A reader assumes labels display these values literally. In fact a header or filename containing `<`, `&` or markup is interpreted: text disappears or is restyled, and Qt rich text can reference local images.
- **Consequence:** Wrong or missing text in the inspector (for example an OBJECT of 'M 31 <test>'), and a small, undocumented rendering surface for crafted FITS headers. It is not covered by SECURITY_ASSESSMENT F7 (that finding is about model context, not Qt labels).
- **Recommended fix:** `html.escape()` every interpolated value in these three places, or set `Qt.PlainText` where no markup is needed (the media title), matching rematch/import.
- **How to verify the fix:** Test: build HoldingInspectDialog with `reason='OBJECT header “<b>x</b>”'` and assert the label's plain text contains the literal '<b>x</b>'.

#### [R-UI-DIALOGS-10] build_qss() is named like a pure builder but writes SVG files into a shared temp directory

- **Dimension:** D2
- **Severity:** Low
- **Confidence:** High
- **Slice:** UI dialogs, settings, theme, remaining UI modules
- **Location:** `m110/ui/theme/qss.py`:24-56 (_tinted_url, build_qss)
- **Evidence:** `_TINT_DIR = Path(tempfile.gettempdir()) / "m110-qss-glyphs"`. `build_qss` calls `_tinted_url` five times, and each may `mkdir`, write `<name>-<hex>.svg.<pid>.tmp` and `os.replace` it, then return a path that Qt loads later. Tests and contrast checks call `build_qss` freely.
- **Misread:** A reader, or a test author, treats `build_qss(tokens)` as a string-producing pure function, safe to call anywhere (for example in the sealed test run). It performs disk writes outside the data root and outside `~/.m110`. On Linux `/tmp` is shared between users, so another user can own or pre-populate that directory.
- **Consequence:** Hidden I/O on every theme switch and test call. On a shared machine, glyphs fall back silently, or a pre-planted SVG with the expected name could be what Qt loads between the check and the use (low impact).
- **Recommended fix:** Split into `ensure_tinted_glyphs(tokens) -> dict[str, str]` (named as I/O, called once by ThemeManager.apply) and a pure `build_qss(tokens, glyph_urls)`. Put the cache under a per-user directory (`APP_CONFIG_DIR/cache`, or a `QStandardPaths` cache dir) instead of shared `/tmp`.
- **How to verify the fix:** Unit test that `build_qss` with injected URLs touches no filesystem (monkeypatch `Path.write_text` to raise). Check the cache dir is under the user's config/cache root.

#### [R-UI-DIALOGS-11] icons.icon(theme=...) uses only the palette's name, so LIGHT_WELL quietly resolves to DARK; THEMES and ALL_THEMES are duplicates

- **Dimension:** D3
- **Severity:** Low
- **Confidence:** High
- **Slice:** UI dialogs, settings, theme, remaining UI modules
- **Location:** `m110/ui/theme/icons.py`:55-74 (and m110/ui/theme/tokens.py 138-139, 159-164) (icon, _icon, THEMES, ALL_THEMES, LIGHT_WELL)
- **Evidence:** `icon(..., theme: tokens.Tokens | None = None)` calls `_icon(name, t.name, ...)`, which looks up `tokens.ALL_THEMES[theme_name]`. `LIGHT_WELL = replace(DARK, ...)` keeps `name="dark"`, so `icon(theme=on_well())` under the light theme draws with DARK's colours, not the lifted well colours. tokens.py defines `THEMES` and `ALL_THEMES` with identical contents.
- **Misread:** The signature says 'pass a palette'. A reader passes `on_well()` to get well-appropriate glyph colours and gets the dark palette instead. Two dict names suggest two different concepts (pickable themes vs all palettes), and there is only one.
- **Consequence:** Latent: no caller passes `theme=` today, but `on_well()` is how image_grid and catalog_board pick their colours, so the next well icon would be miscoloured on the light theme without any error.
- **Recommended fix:** Key the lru_cache on the Tokens value itself (it is a frozen, hashable dataclass) instead of its name, and drop `ALL_THEMES` in favour of `THEMES`. Or give LIGHT_WELL its own name such as `"light-well"`.
- **How to verify the fix:** Test: `icon('info', theme=tokens.on_well(tokens.LIGHT))` produces a pixmap whose colour matches `LIGHT_WELL.text_secondary`, not `DARK.text_secondary`.

#### [R-UI-DIALOGS-12] Stale or misleading cross-references in docstrings

- **Dimension:** D8
- **Severity:** Low
- **Confidence:** High
- **Slice:** UI dialogs, settings, theme, remaining UI modules
- **Location:** `m110/ui/publish_dialog.py`:4-6, 197 (also m110/ui/export_dialog.py 221; m110/ui/image_viewer.py 31-45) (PublishDialog module docstring, save button comment, ExportShareDialog._make_progress comment, ScalableImage docstring)
- **Evidence:** publish_dialog: 'Mirrors the threaded plan/apply pattern of `import_dialog.py`' (import_dialog uses the bare-deleteLater teardown that publish_dialog itself fixed) and `# Save persists every choice without publishing (mirrors backup_dialog).` (backup_dialog no longer exists; its replacement, BackupPane, has no Save at all). export_dialog: '(same pattern as ingest/import)' above a drain_worker teardown that ingest/import do not use. ScalableImage's first line, 'never upscaled past native', is contradicted by `fit="cover"`, which `scaledToWidth(pw)` stretches to the full pane width.
- **Misread:** A reader follows the pointer to the 'pattern' module and copies the unsafe teardown, or goes looking for a backup Save that is gone. They may also assume cover mode preserves native resolution.
- **Consequence:** Copying the wrong worker lifecycle (see R-UI-DIALOGS-02). Wasted searching for code that no longer exists.
- **Recommended fix:** Point the docstrings at `widgets.drain_worker` and the shared lifecycle instead of sibling dialogs. Drop the backup_dialog reference. Scope the 'never upscaled' claim to the width/both modes.
- **How to verify the fix:** `grep -rn 'backup_dialog' m110/` returns nothing. Review that no docstring names import_dialog/ingest_dialog as the model to copy.

#### [R-UI-DIALOGS-13] Assistant review parses model-written outbox files in a selection slot with no guard, and parses them again in _accept via __import__

- **Dimension:** D4
- **Severity:** Low
- **Confidence:** Medium
- **Slice:** UI dialogs, settings, theme, remaining UI modules
- **Location:** `m110/ui/assistant_review.py`:150-180, 184-209 (AssistantReviewDialog._show_current / _accept)
- **Evidence:** `_show_current` (connected to `currentItemChanged`, and run by `reload()` via `setCurrentRow(0)`) does `envelope = json.loads(outbox.read(item.name))` and `apply_mod.repreview(envelope)` (which builds `prioritize.Weights(**payload-derived kwargs)`), with no try/except. `_accept` re-reads with `__import__("json").loads(outbox.read(item.name))` and catches only `ApplyError`. The outbox is written by the MCP server on behalf of a model.
- **Misread:** A reader assumes that, because outbox entries pass through the server, they are always well-formed, and that `ApplyError` is the only failure mode. The selection handler is a trust boundary but does not look like one.
- **Consequence:** One malformed or schema-drifted proposal (for example from an older or newer server version) raises in the first-row selection handler every time the dialog opens. The user sees the crash dialog and cannot reach the Discard button for that item.
- **Recommended fix:** Parse and validate once, in an engine helper (`apply.load_envelope(name) -> Envelope | raises ApplyError`), used by both methods. In `_show_current`, catch `ApplyError` and show 'This item can't be read — Discard it' with Discard enabled.
- **How to verify the fix:** Test: write a non-JSON file and a proposal with an unknown weights key into the outbox, open the dialog, and assert no exception, an explanatory status, and that Discard removes the item.

#### [R-UI-DIALOGS-14] _apply_format writes the LOCAL slot directly, bypassing _commit and self.slot

- **Dimension:** D2
- **Severity:** Low
- **Confidence:** High
- **Slice:** UI dialogs, settings, theme, remaining UI modules
- **Location:** `m110/ui/backup_pane.py`:534-549 (_SlotPanel._apply_format)
- **Evidence:** `if info.format_forced: backup.update_slot(LOCAL, format=info.format)`. The class docstring says each control 'writes only its own slot (`_commit`)'. It is only correct because the early `if self._format is None: return` happens to exclude the cloud panel.
- **Misread:** A reader thinks every slot write goes through `_commit(self.slot, ...)`. Someone who gives the cloud slot a format combo (or adds a third slot) would not notice this line writing LOCAL.
- **Consequence:** A future change writes the wrong slot's format, which is a quiet backup-configuration error.
- **Recommended fix:** Use `self._commit(format=info.format)`. This also emits `changed` consistently.
- **How to verify the fix:** Existing backup-pane tests still pass. `grep -n 'update_slot(LOCAL' m110/ui` is empty.

#### [R-UI-SHELL-10] Stale or misplaced comments and docstrings

- **Dimension:** D8
- **Severity:** Low
- **Confidence:** High
- **Slice:** UI shell, pages, shared widgets, detail pane
- **Location:** `m110/ui/pages/catalog.py`:250-255, 755-757 (CatalogPage.restyle / _set_view_mode (also media.py:4-7,85; overview.py:745-746; widgets.py:1098-1099; main.py:1161-1164))
- **Evidence:** CatalogPage.restyle's 'docstring' comes after `restyle_view_switcher(...)`, so it is a no-op string expression, not the docstring. catalog.py:755 says 'select_object switching Feed → Grid', but Feed is gone (VIEW_MODES comment) and select_object no longer switches modes. media.py says the view choice is 'driven from the Library's shared segment', but MediaPage builds its own view switcher in header_controls. overview.py:745 says 'the auto-prioritizer isn't shipped', but Planning ships it (prioritize.rank_for_active). make_segment's docstring cites 'Deep-sky|Media and List|Grid|Feed|Map rows'. main._on_pins_changed mentions 'the Summary priority view' (Summary merged into Overview).
- **Misread:** Readers follow these to a Feed mode, a shared Library segment, or a missing prioritizer that no longer exist, or assume restyle has a docstring help() would show.
- **Consequence:** Wasted tracing and wrong assumptions about the coupling between Media and Deep Sky.
- **Recommended fix:** Move the restyle docstring to the first line and update or delete the stale sentences.
- **How to verify the fix:** CatalogPage.restyle.__doc__ is not None. A grep for 'Feed' and 'shared segment' in m110/ui finds only current references.

#### [R-UI-SHELL-11] Import page uses private workers from the retired IngestDialog module, and dead sentinels remain

- **Dimension:** D6
- **Severity:** Low
- **Confidence:** High
- **Slice:** UI shell, pages, shared widgets, detail pane
- **Location:** `m110/ui/pages/import_page.py`:37-40, 681, 816 (imports of _ScanWorker/_ApplyWorker/_fmt_size; '— choose —' checks)
- **Evidence:** import_page imports `_ScanWorker, _ApplyWorker, _fmt_size` from m110/ui/ingest_dialog.py. Its module docstring calls ImportPage 'the successor to the old Ingest dialog'. IngestDialog has no production caller, only tests/test_ui_ingest.py. _ApplyWorker.run also runs processing.run_autoprep after apply_ops, which is invisible from the Import page. `prev_obj != "— choose —"` and `obj == "— choose —"` test a placeholder the combo no longer produces (it starts empty, line 743). CatalogPage.set_locked (catalog.py:232) has no callers.
- **Misread:** That ingest_dialog is dead and deletable, or that the Import page's apply step is just apply_ops. Also that a '— choose —' entry exists in the picker.
- **Consequence:** Deleting the 'old dialog' breaks Import. A reader of the Import page does not see that applying an import also runs autoprep (the reason is_busy gates the shell refresh).
- **Recommended fix:** Move the two workers and _fmt_size to a neutral public module (e.g. m110/ui/ingest_workers.py), drop or relocate IngestDialog, and remove the dead sentinel and set_locked.
- **How to verify the fix:** grep shows no `from m110.ui.ingest_dialog import _` and no '— choose —'. The Import page tests pass.

#### [R-UI-SHELL-12] Devices limits editor maps a None ceiling to 90° but diffs against None, so it would record a spurious override

- **Dimension:** D4
- **Severity:** Low
- **Confidence:** Medium
- **Slice:** UI shell, pages, shared widgets, detail pane
- **Location:** `m110/ui/pages/devices.py`:598-622 (DevicesPage._show_limits / _limits_overrides)
- **Evidence:** _show_limits: `self.ceiling.setValue(dev.start_alt_ceiling_deg or 90.0)`. _limits_overrides returns every field where `getattr(base, k) != v`. planning_config.Device declares `start_alt_ceiling_deg: float = 78.0  # (None = no ceiling)` (planning_config.py:95). No current preset uses None, so the bug is latent.
- **Misread:** That loading model defaults and saving produces no overrides. The type annotation says float while the comment allows None.
- **Consequence:** Once a preset or override has no ceiling, the note immediately reads 'Your changes… start ceiling', and Save stores a 90° ceiling the user never set. No test covers _limits_overrides.
- **Recommended fix:** Type the field `float | None` and represent 'no ceiling' explicitly in the UI (a checkbox, or the spin box's special value text). Compare normalized values in _limits_overrides.
- **How to verify the fix:** A unit test with a Device(start_alt_ceiling_deg=None) preset: after _show_limits, _limits_overrides returns {}.

#### [R-UI-SHELL-13] reveal_in_manager is an unlisted subprocess site, and its Windows branch skips _child_env

- **Dimension:** D12
- **Severity:** Low
- **Confidence:** High
- **Slice:** UI shell, pages, shared widgets, detail pane
- **Location:** `m110/ui/widgets.py`:462-478 (reveal_in_manager)
- **Evidence:** macOS runs `subprocess.Popen(["/usr/bin/open", "-R", str(p)], env=launch._child_env(), ...)` (a private engine helper). Windows runs `subprocess.Popen(["explorer", f"/select,{p}"])` with the inherited environment. SECURITY_ASSESSMENT.md §2.2 lists the process-spawn sites and says desktop 'Open folder' goes through QDesktopServices.openUrl. CLAUDE.md: 'Every launched tool gets launch._child_env()'.
- **Misread:** An auditor using §2.2 or launch.py believes all process launching is enumerated there and sanitized.
- **Consequence:** Process spawning is spread across layers and missing from the threat model. The env rule is applied inconsistently, which invites copying the unsanitized branch. Risk is low: argv form, paths are app-derived.
- **Recommended fix:** Move reveal into launch.py (launch.reveal(path)) so all spawns live in one module, apply _child_env on every branch, and add the site to SECURITY_ASSESSMENT §2.2.
- **How to verify the fix:** grep 'subprocess' in m110/ui returns nothing. The launch tests assert the env passed for reveal.

#### [R-UI-SHELL-14] Deferral of open_object out of item-view handlers is inconsistent

- **Dimension:** D9
- **Severity:** Low
- **Confidence:** High
- **Slice:** UI shell, pages, shared widgets, detail pane
- **Location:** `m110/ui/pages/devices.py`:678-681, 759-764 (DevicesPage._on_object_activated / _on_capture_activated (vs overview.py:102-107, processing.py:59-64, planning.py:551-555 & 877-881, sessions.py:52-55, catalog_board.py:350-356))
- **Evidence:** Devices and CatalogBoard defer open_object, with comments like 'never open a window from inside the item view's own handler' and 'Opening an object switches pages: never from inside the handler'. Overview._wire_open, Processing._wire_open, Planning._open_row/_open_plan_row and SessionsPage._go emit open_object synchronously from itemDoubleClicked or cellDoubleClicked. SessionsPage._go runs inside a modal QDialog, which overview's lambda accepts and then routes.
- **Misread:** A reader cannot tell whether routing from a double-click must be deferred (as two sites insist) or is safe (as five sites assume), so new code copies whichever is closest.
- **Consequence:** If routing ever triggers a rebuild of the originating page, the synchronous sites become the documented use-after-free. If it never does, the deferrals and their warnings are noise.
- **Recommended fix:** Decide once. Either route through a shell helper that always defers (MainWindow.open_object -> defer), or drop the deferrals and the 'never' comments. Then assert it in test_ui_modal_safety.
- **How to verify the fix:** One code path for routing. A test double-clicks a row on each page and asserts select_object runs after the handler returns (or is documented as safe).

#### [R-UI-SHELL-15] _export_stem claims a filename-safe stem but only strips spaces from user-editable ids

- **Dimension:** D8
- **Severity:** Low
- **Confidence:** High
- **Slice:** UI shell, pages, shared widgets, detail pane
- **Location:** `m110/ui/detail.py`:844-851 (DetailPane._export_stem)
- **Evidence:** Docstring: 'Object designation for export filenames … filename-safe'. Code: `str(obj_id).replace(" ", "")`. Library ids can be free text (the holding area accepts 'any name', creating an entry). webexport.suggested_name (webexport.py:91-97) only strips whitespace.
- **Misread:** That the stem is sanitized, so callers need no further cleaning.
- **Consequence:** An id containing '/' or ':' (e.g. a comet 'C/2023 A3', or a typed name) yields a suggested export name that a save dialog treats as a path. Cosmetic to mildly confusing.
- **Recommended fix:** Sanitize in one place (webexport.suggested_name), replacing characters outside [A-Za-z0-9._-], and drop the claim from _export_stem.
- **How to verify the fix:** Unit test: suggested_name('C/2023 A3', …) contains no path separator.

#### [R-UI-SHELL-16] Journal feed orders cards by comparing timestamps from three different sources

- **Dimension:** D4
- **Severity:** Low
- **Confidence:** High
- **Slice:** UI shell, pages, shared widgets, detail pane
- **Location:** `m110/ui/pages/journal.py`:80-96, 40-44 (JournalPage.reload / _date_epoch)
- **Evidence:** Captured objects are keyed by `derived.images_for(slug)[0]['mtime']`, falling back to local-midnight epoch of last_capture (`_date_epoch`, bare `except Exception -> 0.0`). Non-captured objects are keyed by journal.md st_mtime. All are sorted together. CLAUDE.md: 'Never trust mtime for provenance/freshness; use header dates'.
- **Misread:** That the feed is chronological by capture or processing activity, as the module docstring implies.
- **Consequence:** A copy, restore or backup that touches mtimes reorders the feed. An object with no images but a recent capture sorts by midnight of its date, interleaved arbitrarily with file mtimes.
- **Recommended fix:** Name the key explicitly (activity_epoch) and derive it from header dates where available (stack DATE, last DATE-OBS), with mtime only as a documented fallback. Ideally compute it in derived/images.json rather than in the page.
- **How to verify the fix:** A test seeds two objects with known capture dates and touched mtimes and asserts the order follows the header dates.

#### [R-UI-SHELL-17] widgets.py, described as 'Shared UI helpers', holds launch policy, process spawning and derived-data queries

- **Dimension:** D6
- **Severity:** Low
- **Confidence:** High
- **Slice:** UI shell, pages, shared widgets, detail pane
- **Location:** `m110/ui/widgets.py`:1, 316-479 (module docstring; targets_for_slug, working_dirs_for_slug, stack_in_stackingwizard, launch_siril, reveal_in_manager)
- **Evidence:** The 1234-line module mixes FlowLayout, delegates and table sizing with `targets_for_slug` (a derived totals query), Siril working-dir resolution, StackingWizard launch policy ('Reveal and launch, deliberately…', which checks `astrowizard_dir(t)/'lights'`), launch fallbacks and subprocess spawning, besides worker and nested-loop utilities.
- **Misread:** A reader following CLAUDE.md's module map looks in launch.py and processing.py for how tools are launched and which folder a tool gets, and misses the policy here.
- **Consequence:** Launch behaviour changes are made in the wrong layer or twice. The engine/UI split ('UI is a thin client') is weakened.
- **Recommended fix:** Move targets_for_slug and the StackingWizard folder choice into the engine (processing or launch), and split widgets.py into tables, thumbnails, launch_ui and qt_safety modules. No behaviour change.
- **How to verify the fix:** widgets.py no longer imports derived, siril or launch. The existing tests pass unchanged.

#### [R-UI-SHELL-18] PlanningPage plan state is partly created outside __init__ and read back with getattr defaults

- **Dimension:** D2
- **Severity:** Low
- **Confidence:** High
- **Slice:** UI shell, pages, shared widgets, detail pane
- **Location:** `m110/ui/pages/planning.py`:336-340, 377, 395-396 (PlanningPage._on_generate / _on_plan_ready / _resequence)
- **Evidence:** `self._seq_args` and `self._planner_day` are first assigned in _on_generate. _resequence reads `getattr(self, "_seq_args", {})` and `getattr(self, "_excluded", set())` (though _excluded is set in __init__). _on_plan_ready reads `getattr(self, "_planner_day", None)`. _invalidate_plan clears _plan_meta and friends but not _seq_args.
- **Misread:** That __init__ lists the full plan state. Which fields belong to 'the current plan', and which survive invalidation, is spread across methods.
- **Consequence:** A change to invalidation or re-sequencing can resequence with stale scores and filters from a previous Generate, or miss a field. Small but easy to get wrong.
- **Recommended fix:** Initialize _seq_args = {} and _planner_day = None in __init__, drop the getattr defaults, and reset them in _invalidate_plan, or group the plan state in a small dataclass.
- **How to verify the fix:** grep 'getattr(self, "_' in planning.py returns nothing. The existing planner tests pass.

#### [R-UI-SHELL-6] main.py relies on CatalogPage/DetailPane private members and duplicates the fill/enrich availability rule using engine private functions

- **Dimension:** D6
- **Severity:** Low
- **Confidence:** High
- **Slice:** UI shell, pages, shared widgets, detail pane
- **Location:** `m110/ui/main.py`:584-595, 628-660, 736, 756, 1323 (MainWindow._build_object_menu / _update_object_menu / focus_search / _edit_copy / _repaint_images)
- **Evidence:** main.py uses `cat._toggle_publish`, `cat._fill_one`, `cat._enrich_one_online`, `cat._remove_one`, `self.catalog._cat`, `self.catalog._enrich_worker`, `self.catalog._search` and `self.catalog._refresh_open_detail()`. _update_object_menu recomputes `catalog_mod._compute_fill(entry, ref)` and `catalog_mod._has_gaps({**entry, **filled})` exactly as CatalogPage._object_menu does (catalog.py:805-817).
- **Misread:** That CatalogPage's underscore members are internal and safe to rename or restructure, or that the Fill/Enrich enablement rule lives in one place.
- **Consequence:** A refactor of CatalogPage silently breaks Object-menu actions that only run when clicked. A change to when Fill/Enrich is offered must be made twice, in two files.
- **Recommended fix:** Promote what the shell needs to public CatalogPage methods (toggle_publish, fill_one, enrich_one, remove_one, library_entry(slug), search_field, refresh_open_detail, can_fill(slug)/can_enrich(slug)). Have both the context menu and the Object menu call can_fill/can_enrich, and move the rule into the engine (catalog.fill_availability(slug)).
- **How to verify the fix:** grep 'catalog\._[a-z]' and 'catalog_mod\._' in m110/ui/main.py returns nothing. The existing Object-menu tests pass.

#### [R-UI-SHELL-7] STATUS_ROLE means different item-data roles in widgets.py and image_grid.py

- **Dimension:** D3
- **Severity:** Low
- **Confidence:** High
- **Slice:** UI shell, pages, shared widgets, detail pane
- **Location:** `m110/ui/widgets.py`:129 (STATUS_ROLE (also image_grid.py:39 STATUS_ROLE, catalog_board.py:41 STATUS_KEY_ROLE))
- **Evidence:** widgets.STATUS_ROLE = UserRole + 7 (read by StatusPillDelegate). image_grid.STATUS_ROLE = UserRole + 2 (read by TileDelegate). catalog_board.STATUS_KEY_ROLE = UserRole + 21 (read by StatusBarDelegate). All three carry the same capture-status key. catalog.py imports STATUS_ROLE from widgets and KEY_ROLE from image_grid side by side.
- **Misread:** That STATUS_ROLE is one app-wide role, so importing it from either module is equivalent.
- **Consequence:** Importing the wrong one leaves the pill or tile delegate reading None, which fails silently (a muted '—' instead of a chip). Tests that check model state, not paint, would not catch it.
- **Recommended fix:** Define the status role once (for example in widgets or a small roles module) and import it in image_grid and catalog_board, or give each a distinct name (TILE_STATUS_ROLE).
- **How to verify the fix:** grep 'STATUS_ROLE =' across m110/ui finds a single definition. The paint/golden tests still pass.

#### [R-UI-SHELL-8] Import remap combo opens a modal from currentTextChanged (combo popup or wheel), contrary to the documented nested-loop rule

- **Dimension:** D7
- **Severity:** Low
- **Confidence:** Medium
- **Slice:** UI shell, pages, shared widgets, detail pane
- **Location:** `m110/ui/pages/import_page.py`:865-899 (ImportPage._set_object_cell / _on_remap)
- **Evidence:** `combo.currentTextChanged.connect(lambda txt, idx=r: self._on_remap(idx, txt))`. _on_remap retargets the group, rewrites the Destination/Pointing cells, then calls `QMessageBox.question(... 'Remember alias?')` synchronously. currentTextChanged fires from the popup list view's click handler, and also from mouse-wheel scrolling over the combo on styles that allow it. CLAUDE.md: 'never open a modal/menu from inside an item-view handler'. Elsewhere the slice defers such calls.
- **Misread:** That a remap only happens through a deliberate pick, and that this modal follows the defer convention like the rest of the slice.
- **Consequence:** Scrolling the table over a mis-pointed row can silently retarget its destination and pop an alias prompt for each wheel step. A future rebuild of the import table during that modal would hit the use-after-free class the rule exists to prevent.
- **Recommended fix:** Connect to `activated` (user choice only) and open the alias question through `defer(self, ...)`. Optionally set Qt.WheelFocus/StrongFocus on the combo so the wheel needs focus.
- **How to verify the fix:** A pytest-qt test that sends a wheel event over the remap combo leaves g.dest_dir unchanged. A test that activates an entry shows the prompt only after the handler returns (patch QMessageBox.question and assert it is called on the next event cycle).

#### [R-UI-SHELL-9] Holding-area refresh swallows every exception and then reports 'Nothing held.'

- **Dimension:** D2
- **Severity:** Low
- **Confidence:** High
- **Slice:** UI shell, pages, shared widgets, detail pane
- **Location:** `m110/ui/pages/import_page.py`:607-623, 641-651 (ImportPage.refresh_holding / _populate_holding)
- **Evidence:** `try: self._holding_groups = ingest.group_ops(ingest.scan_holding()) except Exception: self._holding_groups = []`, and then _populate_holding sets the header to 'Nothing held.' when the list is empty. annotate_holding is wrapped the same way. Nothing is logged.
- **Misread:** That an empty panel means Inbox/ is empty.
- **Consequence:** A permission error or a bug in scan_holding hides files that are really waiting in Inbox/. The user is told nothing is held, and the files sit unassigned.
- **Recommended fix:** Catch narrowly (OSError), log the exception, and show 'Couldn't read the holding area: <reason>' instead of 'Nothing held.'.
- **How to verify the fix:** A test that monkeypatches ingest.scan_holding to raise asserts that the header text names the failure and that a log record is emitted.

#### [R-X-11] Path-safety logic is spread over five sanitizers and four containment idioms, and the security-critical helpers are private names imported across modules

- **Dimension:** D12
- **Severity:** Low
- **Confidence:** High
- **Slice:** Cross-cutting (D9/D11/D12)
- **Location:** `m110/ingest.py`:249-261 (_safe_segment (imported by calibration, siril, devices); also m110/launch.py:281-304 _child_env (stacking, stackhammer, ui/widgets); m110/build_images.py:56 _open_image (assistant/vision, media, publish/images, webexport, ui/holding_inspect_dialog); m110/assistant/outbox.py:129-162 safe_name/_resolved_within; m110/assistant/tools/docs.py:45-50; m110/assistant/apply.py:224-234; m110/objects.py:72-79; m110/fieldguide.py:68-70; m110/scan_sessions.py:305-310)
- **Evidence:** Name to segment: `_safe_segment` (strips separators, '..', controls), `outbox.safe_name` (NFKD plus whitelist), `fieldguide._slugify` ([^a-z0-9]), `scan_sessions.slugify`, `objects.object_folder_name` ('/' only, F9), and `apply._preset_job_dir` (`Path(x).name == x`, which admits '..', R-ASSISTANT-PLANNING-9). Containment: apply_ops resolve check, `outbox._resolved_within` (resolve then parents), `saved_plans` (parents only), `discard_holding` (checks the resolved path but unlinks the unresolved one), and none at all in objects.write_journal, planning_config.profile_path, pooled restore (R-BACKUP-PUBLISH-8) or the stacking tools (R-X-3). A grep shows 16 files using the three underscore helpers across module boundaries.
- **Misread:** An auditor searching for 'the' path sanitizer or env sanitizer finds a private helper and assumes it is local to its module, or assumes every writer uses it. An editor 'tidying' `ingest._safe_segment` would not expect calibration, siril and devices to depend on it.
- **Consequence:** Writers keep being added without containment (F1, then F9, then R-X-3 and R-BACKUP-PUBLISH-8), because there is no single, visible, tested API to reach for.
- **Recommended fix:** Promote `safe_segment(name)` and `contained(path, root)` to a public engine module (for example m110/safepath.py), and expose `launch.child_env` and a public image opener. Re-export the old names during the freeze. Have new writers and tests import the public names.
- **How to verify the fix:** A grep test asserts no module outside its owner imports `_safe_segment`, `_child_env` or `_open_image`. Every writer listed above gets a traversal test calling contained().

#### [R-X-13] Published journal HTML passes raw HTML through and is marked |safe, so the F7 impact ceiling is understated

- **Dimension:** D12
- **Severity:** Low
- **Confidence:** High
- **Slice:** Cross-cutting (D9/D11/D12)
- **Location:** `m110/publish/site.py`:137-139 (render (journal_html); m110/publish/templates/object.html:112; m110/publish/templates/journal.html:23)
- **Evidence:** `md_lib.markdown(objects.journal_to_markdown(body), extensions=['fenced_code','tables'])`. Python-Markdown passes inline and block HTML through unchanged by default, and both templates emit `{{ ...journal_html|safe }}`, while the rest of the site relies on Jinja autoescape. Journal text can be assistant-authored (an accepted append_journal), and F7 says that text may originate from attacker-controlled FITS OBJECT strings. Nothing in site.py marks the `|safe` crossing as a trust decision.
- **Misread:** A reviewer sees `select_autoescape(['html'])` and F7's 'link or image' ceiling, and concludes published pages cannot carry script.
- **Consequence:** Accepted assistant text containing `<script>` or event-handler attributes would run on the user's public GitHub Pages site. The conditions are narrow (crafted file, assistant use, user accepts, user publishes), consistent with Low.
- **Recommended fix:** Escape raw HTML before rendering for publish (for example html.escape on lines outside fences, or a Markdown configuration that strips HTML), or name the field so the trust decision is visible (journal_html_trusted). Correct F7's impact sentence.
- **How to verify the fix:** Test: a journal body containing `<script>alert(1)</script>` and `<img onerror=...>` publishes with those characters escaped in objects/<slug>.html.

#### [R-X-14] Engine failure reports use print() in about 10 library sites, which bypasses the bug-report log and forces the MCP stdout redirect

- **Dimension:** D9
- **Severity:** Low
- **Confidence:** High
- **Slice:** Cross-cutting (D9/D11/D12)
- **Location:** `m110/build_images.py`:109, 127, 275 (_open_image / thumbnail / hero failures (also m110/catalog.py:75; m110/refresh.py:75; m110/publish/images.py:61; m110/build_derived.py:946-952; m110/scan_sessions.py:440, 452; m110/assistant/mcp_server.py:7-12))
- **Evidence:** Image open and save failures, 'image render skipped', and the library self-heal ('removed duplicate object blocks') are print()ed to stdout. Other engine modules (catalog online lookup, ingest, siril, prioritize, migrate) use logging.getLogger('m110'), whose handler writes ~/.m110/logs/m110.log, the log the crash dialog attaches. A frozen .app has no visible stdout. mcp_server must swap sys.stdout for stderr precisely because of these prints. (The CLI mains in stacking and stackhammer print by design; that is not part of this finding.)
- **Misread:** A maintainer reading a beta tester's attached log believes it records render failures and library rewrites. It records neither.
- **Consequence:** The most diagnostic events (a decode failure, the app rewriting library.toml) are missing from bug reports. Any new print in a library module silently becomes a stdout hazard for the MCP server.
- **Recommended fix:** Use logging.getLogger('m110').warning/info in library code. Keep print only in console-script mains.
- **How to verify the fix:** caplog test: a failing hero save and a duplicate-block heal each emit a record on the 'm110' logger. A grep test forbids print( in m110 modules other than the CLI mains.

#### [R-X-15] Proposal summaries and one tool description hand-write UI paths and behaviour that have drifted from the app

- **Dimension:** D11
- **Severity:** Low
- **Confidence:** High
- **Slice:** Cross-cutting (D9/D11/D12)
- **Location:** `m110/assistant/tools/proposing.py`:126, 196, 205, 227, 262 (propose_weights / propose_pins / propose_journal_entry summaries and description)
- **Evidence:** 'right-click the object in M110's **Library** or **Planning** list': the place is 'Deep Sky' (ui/sidebar.py:42), and 'Library' is only its group header. 'right-click → Pin as priority': the label is 'Pin as Priority'. 'click **Edit** under Object Notes': the section is titled 'Notes' (detail.py:462). propose_journal_entry's description says it 'returns the markdown for the user to paste into M110's Object Notes', but emit() stages it and the banner applies it in one click (apply._HANDLERS includes append_journal). propose_integration_goal's summary says 'accept it in M110's assistant banner', so sibling tools describe the same flow two ways.
- **Misread:** The model relays these as exact UI instructions and believes pasting is the only route.
- **Consequence:** Users are sent to controls that are named differently, or told to paste text the app would apply for them. Low impact, but the error happens automatically in every session.
- **Recommended fix:** Have every proposal summary lead with the banner route that emit() actually provides, keep manual steps as a fallback, and use the current labels. Fix the journal description to match emit().
- **How to verify the fix:** Test: a source scan asserts each quoted UI label in proposing.py summaries appears in m110/ui (for example 'Deep Sky', 'Pin as Priority', 'Tuning weights').

### Info (2)

#### [R-ASSISTANT-PLANNING-16] Stale planning prose: 'online' glow lookup, 'deep-remaining duration caps', 'build_prioritized degrades'

- **Dimension:** D8
- **Severity:** Info
- **Confidence:** High
- **Slice:** MCP assistant and the planning engine it exposes
- **Location:** `m110/planning_config.py`:9-10 (module docstring)
- **Evidence:** planning_config.py:9-10 says glow fields are filled 'by looking up the location online'; glow.py:9 says v1 is 'bundled, fully offline'. DONE.md:3499 (the archived engineering reference the project tells contributors to grep) lists 'deep-remaining duration caps' for sequence_plan; DONE.md:215-221 records that the cap was removed. prioritize.py:33 says `build_prioritized` degrades; it is build_contexts that degrades (build_prioritized is a test convenience).
- **Misread:** Readers believe glow needs network access, that sequence_plan still trims near-deep targets, and that the degrade logic lives in build_prioritized.
- **Consequence:** Minor misdirection when changing the glow, sequencing or ranking code.
- **Recommended fix:** Correct the three sentences in place.
- **How to verify the fix:** Grep the touched lines. No behaviour change.

#### [R-PROCESSING-16] Dead constant _CAL_STAGE duplicates _stage_names

- **Dimension:** D8
- **Severity:** Info
- **Confidence:** High
- **Slice:** Processing round-trips and stacking
- **Location:** `m110/stacking.py`:1775-1785 (_CAL_STAGE)
- **Evidence:** `_CAL_STAGE = {t: (f"cal_{t}", f"master_{t}.fit") …}` has no references in m110/ or tests/. _stage_names produces the same names with a suffix and is what the code uses. The comment above describes the naming rule as if it lived in _CAL_STAGE.
- **Misread:** An editor changes _CAL_STAGE to rename staging dirs and nothing happens.
- **Consequence:** Wasted edits; two places that appear to own the naming.
- **Recommended fix:** Delete _CAL_STAGE and move its comment onto _stage_names.
- **How to verify the fix:** grep _CAL_STAGE returns nothing; tests pass.

---

## 7.5 Open questions

**Ingest, capture facts, calibration, store config**

- Do Seestar sub filenames carry a per-sub local timestamp, as calibration.applied_darks/split_runs assume? That decides whether R-INGEST-1 is a docs fix or a behaviour fix. A directory listing of one midnight-spanning MyWorks/*_sub run would settle it.
- Which supported devices or capture programs write only OBJCTRA/OBJCTDEC (no numeric RA/DEC)? That sets how far R-INGEST-3 reaches. A Dwarf 3 and an ASIAIR header sample would answer it.
- Do any supported devices reuse sub filenames across sessions for one target (e.g. per-session counters)? That sets how often R-INGEST-2 triggers.
- Does a SystemExit inside RefreshWorker.run (QThread) leave the progress dialog up? Needs a quick offscreen repro to confirm R-INGEST-9's consequence.
- Is the asymmetry in _classify_raw_dir (typed light with no OBJECT routed by any folder name) intended for N.I.N.A. target-named folders that are off-catalog? Intent needed to pick the fix for R-INGEST-4.

**Processing round-trips and stacking**

- Is the preset's 300-500 pixfrac of 0.7 (siril.drizzle_for) an intentional Naztronomy-GUI starting point, or should it follow the stacker's measured 0.75? Neither DONE.md nor the code says. Answering this decides the fix for R-PROCESSING-4.
- Is m110-stack on a folder outside the store a supported use (the module docstring advertises it) or only a convenience? If supported, R-PROCESSING-1 needs a working-dir change, not just a guard. To settle it I would need the user guide or the ROADMAP decision for 4c.
- Does any UI path call archive_run/apply_import on a split sandbox where the user saved output at the siril/ root? If so, the job_dirs scope in R-PROCESSING-12 is a behaviour gap, not just a reading cost. I would need m110/ui/import_dialog.py to confirm.
- calibration.frame_facts / target_facts: do they write a header cache to disk? If so, plan_prep and plan_rematch ('Reads only') also write. That is outside this slice.
- Has the Windows branch of roundtrip._pid_alive (OpenProcess/STILL_ACTIVE) ever been exercised? It is untested on CI (macOS/Linux), and the docstring explains that the naive alternative kills the stack.

**Library, derived rollups, goals, images, misc engine**

- What does rederive() actually cost on a large store? DONE.md's ~6 s is for the full derive inside a sync; a timing on the test corpus or a clone of the live store would confirm R-LIBRARY-02's severity.
- Does the proposal card in the app show an assistant-proposed goal `reason` verbatim (including newlines) before Apply? Need ui/ proposal rendering code.
- Can QLineEdit-based inputs (custom goal name, device nickname used in copy_for_telescope labels, hero_caption frontmatter) carry a newline or other control character into the TOML or frontmatter writers? Need the dialogs and a quick paste test.
- Does devices.toml (devices._q, outside this slice) follow the same tolerant-load plus rewrite pattern, which would make it a fourth instance of R-LIBRARY-01?
- Is there any test that enforces 'no m110.ui import from engine modules', as opposed to only 'no PySide6'?
- Does the UI ever let the user deselect all goals (R-LIBRARY-17), or is the Messier fallback hidden behind UI constraints?

**MCP assistant and the planning engine it exposes**

- Does the Claude Desktop flow in practice always trigger a focus auto-sync between staging and review? R-ASSISTANT-PLANNING-2 assumes so from ui/main.py changeEvent. A manual run, or a test that refreshes and then calls check_drift, would confirm.
- Is `assistant_direct_save` meant to be covered by the 'only folder the assistant can write to' disclosure (i.e. is the disclosure considered stale or intentionally simplified)? I would need the product decision record or the CHANGELOG entry that introduced it.
- Does objects.read_journal_text tolerate a slug containing '/' (as passed by check_drift for Stackhammer proposals) by raising only OSError? I did not read m110/objects.py.
- Do the SKILL.md procedures (m110/assistant/skills/*/SKILL.md) repeat the stale 'paste it into Object Notes' / 'save from the Planning page' instructions? I read only the loader, not the bodies.
- Does any UI surface besides the Planning table (which hides n2c >= 60) display nights_to_close, and would it show the 150 sentinel? I would need to grep ui/ and the night-timeline widget.
- Would Siril or the Stackhammer window ever read a preset at Images/<t>/presets/ (the '..' case in R-ASSISTANT-PLANNING-9)? I would need stackhammer.find/read paths on the Siril side.

**Backup and publishing**

- Threat model: is a snapshot manifest on a shared NAS or an S3 bucket meant to be trusted (SA table row 'Restore' lists 'the snapshot manifest the user chose' as trusted)? The answer decides whether finding 8 is latent or live.
- Which format-resolution rule is intended: destination-first (formats.py docstring, DONE.md, the test name) or preference-first (the code)? Finding 3's fix depends on it.
- Is ui/main.py line 1392's call to _maybe_auto_backup also on the GUI thread (like the QTimer at 364-368)? I saw only the call site, not its enclosing slot.
- Are there callers outside this slice (e.g. ui/restore_dialog's file tree) that rely on pooled.read_manifest/snapshot_files returning None/{} on error? Changing finding 6's semantics needs that list.
- The Jinja templates (m110/publish/templates/*.html) were not reviewed: are any fields rendered with |safe besides journal_html, and is journal markdown sanitised before going on a public site (SA F7 notes injected markdown links)?

**UI shell, pages, shared widgets, detail pane**

- Does error_report.install_excepthook turn an exception raised during MainWindow() (e.g. LibraryParseError from CatalogPage.__init__) into a usable dialog, or does the process exit? This decides the real severity of R-UI-SHELL-5. Need m110/ui/error_report.py.
- In build_derived.build_processing, can a folder with ready_for_import=True carry status out_of_date/not_processed (it appears so), and how common is that in practice? This decides how often the R-UI-SHELL-2 badge is wrong.
- Is the window between a worker's done-emit and run() returning ever widened by later statements (e.g. logging after emit) in the ingest_dialog workers? Need m110/ui/ingest_dialog.py in full.
- Does any code path rebuild the Import page's scan table while the remap 'Remember alias?' modal is open (e.g. imported or refresh signals)? This decides whether R-UI-SHELL-8 is latent or live.
- Is html-escaping of header-derived labels (TELESCOP) intentionally out of scope in the threat model, or should RichText sinks be listed in SECURITY_ASSESSMENT §2.3?

**UI dialogs, settings, theme, remaining UI modules**

- Is the IngestDialog class kept deliberately (for example as a fallback or for tests), or can it be deleted with its tests ported to pages/import_page.py? BUGS.md calls it legacy, but CLAUDE.md lists it in the import flow.
- Does Qt process the DeferredDelete of a QThread whose done-slot ran during the worker's final statements before the thread exits, in practice, on macOS? That decides whether R-UI-DIALOGS-02 is a reachable crash today or only a latent one. A slowed-run() repro like the one in BUGS.md:1615 would settle it.
- Should Compute…/Import… in the site editor be immediate, as the engine functions are designed, or staged until Save, as the code comments and the user message claim? The intended contract is needed before choosing the fix in R-UI-DIALOGS-03.
- Are pages/*.py (catalog, import_page, planning, devices, overview, media, journal, processing, sessions) covered by another slice? They were treated as out of scope here, but import_page shares the ingest workers and the bare-deleteLater teardown.
- Do proposal envelopes get schema-validated (weights keys, pins shape) before reaching the outbox? That determines whether R-UI-DIALOGS-13 is reachable from a well-behaved server or only from version skew or corruption.

**Cross-cutting**

- Does the MCP SDK v2 low-level Server dispatch concurrent tools/call requests in parallel (several anyio.to_thread workers at once)? If so, engine module caches and the load_library heal need a thread-safety review. I would need the SDK's request-dispatch code or a concurrency test against m110-mcp.
- Does a frozen Linux AppImage export LD_LIBRARY_PATH such that ghpages' system git (and the ssh or git-remote-https it spawns) loads bundled libssl/libcrypto? This needs a GitHub Pages deploy from a real AppImage build (R-X-6).
- When the assistant review dialog finds drift, does it offer an 'apply anyway' (force=True) path? Given R-ASSISTANT-PLANNING-2 (nearly every proposal reports drift), that decides whether a forged or hand-edited envelope realistically gets applied (R-X-9). I would need ui/assistant_review.py's apply flow.
- Can a FITS TELESCOP/INSTRUME value carry control characters through astropy into devices.toml section keys via devices._q? FITS restricts cards to printable ASCII, but astropy's tolerance for non-conforming headers would decide whether R-X-10 is also reachable from a crafted file.
- Is the settings.json race in R-X-1 observed in practice? The ~/.m110/logs of beta users, or a stress test with the backup worker and the splitter, would show whether data_root has ever reverted to the default.


---

## Appendix: findings JSON

Rubric §7.4 asks for the findings as JSON at the end of the report. They are in [`findings.json`](findings.json), not inlined here, because inlining would roughly double this file past GitHub's Markdown-render limit. Its schema is the rubric's, plus `slice`, `reviewer_severity`, and `independent_verification`. Since 2026-12-03 each finding also carries a `status` (`open`, `fixed` or `wontfix`; see `status_legend` in the file) and, once resolved, a `resolution` with the date, PR and commits. This report is the point-in-time record and is not updated as findings close; `findings.json` is.
