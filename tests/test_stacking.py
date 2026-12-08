"""Tests for m110/stacking.py — the settings decisions, not Siril itself.

Ported with the module from the Astronomy project, where every one of these
encoded something got wrong at least once while building the NGC 7000 and M15
stacks. The M110-specific additions (layout resolution, the read-only proposal
path, the handoff) are at the bottom. Temp fixtures only — nothing here runs
Siril, and nothing touches a live store.
"""

import json

import numpy as np
import pytest

from m110 import config, stacking
from m110.stacking import (
    Frame,
    Overrides,
    Proposal,
    SolveOutcome,
    StackingError,
    Survey,
    apply_handoff,
    as_ranges,
    build_plan,
    build_proposal,
    build_ssf_apply,
    build_ssf_solve,
    clear_scratch,
    build_ssf_stack,
    coverage_depth,
    drizzle_for,
    failures_by_night,
    find_degenerate,
    format_solve_report,
    naztronomy_name,
    apply_handoff,
    build_plan,
    handoff_candidates,
    handoff_targets,
    naztronomy_name,
    parse_solve_log,
    reconcile,
    rejection_for,
    resolve_layout,
    resolve_verbosity,
    run_siril,
    select_frames,
    seq_names,
    summarize,
    target_for,
)


# --------------------------------------------------------------------------
# drizzle / rejection thresholds
# --------------------------------------------------------------------------


@pytest.mark.parametrize("depth,on,scale,pixfrac", [
    (20, False, 1.0, 1.0),
    (99, False, 1.0, 1.0),      # just under the floor
    (100, True, 1.5, 1.0),
    (108, True, 1.5, 1.0),      # NGC 7000 mosaic
    (299, True, 1.5, 1.0),
    (339, True, 1.5, 0.75),     # M15
    (600, True, 2.0, 0.5),
])
def test_drizzle_by_depth(depth, on, scale, pixfrac):
    got_on, got_scale, got_pf, why = drizzle_for(depth)
    assert (got_on, got_scale, got_pf) == (on, scale, pixfrac)
    assert why


@pytest.mark.parametrize("depth,expected", [
    (5, "p 0.2 0.1"),           # too few for a sigma estimate
    (30, "w 3 3"),              # Naztronomy's default range
    (50, "w 3 3"),
    (108, "w 3 3"),
    (753, "w 3 3"),
])
def test_rejection_by_depth(depth, expected):
    assert rejection_for(depth)[0] == expected


# --------------------------------------------------------------------------
# coverage depth — the number that separates a mosaic from a deep single target
# --------------------------------------------------------------------------


def _survey(ra, dec, fov_w=1.28, fov_h=0.72):
    s = Survey(n_frames=len(ra))
    s._ra, s._dec = np.array(ra, dtype=float), np.array(dec, dtype=float)
    s.fov_w, s.fov_h = fov_w, fov_h
    return s


def test_coverage_depth_single_target_counts_every_frame():
    # All pointings within a few arcmin: every frame covers every point.
    n = 40
    s = _survey([300.0 + i * 0.001 for i in range(n)], [40.0] * n)
    assert coverage_depth(s) == (n, n)


def test_one_junk_pointing_does_not_turn_a_single_target_into_a_mosaic():
    """Found on a real 744-frame LP set: one frame carrying DEC -90 (the south
    celestial pole, against a target at +69) stretched the sky span from ~1 degree
    to ~105. That flipped `is_mosaic` on, projected a 76-gigapixel canvas and an
    86 GB scratch, and would have proposed mosaic settings for a single target."""
    frames = [Frame(name=f"a{i}.fit", exposure=20.0, ra=150.0 + i * 0.001, dec=69.2)
              for i in range(40)]
    frames.append(Frame(name="junk.fit", exposure=20.0, ra=294.19, dec=-90.0))
    geom = {"naxis1": 1080, "naxis2": 1920, "xpixsz": 2.9, "focal": 250.0,
            "object": "M 81"}

    s = summarize(frames, geom)

    assert s.stray_pointings == 1
    assert not s.is_mosaic
    assert s.span_h < 2.0, "the pole frame must not stretch the span"
    assert s.n_frames == 41, "geometry only — every frame is still stacked"


def test_a_real_mosaics_spread_pointings_are_never_treated_as_strays():
    """The cut has to survive a genuine mosaic, whose tiles ARE far apart. What
    separates a tile from a junk header is company, not distance from centre."""
    frames = []
    for row in range(3):
        for col in range(3):
            for i in range(8):
                frames.append(Frame(name=f"t{row}{col}_{i}.fit", exposure=20.0,
                                    ra=300.0 + col * 0.6, dec=44.0 + row * 0.35))
    s = summarize(frames, {"naxis1": 1080, "naxis2": 1920,
                           "xpixsz": 2.9, "focal": 250.0})
    assert s.stray_pointings == 0
    assert s.is_mosaic


def test_coverage_depth_mosaic_is_far_below_frame_count():
    # Two tiles a degree apart — well beyond half the short axis (0.36 deg).
    ra = [300.0] * 20 + [301.0] * 20
    s = _survey(ra, [40.0] * 40)
    median, minimum = coverage_depth(s)
    assert median == 20, "each tile should only see its own frames"
    assert minimum == 20
    assert median < s.n_frames


# --------------------------------------------------------------------------
# the settings Siril silently drops
# --------------------------------------------------------------------------


def test_noise_weighting_is_replaced_when_overlap_norm_is_on():
    # Siril: "Weighting by noise cannot be used with overlap normalization,
    # ignoring weights" — reconcile must decide rather than let it be dropped.
    p = Proposal()
    p.set("overlap_norm", True, "")
    p.set("weight", "noise", "")
    reconcile(p)
    assert p.get("weight") == "wfwhm"
    assert p.get("overlap_norm") is True
    assert any("noise weighting" in w.lower() for w in p.warnings)


def test_noise_weighting_survives_without_overlap_norm():
    p = Proposal()
    p.set("overlap_norm", False, "")
    p.set("weight", "noise", "")
    reconcile(p)
    assert p.get("weight") == "noise"
    assert not p.warnings


def _mixed_exposure_survey(fwhm=None):
    s = Survey(n_frames=40, exposures={20.0: 20, 30.0: 20},
               filters={"LP": 40}, naxis1=1080, naxis2=1920,
               depth_median=40, depth_min=40)
    s.fwhm_by_exposure = fwhm or {}
    return s


def test_unmeasured_sharpness_never_claims_comparable_sharpness(tmp_path):
    """The read-only path skips the Siril pass that compares exposures, so the
    old `else` branch recommended noise weighting and justified it with a
    measurement nobody took. Same class as the Gaia "not checked is not not
    found" bug, but worse: it changed the recommendation, not just a warning.

    wFWHM is the safe unmeasured default because the risk is asymmetric — noise
    weighting on a set whose longer subs are softer actively drags resolution
    down, while wFWHM on a comparably-sharp set only leaves SNR on the table.
    """
    p = build_proposal(_mixed_exposure_survey(), None, tmp_path, gaia_checked=False)

    assert p.get("weight") == "wfwhm"
    assert "not measured" in p.settings["weight"].why
    assert "comparable sharpness" not in p.settings["weight"].why
    assert any("provisional" in w.lower() for w in p.warnings)


def test_measured_comparable_sharpness_picks_noise_and_shows_its_numbers(tmp_path):
    p = build_proposal(_mixed_exposure_survey({20.0: 3.10, 30.0: 3.20}), None,
                       tmp_path, gaia_checked=False)
    assert p.get("weight") == "noise"
    why = p.settings["weight"].why
    assert "measured" in why and "3.20" in why and "3.10" in why
    assert not any("provisional" in w.lower() for w in p.warnings)


def test_the_projection_follows_an_overridden_drizzle_scale(tmp_path):
    """A what-if that returns the pre-override number is worse than refusing to
    answer one. Cost scales with the square of the drizzle scale, so this is the
    figure most worth being right — and it was computed once, before overrides,
    so `--no-drizzle` came back with an unchanged 86 GB."""
    d = tmp_path / "siril"
    for i in range(4):
        _sub(d / "lights" / f"L{i}.fit", OBJECT="M81", **_GEOM)

    proposed = build_plan(d, Overrides(drizzle=2.0), deep_measure=False).proposal
    off = build_plan(d, Overrides(no_drizzle=True), deep_measure=False).proposal

    assert proposed.canvas[0] == pytest.approx(off.canvas[0] * 2, rel=0.02)
    assert off.get("drizzle_scale") == 1.0
    # 2.5x, not 4x: drizzle scales the registered sequence by the square of the
    # scale, but the CFA link and the pp_/bkg_pp_ copies stay at native size, and
    # at 1x those fixed intermediates happen to equal the registered sequence.
    # Pinning the real ratio is worth more than asserting "bigger".
    assert proposed.disk_gb / off.disk_gb == pytest.approx(2.5, rel=0.05)


def test_reprojecting_never_leaves_two_contradictory_disk_warnings(tmp_path):
    d = tmp_path / "siril"
    for i in range(4):
        _sub(d / "lights" / f"L{i}.fit", OBJECT="M81", **_GEOM)
    p = build_plan(d, Overrides(no_drizzle=True), deep_measure=False).proposal
    disk_warnings = [w for w in p.warnings if "framing=max projects" in w]
    assert len(disk_warnings) <= 1


def test_measured_softer_long_subs_still_picks_wfwhm(tmp_path):
    """The decisive case: longer subs blurrier, so noise weighting would reward
    them for having better per-frame SNR."""
    p = build_proposal(_mixed_exposure_survey({20.0: 3.09, 30.0: 4.85}), None,
                       tmp_path, gaia_checked=False)
    assert p.get("weight") == "wfwhm"
    assert "softer" in p.settings["weight"].why


