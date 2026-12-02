# Sync performance — December 2026

*2026-12-02 · branch `feature/sync-perf` · reproducible with [`bench/`](bench/README.md)*

The user reported that Sync is slow again. In September it went from 25 s to about
5 s (`b9a9f21`, the pruned sandbox walk). This report measures where a sync spends
its time now, fixes the safe wins, and answers the question behind the report: **will
this keep happening as the app grows, and do we need a different state store or a
cache?**

**Short answer.** Yes, it will keep happening the way Sync is built today, and no new
database is needed. Every sync recomputes everything from the filesystem. Each
feature adds its own per-target or per-file read with its own cache, or with none.
Both regressions so far came from that pattern. This branch removes the repeats and
adds a **read-budget test**: CI now fails when a feature adds a header read,
byte-compare or hash to an unchanged sync. The structural fix I recommend is **one
file-facts index plus per-target dirty tracking**, kept as JSON in `derived/` (§4).
It is a proposal for you to approve; nothing in this branch builds it.

---

## 1. How it was measured

**The live store was never touched.** Its *shape* was read with read-only `find`/`ls`
counts, and everything was profiled against a synthetic store of that shape, built
under a sealed `M110_DATA_ROOT` + `SETTINGS_FILE` + `APP_CONFIG_DIR`, with outbound
network blocked.

