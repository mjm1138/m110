"""Sync cost on an unchanged store (docs-archive/sync-perf-2026-12/REPORT.md).

Each test pins one redundant read the report found and removed: the same answer,
asked for once instead of once per target / per card / per filename. Temp
fixtures only."""
import os
from pathlib import Path

import numpy as np
from astropy.io import fits

from m110 import (build_derived, calibration, catalog, config, derived, hints,
                  processing, scan_sessions, siril)
from tests._helpers import nina_frame, seed_capture, seed_root
from tests.test_mixed_capture import S50, _mixed_m74


def _count_headers(monkeypatch, module=None):
    """Count astropy header reads (the scan imports `fits` lazily, per call)."""
    calls = []
    real = fits.getheader

    def spy(path, *a, **k):
        calls.append(Path(path).name)
        return real(path, *a, **k)
    monkeypatch.setattr(fits, "getheader", spy)
    return calls


# ── scan: an unchanged store reads no headers ────────────────────────────────

def _seestar_subs(target, n, *, eq=1):
    lights = config.lights_dir(target)
    lights.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        h = fits.PrimaryHDU(np.zeros((2, 2), dtype="uint16"))
        for k, v in {"TELESCOP": S50, "INSTRUME": "Seestar S50", "CREATOR": "ZWO Seestar S50",
                     "BIAS": 468, "EXPTIME": 20.0, "GAIN": 80, "XBINNING": 1,
                     "CCD-TEMP": 12.0, "FILTER": "IRCUT", "EQMODE": eq,
                     "DATE-OBS": f"2026-10-16T0{i}:00:00"}.items():
            h.header[k] = v
        h.writeto(lights / f"Light_{target}_20.0s_IRCUT_20261015-2{i}0000.fit")


def test_a_rescan_of_an_unchanged_store_reads_no_header(tmp_path, monkeypatch):
    seed_root(tmp_path, monkeypatch)
    _seestar_subs("M 72", 4)
    _mixed_m74(n_app=0, with_darks=False)        # N.I.N.A. subs: no filename fast path
    first = scan_sessions.scan()
    reads = _count_headers(monkeypatch)
    again = scan_sessions.scan()
    # DATE-OBS (segment bounds), EQMODE (mount mode) and a N.I.N.A. sub's session
    # key come from the header cache now, like the capture facts did already: no
    # per-session — and no per-N.I.N.A.-sub — header reads.
    assert reads == []
    assert again == first
    nina = [r for r in again if r["object_dir"] == "M74"]
    assert [(r["date"], r["exposure_s"], r["filter"], r["frames"]) for r in nina] == [
        ("2026-11-06", 30, "IRCUT", 3)]
    (row,) = [r for r in again if r["object_dir"] == "M 72"]
    assert row["mount_mode"] == "EQ"
    assert (row["first_obs"], row["last_obs"]) == ("2026-10-16T00:00:00",
                                                   "2026-10-16T03:00:00")


def test_an_older_header_cache_entry_gains_the_new_fields_once(tmp_path, monkeypatch):
    seed_root(tmp_path, monkeypatch)
    _seestar_subs("M 72", 3, eq=0)
    first = scan_sessions.scan()
    # A cache written before date_obs/eqmode were kept: one read per needed sub
    # (the two segment ends; the mount-mode sub is the first of them), then none.
    cache = config.DERIVED_DIR / "session_headers.json"
    import json
    data = json.loads(cache.read_text())
    for v in data.values():
        v.pop("date_obs"), v.pop("eqmode")
    cache.write_text(json.dumps(data))
    reads = _count_headers(monkeypatch)
    assert scan_sessions.scan() == first
    assert sorted(set(reads)) == sorted({
        "Light_M 72_20.0s_IRCUT_20261015-200000.fit",
        "Light_M 72_20.0s_IRCUT_20261015-220000.fit"})
    reads.clear()
    scan_sessions.scan()
    assert reads == []
    assert first[0]["mount_mode"] == "Alt-Az"