# --------------------------------------------------------------------------
# empty registered frames
# --------------------------------------------------------------------------


def test_find_degenerate_flags_the_undersized_frame(tmp_path):
    for i in range(1, 11):
        size = 1_000_000 if i == 7 else 17_000_000
        (tmp_path / f"r_bkg_pp_lights_{i:05d}.fit.fz").write_bytes(b"\0" * size)
    assert find_degenerate(tmp_path, "r_bkg_pp_lights_") == [7]


def test_find_degenerate_returns_nothing_for_a_healthy_sequence(tmp_path):
    for i in range(1, 11):
        (tmp_path / f"r_bkg_pp_lights_{i:05d}.fit.fz").write_bytes(b"\0" * 17_000_000)
    assert find_degenerate(tmp_path, "r_bkg_pp_lights_") == []


def test_degenerate_frames_become_unselect_lines():
    p = Proposal()
    for k, v in (("bg_extract", True), ("rejection", "l 5 5"), ("weight", "noise"),
                 ("overlap_norm", False), ("rgb_equal", False), ("feather", 30),
                 ("out", "result"), ("compress", True)):
        p.set(k, v, "")
    ssf = build_ssf_stack("lights", p, [147])
    assert "unselect r_bkg_pp_lights_ 147 147" in ssf
    assert "-feather=30" in ssf
    assert "-overlap_norm" not in ssf


# --------------------------------------------------------------------------
# sequence naming — the prefix chain has to match what Siril actually writes
# --------------------------------------------------------------------------


def test_seq_names_with_and_without_background_extraction():
    p = Proposal()
    p.set("bg_extract", True, "")
    assert seq_names("lights", p) == ("bkg_pp_lights_", "r_bkg_pp_lights_")
    p.set("bg_extract", False, "")
    assert seq_names("lights", p) == ("pp_lights_", "r_pp_lights_")


# --------------------------------------------------------------------------
# Naztronomy-compatible output filename
# --------------------------------------------------------------------------


def test_naztronomy_name_reproduces_a_real_filename():
    from datetime import datetime
    hdr = {"OBJECT": "NGC 7000", "EXPTIME": 20.0, "STACKCNT": 810,
           "DATE-OBS": "2026-08-02T00:31:41"}
    got = naztronomy_name(hdr, True, 2.0, datetime(2026, 8, 2, 14, 22))
    assert got == "NGC_7000_810x20sec_2026-08-02_drizzle-2-0x_2026-08-02_1422_og"


# --------------------------------------------------------------------------
# frame selection — indices must be relative to the full file list, because
# `link` ingests everything and `unselect` is applied afterwards
# --------------------------------------------------------------------------


def _m15_frames():
    """243 x 10s on 2026-07-13, then 96 x 20s on 2026-07-19 — the real shape."""
    return ([Frame(name=f"a{i:04d}.fit", exposure=10.0, date="2026-07-13")
             for i in range(243)]
            + [Frame(name=f"b{i:04d}.fit", exposure=20.0, date="2026-07-19")
               for i in range(96)])


def test_only_exposure_keeps_the_right_frames_and_indices():
    frames = _m15_frames()
    kept, dropped = select_frames(frames, [10.0], None, None)
    assert len(kept) == 243
    assert all(f.exposure == 10.0 for f in kept)
    assert dropped == list(range(244, 340))     # 1-based, the 20s tail


def test_exclude_night_drops_that_session():
    kept, dropped = select_frames(_m15_frames(), None, ["2026-07-19"], None)
    assert len(kept) == 243
    assert len(dropped) == 96


def test_only_night_is_the_inverse():
    kept, dropped = select_frames(_m15_frames(), None, None, ["2026-07-19"])
    assert len(kept) == 96
    assert dropped == list(range(1, 244))


def test_no_filters_keeps_everything():
    kept, dropped = select_frames(_m15_frames(), None, None, None)
    assert len(kept) == 339 and dropped == []


def test_summary_reflects_the_selection_not_the_folder():
    frames = _m15_frames()
    kept, _ = select_frames(frames, [10.0], None, None)
    s = summarize(kept, {})
    assert s.n_frames == 243
    assert s.exposures == {10.0: 243}
    assert s.integration_min == pytest.approx(243 * 10 / 60)
    assert list(s.nights) == ["2026-07-13"]


def test_as_ranges_collapses_runs():
    assert as_ranges([1, 2, 3, 7, 8, 20]) == [(1, 3), (7, 8), (20, 20)]
    assert as_ranges([]) == []


def test_excluded_frames_become_unselect_ranges_in_phase_one():
    p = Proposal()
    for k, v in (("bg_extract", True), ("drizzle", True), ("drizzle_scale", 1.5),
                 ("pixfrac", 0.7), ("debayer", False), ("compress", True),
                 ("compress_quant", 64), ("filters", None)):
        p.set(k, v, "")
    ssf = build_ssf_solve("lights", p, list(range(244, 340)))
    assert "unselect lights_ 244 339" in ssf
    assert ssf.index("link lights") < ssf.index("unselect lights_")


def test_naztronomy_name_omits_drizzle_segment_when_off():
    from datetime import datetime
    hdr = {"OBJECT": "M 109", "EXPTIME": 20.0, "STACKCNT": 343,
           "DATE-OBS": "2026-06-17T03:00:00"}
    got = naztronomy_name(hdr, False, 1.0, datetime(2026, 6, 21, 17, 15))
    assert got == "M_109_343x20sec_2026-06-17_2026-06-21_1715_og"
    assert "drizzle" not in got


# --------------------------------------------------------------------------
# M110 integration: layout, the read-only path, the handoff
# --------------------------------------------------------------------------


# Enough header for the surveyor to derive a plate scale and therefore a canvas
# and a disk projection. Seestar S50 numbers.
_GEOM = {"XPIXSZ": 2.9, "FOCALLEN": 250.0}


def _sub(path, **cards):
    """A tiny FITS frame with the cards the surveyor and handoff actually read."""
    from astropy.io import fits
    path.parent.mkdir(parents=True, exist_ok=True)
    h = fits.PrimaryHDU(np.zeros((2, 2), dtype="float32"))
    h.header["EXPTIME"] = cards.pop("EXPTIME", 20.0)
    h.header["DATE-OBS"] = cards.pop("DATE_OBS", "2026-05-25T22:00:00")
    for k, v in cards.items():
        h.header[k.replace("_", "-")] = v
    h.writeto(path)
    return path


def test_resolve_layout_accepts_a_sandbox_a_lights_dir_and_a_loose_folder(tmp_path):
    sandbox = tmp_path / "siril"
    _sub(sandbox / "lights" / "a.fit")
    assert resolve_layout(sandbox) == (sandbox.resolve(), (sandbox / "lights").resolve())
    # Pointed straight at lights/ — Siril's cwd must still be its parent.
    assert resolve_layout(sandbox / "lights")[0] == sandbox.resolve()
    # A loose folder of subs, never in a store. `.fits` counts too (Dwarf writes it).
    loose = tmp_path / "loose"
    _sub(loose / "b.fits")
    assert resolve_layout(loose) == (loose.parent.resolve(), loose.resolve())


def test_resolve_layout_raises_rather_than_exiting(tmp_path):
    """The original script `sys.exit`d here, which would kill an importing process."""
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(StackingError):
        resolve_layout(empty)


def test_target_for_finds_the_capture_target_and_declines_outside_the_store(
        tmp_path, monkeypatch):
    monkeypatch.setattr(config, "IMAGES_DIR", tmp_path / "Images")
    (tmp_path / "Images" / "M81 M82" / "siril" / "LP").mkdir(parents=True)
    assert target_for(config.siril_dir("M81 M82")) == "M81 M82"
    assert target_for(config.siril_job_dir("M81 M82", "LP")) == "M81 M82"
    assert target_for(tmp_path / "elsewhere") is None


def test_the_read_only_path_writes_nothing_and_says_what_it_skipped(tmp_path):
    """`deep_measure=False` is what makes the assistant tool honest: pure header
    reads, and the two Siril-backed checks are declared missing rather than
    silently reported as negative."""
    d = tmp_path / "siril"
    for i in range(3):
        _sub(d / "lights" / f"Light_{i}.fit", OBJECT="M27", FILTER="LP")
    before = {p: p.stat().st_mtime_ns for p in tmp_path.rglob("*")}

    plan = build_plan(d, Overrides(), deep_measure=False)

    assert {p: p.stat().st_mtime_ns for p in tmp_path.rglob("*")} == before
    assert plan.survey.n_frames == 3
    assert any("headers only" in w for w in plan.proposal.warnings)
    # "not checked" must not be reported as "not found".
    assert not any("catalogue not found" in w for w in plan.proposal.warnings)
    assert "stack" in plan.stack_ssf and "seqapplyreg" in plan.register_ssf
    assert "seqplatesolve" in plan.solve_ssf


def test_as_json_is_serialisable_and_carries_the_proposal(tmp_path):
    d = tmp_path / "siril"
    _sub(d / "lights" / "Light_0.fit", OBJECT="M27")
    payload = build_plan(d, deep_measure=False).as_json()
    json.loads(json.dumps(payload, default=str))          # what the CLI/tool emit
    assert payload["survey"]["n_frames"] == 1
    assert "rejection" in payload["settings"]
    # All three phases, or a reader cannot see what the run will actually do.
    assert "seqplatesolve" in payload["solve_script"]
    assert "seqapplyreg" in payload["register_script"]
    assert "stack " in payload["stack_script"]


# --------------------------------------------------------------------------
# calibration masters (feature/draco)
# --------------------------------------------------------------------------