| | live store (counts only) | bench store `t75s760` |
|---|---|---|
| capture targets | 75 | 75 Seestar-app + 8 N.I.N.A. (+ the test corpus's 20) |
| raw subs in `lights/` | 56,885 | 56,466 app + 3,360 N.I.N.A. |
| …hardlinked into `siril/` + `astrowizard/` | ≈ 170k files under `Images/` | same (built by the first sync) |
| N.I.N.A.-named subs (no Seestar filename) | **3,359** in 10 targets | 3,360 in 8 targets |
| calibration library | 1,436 raw N.I.N.A. darks + 60 flats, 5.8 GB | 1,418 + 60 at the real 4.15 MB each, 6 GB |
| `working_files/` | 179 files, ~8 GB; 25 same-size pairs with a copy in `stacks/`/`finished/` (≈ 0.9 GB) | 8 targets × (3 × 36 MB FITS + 2 × 5 MB PNG), each with a byte-identical copy |
| `sessions.jsonl` rows | 383 | 440 |

A header read costs about 1.1 ms whether the file is 4 MB or tiny (warm cache), so
the bench's small subs reproduce header costs. Byte-compares and hashes used
full-size files.

**Phases** are exactly `RefreshWorker.run`: `add_captured_objects` →
`prune_superseded_stubs` → `scan` → `build_derived.compute` → write → `render_images`
→ `prepare_missing` → `reconcile_rejected` → `rematch_calibration`. The UI-thread page
rebuild that follows (`MainWindow._apply_refresh` → every page's `reload()`) was timed
separately, offscreen. Each phase counts `os.stat`, `os.scandir`, `open`,
`fits.getheader` and `fits.open` calls (`DirEntry.stat()` is not counted).

**Load caveat.** A Stackhammer run used about 5 cores for the whole session (load
average 10–15). Wall-clock numbers are therefore the **minimum of n runs**,
alternating baseline and fix in fresh processes. The call counts are deterministic
and carry the argument.

- **Launch sync** = the first sync in a new process (in-memory caches empty).
- **Focus sync** = every later sync. It is the common case: window focus, after
  import, Resync.

## 2. Measurements

### 2.1 Before → after, live-shaped store

| | baseline | this branch |
|---|---|---|
| header reads per focus sync | **4,697** | **0** |
| header reads per launch sync | 6,410 | 294 (3 per sandboxed target, P6) |
| `os.stat` per focus sync (scan · derive · re-match) | 88.7k · 125.7k · 122.4k | 28.9k · 11.0k · 0.9k |
| **focus sync**, cleanest run (each version alone, min of 3) | **7.2 s** | **2.2 s** |
| **launch sync**, same run | **8.1 s** | **2.5 s** |
| focus sync, every run under load (min of each batch) | 6.6 – 16.3 s | 2.2 – 4.3 s |
| UI-thread page rebuild after each sync | **3.0–3.3 s** (Overview 1.1, Journal 1.2–1.4, Import 0.3–0.4, Devices 0.3) | **0.01–0.14 s** (F9: the page on screen + Deep Sky + Media; was 0.34–0.65 s with every page) |

The wall-clock range is wide because external load changed from batch to batch:
identical work measured anywhere from 1× to 3×. The counts don't move. Each header
read is ~1.1 ms on a warm cache and more from a cold disk or a NAS, so the 4,697
reads alone are 5+ s of the baseline. Of those, 3,360 are N.I.N.A. subs, which makes
them the largest single cost on the live store today (§3, F1). Without the N.I.N.A.
subs, the same store measured focus 6.6 → 2.6 s and launch 9.2 → 3.4 s.

Per phase, focus sync, minimum (seconds):

| phase | baseline | fix | what it is now |
|---|---|---|---|
| scan | 5.7 | 1.1–1.7 | stats ~29k sampled subs to validate the header cache, lists every `lights/` |
| derive | 1.6–2.8 | 0.8–1.6 | byte-compares of imported leftovers (P2), stack headers (P3), master hashes (P4) |
| render | 0.29–0.35 | 0.10 | |
| re-match | 2.3–4.2 | 0.6–1.2 | lists every target's lights to sample 3 subs for its device (P6) |
| UI rebuild | 3.0–3.3 | 0.01–0.14 | the page on screen + Deep Sky + Media (F9); a passed-over page costs its own 0.01–0.14 s once, when opened |

### 2.2 How it scales

Focus sync, each version alone in a fresh process after its caches settled. The
counts are exact. Times are the minimum of 3 under load, so read them as an order of
magnitude.

| store | targets | subs | header reads | `os.stat` | focus (min) | launch |
|---|---|---|---|---|---|---|
| `t75s100` | 90 | 7.6k | 308 → **0** | 61.6k → 26.9k | 7.7 → 1.3 s | 12.3 → 3.7 s |
| `t75s400` | 90 | 29.8k | 770 → **0** | 181k → 35.6k | 13.5 → 3.7 s | 15.6 → 8.7 s |
| `t150s380` | 165 | 56.7k | 1,418 → **0** | 344k → 67.4k | 7.8 → 2.4 s | 36.0 → 2.7 s |
| `t75s760` + N.I.N.A. | 98 | 59.8k (3.4k N.I.N.A.) | 4,697 → **0** | 346k → 50.8k | 7.2 → 2.2 s | 8.1 → 2.5 s |

(The target counts include the test corpus's own folders; every store also carries
the 1,478-frame library and the `working_files/` pairs.)

**Baseline.** Cost grows with the number of subs, through per-light stats in
`build_processing`, the re-match's per-target light listings and its per-target
library fingerprint. It also grows with the number of targets × the size of the
calibration library, and with the number of N.I.N.A. subs (a header read each). On
top of that comes a fixed ~3 s of UI-thread rebuild.

**This branch.** What is left is mostly linear in the number of *files listed and
stat'ed* (microseconds each), not in header reads or bytes read (milliseconds each).
The exceptions are P2–P4 below.

### 2.3 What regressed since September

`b9a9f21` (2026-09-15) took the live store from 25 s to about 5 s. Since then:

| when | change | per-sync cost it added (live shape, baseline) |
|---|---|---|
| 2026-10-18/19 | device calibration library; Seestar dark inference (`_capture_fields`: a 48-sub header sample per session, cached) | per-session `DATE-OBS`×2 + `EQMODE` reads stayed uncached: ~1,300 header reads; every library filename parsed per session |
| 2026-10-21 | Devices page → `derived/devices.json` (`device_rollup`) | SHA-256 of each library candidate per sync (P4) |
| 2026-11 (#203) | N.I.N.A./PINS import | **every N.I.N.A. sub's header read on every sync** (`_session_key` fallback, uncached) |
| 2026-11-13/14 | *(data)* 1,436 raw darks imported into `Calibration/` | the library is read in full on every launch (in-memory cache only); its fingerprint stats every frame |
| 2026-11-20 `6c8bba1` | sync-time calibration re-match | per target: fingerprint of the whole library (75 × 1,496 stats), a full sorted listing + stat of its lights (57k stats), and `has_unimported_output` again (a third byte-compare pass) |
| (UI, accumulated) | Overview identifiers, Journal cards, Import holding panel | bundled catalogs parsed ~2,000× per Overview rebuild; `library.toml` + `images.json` parsed once per Journal card |

Nothing here is a bug in the usual sense. Each feature was cheap on the store its
author tested, and the cost was in the product: per target × per frame × per sync.

## 3. Inefficiencies, ranked

### Fixed in this branch (each with a test in `tests/test_sync_perf.py`)

Savings are for the live-shaped store, focus sync unless noted.

| # | inefficiency | fix | est. saving |
|---|---|---|---|
| F1 | A N.I.N.A. sub has no Seestar filename, so `_session_key` read its header, on **every sync, for every such sub** (3,359 live) | `_HeaderCache` keeps `DATE-LOC`/`DATE-OBS`, `EXPTIME` and the profile filter (name + size key, as before) | **~4 s+** at 1.1 ms a read, more from a cold disk or NAS (grows with every N.I.N.A. night) |
| F2 | 3 uncached header reads per session row: segment bounds (`DATE-OBS` ×2) + `EQMODE` | same cache; an old entry gains the fields on first use (one read), never by re-reading every sampled sub | ~1.3 s |
| F3 | re-match fingerprinted the whole library **once per target**; listed and stat'ed every light to test "has lights?" and to sample 3; ran `has_unimported_output` before the cheap stamp check | `calibration.fingerprint_pass()` (thread-local, block-scoped); `siril._has_lights` stops at the first sub; `DirEntry` types instead of stats; stamp check first | ~1.7–3.5 s |
| F4 | `build_processing` asked `workflows_with_output` **twice** per folder (two sandbox walks + byte-compares); 2–3 stats per light | ask once; one `DirEntry.stat` per light | ~0.9 s |
| F5 | the filename hints re-read `settings.json` on every classify (~15k reads per sync) | memo keyed on the settings file's stat identity (`config.settings_signature`); `save_setting` always lands a new inode | ~0.4 s |
| F6 | `library.toml` parsed per rendered object (85×/sync) and per Journal card; bundled catalogs ~2,000× per Overview rebuild; reference 12× per Import rebuild; `images.json` per Journal card | stat-keyed memo for `library.toml` (deep copies out; a failed parse is never kept); the immutable seed parsed once; Journal reads the manifest once | render 0.3 → 0.1 s; **UI rebuild 3.0–3.3 → 0.4–0.65 s** |
| F7 | **every launch** re-read all 1,478 library headers (the facts cache lived in memory only) | persisted as `derived/calibration_headers.json`: frames under `Calibration/`, keyed path + size + mtime_ns + inode, version-stamped. Derived tier, safe to delete, no store-version bump | launch −1.6 to −4 s |
| F8 | dark inference parsed every library filename's clock per session (586k parses), raw frames included | settings checked before the parse; raw frames never qualify | ~0.2–0.5 s |
| F9 | *(was P1, approved 2026-12-02)* **every page was rebuilt on the UI thread after every sync**, visible or not | `MainWindow._apply_refresh` rebuilds the page on screen plus Deep Sky and Media (cheap when unchanged; the sidebar counts and the Object menu read them) and marks the rest `_stale_pages`; `_reload_if_stale` rebuilds one when it is next shown, before its header subtitle is read, and waits out a modal like the sync itself. Tests: `tests/test_ui_lazy_reload.py`; bench: `bench/profile_apply_refresh.py` | UI freeze 0.34–0.37 → **0.01–0.14 s** by page (Overview 0.09, Journal 0.12, Devices 0.14, Deep Sky 0.01) |

**Guard:** `test_an_unchanged_store_syncs_within_its_read_budget` runs the
GUI-equivalent sync on a fixture three times. It asserts the focus sync costs **0
header reads**, plus exact counts of the reads still allowed (stack-header opens,
byte-compares, master hashes), and that a launch sync reads at most 3 headers per
sandboxed target. The counts are calls, not timings, so the test is stable in CI. A
feature that adds a per-sync read fails it and has to say why in the commit.

### Remaining: proposals, not built

Ranked by estimated live cost after this branch.

| # | inefficiency | proposal | est. cost now |
|---|---|---|---|
| ~~P1~~ | *built as F9* | — | — |
| P2 | `has_unimported_output` **byte-compares** every finished file still sitting beside its imported copy (live: 25 same-size pairs, ≈ 0.9 GB × 2 files, every sync) | an import ledger (what was imported, from which source identity), or a verdict cache keyed on both files' stat identity. Display path only: `scan_finished` / `apply_import` keep comparing bytes | 0.5–1 s warm; **many seconds from a cold disk or a NAS** |
| P3 | `read_latest_stack_metadata` opens every stack header in `stacks/` + `working_files/` on every sync (~600 live) | the same stat-keyed header cache | 0.3–0.7 s |
| P4 | `device_rollup` SHA-256s each library candidate to look up its pixel-stats cache | key the stats on stat identity; hash only on a miss | 0.1–0.3 s, grows with the library |
| P5 | scan stats ~29k sampled subs to validate its cache and lists every `lights/` (57k names); `build_processing` stats every light for a *display* date | a per-target directory signature (dir mtime_ns + entry count) skips an unchanged target outright: incremental scan | 1–1.5 s |
| P6 | the re-match lists every target's lights to sample 3 subs for its device; on launch, 3 header reads per target | take the device from the target's session rows | 0.3–0.5 s |
| P7 | *(correctness, pre-existing)* `_HeaderCache.facts` caches the all-`None` defaults for a header it could not read, against "unreadable ≠ absent". A sub unreadable during one sync (an SMB hiccup) keeps an unknown device until its size changes | don't keep a failed read. This branch already follows the rule for every field it adds | — (BUGS.md) |

With P1–P6 built, an unchanged focus sync should cost about 0.3–0.6 s, whatever the
number of subs.

## 4. The architecture question

### Will it recur?

**Yes, as long as Sync is a full recompute whose readers each keep their own cache.**
The evidence is in this report. Before this branch there were three unrelated header
caches (`session_headers.json`, calibration's in-memory facts, `master_stats.json` by
content hash), and none for N.I.N.A. session keys, stack headers or session bounds.
Every new reader started out uncached, because that is the easy default. Both
regressions so far had the same shape: a new pass whose cost was targets × files ×
syncs, invisible on the developer's fixture.

### Options

| option | for | against |
|---|---|---|
| **A. SQLite index** (a different state store) | incremental writes, queries, scales to millions of rows | a schema and its migrations during the freeze; cross-process access (`m110-mcp`, `m110-stack`); one more thing for backup to know about. The truth still has to stay in the FITS headers, so the database would only ever be a cache |
| **B. One file-facts index + per-target dirty tracking** (JSON in `derived/`) | one cache with one set of rules (stat identity = "re-read", header = truth, unreadable never kept) shared by scan, calibration, stacks and ingest preview. A per-target input signature lets derive, re-match and render skip unchanged targets. Derived tier: no store bump, safe to delete | invalidation must be right in one place (it is the place the budget test watches); JSON has to be rewritten whole (5–10 MB at today's size, ~100 ms) |
| **C. File watcher** (FSEvents / `QFileSystemWatcher` / watchdog) | no stat pass at all when it works | unreliable on SMB/NFS stores (#161 shows people run M110 on a NAS); misses everything while the app is closed, so a full validation pass is needed at launch anyway; per-platform behaviour in frozen builds |
| **D. Keep adding per-phase caches** (what this branch does) | cheap; each fix is local | the pattern that produced both regressions; caches multiply with their own invalidation rules |

### Recommendation: B, in three steps, after 1.0-rc

1. **`m110/fileindex.py`** (Qt-free): `facts(path)` returns the union of the header
   cards every reader needs, keyed on (store-relative path, size, mtime_ns, inode).
   It never caches a failed read, and it carries a version stamp so a changed reader
   invalidates the whole index. Move `_HeaderCache`, `calibration_headers.json`,
   stack metadata (P3) and the master-stats key (P4) onto it.
2. **Per-target input signatures**: `lights/`, `stacks/`, `finished/`,
   `working_files/` and the sandboxes, as (dir mtime_ns, entry count, names digest).
   `build_processing`, the re-match and `render_images` reuse last sync's row for an
   unchanged target (P2, P5, P6). The import-ledger part of P2 lands here too.
3. ~~**P1** (rebuild only the visible page)~~ — built on this branch as F9.

Switch B's backend to SQLite only if the index passes ~250k entries or needs writers
in more than one process. The interface would not change.

**Rules it keeps.** Header truth over mtime: stat identity only ever says "this is not
the file we read", never when or what. Unreadable ≠ absent: a failed read is never
cached. The engine stays Qt-free. No store-version bump: all of it is in the derived
tier, safe to delete, and rebuilt by reading headers again. If a later step needed a
non-derived file, that would mean a `DATA_MODEL.md` entry, a `.store_version` bump
and a `migrate.py` step, and the freeze rules out a bump before 1.0, so B is shaped
to avoid one.

**Cost.** About 2–3 days, plus a soak on a copy of a real store. Until then, this
branch's fixes and the budget test keep the regression from coming back unnoticed.

## 5. Not done / caveats

- Timings come from a loaded machine and a synthetic store. Cold-disk and NAS
  behaviour was not measured; P2 is the item most sensitive to it.
- The UI rebuild was timed offscreen (Fusion), not in a real cocoa window.
- `calibration_headers.json` is the one new file. It is documented in
  `DATA_MODEL.md` as derived. On the first launch after upgrading, the library and
  the N.I.N.A. subs' headers are read once more to fill the caches.