def test_an_unreadable_header_is_not_cached_as_absent(tmp_path, monkeypatch):
    seed_root(tmp_path, monkeypatch)
    _seestar_subs("M 72", 2)
    scan_sessions.scan()
    cache = scan_sessions._HeaderCache()
    sub = sorted(config.lights_dir("M 72").iterdir())[0]
    key = f"{sub.parent.parent.name}/{sub.name}"
    cache.data[key].pop("date_obs")
    monkeypatch.setattr(scan_sessions, "_read_observed", lambda p: None)
    assert cache.observed(sub)["date_obs"] is None          # nothing to read …
    assert "date_obs" not in cache.data[key]                # … and nothing kept


# ── derive: one sandbox walk per folder ──────────────────────────────────────

def test_build_processing_asks_each_folder_for_output_once(tmp_path, monkeypatch):
    seed_root(tmp_path, monkeypatch)
    _seestar_subs("M 72", 2)
    _mixed_m74(n_app=0, with_darks=False)
    sessions = scan_sessions.scan()
    asked = []
    real = processing.workflows_with_output
    monkeypatch.setattr(processing, "workflows_with_output",
                        lambda t: asked.append(t) or real(t))
    totals = build_derived.build_totals(catalog.load_library(), sessions)
    out = build_derived.build_processing(totals, None, {}, sessions)
    assert sorted(out["folders"]) == ["M 72", "M74"]
    assert sorted(asked) == ["M 72", "M74"]                  # once each, not twice
    assert all(f["ready_for_import"] is False and f["ready_workflows"] == []
               for f in out["folders"].values())


# ── re-match: a current stamp does nothing expensive ─────────────────────────

def test_a_current_stamp_never_byte_compares_imported_output(tmp_path, monkeypatch):
    seed_root(tmp_path, monkeypatch)
    _mixed_m74(n_app=0)
    siril.apply_prep(siril.plan_prep("M74"))

    def boom(*a):
        raise AssertionError("asked for unimported output on a current stamp")
    monkeypatch.setattr(siril, "has_unimported_output", boom)
    assert siril.plan_rematch("M74").status == "current"


def test_the_library_is_listed_once_per_rematch_pass(tmp_path, monkeypatch):
    seed_root(tmp_path, monkeypatch)
    _mixed_m74(n_app=0)
    lights = config.lights_dir("M74")
    for t in ("M75", "M76"):                       # three targets, one telescope
        dest = config.lights_dir(t)
        dest.mkdir(parents=True)
        for f in lights.iterdir():
            os.link(f, dest / f.name)
    for t in ("M74", "M75", "M76"):
        siril.apply_prep(siril.plan_prep(t))
    lib = str(config.CALIBRATION_DIR)
    listed = []
    real = calibration._listing
    monkeypatch.setattr(calibration, "_listing",
                        lambda d: (listed.append(d) if str(d).startswith(lib) else None)
                        or real(d))
    out = processing.rematch_calibration()
    assert out["updated"] == [] and out["skipped"] == []
    assert len(listed) == len(calibration.TIERS)             # not × 3 targets
    # Outside a pass nothing is remembered: a new frame changes the fingerprint.
    fp = calibration.library_fingerprint(S50)
    nina_frame(config.calibration_dir(S50, "darks") / "new.fits", imagetyp="DARK",
               obj=None, exp=30.0, temp=5.0, filt="Dark")
    assert calibration.library_fingerprint(S50) != fp


def test_a_pass_memo_is_this_threads_and_this_blocks_only(tmp_path, monkeypatch):
    seed_root(tmp_path, monkeypatch)
    _mixed_m74(n_app=0)
    import threading
    with calibration.fingerprint_pass():
        fp = calibration.library_fingerprint(S50)
        seen = {}
        nina_frame(config.calibration_dir(S50, "darks") / "new.fits", imagetyp="DARK",
                   obj=None, exp=30.0, temp=5.0, filt="Dark")
        th = threading.Thread(target=lambda: seen.update(
            fp=calibration.library_fingerprint(S50)))
        th.start(), th.join()
        assert seen["fp"] != fp                       # another thread lists afresh
        assert calibration.library_fingerprint(S50) == fp    # this pass: memo
    assert calibration.library_fingerprint(S50) == seen["fp"]