def _draco_job(tmp_path, n=3, **extra):
    d = tmp_path / "siril"
    for i in range(n):
        _sub(d / "lights" / f"Unknown_300s60_Duo-Band_2026091{i}-220535997_13C.fits",
             EXPTIME=300.0, GAIN=60, XBINNING=1, DET_TEMP=11 + i, FILTER="Duo-Band",
             TELESCOP="Draco", OBJECT="NGC 6992", **extra)
    return d


def _calibrate_line(ssf: str) -> str:
    return next(l for l in ssf.splitlines() if l.startswith("calibrate "))


def test_masters_beside_lights_go_onto_the_calibrate_line(tmp_path):
    d = _draco_job(tmp_path)
    dark = _sub(d / "darks" / "d13.fits", IMAGETYP="Master Dark", EXPTIME=300.0)
    bias = _sub(d / "biases" / "b.fits", IMAGETYP="Master Bias")
    plan = build_plan(d, Overrides(), deep_measure=False)
    cal = plan.proposal.get("calibration")
    assert cal == {"darks": str(dark.resolve()), "biases": str(bias.resolve())}
    line = _calibrate_line(plan.solve_ssf)
    assert line == (f'calibrate lights_ "-dark={dark.resolve()}" -cc=dark '
                    f'"-bias={bias.resolve()}" -cfa -debayer')
    assert "-flat=" not in line and "-equalize_cfa" not in line
    # drizzle on → no -debayer, the masters stay
    line = _calibrate_line(build_plan(d, Overrides(drizzle=2.0), deep_measure=False).solve_ssf)
    assert line.endswith("-cfa") and "-dark=" in line
    payload = plan.as_json()
    json.loads(json.dumps(payload))
    assert payload["settings"]["calibration"] == cal
    assert "beside lights/" in payload["justifications"]["calibration"]


def test_a_flat_adds_equalize_cfa(tmp_path):
    d = _draco_job(tmp_path)
    flat = _sub(d / "flats" / "f.fits", IMAGETYP="Master Flat")
    line = _calibrate_line(build_plan(d, Overrides(), deep_measure=False).solve_ssf)
    assert f'"-flat={flat.resolve()}" -equalize_cfa -cfa' in line


def test_no_calibration_override_stacks_raw(tmp_path):
    d = _draco_job(tmp_path)
    _sub(d / "darks" / "d13.fits", IMAGETYP="Master Dark")
    plan = build_plan(d, Overrides(no_calibration=True), deep_measure=False)
    assert plan.proposal.get("calibration") is None
    assert _calibrate_line(plan.solve_ssf) == "calibrate lights_ -debayer"
    assert "disabled on the command line" in plan.proposal.settings["calibration"].why


def test_raw_darks_beside_lights_are_built_into_a_master_first(tmp_path):
    """A folder of raw darks at the lights' settings (what Siril prep links from a
    target's own darks/, or a N.I.N.A. raw set from the library) is stacked into a
    master by the solve script's prelude, then used on the calibrate line (#203)."""
    d = _draco_job(tmp_path)
    darks = [_sub(d / "darks" / f"Dark_{i}.fit", IMAGETYP="DARK", EXPTIME=300.0,
                  GAIN=60, XBINNING=1) for i in range(3)]
    plan = build_plan(d, Overrides(), deep_measure=False)
    assert plan.proposal.get("calibration") == {
        "darks": [str(p.resolve()) for p in darks]}
    assert any("3 raw dark frames in darks/" in w for w in plan.proposal.warnings)
    lines = plan.solve_ssf.splitlines()
    prelude = lines.index("cd cal_darks")
    assert lines[prelude:prelude + 4] == [
        "cd cal_darks", "link cal_darks -out=..", "cd ..",
        "stack cal_darks_ rej 3 3 -nonorm -out=master_darks.fit"]
    assert prelude < lines.index(_calibrate_line(plan.solve_ssf))
    assert _calibrate_line(plan.solve_ssf) == (
        'calibrate lights_ "-dark=master_darks.fit" -cc=dark -cfa -debayer')
    # build_plan wrote nothing; the run step stages the set into process/
    assert not (d / "process").exists()
    assert stacking.stage_calibration_sets(d, plan.proposal.get("calibration")) == ["darks"]
    staged = sorted((d / "process" / "cal_darks").iterdir())
    assert [p.name for p in staged] == [f"0000{i + 1}_Dark_{i}.fit" for i in range(3)]
    assert staged[0].stat().st_ino == darks[0].stat().st_ino        # a hardlink


def test_raw_darks_at_the_wrong_exposure_are_reported_not_stacked(tmp_path):
    d = _draco_job(tmp_path)
    for i in range(3):
        _sub(d / "darks" / f"Dark_{i}.fit", IMAGETYP="DARK", EXPTIME=60.0)
    plan = build_plan(d, Overrides(), deep_measure=False)
    assert plan.proposal.get("calibration") is None
    assert any("3 raw frames in darks/ are 60 s darks for 300 s lights" in w
               for w in plan.proposal.warnings)
    assert _calibrate_line(plan.solve_ssf) == "calibrate lights_ -debayer"


def test_calibrate_options_quote_the_whole_token(tmp_path):
    """Siril 1.4.5 keeps the quotes of `-dark="…"` as part of the file name and
    fails the calibrate line ("[any_allowed_extension] not found"); only a quoted
    whole token works, spaces included. Regression for every calibrated stack."""
    d = _draco_job(tmp_path)
    _sub(d / "darks" / "d 13.fits", IMAGETYP="Master Dark", EXPTIME=300.0)
    line = _calibrate_line(build_plan(d, Overrides(), deep_measure=False).solve_ssf)
    assert '="' not in line
    assert f'"-dark={(d / "darks" / "d 13.fits").resolve()}"' in line


def test_master_prelude_builds_bias_before_a_bias_calibrated_flat():
    from m110.stacking import build_master_prelude
    L = build_master_prelude({"biases": ["b1", "b2"], "flats": ["f1", "f2"],
                              "darks": "/abs/master_dark.fit"})
    assert L[1] == "setcompress 0"          # Siril persists setcompress across runs
    assert [l for l in L if l.startswith(("stack", "calibrate"))] == [
        "stack cal_biases_ rej 3 3 -nonorm -out=master_biases.fit",
        'calibrate cal_flats_ "-bias=master_biases.fit"',
        "stack pp_cal_flats_ rej 3 3 -norm=mul -out=master_flats.fit"]


def test_the_library_is_matched_on_the_selected_frames(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CALIBRATION_DIR", tmp_path / "Calibration")
    d = _draco_job(tmp_path)
    lib = config.calibration_dir("Draco", "darks")
    d13 = _sub(lib / "d13.fits", IMAGETYP="Master Dark", EXPTIME=300.0, GAIN=60,
               XBINNING=1, CCD_TEMP=13, NCOMBINE=10)
    _sub(lib / "d26.fits", IMAGETYP="Master Dark", EXPTIME=300.0, GAIN=60,
         XBINNING=1, CCD_TEMP=26, NCOMBINE=1)
    plan = build_plan(d, Overrides(), deep_measure=False)
    assert plan.proposal.get("calibration") == {"darks": str(d13.resolve())}
    assert "Calibration/Draco/" in plan.proposal.settings["calibration"].why
    assert any("calibration: no master bias" in w for w in plan.proposal.warnings)
    assert f'"-dark={d13.resolve()}"' in _calibrate_line(plan.solve_ssf)

    # A second exposure population → calibrated per subset (each exposure its own
    # match, merged before registration) — and one calibration again once the
    # selection removes it.
    for i in range(4):
        _sub(d / "lights" / f"Unknown_10s80_Duo-Band_20260919-23000{i}000_13C.fits",
             EXPTIME=10.0, GAIN=80, XBINNING=1, DET_TEMP=13, TELESCOP="Draco")
    plan = build_plan(d, Overrides(), deep_measure=False)
    assert plan.proposal.get("calibration") is None
    subs = plan.proposal.get("calibration_subsets")
    assert [(sb["label"], sb["calibration"]) for sb in subs] == [
        ("4 × 10 s", None),                       # its names sort first
        ("3 × 300 s", {"darks": str(d13.resolve())})]
    assert any(w.startswith("calibration [4 × 10 s]: no master dark for 10 s")
               for w in plan.proposal.warnings)
    plan = build_plan(d, Overrides(only_exposure=[300.0]), deep_measure=False)
    assert plan.proposal.get("calibration") == {"darks": str(d13.resolve())}
    assert plan.proposal.get("calibration_subsets") is None


def test_frames_without_a_telescope_get_no_library_and_say_why(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CALIBRATION_DIR", tmp_path / "Calibration")
    d = tmp_path / "siril"
    for i in range(3):
        _sub(d / "lights" / f"Light_{i}.fit", OBJECT="M27", FILTER="LP")
    plan = build_plan(d, Overrides(), deep_measure=False)
    assert plan.proposal.get("calibration") is None
    assert any("no TELESCOP" in w for w in plan.proposal.warnings)
    assert "no master darks/flats/biases" in plan.proposal.settings["calibration"].why


def test_det_temp_and_binning_are_read_off_the_frames(tmp_path):
    d = _draco_job(tmp_path, n=1)
    from m110.stacking import read_frames
    frames, geom = read_frames(d / "lights")
    assert frames[0].temp == 11.0 and frames[0].binning == 1
    assert geom["telescop"] == "Draco"


# --------------------------------------------------------------------------
# surviving a partial plate solve
# --------------------------------------------------------------------------


def _solve_proposal(**over):
    p = Proposal()
    for k, v in (("bg_extract", True), ("drizzle", True), ("drizzle_scale", 1.5),
                 ("pixfrac", 0.7), ("debayer", False), ("compress", True),
                 ("compress_quant", 64), ("filters", None)):
        p.set(k, over.get(k, v), "")
    return p


# The lines Siril 1.4.4 actually emitted for M81/LP: 123 of 221 frames solved,
# the reference frame among the failures, the astrometric registration computed
# and written to the .seq anyway, and then the script killed at "Finalizing
# sequence processing failed" — which is what used to take seqapplyreg down with
# it. Contrast REAL_TOLERATED_LOG: a partial solve does not always abort.
REAL_PARTIAL_LOG = """\
log: Running command: seqplatesolve
log: Image bkg_pp_lights_00001 did not solve
log: Image bkg_pp_lights_00122 did not solve
log: Image bkg_pp_lights_00146 did not solve
log: Sequence processing partially succeeded, with 3 images that failed.
log: 6 images successfully platesolved out of 9 included
log: Computing astrometric registration...
log: Reference image was not platesolved, changing reference
log: Astrometric registration computed.
Writing sequence file bkg_pp_lights_.seq
log: Finalizing sequence processing failed.
log: Script execution failed.
"""


# M27, same Siril version, same "partially succeeded" — and it ran to completion.
# 76 of 2312 failed and the reference frame was not one of them, so there is no
# "Reference image was not platesolved" line and finalize survived.
REAL_TOLERATED_LOG = """\
log: Sequence processing partially succeeded, with 76 images that failed.
log: 2236 images successfully platesolved out of 2312 included
log: Astrometric registration computed.
Writing sequence file bkg_pp_lights_.seq
log: Running command: seqapplyreg
log: Script execution finished successfully.
"""


def test_the_solve_phase_stops_before_registration():
    """The split IS the fix: Siril aborts the script when a solve is partial, so
    anything after seqplatesolve in that script never runs."""
    ssf = build_ssf_solve("lights", _solve_proposal())
    assert "seqplatesolve" in ssf
    assert "seqapplyreg" not in ssf


def test_registration_is_its_own_run_over_the_sequence_left_on_disk():
    ssf = build_ssf_apply("lights", _solve_proposal())
    assert "seqapplyreg bkg_pp_lights_" in ssf
    # It must re-enter process/ and re-declare compression: a fresh Siril process
    # inherits neither, and the registered sequence is the biggest thing written.
    assert "cd process" in ssf
    assert ssf.index("setcompress 1") < ssf.index("seqapplyreg")


def test_registration_only_touches_frames_that_solved():
    """Without -filter-included Siril builds its filter from the quality
    percentiles alone — on the M81 run that planned 206 frames instead of 117,
    with the thresholds themselves computed over the unsolved population."""
    ssf = build_ssf_apply("lights", _solve_proposal())
    assert "-filter-included" in ssf


def test_a_partial_solve_is_read_out_of_a_real_siril_log():
    o = parse_solve_log(REAL_PARTIAL_LOG)
    assert (o.solved, o.included) == (6, 9)
    assert o.failed == [1, 122, 146]
    assert o.known and not o.complete
    assert o.fraction == pytest.approx(6 / 9)


def test_a_partial_solve_siril_tolerated_is_still_read_as_partial():
    """M27 lost 76 of 2312 frames and Siril finished the script anyway. The run
    must still notice and report it — 76 frames leaving the stack silently is the
    lesser bug, not a non-bug — and must not treat exit 0 as "nothing to say"."""
    o = parse_solve_log(REAL_TOLERATED_LOG)
    assert (o.solved, o.included) == (2236, 2312)
    assert o.known and not o.complete
    assert o.fraction > 0.96


def test_a_clean_run_reads_as_complete():
    o = parse_solve_log("log: 221 images successfully platesolved out of 221 included")
    assert o.complete and not o.failed


def test_a_failure_before_the_solve_is_not_mistaken_for_a_partial_one():
    """No tally in the log means the run broke somewhere else, and the exit code
    is all there is to report — a different situation from a partial solve, and
    conflating them is what produced 'Registration failed (exit 1)'."""
    o = parse_solve_log("log: calibrate: not enough memory\nlog: Script execution failed.")
    assert not o.known and not o.complete
    assert o.fraction == 0.0


def test_a_sequence_name_containing_digits_does_not_confuse_the_frame_index():
    o = parse_solve_log("log: Image bkg_pp_M81_2026_00146 did not solve")
    assert o.failed == [146]


def test_no_stars_found_counts_as_a_failure_by_sequence_index():
    """Siril names a frame it found no stars in by index, not by file name
    (#242) — and those are most of a hazy night's failures."""
    o = parse_solve_log("log: Image 7: no stars found\n"
                        "log: Image bkg_pp_lights_00003 did not solve\n"
                        "log: Image bkg_pp_lights_00009 platesolved but could not be saved\n"
                        "log: 7 images successfully platesolved out of 10 included\n")
    assert o.failed == [3, 7, 9]
    assert len(o.failed) == o.included - o.solved


def test_the_m74_shaped_run_reports_every_failure_by_night():
    """The run that found #242: 34 of 60 solved, 11 'did not solve' and 15 'no
    stars found' (interleaved, as Siril's threads write them). The per-night
    table listed 11; it must add up to 26."""
    frames = ([Frame(name=f"a{i}.fit", date="2026-11-01") for i in range(30)]
              + [Frame(name=f"b{i}.fit", date="2026-11-05") for i in range(30)])
    lines = []
    for n in range(31, 57):                     # 26 failures, all on the 2nd night
        lines.append(f"log: Image bkg_pp_lights_{n:05d} did not solve" if n % 2
                     and len([l for l in lines if "did not" in l]) < 11
                     else f"log: Image {n}: no stars found")
    lines.reverse()
    lines.append("log: 34 images successfully platesolved out of 60 included")
    o = parse_solve_log("\n".join(lines))
    assert sum("did not solve" in l for l in lines) == 11
    assert len(o.failed) == 26
    by = failures_by_night(o.failed, frames)
    assert by == {"2026-11-01": (0, 30), "2026-11-05": (26, 30)}
    assert sum(bad for bad, _ in by.values()) == o.included - o.solved
    text = format_solve_report(o, by, 0.25, continuing=True)
    assert "26 of   30" in text
    assert "--exclude-night 2026-11-05" in text
    assert "could not be traced" not in text


def test_failures_the_log_does_not_name_are_reported_not_hidden():
    """Any failure still missing from the per-night table is said out loud, so
    the table never passes for the whole story."""
    o = SolveOutcome(solved=5, included=10, failed=[5, 6, 7])
    text = format_solve_report(o, failures_by_night(o.failed, _night_frames()),
                               0.25, continuing=True)
    assert "2 failed frames could not be traced to a night" in text


def _night_frames():
    # 2 clean nights, 1 bad one — the M81 shape in miniature.
    return ([Frame(name=f"a{i}.fit", date="2026-06-05") for i in range(4)]
            + [Frame(name=f"b{i}.fit", date="2026-06-28") for i in range(4)]
            + [Frame(name=f"c{i}.fit", date="2026-07-03") for i in range(2)])


def test_failed_frames_are_attributed_to_the_night_they_came_from():
    # 1-based positions: 5-8 are the second night, 9-10 the third.
    by = failures_by_night([5, 6, 7, 8, 9], _night_frames())
    assert by == {"2026-06-05": (0, 4), "2026-06-28": (4, 4), "2026-07-03": (1, 2)}


def test_a_night_the_user_already_excluded_is_not_reported_as_clean():
    """--exclude-night unselects those frames before the solver sees them, so
    counting them would show a suspiciously perfect 0-of-4."""
    by = failures_by_night([5, 6, 7, 8], _night_frames(), excluded=[1, 2, 3, 4])
    assert "2026-06-05" not in by
    assert by["2026-06-28"] == (4, 4)


def test_the_report_names_the_bad_night_as_an_exclude_night_argument():
    o = SolveOutcome(solved=5, included=10, failed=[5, 6, 7, 8, 9])
    text = format_solve_report(o, failures_by_night(o.failed, _night_frames()),
                               0.25, continuing=True)
    assert "--exclude-night 2026-06-28" in text
    # 2026-07-03 lost one frame of two. Half a night is a coin toss, and dropping
    # it would cost a good frame to remove a single failure — not a culprit.
    assert "--exclude-night 2026-07-03" not in text
    assert "--exclude-night 2026-06-05" not in text
    assert "Continuing with the 5 solved frames" in text


def test_scattered_failures_point_at_the_setup_rather_than_a_night():
    """Whether the failures cluster IS the diagnosis, and the two causes want
    opposite fixes — so a spread must never be reported as a bad night."""
    frames = _night_frames()
    o = SolveOutcome(solved=7, included=10, failed=[1, 5, 9])
    text = format_solve_report(o, failures_by_night(o.failed, frames), 0.9,
                               continuing=False)
    assert "--exclude-night" not in text
    assert "Gaia" in text and "focal length" in text


def test_a_stopped_run_says_how_to_stack_the_frames_that_did_solve():
    o = SolveOutcome(solved=5, included=10, failed=[5, 6, 7, 8, 9])
    text = format_solve_report(o, failures_by_night(o.failed, _night_frames()),
                               0.9, continuing=False)
    assert "--min-solved 50" in text


def _drive_main(tmp_path, monkeypatch, solve_rc, solve_log, extra_argv=(),
                calls=None):
    """Run `main --run` over a tiny two-night set with Siril stubbed out.

    Returns (exit code, [phases actually run], printed text). The orchestration
    is the whole point of the change and cannot be reached by testing the script
    builders — the old code aborted *between* them.
    """
    import sys
    from m110 import stacking as st

    d = tmp_path / "siril"
    for i in range(3):
        _sub(d / "lights" / f"Light_a{i}.fit", OBJECT="M81",
             DATE_OBS="2026-06-05T22:00:00")
    for i in range(3):
        _sub(d / "lights" / f"Light_b{i}.fit", OBJECT="M81",
             DATE_OBS="2026-06-28T22:00:00")

    ran: list[str] = []

    def fake_run(siril, working, ssf, log_path, heartbeat, on_line=None,
                 on_raw=None):
        if calls is not None:
            calls.append((heartbeat, on_raw is not None))
        if "seqplatesolve" in ssf:
            ran.append("solve")
            log_path.write_text(solve_log, encoding="utf-8")
            return solve_rc, []
        if "seqapplyreg" in ssf:
            ran.append("register")
            return 0, []
        ran.append("stack")
        _sub(working / "result.fit", OBJECT="M81", STACKCNT=5, LIVETIME=100.0)
        return 0, []

    monkeypatch.setattr(st, "run_siril", fake_run)
    monkeypatch.setattr(st, "require_siril", lambda: "siril")
    monkeypatch.setattr(st, "find_degenerate", lambda *a, **k: [])
    monkeypatch.setattr(sys, "argv",
                        ["m110-stack", str(d), "--run", "--plain-name",
                         "--keep-process", *extra_argv])
    monkeypatch.delenv("SIRIL_CLI", raising=False)
    return st.main(), ran


# --------------------------------------------------------------------------
# the scratch dir must not outlive its frame selection
# --------------------------------------------------------------------------


def test_clear_scratch_removes_the_dir_and_reports_what_it_freed(tmp_path):
    proc = tmp_path / "process"
    (proc / "sub").mkdir(parents=True)
    (proc / "pp_lights_.seq").write_text("S 'pp_lights_' 1 1 1 5 1 6 0 0 0\n")
    (proc / "sub" / "pp_lights_00001.fit").write_bytes(b"x" * 2048)
    assert clear_scratch(proc) > 0
    assert not proc.exists()


def test_clear_scratch_will_not_delete_a_directory_that_is_not_a_siril_scratch(
        tmp_path):
    """The containment check on a recursive delete. `resolve_layout` accepts a
    bare folder of subs, where a `process/` sibling may be the user's own work —
    and with no sequence file there is no stale sequence to clear anyway."""
    proc = tmp_path / "process"
    proc.mkdir()
    (proc / "my_own_work.fit").write_bytes(b"x" * 2048)
    assert clear_scratch(proc) == 0.0
    assert (proc / "my_own_work.fit").exists()


def test_clear_scratch_is_a_no_op_when_there_is_no_scratch(tmp_path):
    assert clear_scratch(tmp_path / "process") == 0.0


def test_a_stale_scratch_is_cleared_so_the_frame_selection_actually_applies(
        tmp_path, monkeypatch, capsys):
    """Siril will not rebuild a sequence file that already exists, and process/
    survives a failed run — so a re-run inherited the previous run's sequences
    and --exclude-night silently did nothing. Measured on six frames: `unselect
    lights_ 4 6` reports "3 images are selected" and then "Sequence found:
    pp_lights_ 1->6". The proposal printed 3; Siril stacked 6."""
    import sys
    from m110 import stacking as st

    d = tmp_path / "siril"
    for i in range(3):
        _sub(d / "lights" / f"Light_a{i}.fit", OBJECT="M81",
             DATE_OBS="2026-06-05T22:00:00")
    for i in range(3):
        _sub(d / "lights" / f"Light_b{i}.fit", OBJECT="M81",
             DATE_OBS="2026-06-28T22:00:00")
    # What a previous failed run left behind.
    stale = d / "process"
    stale.mkdir(parents=True)
    (stale / "pp_lights_.seq").write_text("S 'pp_lights_' 1 6 6 5 1 6 0 0 0\n")

    seen: list[bool] = []

    def fake_run(siril, working, ssf, log_path, heartbeat, on_line=None,
                 on_raw=None):
        if "seqplatesolve" in ssf:
            seen.append((working / "process" / "pp_lights_.seq").exists())
            log_path.write_text("log: 3 images successfully platesolved out of "
                                "3 included\n")
        elif "seqapplyreg" not in ssf:
            _sub(working / "result.fit", OBJECT="M81", STACKCNT=3)
        return 0, []

    monkeypatch.setattr(st, "run_siril", fake_run)
    monkeypatch.setattr(st, "require_siril", lambda: "siril")
    monkeypatch.setattr(st, "find_degenerate", lambda *a, **k: [])
    monkeypatch.delenv("SIRIL_CLI", raising=False)
    monkeypatch.setattr(sys, "argv",
                        ["m110-stack", str(d), "--run", "--plain-name",
                         "--keep-process", "--exclude-night", "2026-06-28"])
    assert st.main() == 0
    # The solve phase must not have found the previous run's sequence.
    assert seen == [False]
    assert "Cleared" in capsys.readouterr().out


def test_restack_is_the_one_thing_that_keeps_the_scratch(
        tmp_path, monkeypatch, capsys):
    """--restack exists precisely to reuse it, so it must be exempt — otherwise
    the flag would delete the very thing it promises to reuse."""
    import sys
    from m110 import stacking as st

    d = tmp_path / "siril"
    _sub(d / "lights" / "Light_0.fit", OBJECT="M81")
    proc = d / "process"
    proc.mkdir(parents=True)
    (proc / "r_bkg_pp_lights_00001.fit").write_bytes(b"x" * 64)

    def fake_run(siril, working, ssf, log_path, heartbeat, on_line=None,
                 on_raw=None):
        _sub(working / "result.fit", OBJECT="M81", STACKCNT=1)
        return 0, []

    monkeypatch.setattr(st, "run_siril", fake_run)
    monkeypatch.setattr(st, "require_siril", lambda: "siril")
    monkeypatch.setattr(st, "find_degenerate", lambda *a, **k: [])
    monkeypatch.delenv("SIRIL_CLI", raising=False)
    monkeypatch.setattr(sys, "argv",
                        ["m110-stack", str(d), "--run", "--restack",
                         "--plain-name", "--keep-process"])
    assert st.main() == 0
    assert (proc / "r_bkg_pp_lights_00001.fit").exists()


def _run_loose_folder(tmp_path, monkeypatch, *, seed_process):
    """`m110-stack <parent>/raw` over a loose folder of subs: `working` is the
    PARENT, so `<parent>/process/` is wherever that folder happens to have one."""
    import sys
    from m110 import stacking as st

    parent = tmp_path / "M42"
    raw = parent / "raw"
    for i in range(2):
        _sub(raw / f"Light_{i}.fit", OBJECT="M42")
    proc = parent / "process"
    if seed_process:
        proc.mkdir(parents=True)
        (proc / "mine.txt").write_text("my own processing notes")

    def fake_run(siril, working, ssf, log_path, heartbeat, on_line=None,
                 on_raw=None):
        (working / "process").mkdir(exist_ok=True)
        (working / "process" / "pp_raw_.seq").write_text("S\n")
        if "seqplatesolve" in ssf:
            log_path.write_text("log: 2 images successfully platesolved out of "
                                "2 included\n")
        elif "seqapplyreg" not in ssf:
            _sub(working / "result.fit", OBJECT="M42", STACKCNT=2)
        return 0, []

    monkeypatch.setattr(st, "run_siril", fake_run)
    monkeypatch.setattr(st, "require_siril", lambda: "siril")
    monkeypatch.setattr(st, "find_degenerate", lambda *a, **k: [])
    monkeypatch.delenv("SIRIL_CLI", raising=False)
    monkeypatch.setattr(sys, "argv", ["m110-stack", str(raw), "--run",
                                      "--plain-name"])        # no --keep-process
    assert st.main() == 0
    return proc


def test_a_successful_run_never_deletes_a_process_folder_it_did_not_make(
        tmp_path, monkeypatch, capsys):
    """R-PROCESSING-1: the post-run cleanup was an unguarded rmtree, so the
    user's own <parent>/process/ was deleted after a successful stack."""
    proc = _run_loose_folder(tmp_path, monkeypatch, seed_process=True)
    assert (proc / "mine.txt").read_text() == "my own processing notes"
    assert "wasn't a Siril scratch" in capsys.readouterr().out


def test_a_successful_run_still_cleans_its_own_scratch(tmp_path, monkeypatch):
    proc = _run_loose_folder(tmp_path, monkeypatch, seed_process=False)
    assert not proc.exists()


def test_the_ssf_flag_writes_one_file_per_phase(tmp_path, monkeypatch, capsys):
    """One file is exactly the bug: fed to Siril as a single script, a partial
    plate solve aborts it before the solved frames are ever registered."""
    import sys
    from m110 import stacking as st

    d = tmp_path / "siril"
    _sub(d / "lights" / "Light_0.fit", OBJECT="M81")
    monkeypatch.setattr(st, "require_siril", lambda: "siril")
    monkeypatch.delenv("SIRIL_CLI", raising=False)
    monkeypatch.setattr(sys, "argv",
                        ["m110-stack", str(d), "--ssf", str(tmp_path / "p.ssf")])
    assert st.main() == 0

    written = {f.name: f.read_text() for f in tmp_path.glob("p.*.ssf")}
    assert set(written) == {"p.solve.ssf", "p.register.ssf", "p.stack.ssf"}
    assert "seqapplyreg" not in written["p.solve.ssf"]
    assert "seqapplyreg" in written["p.register.ssf"]
    assert not (tmp_path / "p.ssf").exists()


def test_a_partial_solve_no_longer_takes_registration_down_with_it(
        tmp_path, monkeypatch, capsys):
    """The bug: Siril exits non-zero on a partial solve, the run treated that as
    fatal, and 123 perfectly good registered frames were thrown away."""
    log = ("log: Image bkg_pp_lights_00004 did not solve\n"
           "log: 5 images successfully platesolved out of 6 included\n"
           "log: Astrometric registration computed.\n"
           "log: Finalizing sequence processing failed.\n"
           "log: Script execution failed.\n")
    rc, ran = _drive_main(tmp_path, monkeypatch, solve_rc=1, solve_log=log)
    assert rc == 0
    assert ran == ["solve", "register", "stack"]
    out = capsys.readouterr().out
    assert "solved 5 of 6" in out
    # The phase-1 log is full of "...failed" lines describing the situation we
    # just reported and chose to continue past; echoing them next to a finished
    # stack would only contradict it.
    assert "Script execution failed" not in out


def test_a_partial_solve_siril_did_not_abort_still_runs_and_still_reports(
        tmp_path, monkeypatch, capsys):
    """The M27 shape: exit 0 with frames missing. Nothing to rescue, but the run
    must not stay quiet about the ones that dropped out."""
    rc, ran = _drive_main(
        tmp_path, monkeypatch, solve_rc=0,
        solve_log=("log: 5 images successfully platesolved out of 6 included\n"
                   "log: Script execution finished successfully.\n"))
    assert rc == 0
    assert ran == ["solve", "register", "stack"]
    assert "solved 5 of 6" in capsys.readouterr().out


def test_too_few_solved_frames_stops_before_anything_expensive_runs(
        tmp_path, monkeypatch, capsys):
    log = ("log: 1 images successfully platesolved out of 6 included\n"
           "log: Script execution failed.\n")
    rc, ran = _drive_main(tmp_path, monkeypatch, solve_rc=1, solve_log=log)
    assert rc == 1
    assert ran == ["solve"]
    assert "below the 25% needed" in capsys.readouterr().out


def test_min_solved_lets_the_user_take_the_subset_anyway(
        tmp_path, monkeypatch, capsys):
    log = ("log: 1 images successfully platesolved out of 6 included\n"
           "log: Script execution failed.\n")
    rc, ran = _drive_main(tmp_path, monkeypatch, solve_rc=1, solve_log=log,
                          extra_argv=("--min-solved", "10"))
    assert rc == 0
    assert ran == ["solve", "register", "stack"]


def test_a_failure_that_is_not_a_partial_solve_still_stops_the_run(
        tmp_path, monkeypatch, capsys):
    """No tally in the log: the run broke before the solver got that far, and
    there is nothing on disk for phase 2 to register."""
    rc, ran = _drive_main(tmp_path, monkeypatch, solve_rc=1,
                          solve_log="log: calibrate: not enough memory\n")
    assert rc == 1
    assert ran == ["solve"]
    assert "Plate solving failed (exit 1)" in capsys.readouterr().out


def test_a_clean_solve_runs_all_three_phases_and_says_nothing_about_failures(
        tmp_path, monkeypatch, capsys):
    rc, ran = _drive_main(
        tmp_path, monkeypatch, solve_rc=0,
        solve_log="log: 6 images successfully platesolved out of 6 included\n")
    assert rc == 0
    assert ran == ["solve", "register", "stack"]
    assert "Failures by night" not in capsys.readouterr().out


# ── the handoff ──────────────────────────────────────────────────────────────

def test_handoff_hardlinks_the_stack_and_records_its_provenance(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "IMAGES_DIR", tmp_path / "Images")
    sandbox = config.siril_dir("M27")
    stack = _sub(sandbox / "M27_1746x20sec_og.fit",
                 OBJECT="M27", FILTER="LP", STACKCNT=1746, LIVETIME=34920.0,
                 DATE="2026-08-17T11:13:00")

    dest = apply_handoff(stack)

    assert dest == config.astrowizard_dir("M27") / stack.name
    assert dest.stat().st_ino == stack.stat().st_ino     # hardlinked, costs no disk
    prov = json.loads((dest.parent / (stack.name + ".src.json")).read_text())
    # Provenance comes from what Siril recorded in the header, never from mtime —
    # ingest and import both copy bytes, so mtime is copy time and lies.
    assert prov["source"] == stack.name
    assert prov["frames"] == 1746
    assert prov["stacked_at"] == "2026-08-17T11:13:00"
    assert prov["object"] == "M27"


def test_handoff_refuses_an_unknown_tool_and_a_path_outside_the_store(
        tmp_path, monkeypatch):
    monkeypatch.setattr(config, "IMAGES_DIR", tmp_path / "Images")
    inside = _sub(config.siril_dir("M27") / "s.fit")
    with pytest.raises(StackingError, match="Unknown handoff target"):
        apply_handoff(inside, "pixinsight")
    outside = _sub(tmp_path / "elsewhere" / "s.fit")
    with pytest.raises(StackingError, match="not inside the M110 store"):
        apply_handoff(outside)


def test_handoff_targets_never_offers_the_stacker_as_a_destination():
    """siril is the head of the chain, not somewhere a finished stack is sent."""
    assert "siril" not in handoff_targets()
    assert set(handoff_targets()) <= set(config.SANDBOX_DIRNAMES)


def test_handoff_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "IMAGES_DIR", tmp_path / "Images")
    stack = _sub(config.siril_dir("M27") / "s.fit", OBJECT="M27")
    assert apply_handoff(stack) == apply_handoff(stack)   # re-running must not raise


def test_every_siril_spawn_sanitizes_the_child_environment():
    """Asserted on the source, because the failure is invisible from a dev run.

    A frozen M110 exports QT_PLUGIN_PATH / QML*_IMPORT_PATH / _MEI* into its
    children. Siril's own bundled Python then loads our Qt alongside its PyQt6 —
    two Qt sets in one process, objc duplicate-class warnings, then SIGABRT.
    Running from source those vars are unset, so a passing manual test proves
    nothing; only the packaged build fails, and only for a user.
    """
    import ast
    import inspect

    from m110 import stacking

    src = inspect.getsource(stacking)
    spawns = [
        node for node in ast.walk(ast.parse(src))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in ("run", "Popen", "call", "check_output")
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "subprocess"
    ]
    assert spawns, "no subprocess spawns found — did the module move?"
    for node in spawns:
        kwargs = {k.arg for k in node.keywords}
        assert "env" in kwargs, (
            f"subprocess spawn at line {node.lineno} inherits our environment; "
            "it must pass env=launch._child_env()")


# ── choosing a stack to hand off (ROADMAP 14a) ───────────────────────────────

def _stack(path, **cards):
    cards.setdefault("STACKCNT", 100)
    cards.setdefault("LIVETIME", 6000.0)
    return _sub(path, **cards)


def test_candidates_span_the_three_tiers_a_stack_can_live_in(tmp_path, monkeypatch):
    """A finished stack legitimately sits in any of them, and the sandbox one is
    the common case right after a run — omitting it would mean the handoff could
    not be used until an import the user may not want yet."""
    monkeypatch.setattr(config, "IMAGES_DIR", tmp_path / "Images")
    t = "M27"
    _stack(config.stacks_dir(t) / "imported.fit", DATE="2026-08-01T00:00:00")
    _stack(config.device_stacks_dir(t) / "Stacked_226.fit", DATE="2026-07-01T00:00:00")
    _stack(config.siril_dir(t) / "lights" / "a.fit")          # an input, never offered
    _stack(config.siril_dir(t) / "fresh.fit", DATE="2026-08-19T00:00:00")

    got = handoff_candidates(t)

    # Newest stacked first, by the header's own DATE — not by tier and not by
    # mtime, which is copy time for anything ingest or import put there.
    assert [c.name for c in got] == ["fresh.fit", "imported.fit", "Stacked_226.fit"]
    assert {c.tier for c in got} == {"stacks", "device-stacks", "siril"}
    assert "a.fit" not in {c.name for c in got}, "lights/ is an input, not a deliverable"
    assert got[0].frames == 100 and got[0].integration_min == 100.0


def test_intermediates_are_never_offered_as_a_stack(tmp_path, monkeypatch):
    """They carry the same STACKCNT and LIVETIME as the stack they came from, so
    they sort to the very top on merit and are exactly wrong — derived layers, not
    the image. Seen on a real NGC 6543 sandbox, where the two most recent files
    were precisely that pair. Filtered through the shared `hints` vocabulary, so a
    user's edits to it apply here too."""
    monkeypatch.setattr(config, "IMAGES_DIR", tmp_path / "Images")
    t = "NGC 6543"
    sb = config.siril_dir(t)
    _stack(sb / "C_6_854x20sec_og.fit", DATE="2026-08-20T15:37:08")
    _stack(sb / "starless_C_6_854x20sec_og.fit", DATE="2026-08-20T15:40:36")
    _stack(sb / "starmask_C_6_854x20sec_og.fit", DATE="2026-08-20T15:40:36")

    assert [c.name for c in handoff_candidates(t)] == ["C_6_854x20sec_og.fit"]


def test_a_candidate_already_handed_over_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "IMAGES_DIR", tmp_path / "Images")
    t = "M27"
    stack = _stack(config.stacks_dir(t) / "s.fit", DATE="2026-08-01T00:00:00")
    assert handoff_candidates(t)[0].already is False

    apply_handoff(stack)
    assert handoff_candidates(t)[0].already is True