def test_has_lights_ignores_processing_products(tmp_path, monkeypatch):
    seed_root(tmp_path, monkeypatch)
    lights = config.lights_dir("M74")
    lights.mkdir(parents=True)
    assert siril._has_lights("M74") is False
    (lights / "M74_300x20sec_processed.fit").write_bytes(b"x")
    assert siril._has_lights("M74") == bool(siril._lights("M74")) is False
    (lights / "Light_M 74_20.0s_IRCUT_20261018-000000.fit").write_bytes(b"x")
    assert siril._has_lights("M74") is True
    assert siril._has_lights("nowhere") is False


# ── calibration headers survive a restart ────────────────────────────────────

def test_library_header_facts_are_kept_for_the_next_launch(tmp_path, monkeypatch):
    seed_root(tmp_path, monkeypatch)
    for i in range(3):
        nina_frame(config.calibration_dir(S50, "darks") / f"d{i}.fits", imagetyp="DARK",
                   obj=None, exp=30.0, temp=5.7, filt="Dark")
    first = calibration.library(S50)
    assert (config.DERIVED_DIR / "calibration_headers.json").is_file()
    calibration.clear_caches()                                 # a new process
    reads = _count_headers(monkeypatch)
    assert calibration.library(S50) == first
    assert reads == []
    # A replaced frame is a different file: read again, never served stale.
    calibration.clear_caches()
    (config.calibration_dir(S50, "darks") / "d0.fits").unlink()
    nina_frame(config.calibration_dir(S50, "darks") / "d0.fits", imagetyp="DARK",
               obj=None, exp=30.0, temp=9.5, filt="Dark")
    temps = sorted(m.temp_c for m in calibration.library(S50)["darks"])
    assert reads == ["d0.fits"] and 9.5 in temps


def test_a_cache_from_another_version_is_ignored(tmp_path, monkeypatch):
    seed_root(tmp_path, monkeypatch)
    nina_frame(config.calibration_dir(S50, "darks") / "d0.fits", imagetyp="DARK",
               obj=None, exp=30.0, temp=5.7, filt="Dark")
    calibration.library(S50)
    calibration.clear_caches()
    monkeypatch.setattr(calibration, "FACTS_VERSION", calibration.FACTS_VERSION + 1)
    reads = _count_headers(monkeypatch)
    calibration.library(S50)
    assert reads == ["d0.fits"]


# ── parse memos: same answers, own copies, a change is seen at once ──────────

def test_hints_are_read_once_until_settings_change(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "settings.json")
    reads = []
    real = config.get_setting
    monkeypatch.setattr(config, "get_setting", lambda *a: reads.append(a) or real(*a))
    for _ in range(50):
        assert hints.is_finished_name("M27_final.png")
    assert len(reads) <= 1
    hints.set_hints(["keeper"], [])
    assert hints.is_finished_name("M27_keeper.png")
    assert not hints.is_finished_name("M27_final.png")
    h = hints.get_hints()
    h["finished"].append("leak")
    assert "leak" not in hints.get_hints()["finished"]


def test_library_reads_are_copies_and_follow_the_file(tmp_path, monkeypatch):
    seed_root(tmp_path, monkeypatch)
    catalog._append_library_entries({"m31": {"id": "M31", "name": "Andromeda"}})
    lib = catalog.load_library()
    lib["m31"]["name"] = "mutated"
    lib["ghost"] = {}
    assert catalog.load_library()["m31"]["name"] == "Andromeda"
    assert "ghost" not in catalog.load_library()
    catalog._append_library_entries({"m33": {"id": "M33"}})      # append in place
    assert "m33" in catalog.load_library()
    # A same-size rewrite through the store writer is a new file: seen at once.
    text = config.LIBRARY_TOML.read_text()
    tmp = config.LIBRARY_TOML.with_suffix(".tmp")
    tmp.write_text(text.replace("Andromeda", "Andromedb"))
    os.replace(tmp, config.LIBRARY_TOML)
    assert catalog.load_library()["m31"]["name"] == "Andromedb"