def test_a_stack_with_an_unreadable_header_is_still_offered(tmp_path, monkeypatch):
    """It may be perfectly good. Showing it without its facts beats hiding it,
    and an undated stack sorts last rather than being dropped."""
    monkeypatch.setattr(config, "IMAGES_DIR", tmp_path / "Images")
    t = "M27"
    config.stacks_dir(t).mkdir(parents=True)
    (config.stacks_dir(t) / "not-really-fits.fit").write_text("junk")
    _stack(config.stacks_dir(t) / "good.fit", DATE="2026-08-01T00:00:00")

    got = handoff_candidates(t)
    assert [c.name for c in got] == ["good.fit", "not-really-fits.fit"]
    assert got[-1].frames is None and got[-1].size_bytes > 0


def test_candidates_are_read_only_and_reject_an_unknown_tool(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "IMAGES_DIR", tmp_path / "Images")
    t = "M27"
    _stack(config.stacks_dir(t) / "s.fit")
    before = {p: p.stat().st_mtime_ns for p in (tmp_path / "Images").rglob("*")}

    handoff_candidates(t)

    assert {p: p.stat().st_mtime_ns for p in (tmp_path / "Images").rglob("*")} == before
    assert not config.astrowizard_dir(t).exists(), "listing must not create the sandbox"
    with pytest.raises(StackingError, match="Unknown handoff target"):
        handoff_candidates(t, "pixinsight")