def test_seed_reads_are_copies(tmp_path, monkeypatch):
    ref = catalog.load_reference()
    slug = next(iter(ref))
    ref[slug]["name"] = "mutated"
    assert catalog.load_reference()[slug].get("name") != "mutated"
    cat = catalog.load_bundled_catalog("messier")
    cat["members"].clear()
    assert catalog.load_bundled_catalog("messier")["members"]
    assert catalog.object_identifiers("m31") == ["M31"]
    assert catalog.catalogs_for_slug("ngc-7000")                  # Caldwell C20


# ── the Journal page parses images.json once per rebuild ─────────────────────

def test_journal_rebuild_reads_the_image_manifest_once(tmp_path, monkeypatch, qapp):
    root = seed_root(tmp_path, monkeypatch)
    _seestar_subs("M 72", 2)
    seed_capture(root)                       # two captured objects → two cards
    calls = []
    real = derived.load_images
    monkeypatch.setattr(derived, "load_images", lambda: calls.append(1) or real())
    from m110.ui.pages.journal import JournalPage
    page = JournalPage()
    try:
        calls.clear()
        page.reload()
        assert len(calls) == 1 and page.card_count() == 2
    finally:
        page.deleteLater()
        qapp.processEvents()


# ── the budget: what an unchanged store may still cost per sync ──────────────

def _gui_sync():
    """What `RefreshWorker.run` does, in order."""
    from m110 import refresh
    refresh.run_refresh()
    processing.prepare_missing()
    processing.reconcile_rejected()
    processing.rematch_calibration()


def _stack(path, frames):
    path.parent.mkdir(parents=True, exist_ok=True)
    h = fits.PrimaryHDU(np.arange(64, dtype="float32").reshape(8, 8))
    for k, v in {"STACKCNT": frames, "LIVETIME": frames * 20.0, "EXPTIME": 20.0,
                 "DATE": "2026-11-20T08:00:00", "OBJECT": "M 72"}.items():
        h.header[k] = v
    h.writeto(path)


def test_an_unchanged_store_syncs_within_its_read_budget(tmp_path, monkeypatch):
    """A ratchet, not a target: every read an unchanged store still pays per sync,
    counted (never timed, so it is stable in CI). A feature that adds a per-target
    or per-file read to Sync fails here and has to say why — the way sync has
    regressed twice (REPORT.md). Lower a number when a cache removes the read;
    raise one only with a reason in the commit."""
    import shutil
    from m110 import roundtrip
    seed_root(tmp_path, monkeypatch)
    _seestar_subs("M 72", 3)
    _mixed_m74(n_app=0)                                # + a raw-dark library
    stack = config.stacks_dir("M 72") / "M_72_processed.fit"
    _stack(stack, 3)
    wf = config.target_dir("M 72") / "working_files"
    wf.mkdir()
    shutil.copyfile(stack, wf / stack.name)            # imported, left behind
    _gui_sync()                                        # builds sandboxes + caches
    _gui_sync()

    counts = {"getheader": 0, "fits.open": 0, "same_bytes": 0, "content_key": 0}

    def counting(name, real):
        def f(*a, **k):
            counts[name] += 1
            return real(*a, **k)
        return f
    monkeypatch.setattr(fits, "getheader", counting("getheader", fits.getheader))
    monkeypatch.setattr(fits, "open", counting("fits.open", fits.open))
    monkeypatch.setattr(roundtrip, "same_bytes",
                        counting("same_bytes", roundtrip.same_bytes))
    monkeypatch.setattr(calibration, "_content_key",
                        counting("content_key", calibration._content_key))

    _gui_sync()                                        # a focus sync
    assert counts == {
        "getheader": 0,        # scan, library, re-match: all cached
        # stack headers come from derived/stack_headers.json (REPORT P3, was 2:
        # the stack and its working_files copy)
        "fits.open": 0,
        # has_unimported_output byte-compares the working_files copy against the
        # imported stack, once per sync (it was three times) → REPORT P2
        "same_bytes": 1,
        # device_rollup hashes each library candidate to find its pixel stats
        # (one raw set here) → REPORT P4
        "content_key": 1,
    }

    calibration.clear_caches()                         # a new launch
    for k in counts:
        counts[k] = 0
    _gui_sync()
    # target_facts samples three subs per sandboxed target in a new process (its
    # cache is in memory); the library's own headers come from disk now.
    assert counts["getheader"] <= 3 * 2