@pytest.mark.parametrize("history,stretched", [
    # Straight off the stacker — Siril's own wording.
    (["mean stacking with winsorized sigma clipping rejection (low=3.000 high=3",
      ".000), additive+scaling normalized input, normalized output"], False),
    # Linear steps. None of these disqualify a stack, and treating them as if
    # they did would rule out perfectly good inputs.
    (["Background extraction (Correction: Subtraction)", "Plate Solve",
      "Photometric CC (algorithm: SPCC)", "GraXpert AI deconvolve: strength 0.50"],
     False),
    # The real case: a file named `_denoise` whose history shows a stretch three
    # entries back. The name says linear step, the header says otherwise.
    (["Background extraction (Correction: Subtraction)", "Plate Solve",
      "VeraLux v1.5.2 Stretch", "GraXpert AI denoise: strength 0.76"], True),
    (["Histogram Transformation"], True),
    (["VeraLux Curves", "SCNR (type=maximum neutral)"], True),
    (["Asinh stretch (10.0)"], True),
])
def test_a_stretch_is_read_from_history_not_from_the_filename(history, stretched):
    from m110.stacking import _is_stretched
    assert _is_stretched(history) is stretched


def test_candidates_report_whether_the_stack_is_still_linear(tmp_path, monkeypatch):
    """AstroWizard starts at background extraction and stretching, so a stretched
    input is the wrong thing — and `stacks/` accumulates both side by side."""
    monkeypatch.setattr(config, "IMAGES_DIR", tmp_path / "Images")
    t = "M27"
    _stack(config.stacks_dir(t) / "og.fit", DATE="2026-08-01T00:00:00",
           HISTORY="mean stacking with winsorized sigma clipping rejection")
    _stack(config.stacks_dir(t) / "denoise.fit", DATE="2026-08-19T00:00:00",
           HISTORY="VeraLux v1.5.2 Stretch")
    _stack(config.stacks_dir(t) / "nohistory.fit", DATE="2026-07-01T00:00:00")

    by_name = {c.name: c for c in handoff_candidates(t)}
    assert by_name["og.fit"].stretched is False
    assert by_name["denoise.fit"].stretched is True
    # Nothing recorded is not the same as "linear" — say so rather than guess.
    assert by_name["nohistory.fit"].stretched is None