# ── P3: stack headers read through derived/stack_headers.json ────────────────

def _stack_sync():
    from m110 import refresh
    refresh.run_refresh(render=False)
    return derived.load_processing()["folders"]["M 72"]


def _count_opens(monkeypatch):
    opened = []
    real = fits.open

    def spy(path, *a, **k):
        opened.append(Path(path).name)
        return real(path, *a, **k)
    monkeypatch.setattr(fits, "open", spy)
    return opened


def test_stack_metadata_is_read_once_and_reread_when_the_stack_changes(
        tmp_path, monkeypatch):
    seed_root(tmp_path, monkeypatch)
    _seestar_subs("M 72", 3)
    stack = config.stacks_dir("M 72") / "M_72_processed.fit"
    _stack(stack, 3)
    assert _stack_sync()["stack_meta"]["stack_frames"] == 3
    opened = _count_opens(monkeypatch)
    assert _stack_sync()["stack_meta"]["stack_frames"] == 3
    assert opened == []                                 # unchanged: no header read
    stack.unlink()
    _stack(stack, 2)                                    # restacked: a new file
    st = stack.stat()                                   # (a coarse-clock FS could give
    os.utime(stack, ns=(st.st_atime_ns, st.st_mtime_ns + 10**9))  # it the same tick)
    assert _stack_sync()["stack_meta"]["stack_frames"] == 2           # the header's value, not the cache's
    assert opened == [stack.name]


def test_a_stack_header_that_cannot_be_read_is_not_cached(tmp_path, monkeypatch):
    import json
    seed_root(tmp_path, monkeypatch)
    _seestar_subs("M 72", 3)
    bad = config.stacks_dir("M 72") / "M_72_truncated.fit"
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_bytes(b"not a FITS file")
    good = config.stacks_dir("M 72") / "M_72_processed.fit"
    _stack(good, 3)
    _stack_sync()
    files = json.loads((config.DERIVED_DIR / "stack_headers.json").read_text())["files"]
    assert set(files) == {"M 72/stacks/M_72_processed.fit"}   # unreadable ≠ absent
    opened = _count_opens(monkeypatch)
    _stack_sync()
    assert opened == [bad.name]                         # asked again, every sync


def test_a_removed_stack_drops_out_of_the_cache(tmp_path, monkeypatch):
    import json
    seed_root(tmp_path, monkeypatch)
    _seestar_subs("M 72", 3)
    a = config.stacks_dir("M 72") / "M_72_a.fit"
    b = config.stacks_dir("M 72") / "M_72_b.fit"
    _stack(a, 3)
    _stack(b, 2)
    _stack_sync()
    b.unlink()
    _stack_sync()
    files = json.loads((config.DERIVED_DIR / "stack_headers.json").read_text())["files"]
    assert set(files) == {"M 72/stacks/M_72_a.fit"}


def test_a_stack_cache_from_another_version_is_ignored(tmp_path, monkeypatch):
    import json
    seed_root(tmp_path, monkeypatch)
    _seestar_subs("M 72", 3)
    stack = config.stacks_dir("M 72") / "M_72_processed.fit"
    _stack(stack, 3)
    _stack_sync()
    path = config.DERIVED_DIR / "stack_headers.json"
    blob = json.loads(path.read_text())
    for entry in blob["files"].values():
        entry[1]["count"] = 999                         # what an old reader might have kept
    blob["version"] = "0.0.0/0"
    path.write_text(json.dumps(blob))
    assert _stack_sync()["stack_meta"]["stack_frames"] == 3