def test_the_sidecar_records_whether_what_was_handed_over_was_linear(
        tmp_path, monkeypatch):
    monkeypatch.setattr(config, "IMAGES_DIR", tmp_path / "Images")
    stack = _stack(config.stacks_dir("M27") / "s.fit", DATE="2026-08-01T00:00:00",
                   HISTORY="VeraLux v1.5.2 Stretch")
    dest = apply_handoff(stack)
    prov = json.loads((dest.parent / (stack.name + ".src.json")).read_text())
    assert prov["stretched"] is True


def test_no_candidates_for_a_target_with_nothing_stacked(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "IMAGES_DIR", tmp_path / "Images")
    _sub(config.lights_dir("M27") / "Light_0.fit")
    assert handoff_candidates("M27") == []


# --------------------------------------------------------------------------
# how much a run says while it works (-v / -vv / -vvv)
# --------------------------------------------------------------------------


@pytest.mark.parametrize("verbose,heartbeat,expected", [
    (0, None, (60, False)),
    (1, None, (30, False)),
    (2, None, (10, False)),
    (3, None, (10, True)),
    (7, None, (10, True)),       # -vvvvvvv is still just "everything"
    (0, 5, (5, False)),          # the explicit interval wins...
    (1, 120, (120, False)),
    (3, 300, (300, True)),       # ...but never decides whether output streams
])
def test_verbosity_levels_resolve_to_a_heartbeat_and_a_stream(
        verbose, heartbeat, expected):
    assert resolve_verbosity(verbose, heartbeat) == expected


@pytest.mark.parametrize("argv,expected", [
    ((), (60, False)),
    (("-v",), (30, False)),
    (("-vv",), (10, False)),
    (("-vvv",), (10, True)),
    (("-vvv", "--heartbeat", "45"), (45, True)),
])
def test_every_phase_of_a_run_gets_the_verbosity_that_was_asked_for(
        tmp_path, monkeypatch, capsys, argv, expected):
    """All three phases, not just the first: the stack is the phase that runs for
    hours, and it is the last call site — the easy one to leave on the default."""
    calls: list = []
    rc, ran = _drive_main(tmp_path, monkeypatch, 0, "", extra_argv=argv,
                          calls=calls)
    assert rc == 0 and ran == ["solve", "register", "stack"]
    assert calls == [expected] * 3
    # The run says which level it is at, so a user who wanted more knows how.
    assert f"every {expected[0]}s" in capsys.readouterr().out


def _fake_siril(tmp_path, body: str):
    """An executable standing in for siril-cli: drains the script on stdin, then
    runs `body`. POSIX only — it is launched by shebang, as Siril is by path."""
    import sys

    exe = tmp_path / "fake-siril"
    exe.write_text(f"#!{sys.executable}\nimport sys, time\nsys.stdin.read()\n"
                   + body, encoding="utf-8")
    exe.chmod(0o755)
    return str(exe)


_POSIX_ONLY = pytest.mark.skipif(
    __import__("sys").platform == "win32", reason="fake siril is a shebang script")


@_POSIX_ONLY
def test_streaming_echoes_every_siril_line_with_stage_markers_in_place(tmp_path):
    siril = _fake_siril(tmp_path, (
        "print('log: Running command: register', flush=True)\n"
        "print('log: 12 frames registered', flush=True)\n"
        "print('log: Running command: stack', flush=True)\n"
        "print('progress: 50%', flush=True)\n"))
    out: list[str] = []
    log = tmp_path / "run.log"
    rc, errors = run_siril(siril, tmp_path, "stack\n", log, 60,
                           on_line=out.append, on_raw=out.append)
    assert rc == 0 and errors == []

    raw = ["log: Running command: register", "log: 12 frames registered",
           "log: Running command: stack", "progress: 50%"]
    # Everything Siril said, in order, and identical to what the log holds.
    assert [x for x in out if x in raw] == raw
    assert log.read_text().splitlines() == raw
    # Each stage's marker lands ahead of that stage's own output, so the phases
    # can be found in a long scroll — and nothing is announced twice.
    markers = [x for x in out if x.startswith("  [") and "done" not in x]
    assert [m.split("] ")[1] for m in markers if "starting" not in m] == [
        "register", "stack"]
    assert out.index(markers[-1]) < out.index("log: Running command: stack")
    assert out[-1].endswith("done")


@_POSIX_ONLY
def test_without_streaming_the_terminal_gets_the_heartbeat_and_nothing_else(
        tmp_path):
    siril = _fake_siril(tmp_path, (
        "print('log: Running command: stack', flush=True)\n"
        "print('log: integrating', flush=True)\n"
        "time.sleep(1.5)\n"))
    out: list[str] = []
    log = tmp_path / "run.log"
    rc, _ = run_siril(siril, tmp_path, "stack\n", log, 60, on_line=out.append)
    assert rc == 0
    assert any(x.endswith("] stack") for x in out)
    assert not any("integrating" in x for x in out)
    assert "log: integrating" in log.read_text()      # the log is still complete


# ── frame-selection filters (#174) ───────────────────────────────────────────

from m110 import stacking as _stk                     # noqa: E402


def _filter_survey(depth, filt="IRCUT", n=None):
    return Survey(n_frames=n or depth, exposures={10.0: n or depth},
                  filters={filt: n or depth}, naxis1=1080, naxis2=1920,
                  depth_median=depth, depth_min=depth)


@pytest.mark.parametrize("depth,filt,want", [
    (80, "IRCUT", None),
    (300, "IRCUT", {"roundness": 95.0, "fwhm": 98.0, "star_count": 95.0, "bg": 98.0}),
    (800, "LP", {"roundness": 95.0, "fwhm": 95.0, "star_count": 95.0, "bg": 95.0}),
    (3000, "Duo-Band", {"roundness": 95.0, "fwhm": 95.0, "star_count": 95.0, "bg": 95.0}),
])
def test_proposal_filters_follow_depth_and_filter(tmp_path, depth, filt, want):
    p = build_proposal(_filter_survey(depth, filt), None, tmp_path)
    assert p.get("filters") == want


def test_mosaic_filters_key_on_depth_not_frame_count(tmp_path):
    # 3000 frames but each patch of sky sits in only 300: the 100–500 tier.
    p = build_proposal(_filter_survey(300, n=3000), None, tmp_path)
    assert p.get("filters")["roundness"] == 95.0


def test_register_command_leaves_off_filters_at_100(tmp_path):
    s = _filter_survey(300, "LP")
    p = build_proposal(s, None, tmp_path)
    _stk.apply_filter_overrides(p, s, Overrides(filter_bkg=100, filter_nbstars=100))
    ssf = build_ssf_apply("lights", p)
    assert "-filter-round=95%" in ssf and "-filter-wfwhm=98%" in ssf
    assert "-filter-bkg" not in ssf and "-filter-nbstars" not in ssf


def test_filter_overrides_layer_in_order(tmp_path):
    s = _filter_survey(300)
    p = build_proposal(s, None, tmp_path)
    _stk.apply_filter_overrides(p, s, Overrides(filter_pct=97, filter_bkg=100))
    assert p.get("filters") == {"roundness": 97, "fwhm": 97, "star_count": 97, "bg": 100}

    p = build_proposal(s, None, tmp_path)
    _stk.apply_filter_overrides(p, s, Overrides(filter_round=90))
    assert p.get("filters")["roundness"] == 90 and p.get("filters")["fwhm"] == 98.0

    p = build_proposal(s, None, tmp_path)
    _stk.apply_filter_overrides(p, s, Overrides(no_filters=True, filter_round=90))
    assert p.get("filters") is None


def test_single_filter_override_turns_filters_on_below_floor(tmp_path):
    s = _filter_survey(60)
    p = build_proposal(s, None, tmp_path)
    assert p.get("filters") is None
    _stk.apply_filter_overrides(p, s, Overrides(filter_round=97))
    assert p.get("filters") == {"roundness": 97, "fwhm": 98.0, "star_count": 95.0, "bg": 98.0}


def test_filters_label():
    assert _stk.filters_label(None) == "off"
    assert _stk.filters_label({"roundness": 92.0, "fwhm": 95.0, "star_count": 100.0,
                               "bg": 100.0}) == "round 92% · wFWHM 95%"


@pytest.mark.parametrize("label,filt,warns", [
    ("No Filter (Broadband)", "LP", True),
    ("LP (Narrowband)", "LP", False),
    ("LP (Narrowband)", "IRCUT", True),
    ("Astro filter (UV/IR)", "Duo-Band", True),
    ("Dual-Band", "Duo-Band", False),
    ("Dual-Band", "UNKNOWN", False),
])
def test_check_preset_flags_label_mismatch(label, filt, warns):
    p = Proposal()
    _stk.check_preset({"filter": label}, _filter_survey(50, filt), p)
    assert bool(p.warnings) is warns


# --------------------------------------------------------------------------
# zero-valued overrides — 0 is a value the user typed, not "not given" (#193)
# --------------------------------------------------------------------------


def _mosaic_dir(tmp_path):
    """Two tiles well apart, so the surveyor calls it a mosaic (feather 30)."""
    d = tmp_path / "siril"
    for tile, ra in enumerate((300.0, 300.05)):
        for i in range(4):
            _sub(d / "lights" / f"T{tile}_{i}.fit", OBJECT="NGC 7000",
                 RA=ra, DEC=44.0, **_GEOM)
    return d


def test_mosaic_proposes_feathering_by_default(tmp_path):
    plan = build_plan(_mosaic_dir(tmp_path), deep_measure=False)
    assert plan.survey.is_mosaic
    assert plan.proposal.get("feather") == 30
    assert "-feather=30" in plan.stack_ssf


def test_feather_override_reaches_the_stack_script(tmp_path):
    plan = build_plan(_mosaic_dir(tmp_path), Overrides(feather=10), deep_measure=False)
    assert "-feather=10" in plan.stack_ssf


def test_feather_zero_turns_feathering_off_and_warns_on_a_mosaic(tmp_path):
    plan = build_plan(_mosaic_dir(tmp_path), Overrides(feather=0), deep_measure=False)
    assert plan.proposal.get("feather") is None
    assert "-feather" not in plan.stack_ssf
    assert "disabled" in plan.proposal.settings["feather"].why
    assert any("Feathering is off on a mosaic" in w for w in plan.proposal.warnings)


def test_drizzle_zero_means_no_drizzle_not_scale_zero(tmp_path):
    d = _mosaic_dir(tmp_path)
    zero = build_plan(d, Overrides(drizzle=0), deep_measure=False)
    off = build_plan(d, Overrides(no_drizzle=True), deep_measure=False)
    assert zero.proposal.get("drizzle") is False
    assert zero.proposal.get("drizzle_scale") == 1.0
    assert zero.proposal.get("debayer") is True
    assert "-drizzle" not in zero.register_ssf
    assert zero.register_ssf == off.register_ssf
    assert zero.stack_ssf == off.stack_ssf


@pytest.mark.parametrize("ov", [Overrides(drizzle=-1.0), Overrides(feather=-5)])
def test_negative_drizzle_or_feather_is_refused(tmp_path, ov):
    with pytest.raises(StackingError, match="negative"):
        build_plan(_mosaic_dir(tmp_path), ov, deep_measure=False)



# ── per-subset calibration (#203): a Seestar's app subs + its N.I.N.A. subs ────

S50 = "S50_abcd1234"


def _app_sub(path, **cards):
    """A Seestar-app sub: dark-subtracted on the telescope (per-unit TELESCOP)."""
    return _sub(path, TELESCOP=S50, CREATOR="ZWO Seestar S50", GAIN=80, XBINNING=1,
                CCD_TEMP=12.0, FILTER="IRCUT", OBJECT="M 74", **cards)


def _nina_sub(path, **cards):
    """The same S50 driven by N.I.N.A.: not dark-subtracted, FILTER 'IR'."""
    return _sub(path, TELESCOP="S50 Prime", SWCREATE="PI N Stars (N.I.N.A. 3.3)",
                INSTRUME=f"Seestar {S50} Telephoto Camera", IMAGETYP="LIGHT",
                GAIN=80, XBINNING=1, CCD_TEMP=12.0, FILTER="IR", OBJECT="M 74",
                **cards)


def test_app_and_nina_subs_are_calibrated_per_subset_then_merged(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CALIBRATION_DIR", tmp_path / "Calibration")
    d = tmp_path / "siril"
    # names interleave the two populations: lights order a(app) b(nina) c(app) d(nina)
    _app_sub(d / "lights" / "a.fits", EXPTIME=20.0)
    _nina_sub(d / "lights" / "b.fits", EXPTIME=30.0)
    _app_sub(d / "lights" / "c.fits", EXPTIME=20.0)
    _nina_sub(d / "lights" / "d.fits", EXPTIME=30.0)
    lib = config.calibration_dir(S50, "darks")
    raws = [_sub(lib / f"r{i}.fits", IMAGETYP="DARK", EXPTIME=30.0, GAIN=80,
                 XBINNING=1, CCD_TEMP=11.0, DATE_OBS="2026-11-07T12:00:00")
            for i in range(3)]
    plan = build_plan(d, Overrides(), deep_measure=False)
    p = plan.proposal
    assert p.get("calibration") is None
    subs = p.get("calibration_subsets")
    assert [(sb["label"], sb["positions"]) for sb in subs] == [
        ("2 × 20 s, dark-subtracted on the telescope", [1, 3]),
        ("2 × 30 s", [2, 4])]
    assert subs[0]["calibration"] is None                 # never darked again
    assert subs[1]["calibration"] == {"darks": [str(r.resolve()) for r in raws]}
    lines = plan.solve_ssf.splitlines()
    assert "stack cal_darks_2_ rej 3 3 -nonorm -out=master_darks_2.fit" in lines
    assert [l for l in lines if l.startswith(("unselect", "select", "calibrate", "merge"))] == [
        "unselect lights_ 1 4", "select lights_ 1 1", "select lights_ 3 3",
        "calibrate lights_ -prefix=pp1_ -debayer",
        "unselect lights_ 1 4", "select lights_ 2 2", "select lights_ 4 4",
        'calibrate lights_ "-dark=master_darks_2.fit" -cc=dark -cfa -prefix=pp2_ -debayer',
        "merge pp1_lights_ pp2_lights_ pp_lights_"]
    # the merged sequence is subset-ordered: its 2nd frame is lights' 3rd (c.fits)
    order = stacking.seq_order(p, 4)
    assert order == [1, 3, 2, 4]
    assert stacking._to_lights_positions([2, 4], order) == [3, 4]
    # the run step stages the set under the subset's suffix
    assert stacking.stage_calibration_sets(d, subs[1]["calibration"], "_2") == ["darks"]
    assert len(list((d / "process" / "cal_darks_2").iterdir())) == 3


def test_a_dropped_frame_is_left_out_of_its_subset(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CALIBRATION_DIR", tmp_path / "Calibration")
    d = tmp_path / "siril"
    _app_sub(d / "lights" / "a.fits", EXPTIME=20.0, DATE_OBS="2026-10-18T03:00:00")
    _app_sub(d / "lights" / "b.fits", EXPTIME=20.0, DATE_OBS="2026-10-19T03:00:00")
    _nina_sub(d / "lights" / "c.fits", EXPTIME=30.0, DATE_OBS="2026-11-07T03:00:00")
    plan = build_plan(d, Overrides(exclude_night=["2026-10-19"]), deep_measure=False)
    # both subsets come out uncalibrated (no library) → one calibration, no split
    assert plan.proposal.get("calibration_subsets") is None
    lib = config.calibration_dir(S50, "darks")
    for i in range(2):
        _sub(lib / f"r{i}.fits", IMAGETYP="DARK", EXPTIME=30.0, GAIN=80, XBINNING=1,
             CCD_TEMP=12.0, DATE_OBS="2026-11-07T12:00:00")
    plan = build_plan(d, Overrides(exclude_night=["2026-10-19"]), deep_measure=False)
    subs = plan.proposal.get("calibration_subsets")
    assert [sb["positions"] for sb in subs] == [[1], [3]]
    assert not any(l.startswith("unselect lights_ 2 2")
                   for l in plan.solve_ssf.splitlines())   # selection via `select`


def test_a_nina_seestar_ir_is_the_apps_ircut():
    from m110 import capture_profiles
    h = {"SWCREATE": "N.I.N.A. 3.3", "INSTRUME": f"Seestar {S50} Telephoto Camera",
         "FILTER": "IR"}
    assert capture_profiles.filter_name(h) == "IRCUT"
    assert capture_profiles.filter_name(dict(h, FILTER="LP")) == "LP"
    # another camera's IR filter is an IR filter
    assert capture_profiles.filter_name(dict(h, INSTRUME="ZWO ASI2600MC")) == "IR"
