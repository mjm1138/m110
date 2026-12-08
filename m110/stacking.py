"""Headless Siril stacking, using the Naztronomy method — the ``m110-stack`` CLI.

Reproduces the command sequence of Naztronomy-Smart_Telescope_PP.py through
``siril-cli`` so a stack can be run, scripted and repeated without the GUI, plus
a few settings Naztronomy's GUI does not expose (rejection algorithm chosen by
depth, overlap normalisation for mosaics, noise weighting for mixed exposures,
FITS compression on the intermediates).

Nothing here reimplements an algorithm — every step is a stock Siril 1.4
command. Only the orchestration and the settings *choice* live in Python.

**This is where M110 stopped being purely prepare-and-guide.** Everything else
in the app arranges a sandbox and hands the user to their tool; this module
drives `siril-cli` itself, because a multi-hour stack is exactly the job a human
should not have to sit through. The guide posture survives where it matters:
two-phase by design, so measuring and proposing is read-only and `run_stack` is
reached only after a human has agreed to the settings.

    m110-stack <dir>            # measure + propose (read-only)
    m110-stack <dir> --json     # same, machine-readable
    m110-stack <dir> --run      # execute

<dir> may be an M110 Siril sandbox (containing lights/ and presets/), a folder
containing lights/, or a folder of .fit subs directly.

Qt-free, like every engine module. **astropy is imported lazily** (`_fits()`):
the assistant package reads this module's pure half, and importing astropy at
module scope would break the assistant's no-astropy-at-import budget.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field, asdict, fields
from pathlib import Path

import numpy as np

from . import calibration, capture_profiles, config, devices, launch, roundtrip, siril as siril_mod

PRESET_NAME = siril_mod.PRESET_NAME


class StackingError(Exception):
    """Anything that should stop a stack with a message the user can act on.

    The original script `sys.exit()`d at these points. An engine module raises so
    the CLI can turn it into an exit code and the assistant can turn it into a
    tool refusal, rather than killing whichever process imported us.
    """


def _fits():
    """astropy.io.fits, imported on first use — see the module docstring."""
    from astropy.io import fits
    return fits

# The four frame-selection filters. Their thresholds come from
# `siril.filter_quality_for` — the one table prep's preset and this stacker share
# (#174) — keyed here on coverage depth rather than total frames, like drizzle.
FILTER_KEYS = siril_mod.FILTER_KEYS
# (Overrides field, filter key) for the per-filter command-line overrides.
_FILTER_OVERRIDES = (("filter_round", "roundness"), ("filter_wfwhm", "fwhm"),
                     ("filter_bkg", "bg"), ("filter_nbstars", "star_count"))


# --------------------------------------------------------------------------
# discovery
# --------------------------------------------------------------------------


def find_siril() -> str | None:
    """Path to a scriptable Siril binary, or None.

    Goes through `launch.find_app("siril")` so the user's Preferences override
    (`external_app_paths`) and the per-platform standard locations are honoured
    once, in one place. That resolver returns the **GUI** binary, so we then
    prefer a `siril-cli` sitting beside it: Siril 1.4 ships both in the same
    directory, and the CLI is the one built for `-s`.
    """
    found = launch.find_app("siril")
    if found:
        cli = Path(found).with_name("siril-cli")
        if os.access(cli, os.X_OK):
            return str(cli)
        return found
    return shutil.which("siril-cli")


def require_siril() -> str:
    """`find_siril` or a `StackingError` naming the fix."""
    found = find_siril()
    if not found:
        raise StackingError(
            "Siril was not found. Install it from https://siril.org, or set its "
            "location in M110 › Settings › Tools."
        )
    return found


def gaia_catalogue(siril: str) -> Path | None:
    """Local Gaia astrometry catalogue, or None. Mosaics do not assemble without it."""
    try:
        out = subprocess.run(
            [siril, "-d", "/tmp", "-s", "-"],
            input="requires 1.2.0\nget core.catalogue_gaia_astro\n",
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            env=launch._child_env(),
        ).stdout
    except (subprocess.SubprocessError, OSError):
        return None
    for line in out.splitlines():
        if "catalogue_gaia_astro" in line and "=" in line:
            p = Path(line.split("=", 1)[1].strip())
            return p if p.is_file() else None
    return None


def resolve_layout(root: Path) -> tuple[Path, Path]:
    """(working_dir, lights_dir). Siril's cwd must be the parent of lights/.

    Accepts an M110 sandbox or per-filter job dir (both contain `lights/`), a
    bare `lights/`, or a loose folder of subs — so the CLI works on a directory
    that was never in a store.
    """
    root = root.resolve()
    if (root / "lights").is_dir():
        return root, root / "lights"
    if root.name == "lights":
        return root.parent, root
    if any(p for p in root.iterdir()
           if p.is_file() and config.is_fits_file(p.name)):
        return root.parent, root
    raise StackingError(f"No lights/ folder and no FITS frames under {root}")


def resolve_input(spec) -> Path:
    """A directory, or a capture-folder name in the store.

    Taking a bare name (`m110-stack "NGC 6543"`) is not sugar — it is what lets the
    assistant hand the user a runnable command without putting an absolute path,
    and therefore their home directory, into a model's context.
    """
    p = Path(spec)
    if p.exists():
        return p
    parts = p.parts
    if len(parts) == 1:
        for candidate in (config.siril_dir(parts[0]), config.target_dir(parts[0])):
            if candidate.is_dir():
                return candidate
    elif len(parts) == 2:
        # "<target>/<FILTER>" — a per-filter job in a split sandbox. Mixed-filter
        # targets stack once per filter, so this is the only way to name one of
        # them without an absolute path.
        job = config.siril_job_dir(parts[0], parts[1])
        if job.is_dir():
            return job
    raise StackingError(
        f"{spec!r} is neither a directory nor a capture folder (or "
        "'<folder>/<FILTER>' job) in the store."
    )


def target_for(working: Path) -> str | None:
    """The capture target a working dir belongs to, or None if it is outside the
    store. `Images/<target>/siril[/<FILTER>]` — walk up to the child of Images/."""
    try:
        rel = working.resolve().relative_to(config.IMAGES_DIR.resolve())
    except (ValueError, OSError):
        return None
    return rel.parts[0] if rel.parts else None


# --------------------------------------------------------------------------
# measurement
# --------------------------------------------------------------------------


@dataclass
class Survey:
    n_frames: int = 0
    object_name: str = ""
    exposures: dict = field(default_factory=dict)
    filters: dict = field(default_factory=dict)
    nights: dict = field(default_factory=dict)   # date -> {frames, exposures}
    gains: dict = field(default_factory=dict)
    temps: list = field(default_factory=list)
    fov_w: float = 0.0
    fov_h: float = 0.0
    naxis1: int = 0
    naxis2: int = 0
    plate_scale: float = 0.0
    depth_median: int = 0
    depth_min: int = 0
    is_mosaic: bool = False
    span_w: float = 0.0
    span_h: float = 0.0
    integration_min: float = 0.0
    fwhm_by_exposure: dict = field(default_factory=dict)
    stray_pointings: int = 0
    _ra: object = None
    _dec: object = None
    _files_by_exp: dict = field(default_factory=dict)

    def public(self) -> dict:
        d = asdict(self)
        return {k: v for k, v in d.items() if not k.startswith("_")}


@dataclass
class Frame:
    """One light frame's metadata, in the order Siril's `link` will see them."""
    name: str
    exposure: float | None = None
    filter: str = "UNKNOWN"
    gain: int | None = None
    temp: float | None = None
    date: str = ""
    ra: float | None = None
    dec: float | None = None
    binning: int | None = None      # XBINNING — calibration masters are per binning
    # dark-subtracted before it was saved (the capture path decides —
    # capture_profiles.darks_applied); None when the header was unreadable
    darks_applied: bool | None = None
    bayerpat: str | None = None     # BAYERPAT, upper-case — calibration's grid check


def read_frames(lights: Path | list[Path]) -> tuple[list[Frame], dict]:
    """Every frame's metadata plus the shared geometry, read once.

    Separate from summarising so a subset can be re-summarised without touching
    the disk again — which is what makes --only-exposure / --exclude-night cheap
    and, more importantly, makes the *proposal* reflect the filtered set rather
    than the folder.
    """
    fits = _fits()
    if isinstance(lights, list):              # a split filter's subsets, by name
        files = sorted(lights, key=lambda p: p.name)
    else:
        files = sorted(p for p in lights.iterdir()
                       if p.is_file() and config.is_fits_file(p.name))
    if not files:
        raise StackingError(f"No .fit/.fits frames in {lights}")

    frames: list[Frame] = []
    geom: dict = {}
    for p in files:
        try:
            h = fits.getheader(p)
        except OSError:
            frames.append(Frame(name=p.name))
            continue
        exp = h.get("EXPTIME") or h.get("EXPOSURE")
        # Sensor temperature: CCD-TEMP is the convention; the DwarfLab Draco
        # writes DET-TEMP on its lights.
        temp = h.get("CCD-TEMP")
        if temp is None:
            temp = h.get("DET-TEMP")
        frames.append(Frame(
            name=p.name,
            exposure=float(exp) if exp is not None else None,
            filter=capture_profiles.filter_name(h) or "UNKNOWN",
            gain=int(h["GAIN"]) if h.get("GAIN") is not None else None,
            temp=float(temp) if temp is not None else None,
            date=str(h.get("DATE-OBS") or "")[:10],
            ra=float(h["RA"]) if h.get("RA") is not None else None,
            dec=float(h["DEC"]) if h.get("DEC") is not None else None,
            binning=int(h["XBINNING"]) if h.get("XBINNING") is not None else None,
            darks_applied=capture_profiles.darks_applied(h),
            bayerpat=(str(h.get("BAYERPAT")).strip().upper() or None)
                     if h.get("BAYERPAT") not in (None, "") else None,
        ))
        if not geom:
            geom = {"naxis1": h.get("NAXIS1"), "naxis2": h.get("NAXIS2"),
                    "xpixsz": h.get("XPIXSZ"), "focal": h.get("FOCALLEN"),
                    "object": str(h.get("OBJECT", "")).strip(),
                    "telescop": str(h.get("TELESCOP", "")).strip(),
                    **capture_profiles.facts(h)}
    return frames, geom


def summarize(frames: list[Frame], geom: dict) -> Survey:
    s = Survey(n_frames=len(frames))
    exposures: Counter = Counter()
    filters: Counter = Counter()
    gains: Counter = Counter()
    nights: dict = defaultdict(lambda: {"frames": 0, "exposures": Counter()})
    ras, decs = [], []
    total_exp = 0.0
    s.object_name = geom.get("object", "")
    naxis1, naxis2 = geom.get("naxis1"), geom.get("naxis2")
    xpixsz, focal = geom.get("xpixsz"), geom.get("focal")

    for fr in frames:
        if fr.exposure is not None:
            exposures[fr.exposure] += 1
            total_exp += fr.exposure
            s._files_by_exp.setdefault(fr.exposure, []).append(fr.name)
        filters[fr.filter] += 1
        if fr.gain is not None:
            gains[fr.gain] += 1
        if fr.temp is not None:
            s.temps.append(fr.temp)
        if fr.date:
            nights[fr.date]["frames"] += 1
            if fr.exposure is not None:
                nights[fr.date]["exposures"][fr.exposure] += 1
        if fr.ra is not None and fr.dec is not None:
            ras.append(fr.ra)
            decs.append(fr.dec)

    s.exposures = dict(sorted(exposures.items()))
    s.filters = dict(filters)
    s.gains = dict(gains)
    s.integration_min = total_exp / 60.0
    s.nights = {
        d: {"frames": v["frames"], "exposures": dict(sorted(v["exposures"].items()))}
        for d, v in sorted(nights.items())
    }

    if xpixsz and focal:
        s.plate_scale = float(xpixsz) / float(focal) * 206.265
        if naxis1 and naxis2:
            s.naxis1, s.naxis2 = int(naxis1), int(naxis2)
            s.fov_w = naxis1 * s.plate_scale / 3600.0
            s.fov_h = naxis2 * s.plate_scale / 3600.0

    if ras:
        s._ra, s._dec = np.array(ras), np.array(decs)
        s.stray_pointings = _drop_stray_pointings(s)
        cosd = math.cos(math.radians(float(np.mean(s._dec))))
        s.span_w = float(s._ra.max() - s._ra.min()) * cosd + s.fov_w
        s.span_h = float(s._dec.max() - s._dec.min()) + s.fov_h
        s.depth_median, s.depth_min = coverage_depth(s)
        s.is_mosaic = bool(
            s.fov_w and (s.span_w > 1.5 * s.fov_w or s.span_h > 1.5 * s.fov_h)
        )
    else:
        s.depth_median = s.depth_min = s.n_frames
    return s


def _drop_stray_pointings(s: Survey) -> int:
    """Drop pointings too far from the bulk to be real, and report how many.

    One frame with a junk RA/Dec poisons every geometry number downstream. Seen
    on a real 744-frame LP set: a single frame carrying DEC -90 (the south
    celestial pole, against a target at +69) stretched the sky span from ~1
    degree to ~105, which flipped `is_mosaic` on, projected a 76-gigapixel canvas
    and an 86 GB scratch, and would have proposed mosaic settings — feathering
    and a giant `-framing=max` canvas — for a single-target stack.

    The cut has to survive a **real** mosaic, whose pointings are genuinely
    spread out. What separates the two is not distance from centre but company:
    a mosaic tile is built to overlap its neighbours, so the bulk of pointings
    sits within a few fields of the median, while a junk header sits alone at an
    absurd separation. So the threshold is scaled off the bulk's own spread (p90
    of the separations), with a field-sized floor for the common case where every
    frame is on the same spot and p90 is ~0.

    Geometry only: the frames themselves are still stacked. Nothing here changes
    what goes into the result, only what we believe about where they point.
    """
    if s._ra is None or len(s._ra) < 4:
        return 0
    med_ra, med_dec = float(np.median(s._ra)), float(np.median(s._dec))
    cosd = math.cos(math.radians(med_dec))
    sep = np.hypot((s._ra - med_ra) * cosd, s._dec - med_dec)

    field = max(s.fov_w, s.fov_h) or 1.0
    limit = max(float(np.percentile(sep, 90)) * 3.0, field * 2.0)
    keep = sep <= limit
    dropped = int((~keep).sum())
    if dropped and keep.sum() >= 3:
        s._ra, s._dec = s._ra[keep], s._dec[keep]
        return dropped
    return 0


def select_frames(frames: list[Frame], only_exposure: list[float] | None,
                  exclude_night: list[str] | None,
                  only_night: list[str] | None, *, max_dark_gap: float | None = None,
                  dark_gaps: dict | None = None) -> tuple[list[Frame], list[int]]:
    """(kept frames, 1-based indices to unselect).

    Indices are relative to the FULL sorted file list, because `link` ingests
    every file in lights/ regardless — the selection is applied afterwards with
    `unselect`, and Siril's `calibrate` skips excluded frames by default, so the
    exclusion carries through the rest of the chain.
    """
    kept, dropped = [], []
    for i, fr in enumerate(frames, start=1):
        ok = True
        if only_exposure and (fr.exposure is None or fr.exposure not in only_exposure):
            ok = False
        if only_night and fr.date not in only_night:
            ok = False
        if exclude_night and fr.date in exclude_night:
            ok = False
        if (max_dark_gap is not None and dark_gaps
                and (dark_gaps.get(fr.name) or (None,))[0] is not None
                and dark_gaps[fr.name][0] > max_dark_gap):
            ok = False
        (kept if ok else dropped).append(fr if ok else i)
    return kept, dropped


def as_ranges(indices: list[int]) -> list[tuple[int, int]]:
    """Collapse [1,2,3,7,8] to [(1,3),(7,8)] so the script stays readable."""
    out: list[tuple[int, int]] = []
    for i in sorted(indices):
        if out and i == out[-1][1] + 1:
            out[-1] = (out[-1][0], i)
        else:
            out.append((i, i))
    return out


def measure_fwhm_by_exposure(siril: str, lights: Path, s: Survey,
                             n: int = 5) -> dict[float, float]:
    """Median star FWHM per exposure group, from a sample of raw subs.

    Only worth running when exposures are mixed, and then it is decisive: if the
    longer subs are also the softer ones — more tracking error accumulates in a
    longer sub, and a different night may simply have had worse seeing — then
    weighting by noise actively makes the stack worse, because longer subs have
    the better per-frame SNR and so earn *more* weight for being blurrier.
    Measured on M15: 10s subs median FWHM 3.09, 20s subs 4.85.

    One Siril invocation for the whole sample; process startup dominates
    otherwise.
    """
    if len(s._files_by_exp) < 2:
        return {}
    picks, order = [], []
    for exp, files in sorted(s._files_by_exp.items()):
        step = max(1, len(files) // n)
        sel = files[::step][:n]
        picks += sel
        order += [exp] * len(sel)

    script = "requires 1.4.0\n" + "".join(
        f'load "{f}"\nfindstar\n' for f in picks)
    try:
        out = subprocess.run([siril, "-d", str(lights), "-s", "-"], input=script,
                             capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=600,
                             env=launch._child_env()).stdout
    except (subprocess.SubprocessError, OSError):
        return {}

    vals = [float(m) for m in re.findall(r"FWHM ([0-9.]+)", out)]
    if len(vals) != len(order):
        return {}
    by: dict[float, list[float]] = {}
    for exp, v in zip(order, vals):
        by.setdefault(exp, []).append(v)
    return {e: float(np.median(v)) for e, v in by.items() if v}


def coverage_depth(s: Survey) -> tuple[int, int]:
    """How many frames actually cover a typical point of sky.

    Counts frames whose centre lies within half the *short* axis of the field,
    so every counted frame provably contains the point (a conservative lower
    bound, since frames offset along the long axis also cover it). For a single
    target this is every frame; for a mosaic it is the depth on one patch of
    sky. This — not len(files) — is what drizzle and rejection resolve against.
    """
    if s._ra is None or not s.fov_h:
        return (s.n_frames, s.n_frames)
    cosd = math.cos(math.radians(float(np.mean(s._dec))))
    x, y = s._ra * cosd, s._dec
    r = min(s.fov_w, s.fov_h) / 2.0
    counts = [
        int(np.count_nonzero((x - x[i]) ** 2 + (y - y[i]) ** 2 < r * r))
        for i in range(len(x))
    ]
    return int(np.median(counts)), int(np.min(counts))


# --------------------------------------------------------------------------
# proposal
# --------------------------------------------------------------------------


@dataclass
class Setting:
    value: object
    why: str


@dataclass
class Proposal:
    settings: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)
    canvas: tuple = (0, 0)
    disk_gb: float = 0.0
    disk_gb_compressed: float = 0.0
    free_gb: float = 0.0

    def set(self, key, value, why):
        self.settings[key] = Setting(value, why)

    def get(self, key, default=None):
        s = self.settings.get(key)
        return s.value if s else default


def drizzle_for(depth: int) -> tuple[bool, float, float, str]:
    """Drizzle from coverage depth (workflows/siril_drizzle_guide.md)."""
    if depth < 100:
        return (False, 1.0, 1.0,
                f"only {depth} frames cover a typical point — below the ~100 floor "
                "where drizzle has enough sub-pixel views to converge")
    if depth < 300:
        return (True, 1.5, 1.0, f"{depth}-deep at a point: the safe default")
    if depth < 500:
        return (True, 1.5, 0.75,
                f"{depth}-deep: near-matched pixfrac. 1/scale (0.67) is the geometric ideal but too aggressive on a colour sensor, where red and blue have half green's sample density; 0.75 measured better on all three channels")
    return (True, 2.0, 0.5,
            f"{depth}-deep: aggressive matched pair, worth it only if the seeing "
            "on these nights was genuinely good")


def rejection_for(depth: int) -> tuple[str, str, str]:
    """Rejection algorithm by stack depth. Naztronomy hardcodes Winsorized 3 3."""
    if depth < 10:
        return ("p 0.2 0.1", "percentile clipping",
                f"{depth} frames is too few for a sigma estimate to mean anything")
    return ("w 3 3", "Winsorized sigma",
            f"{depth} frames: the general-purpose choice and Naztronomy's default. "
            "Linear-fit clipping was tried on M15 at this depth and measured no "
            "better, so the extra tier is not worth its complexity")


# Lead of the disk warning `project` emits. It is recomputed whenever the
# projection is, so the stale one has to be identifiable and removed — otherwise
# an overridden proposal carries two contradictory disk warnings.
_DISK_WARNING_LEAD = "-framing=max projects every frame"


def project(s: Survey, p: Proposal, working: Path) -> None:
    """Canvas, scratch size and free space for the settings **currently** in `p`.

    Separate from `build_proposal`, and re-run after any override, because the
    projection is a *function of the settings* rather than of the data alone.
    Computed once up front it silently reported the proposed drizzle's cost for a
    run the user had overridden — so "what if we dropped drizzle?" came back with
    an unchanged 86 GB, which is worse than refusing to answer. Cost scales with
    the square of the drizzle scale, so this is the number most worth being right.

    Idempotent: safe to call repeatedly on the same proposal.
    """
    if not s.plate_scale:
        return
    eff = p.get("drizzle_scale") if p.get("drizzle") else 1.0
    eff = float(eff or 1.0)
    p.canvas = (int(s.span_w * 3600.0 / s.plate_scale * eff),
                int(s.span_h * 3600.0 / s.plate_scale * eff))
    # seqapplyreg -framing=max does NOT write canvas-sized frames: each
    # registered frame keeps its own footprint scaled by drizzle, and the
    # canvas is only assembled at stack time. Measured on the NGC 7000
    # mosaic: 16.9 MB/frame compressed at 1.5x, i.e. 27 GB not 162 GB.
    per_frame = (s.naxis1 * eff) * (s.naxis2 * eff) * 3 * 4 if s.naxis1 else 0
    # Plus the intermediates that live alongside it: the linked CFA sequence
    # and one copy per prefix step (pp_, bkg_pp_), all at native scale.
    steps = 2 + (1 if p.get("bg_extract") else 0)
    intermediates = (s.naxis1 * s.naxis2 * 4 * steps) if s.naxis1 else 0
    p.disk_gb = (per_frame + intermediates) * s.n_frames / 1024**3
    # Measured ~3x for Rice q16-q64 on Seestar registered sequences.
    p.disk_gb_compressed = p.disk_gb / 3.0
    p.free_gb = shutil.disk_usage(working).free / 1024**3

    p.warnings[:] = [w for w in p.warnings if not w.startswith(_DISK_WARNING_LEAD)]
    need = p.disk_gb_compressed if p.get("compress") else p.disk_gb
    if need and need > p.free_gb * 0.8:
        p.warnings.append(
            f"{_DISK_WARNING_LEAD} onto the full {p.canvas[0]}x{p.canvas[1]} "
            f"canvas: ~{need:.0f} GB needed against {p.free_gb:.0f} GB free. Lower "
            "the drizzle scale (cost scales with its square) or stack in parts."
        )


def build_proposal(s: Survey, gaia: Path | None, working: Path,
                   gaia_checked: bool = True) -> Proposal:
    p = Proposal()

    # -- drizzle ---------------------------------------------------------
    driz, scale, pixfrac, why = drizzle_for(s.depth_median)
    p.set("drizzle", driz, why)
    p.set("drizzle_scale", scale, "")
    p.set("pixfrac", pixfrac, "")

    # -- debayer is derived, never a preference --------------------------
    p.set("debayer", not driz,
          "drizzle demosaics as it resamples and needs raw CFA; with drizzle off "
          "nothing else touches the CFA and the stack would come out monochrome")

    # -- rejection -------------------------------------------------------
    rej, rej_name, rej_why = rejection_for(s.depth_median)
    p.set("rejection", rej, f"{rej_name} — {rej_why}")

    # -- weighting -------------------------------------------------------
    if len(s.exposures) > 1:
        f = s.fwhm_by_exposure
        # If the longer subs are also the softer ones, noise weighting rewards
        # them for the wrong reason and drags the stack's resolution down.
        measured = len(f) > 1
        soft = (measured
                and max(f, key=lambda e: e) == max(f, key=lambda e: f[e])
                and max(f.values()) > min(f.values()) * 1.15)
        if not measured:
            # Nothing was measured — either the read-only path skipped it or the
            # Siril probe failed. Do NOT fall through to "comparable sharpness":
            # that asserts a measurement nobody took, and it is the branch that
            # would pick noise weighting. The asymmetry decides the default —
            # noise weighting on a set whose longer subs are softer actively
            # drags resolution down, while wFWHM on a comparably-sharp set merely
            # leaves some SNR on the table.
            p.set("weight", "wfwhm",
                  "exposures are mixed, but their relative sharpness was not "
                  "measured, so this is the safe default rather than a finding. "
                  "Noise weighting may well be better here — measuring is what "
                  "decides it")
            p.warnings.append(
                "Weighting is provisional: comparing sharpness across the mixed "
                "exposures needs a Siril pass that did not run. `m110-stack <dir>` "
                "with no flags measures it and may recommend noise weighting instead."
            )
        elif soft:
            lo, hi = min(f, key=lambda e: f[e]), max(f, key=lambda e: f[e])
            p.set("weight", "wfwhm",
                  f"exposures are mixed AND the longer subs are softer "
                  f"({fmt_exp(hi)} median FWHM {f[hi]:.2f} vs {fmt_exp(lo)} "
                  f"{f[lo]:.2f}). Noise weighting would give those blurrier frames "
                  "more weight for having better per-frame SNR; weight on star "
                  "quality instead")
        else:
            lo, hi = min(f, key=lambda e: f[e]), max(f, key=lambda e: f[e])
            p.set("weight", "noise",
                  f"exposures are mixed and measured comparably sharp "
                  f"({fmt_exp(hi)} median FWHM {f[hi]:.2f} vs {fmt_exp(lo)} "
                  f"{f[lo]:.2f}), so weight on the real SNR difference between "
                  "them rather than star quality")
    else:
        p.set("weight", "wfwhm",
              "single exposure, so weight on star quality — Naztronomy's default")

    # -- normalisation ---------------------------------------------------
    # Off by default even on mosaics. In principle it protects large-scale
    # structure (coefficients from shared sky rather than whole-image statistics),
    # but a frame at the mosaic periphery overlaps only one or two neighbours, so
    # its coefficient is the least constrained in the set and the error chains
    # outward. Measured on NGC 7000: 93% of severe seams sat within ~200px of the
    # footprint edge. It is also the prime suspect for a very slow stack step.
    p.set("overlap_norm", False,
          "whole-image normalisation is better constrained. --overlap-norm "
          "computes coefficients on frame overlaps instead, which protects "
          "large-scale structure but is poorly determined for the sparsely "
          "overlapped frames at a mosaic's edge — where it produced visible "
          "seams on NGC 7000")

    p.set("rgb_equal", False,
          "SPCC is the colour-calibration step in your workflow and does this "
          "properly from a star catalogue; -rgb_equal pre-equalises backgrounds "
          "beforehand and only helps if you were going to skip SPCC")

    # -- background extraction -------------------------------------------
    p.set("bg_extract", True,
          "per-frame linear gradient removal before registration")

    # -- quality filters --------------------------------------------------
    dominant = _dominant_filter(s)
    on, quality = siril_mod.filter_quality_for(s.depth_median, dominant)
    if on:
        p.set("filters", quality,
              f"keep {filters_label(quality)} for a depth of {s.depth_median}. "
              "Each cut drops that share of frames whatever the night was like, and "
              "the four mostly add up. Measured on M1's 767 subs: 95% on all four "
              "beat roundness 92% / wFWHM 95% by 2.7% in core SNR with stars the "
              "same to within 0.3%. Roundness tighter than 95% only costs signal, "
              "and background stays on even with a dual-band filter, because wFWHM "
              "weighting does not see sky brightness")
    else:
        p.set("filters", None,
              f"a depth of {s.depth_median} is too few frames to spare any")

    # -- compression -------------------------------------------------------
    p.set("compress", True,
          "Rice compression on the intermediate sequences — measured ~3x on this "
          "kind of data, which is the difference between a mosaic fitting on disk "
          "and not, and it cuts the I/O on the registered sequence too")
    p.set("compress_quant", 64,
          "quantisation is noise-scaled and lossy: measured deviation from an "
          "uncompressed stack is ~2% of the image noise sigma at q64, ~3% at q16, "
          "while the compression ratio barely moves (2.8x vs 3.2x). Cheap insurance")

    # Feathering is not optional on a mosaic. Without it each frame's
    # contribution ends abruptly at its border, so at the periphery — where only
    # one or two frames cover — any level offset becomes a hard-edged block.
    if s.is_mosaic:
        p.set("feather", 30,
              "mosaic: ramps each frame's contribution down over 30px at its "
              "borders so coverage changes blend instead of stepping. Leaving it "
              "off is what produced visible tiling at the edges of NGC 7000")
    else:
        p.set("feather", None,
              "single target: every frame covers the same sky, so there are no "
              "coverage boundaries to blend")
    p.set("out", "result", "")

    # -- feasibility -------------------------------------------------------
    project(s, p, working)

    # -- warnings ----------------------------------------------------------
    if len(s.exposures) > 1:
        parts = ", ".join(f"{fmt_exp(e)} x{n}" for e, n in s.exposures.items())
        p.warnings.append(
            f"Mixed exposures ({parts}). -norm=addscale brings them to a common "
            "level, but rejection still clips across two brightness populations. "
            "If the result looks wrong, stack each exposure separately and combine."
        )
    if s.stray_pointings:
        n = s.stray_pointings
        p.warnings.append(
            f"{n} frame{'s' if n > 1 else ''} carr{'y' if n > 1 else 'ies'} a "
            "pointing far outside the rest of the set — almost certainly a bad "
            "RA/Dec header rather than a real slew. Ignored when measuring the "
            "sky coverage, because one junk pointing otherwise inflates the span, "
            "reads as a mosaic and projects an absurd canvas. The frames are still "
            "stacked; registration will drop any that genuinely do not overlap."
        )
    if len(s.gains) > 1:
        p.warnings.append(
            f"Mixed gain ({', '.join(str(g) for g in s.gains)}). That changes the "
            "noise model between frames; normalisation does not fully absorb it."
        )
    if s.temps and (max(s.temps) - min(s.temps)) > 15:
        p.warnings.append(
            f"Sensor temperature spans {min(s.temps):.0f}-{max(s.temps):.0f}C "
            "across the set, so dark current differs between frames."
        )
    # Only when we actually looked: "not checked" is not "not found", and telling
    # a user their catalogue is missing when nothing probed for it is worse than
    # silence — it is the kind of confident wrong answer they would act on.
    if gaia is None and gaia_checked:
        p.warnings.append(
            "Local Gaia astrometry catalogue not found. seqplatesolve will fail "
            "offline and Siril falls back to star registration — a mosaic will "
            "NOT assemble."
        )
    return p


def reconcile(p: Proposal) -> None:
    """Resolve settings Siril silently drops when combined.

    ``-weight=noise`` is ignored outright when ``-overlap_norm`` is on ("Weighting
    by noise cannot be used with overlap normalization, ignoring weights") — and
    that is exactly the mosaic + mixed-exposure case where noise weighting was
    wanted. Overlap normalisation is the more valuable of the two on a mosaic, so
    keep it and say plainly what was given up. Verified: wfwhm and nbstars do not
    conflict.
    """
    if p.get("overlap_norm") and p.get("weight") == "noise":
        p.set("weight", "wfwhm",
              "noise weighting is incompatible with overlap normalisation and "
              "Siril would silently ignore it; overlap norm matters more on a "
              "mosaic, so weight on star quality instead")
        p.warnings.append(
            "Noise weighting was wanted here (mixed exposures) but cannot be "
            "combined with overlap normalisation, so wFWHM is used instead. The "
            "exposure-to-exposure SNR difference is then handled by -norm=addscale "
            "alone. To weight by noise, pass --no-overlap-norm and accept weaker "
            "protection of large-scale structure across the mosaic."
        )


def fmt_exp(e: float) -> str:
    return f"{int(e) if e == int(e) else e}s"


def naztronomy_name(hdr, drizzle: bool, scale: float, when, suffix: str = "_og") -> str:
    """Naztronomy's output filename, from the stacked image's own header.

    Mirrors save_image() in Naztronomy-Smart_Telescope_PP.py:
        <OBJECT>_<STACKCNT:03d>x<EXPTIME>sec_<DATE-OBS>[_drizzle-N-Nx]_<now>_og

    Note EXPTIME is whatever Siril wrote for the stack — with mixed exposures
    that is the reference frame's, so the name understates the set. Naztronomy's
    own output has the same property; keeping it keeps the names parseable.
    """
    obj = str(hdr.get("OBJECT", "Unknown")).strip().replace(" ", "_")
    exptime = int(hdr.get("EXPTIME", 0) or 0)
    stackcnt = int(hdr.get("STACKCNT", 0) or 0)
    date_obs = str(hdr.get("DATE-OBS", "") or "")
    try:
        from datetime import datetime as _dt
        date_str = _dt.fromisoformat(date_obs).strftime("%Y-%m-%d")
    except ValueError:
        date_str = when.strftime("%Y-%m-%d")

    name = f"{obj}_{stackcnt:03d}x{exptime}sec_{date_str}"
    if drizzle:
        name += "_drizzle-" + str(round(scale, 2)).replace(".", "-") + "x"
    return name + f"_{when.strftime('%Y-%m-%d_%H%M')}{suffix}"


# --------------------------------------------------------------------------
# preset interop
# --------------------------------------------------------------------------


def load_preset(working: Path) -> dict:
    """The Naztronomy preset M110's own prep wrote, or {}. Read through
    `siril._read_preset` so the two agree on what an unreadable file means."""
    return siril_mod._read_preset(working / "presets" / PRESET_NAME)


def filters_label(f: dict | None) -> str:
    """``round 95% · wFWHM 98% · bkg 98%`` — the filters that cut anything."""
    if not f:
        return "off"
    on = [f"{name} {f[k]:g}%" for k, name in (("roundness", "round"), ("fwhm", "wFWHM"),
                                               ("bg", "bkg"), ("star_count", "stars"))
          if f.get(k, 100) < 100]
    return " · ".join(on) or "off"


def _dominant_filter(s: Survey) -> str:
    return max(s.filters, key=s.filters.get) if s.filters else ""


def apply_filter_overrides(p: Proposal, s: Survey, ov: "Overrides") -> None:
    """--no-filters, then --filter-pct (all four), then the per-filter flags on
    top of whatever is in force — the depth tier's values when filters were off."""
    if ov.no_filters:
        p.set("filters", None, "disabled on the command line")
        return
    if ov.filter_pct is not None:
        p.set("filters", {k: ov.filter_pct for k in FILTER_KEYS},
              f"all four thresholds set to {ov.filter_pct:g}% on the command line")
    single = {k: getattr(ov, name) for name, k in _FILTER_OVERRIDES
              if getattr(ov, name) is not None}
    if single:
        base = p.get("filters") or siril_mod.filter_quality_for(
            s.depth_median, _dominant_filter(s))[1]
        merged = {**base, **single}
        p.set("filters", merged, f"keep {filters_label(merged)} (set on the command line)")


def check_preset(preset: dict, s: Survey, p: Proposal) -> None:
    if not preset:
        return
    declared = str(preset.get("filter", ""))
    if declared and s.filters:
        actual = _dominant_filter(s)
        if actual != "UNKNOWN" and (declared in siril_mod.DUAL_BAND_LABELS) != siril_mod.is_dual_band(actual):
            p.warnings.append(
                f"The M110 preset declares filter '{preset['filter']}' but the "
                f"frames are {actual}. That mislabels the data for SPCC."
            )
    if preset.get("drizzle") and p.get("drizzle") is not None:
        pd, pf = preset.get("drizzle_amount"), preset.get("pixel_fraction")
        if (pd, pf) != (p.get("drizzle_scale"), p.get("pixfrac")):
            p.warnings.append(
                f"The M110 preset asks for drizzle {pd}x / {pf}. Coverage depth of "
                f"{s.depth_median} supports "
                f"{p.get('drizzle_scale')}x / {p.get('pixfrac')}. The preset is "
                "keyed on total frame count, which overstates depth on a mosaic."
            )


# --------------------------------------------------------------------------
# script generation
# --------------------------------------------------------------------------


def seq_names(lights_name: str, p: Proposal) -> tuple[str, str]:
    """(pre-registration sequence, registered sequence) for the chosen settings."""
    seq = f"pp_{lights_name}_"
    if p.get("bg_extract"):
        seq = f"bkg_{seq}"
    return seq, f"r_{seq}"


def find_degenerate(process_dir: Path, reg_seq: str) -> list[int]:
    """1-based positions of registered frames that came out effectively empty.

    seqapplyreg can emit a frame with almost no valid pixels — a sub whose plate
    solution placed it off the common canvas. Whole-image normalisation then dies
    on it ("stats failed for N in seq", "Normalization failed. Check image N+1"),
    taking the whole stack with it after all the expensive work is done.
    Compressed file size is a reliable and very cheap proxy: the empty frame in
    the NGC 7000 run was 1.0 MB against a 17.1 MB median.
    """
    files = sorted(process_dir.glob(f"{reg_seq}*.fit*"))
    if len(files) < 3:
        return []
    sizes = [f.stat().st_size for f in files]
    mid = sorted(sizes)[len(sizes) // 2]
    return [i + 1 for i, s in enumerate(sizes) if s < mid * 0.5]


def clear_scratch(process_dir: Path) -> float:
    """Delete the scratch sequence dir. Returns the GB freed (0.0 if absent).

    Not housekeeping — a correctness fix. Siril will not overwrite a sequence
    file that already exists ("seqfile 'pp_lights_.seq' already exists, not
    overwriting"), and `process/` deliberately survives a failed run, so a
    re-run inherits the *previous* run's derived sequences. `unselect` then
    applies to `lights_` and nothing else: measured on six frames with
    `unselect lights_ 4 6`, the run reports "3 images are selected" and then
    "Sequence found: pp_lights_ 1->6", and every later command sees six.

    So after any failed run, --exclude-night / --only-night / --only-exposure
    silently do nothing while the proposal prints the frame count they *would*
    have produced. A silently wrong stack is far worse than a slow one, and the
    calibrate/background pass this throws away is minutes. `--restack` is the
    documented way to reuse the scratch on purpose, and is the only thing that
    skips this.

    Only ever removes a directory that holds at least one Siril `.seq`. That is
    the containment check on a recursive delete — `<working>/process` is our own
    scratch in a sandbox, but `resolve_layout` also accepts a bare folder of subs,
    where a `process/` sibling could be someone's own work. It is also exactly the
    right *semantic* condition: with no sequence file there is no stale sequence,
    which is the only thing this function exists to clear.
    """
    if not process_dir.is_dir() or not any(process_dir.glob("*.seq")):
        return 0.0
    gb = sum(f.stat().st_size for f in process_dir.rglob("*")
             if f.is_file()) / 1024**3
    shutil.rmtree(process_dir)
    return gb


def _is_foreign_scratch(process_dir: Path) -> bool:
    """Whether `process_dir` exists with something in it but no Siril `.seq` —
    the same containment rule as `clear_scratch`, taken *before* a run, so the
    post-run cleanup never deletes a folder M110 didn't make (R-PROCESSING-1)."""
    if not process_dir.is_dir() or any(process_dir.glob("*.seq")):
        return False
    return any(True for _ in process_dir.iterdir())


def _siril_opt(name: str, path: str) -> str:
    """``"-name=path"`` — the WHOLE token quoted, which is what Siril's tokenizer
    honours. ``-name="path"`` passes the quotes on as part of the file name: Siril
    1.4.5 answers ``"…".[any_allowed_extension] not found`` and the calibrate line
    fails, absolute path or not (verified 2026-11-07, with a space in the path too)."""
    return f'"-{name}={path}"'


def _calibrate_flags(cal: dict, suffix: str = "") -> str:
    """The calibrate options for one calibration (`` "-dark=…" -cc=dark … -cfa``,
    with a leading space), or "" when there is nothing to apply. A raw set's tier
    names the master the prelude builds (`_stage_names`)."""
    ref = {t: (_stage_names(t, suffix)[1] if isinstance(v, list) else v)
           for t, v in (cal or {}).items() if v}
    flags: list[str] = []
    if ref.get("darks"):
        flags += [_siril_opt("dark", ref["darks"]), "-cc=dark"]
    if ref.get("flats"):
        flags += [_siril_opt("flat", ref["flats"]), "-equalize_cfa"]
    if ref.get("biases"):
        flags += [_siril_opt("bias", ref["biases"])]
    if flags:
        flags.append("-cfa")
    return (" " + " ".join(flags)) if flags else ""


def _cal_summary(cal: dict | None) -> str:
    """'dark ✓ (20 raw) · flat — · biase —', or '' when there is no calibration."""
    if not cal:
        return ""
    return " · ".join(f"{t[:-1]} " + _cal_mark(cal.get(t)) for t in calibration.TIERS)


def _cal_mark(v) -> str:
    """How the proposal table shows one tier: ✓ a master, ✓ (n raw) a set, — none."""
    if isinstance(v, list):
        return f"✓ ({len(v)} raw)"
    return "✓" if v else "—"


def build_master_prelude(cal: dict, suffix: str = "") -> list[str]:
    """Siril lines (run in ``process/``) that turn each staged raw set
    (`stage_calibration_sets`) into a master named ``master_<tier>``, the way
    Siril's own OSC preprocessing script does: bias and dark by a plain sigma-
    clipped average (no normalisation); flats calibrated with the bias master when
    there is one, then stacked with multiplicative normalisation. Biases first, so
    the flats can use theirs. Empty when every tier is already a master."""
    L: list[str] = []
    for tier in ("biases", "darks", "flats"):
        frames = cal.get(tier)
        if not isinstance(frames, list):
            continue
        if not L:
            # Siril keeps `setcompress` as a preference across runs, so a previous
            # run's rice setting would save `master_<tier>.fit.fz` — quantised, and
            # not the name calibrate is given. Masters are written plain.
            L += ["# Masters are written uncompressed (setcompress persists in Siril).",
                  "setcompress 0", ""]
        stage, master = _stage_names(tier, suffix)
        L += [f"# Build the master {tier[:-1]} from {len(frames)} raw frames "
              "(matched by exposure/gain/binning and sensor temperature).",
              f"cd {stage}", f"link {stage} -out=..", "cd .."]
        seq = f"{stage}_"
        if tier == "flats":
            bias = cal.get("biases")
            if bias:
                bref = _stage_names("biases", suffix)[1] if isinstance(bias, list) else bias
                L.append(f"calibrate {seq} {_siril_opt('bias', bref)}")
                seq = f"pp_{seq}"
            L += [f"stack {seq} rej 3 3 -norm=mul -out={master}", ""]
        else:
            L += [f"stack {seq} rej 3 3 -nonorm -out={master}", ""]
    return L


def build_ssf_solve(lights_name: str, p: Proposal,
                    unselect: list[int] | None = None) -> str:
    """Phase 1: calibrate, background-extract, plate solve. Stops there.

    Registration used to be the tail of this script, and that is what made a
    partial plate solve able to kill the whole run.

    A partial solve does *not* always abort, and the failure count is not what
    decides it. Three runs, same Siril 1.4.4:

      M27      2312 frames,  76 unsolved (3.3%)  -> finished successfully
      M81/LP    221 frames,  98 unsolved (44%)   -> "Finalizing ... failed"
      M81/LP    114 frames,   1 unsolved (0.9%)  -> "Finalizing ... failed"

    The third is the decisive one: one frame failed out of 114, and it was frame
    #1, the sequence reference — "Reference image was not platesolved, changing
    reference". That line is in both failing logs and in neither passing one. It
    is the *reference frame* failing that finalize does not survive. Siril still
    computes the astrometric registration and writes it into the .seq first, so
    every later command was skipped while a complete, usable registration sat on
    disk.

    Ending the script here means that abort costs nothing, and means this does not
    depend on having the trigger exactly right: the registration is committed to
    the .seq either way, and phase 2 is a separate Siril invocation that reads it
    back. See `build_ssf_apply`.
    """
    seq = f"{lights_name}_"
    L = [
        "# Generated by m110-stack — Naztronomy Smart Telescope method.",
        "# Phase 1 of 3: calibrate, background-extract, plate solve.",
        "requires 1.4.0",
        "",
    ]
    if p.get("job_group"):
        L += [f"# One filter's job folders ({', '.join(p.get('job_group'))}), staged "
              f"together by m110-stack into process/{lights_name}/.",
              f"cd process/{lights_name}",
              "# link, not convert: leaves the CFA intact for the drizzle decision below.",
              f"link {lights_name} -out=..", "cd ..", ""]
    else:
        L += [f"cd {lights_name}",
              "# link, not convert: leaves the CFA intact for the drizzle decision below.",
              f"link {lights_name} -out=../process", "cd ../process", ""]
    subsets = p.get("calibration_subsets") or []
    # Masters from raw calibration sets first — before `unselect` (which names the
    # lights sequence) and before `setcompress`, so a master is never quantised.
    if subsets:
        for k, sub in enumerate(subsets, 1):
            L += build_master_prelude(sub.get("calibration") or {}, f"_{k}")
    else:
        L += build_master_prelude(p.get("calibration") or {})
    if unselect and not subsets:     # subsets select their own frames below
        L.append("# Frame selection: calibrate and everything after skip excluded "
                 "frames.")
        L += [f"unselect {seq} {a} {b}" for a, b in as_ranges(unselect)]
        L.append("")

    if p.get("compress"):
        L += [
            "# Compress the intermediates. The registered sequence is by far the",
            "# biggest thing this pipeline writes; Rice quantisation is noise-scaled.",
            f"setcompress 1 -type=rice {p.get('compress_quant')}",
            "",
        ]

    # Master calibration frames, when the plan found some (see
    # `calibration_for_stack`). Mirrors the Naztronomy script's calibrate line:
    # -cc=dark enables cosmetic correction from the dark, -equalize_cfa evens the
    # CFA channels of the flat, -cfa tells Siril the frames are colour-filter-array.
    # Each option is quoted as a whole token (`_siril_opt`) — a target name can
    # contain spaces.
    debayer = " -debayer" if p.get("debayer") else ""
    L.append("# -debayer because drizzle is off; without it the stack is monochrome."
             if debayer else
             "# No -debayer: drizzle needs raw CFA and demosaics as it resamples.")
    if subsets:
        # Per-subset calibration: frames that need different masters — a Seestar's
        # app subs (dark-subtracted on the telescope) beside its N.I.N.A. subs (not),
        # or two exposures — are each calibrated with their own match, then merged
        # into the sequence everything after expects (`calibration_subsets`).
        n = max(max(sub["positions"]) for sub in subsets)
        n = max([n, *(unselect or [])])
        for k, sub in enumerate(subsets, 1):
            flags = _calibrate_flags(sub.get("calibration") or {}, f"_{k}")
            L += [f"# Subset {k}: {sub['label']} — "
                  + (_cal_summary(sub.get("calibration")) or "no calibration"),
                  f"unselect {seq} 1 {n}"]
            L += [f"select {seq} {a} {b}" for a, b in as_ranges(sub["positions"])]
            L += [f"calibrate {seq}{flags} -prefix=pp{k}_{debayer}", ""]
        L += ["# One sequence again, in subset order (m110-stack maps solve failures "
              "back through it).",
              "merge " + " ".join(f"pp{k}_{seq}" for k in range(1, len(subsets) + 1))
              + f" pp_{seq}", ""]
    else:
        cal = p.get("calibration") or {}
        flags = _calibrate_flags(cal)
        if flags:
            L.append("# Calibrate against the master frames the plan matched "
                     f"({', '.join(t[:-1] for t in calibration.TIERS if cal.get(t))}).")
        L += [f"calibrate {seq}{flags}{debayer}", ""]
    seq = f"pp_{seq}"

    if p.get("bg_extract"):
        L += [f"seqsubsky {seq} 1 -samples=10 -tolerance=2.0", ""]
        seq = f"bkg_{seq}"

    L += [
        "# Plate solve with SIP distortion — this is what lets -framing=max",
        "# assemble a mosaic with no panel sorting and no separate stitch.",
        f"seqplatesolve {seq} -nocache -force -disto=ps_distortion -order=4 -radius=25",
        "",
        "close",
        "",
    ]
    return "\n".join(L)


def build_ssf_apply(lights_name: str, p: Proposal) -> str:
    """Phase 2: apply the registration the solve phase left in the .seq.

    A separate Siril invocation, which is the whole point — see `build_ssf_solve`.
    The sequence is re-read from disk, so this is reached whether phase 1 exited
    clean or aborted on a partial solve.

    `-filter-included` is load-bearing and was missing while the two phases were
    one script: after a partial solve the .seq marks the solved frames as the
    selected ones, and without the flag Siril builds its filter from the quality
    percentiles alone and plans to register frames that have no solution. Measured
    both ways on the M81 sequence: 117 frames with the flag, 206 without. Siril
    does have a fallback, but it runs too late to help — the M27 log shows the
    order plainly, "for a total of images processed of 2157" from the four quality
    filters *first*, then "Some images were not registered, excluding them", then
    "Using selected images filter (2236/2312)". So the percentile thresholds that
    decided which frames were good enough were computed over a population that
    included 76 frames with no solution, and the reference frame is chosen before
    the fallback fires.
    """
    seq, _ = seq_names(lights_name, p)     # the sequence as it is *before* r_
    L = [
        "# Generated by m110-stack — phase 2 of 3: apply registration.",
        "requires 1.4.0",
        "",
        "cd process",
    ]
    if p.get("compress"):
        L += [
            "# Re-stated because this is its own Siril process: the registered",
            "# sequence is by far the biggest thing this pipeline writes.",
            f"setcompress 1 -type=rice {p.get('compress_quant')}",
        ]
    L.append("")

    reg = [f"seqapplyreg {seq}", "-kernel=square", "-framing=max",
           "-filter-included"]
    if p.get("filters"):
        f = p.get("filters")
        # A filter at 100% keeps every frame, so it is left off the command.
        reg += [f"-filter-{flag}={f[k]:g}%"
                for flag, k in (("round", "roundness"), ("wfwhm", "fwhm"),
                                ("bkg", "bg"), ("nbstars", "star_count"))
                if f[k] < 100]
    if p.get("drizzle"):
        reg += ["-drizzle", f"-scale={p.get('drizzle_scale')}",
                f"-pixfrac={p.get('pixfrac')}"]
    L += [" ".join(reg), "", "close", ""]
    return "\n".join(L)


def build_ssf_stack(lights_name: str, p: Proposal, drop: list[int]) -> str:
    """Phase 3: stack the registered sequence, excluding any empty frames.

    Separate from the phases before it so the degenerate-frame check can run in
    between, and so stack settings can be re-tried without repeating registration
    — on a large mosaic the stack is nearly all of the wall clock, but
    registration is still minutes you should not have to pay twice.
    """
    _, seq = seq_names(lights_name, p)
    L = [
        "# Generated by m110-stack — phase 3 of 3: stack.",
        "requires 1.4.0",
        "",
        "cd process",
        "# Deliverable uncompressed, so downstream tools see a plain FITS.",
        "setcompress 0",
        "",
    ]
    if drop:
        L.append("# Empty registered frames: whole-image normalisation dies on "
                 "these.")
        L += [f"unselect {seq} {i} {i}" for i in drop]
        L.append("")

    stack = [f"stack {seq}", f"rej {p.get('rejection')}", "-norm=addscale",
             "-output_norm", "-maximize", "-filter-included", "-32b"]
    if p.get("overlap_norm"):
        stack.append("-overlap_norm")
    if p.get("rgb_equal"):
        stack.append("-rgb_equal")
    if p.get("weight"):
        stack.append(f"-weight={p.get('weight')}")
    if p.get("feather"):
        stack.append(f"-feather={p.get('feather')}")
    stack.append(f"-out=../{p.get('out')}")
    L += [" ".join(stack), "", "close", ""]
    return "\n".join(L)


# --------------------------------------------------------------------------
# plate-solve outcome
# --------------------------------------------------------------------------


# Siril's seqplatesolve names a frame that failed by file name or by index
# (src/algos/astrometry_solver.c, `astrometry_image_hook`):
#
#   "Image bkg_pp_lights_00146 did not solve"           by file name
#   "Image bkg_pp_lights_00146 platesolved but could not be saved"
#   "Image 146: no stars found"                         by 1-based sequence index
#
# For the name form, the frame's 1-based position in the sequence is the
# zero-padded tail of its name, and `link` ingests lights/ in the same sorted
# order `read_frames` walks it, so that number indexes straight into the frame
# list. The name prefix can itself contain digits, hence the lazy \S*? in front:
# only the run of digits immediately before the message can satisfy the pattern.
# The index form is `i + 1` over the same sequence, which Siril numbers from 1,
# so both forms land on the same scale. On a hazy night "no stars found" is most
# of the failures (the M74 run's 26 were 15 of those and 11 "did not solve"), so
# reading only the name form under-reported every bad night (#242).
_FAILED_BY_NAME = re.compile(
    r"Image\s+\S*?(\d+)\s+(?:did not solve|platesolved but could not be saved)")
_FAILED_BY_INDEX = re.compile(r"Image\s+(\d+):\s+no stars found")
_SOLVE_TALLY = re.compile(
    r"(\d+)\s+images successfully platesolved out of\s+(\d+)\s+included")


@dataclass
class SolveOutcome:
    """What phase 1's log says about how many frames actually plate-solved.

    `solved is None` means the log never got as far as saying — the run broke
    somewhere else (a missing catalogue, a failed calibrate) and the exit code is
    the only thing worth reporting. That is a genuinely different situation from
    a solve that partly worked, and conflating them is what produced
    "Registration failed (exit 1)" for a run with 123 perfectly good frames.
    """
    solved: int | None = None
    included: int | None = None
    failed: list[int] = field(default_factory=list)

    @property
    def known(self) -> bool:
        return self.solved is not None and bool(self.included)

    @property
    def complete(self) -> bool:
        return self.known and self.solved >= self.included

    @property
    def fraction(self) -> float:
        return (self.solved / self.included) if self.known else 0.0


def parse_solve_log(text: str) -> SolveOutcome:
    """Read the solve tally and the failed frames out of a Siril log."""
    o = SolveOutcome()
    m = None
    for m in _SOLVE_TALLY.finditer(text):      # last tally wins
        pass
    if m:
        o.solved, o.included = int(m.group(1)), int(m.group(2))
    # Solving runs multi-threaded, so the lines arrive in any order; a frame
    # is one failure however many lines mention it.
    o.failed = sorted({int(n) for rx in (_FAILED_BY_NAME, _FAILED_BY_INDEX)
                       for n in rx.findall(text)})
    return o


def _to_lights_positions(failed: list[int], order: list[int]) -> list[int]:
    """Solve-failure indices of the calibrated sequence → lights-list positions."""
    return [order[i - 1] for i in failed if 0 < i <= len(order)]


def failures_by_night(failed: list[int], frames: list[Frame],
                      excluded: list[int] | None = None) -> dict[str, tuple[int, int]]:
    """night -> (frames that failed to solve, frames offered to the solver).

    Totals count only the frames the solver was actually given, so a night the
    user already dropped with --exclude-night does not appear as a suspiciously
    clean 0-of-0. Indices are 1-based positions in the full sorted lights list,
    the same convention `select_frames` produces.
    """
    skip = set(excluded or ())
    bad = set(failed)
    out: dict[str, list[int]] = {}
    for i, fr in enumerate(frames, start=1):
        if i in skip:
            continue
        night = fr.date or "unknown"
        tally = out.setdefault(night, [0, 0])
        tally[1] += 1
        if i in bad:
            tally[0] += 1
    return {d: (v[0], v[1]) for d, v in sorted(out.items())}


#: A night is only worth offering as an --exclude-night when dropping it removes
#: more failures than it costs good frames — i.e. *more* than half of it failed.
#: Strictly more: an even split is a coin toss, not a bad session.
BAD_NIGHT_FRACTION = 0.5

#: ...and when there is enough of it to be a session rather than a coincidence.
#: Two frames out of two clear any fraction bar trivially; three failures is the
#: least that can distinguish "this night went wrong" from "these frames did".
BAD_NIGHT_MIN_FAILURES = 3


def format_solve_report(o: SolveOutcome, by_night: dict[str, tuple[int, int]],
                        min_solved: float, continuing: bool) -> str:
    """The partial-solve diagnosis, as the text the CLI prints.

    Names the nights because that is the actionable part: solve failures cluster
    by session — bad seeing, cloud, a bumped focuser — far more often than they
    scatter, and a named night is one --exclude-night away from a clean re-run.
    Whether they cluster is itself the diagnosis: concentrated on a night or two
    it is the sky, spread evenly across every night it is the setup, and those
    two want opposite fixes.
    """
    out = [""]
    pct = 100 * o.fraction
    out.append(f"  Plate solving solved {o.solved} of {o.included} frames ({pct:.0f}%).")

    culprits = [d for d, (bad, tot) in by_night.items()
                if tot and bad >= BAD_NIGHT_MIN_FAILURES
                and bad / tot > BAD_NIGHT_FRACTION]
    if len(by_night) > 1:
        out.append("  Failures by night:")
        for d, (bad, tot) in by_night.items():
            share = f"{100 * bad / tot:3.0f}%" if tot else "  - "
            mark = "  <--" if d in culprits else ""
            out.append(f"      {d}   {bad:4d} of {tot:4d}  {share}{mark}")
    # A failure Siril left no per-frame line for cannot be placed on a night.
    # Say so rather than let the table pass for the whole story: advice built on
    # an undercount reads as more optimistic than the run was.
    unplaced = o.included - o.solved - sum(bad for bad, _ in by_night.values())
    if unplaced > 0:
        out.append(f"  {unplaced} failed frame{'s' if unplaced != 1 else ''} "
                   "could not be traced to a night (Siril logged no line naming "
                   f"{'them' if unplaced != 1 else 'it'}).")
    drops = " ".join(f"--exclude-night {d}" for d in culprits)

    if continuing:
        out.append(f"  Continuing with the {o.solved} solved frames; the rest are "
                   "excluded from")
        out.append("  registration and from the stack.")
        if culprits:
            out.append("  To drop the bad night(s) outright instead and re-run:")
            out.append(f"      {drops}")
    else:
        out.append(f"  That is below the {100 * min_solved:.0f}% needed to carry on, "
                   "so nothing was registered or")
        out.append("  stacked.")
        if culprits:
            out.append("  The failures are concentrated, so drop the night(s) and "
                       "re-run:")
            out.append(f"      {drops}")
        else:
            out.append("  The failures are spread across the whole set rather than "
                       "one session, which")
            out.append("  points at the setup rather than the sky — check that the "
                       "local Gaia")
            out.append("  catalogue covers this field, and that the frames' focal "
                       "length and pixel")
            out.append("  size are right.")
        if o.solved:
            out.append(f"  To stack the {o.solved} that did solve, lower the bar: "
                       f"--min-solved {max(1, int(pct))}")
    out.append("")
    return "\n".join(out)


# --------------------------------------------------------------------------
# reporting
# --------------------------------------------------------------------------


def format_report(s: Survey, p: Proposal, siril: str, working: Path,
                  lights: Path) -> str:
    """The human-readable proposal as text. Returns rather than prints: engine
    modules must not write to stdout (the MCP server speaks JSON-RPC there), so
    the CLI owns the printing."""
    out: list[str] = []
    out.append(f"\nSiril     {siril}")
    out.append(f"Working   {working}")
    out.append(f"Lights    {lights}\n")

    out.append("Dataset")
    if s.object_name:
        out.append(f"  object            {s.object_name}")
    out.append(f"  frames            {s.n_frames}   ({s.integration_min:.0f} min raw integration)")
    out.append(f"  exposures         {', '.join(f'{fmt_exp(e)} x{n}' for e, n in s.exposures.items())}")
    out.append(f"  filters           {', '.join(f'{k} x{v}' for k, v in s.filters.items())}")
    if s.gains:
        out.append(f"  gain              {', '.join(f'{g} x{n}' for g, n in s.gains.items())}")
    if s.temps:
        out.append(f"  sensor temp       {min(s.temps):.0f} to {max(s.temps):.0f} C")
    if len(s.nights) > 1:
        out.append(f"  nights            {len(s.nights)}")
        for d, v in s.nights.items():
            exps = ", ".join(f"{fmt_exp(e)} x{n}" for e, n in v["exposures"].items())
            out.append(f"                      {d}  {v['frames']:4d} frames  {exps}")
    if s.plate_scale:
        out.append(f"  plate scale       {s.plate_scale:.2f} arcsec/px")
        out.append(f"  field of view     {s.fov_w:.2f} x {s.fov_h:.2f} deg")
        out.append(f"  sky coverage      {s.span_w:.2f} x {s.span_h:.2f} deg")
    out.append(f"  layout            {'MOSAIC' if s.is_mosaic else 'single target'}")
    out.append(f"  coverage depth    {s.depth_median} frames at a typical point"
          f"{f' (thinnest {s.depth_min})' if s.depth_min != s.depth_median else ''}")

    out.append("\nProposed settings")
    rows = [
        ("drizzle", f"{p.get('drizzle_scale')}x / pixfrac {p.get('pixfrac')}"
                    if p.get("drizzle") else "off (1.0x)"),
        ("debayer", "yes" if p.get("debayer") else "no (drizzle handles CFA)"),
        ("rejection", f"rej {p.get('rejection')}"),
        ("weighting", p.get("weight") or "off"),
        ("overlap norm", "on" if p.get("overlap_norm") else "off"),
        ("feather", f"{p.get('feather')} px" if p.get("feather") else "off"),
        ("rgb_equal", "on" if p.get("rgb_equal") else "off"),
        ("bg extraction", "on" if p.get("bg_extract") else "off"),
        ("quality filters", filters_label(p.get("filters"))),
        ("compression", f"rice q{p.get('compress_quant')}" if p.get("compress") else "off"),
        ("calibration", _cal_summary(p.get("calibration"))
            or ("; ".join(f"{sb['label']}: {_cal_summary(sb['calibration']) or 'none'}"
                          for sb in p.get("calibration_subsets") or []))
            or "off"),
    ]
    for k, v in rows:
        why = p.settings[{"overlap norm": "overlap_norm", "bg extraction": "bg_extract",
                          "quality filters": "filters", "weighting": "weight",
                          "compression": "compress"}.get(k, k)].why
        out.append(f"  {k:17} {v}")
        if why:
            for line in wrap(why, 68):
                out.append(f"  {'':17} {line}")

    if p.canvas[0]:
        out.append(f"\nProjection")
        out.append(f"  canvas            {p.canvas[0]} x {p.canvas[1]} px")
        if p.get("compress"):
            out.append(f"  peak process/     ~{p.disk_gb_compressed:.0f} GB compressed "
                  f"(~{p.disk_gb:.0f} GB uncompressed)")
        else:
            out.append(f"  peak process/     ~{p.disk_gb:.0f} GB")
        out.append(f"  free space        {p.free_gb:.0f} GB")

    if p.warnings:
        out.append("\nWorth knowing")
        for w in p.warnings:
            for i, line in enumerate(wrap(w, 72)):
                out.append(f"  {'!' if i == 0 else ' '} {line}")
    return "\n".join(out)


# Seconds between heartbeat lines at each `-v` count: none, -v, -vv. One step
# further (-vvv) keeps the fastest heartbeat and streams Siril's output as well.
VERBOSITY_HEARTBEATS = (60, 30, 10)


def resolve_verbosity(verbose: int, heartbeat: int | None) -> tuple[int, bool]:
    """(heartbeat seconds, stream Siril's output) for a `-v` count.

    An explicit `--heartbeat` wins over the level's interval — it is the precise
    control, `-v` the memorable one — but never changes whether output streams.
    """
    level = max(0, verbose)
    seconds = (heartbeat if heartbeat is not None
               else VERBOSITY_HEARTBEATS[min(level, len(VERBOSITY_HEARTBEATS) - 1)])
    return seconds, level >= len(VERBOSITY_HEARTBEATS)


def run_siril(siril: str, working: Path, ssf: str, log_path: Path,
              heartbeat: int, on_line=None, on_raw=None) -> tuple[int, list[str]]:
    """Run the script, streaming progress instead of hoarding it until the end.

    Siril's stdout goes to the log line by line as it arrives, and a heartbeat
    reports the current stage with elapsed time. Long steps — a 900-frame stack
    can run for hours — emit nothing on their own, so without the heartbeat
    there is no way to tell "working hard" from "wedged".

    `on_line(str)` receives each heartbeat line. The CLI passes `print`; leaving
    it None makes this silent, which is what lets a caller with its own progress
    surface (or a test) drive the same code.

    `on_raw(str)` receives every line Siril prints, as it is logged (`-vvv`). The
    heartbeat keeps running beside it: full output is no help through a silence,
    and the silences are the reason the heartbeat exists. A stage change is
    announced from the reader, ahead of that stage's own output, so the
    `[mm:ss]` markers stay where the phases actually begin in the scroll.
    """
    import threading
    import time

    t0 = time.monotonic()
    state = {"stage": "starting", "progress": "", "stage_at": t0, "errors": []}
    # What the last heartbeat announced and when. Two threads emit once output
    # streams, so every emission — and the stage it reads — goes under the lock.
    beat = {"stage": None, "at": 0.0}
    lock = threading.Lock()

    def stamp(t):
        return f"{int(t) // 60:3d}:{int(t) % 60:02d}"

    def announce(now):                          # caller holds `lock`
        changed = state["stage"] != beat["stage"]
        line = f"  [{stamp(now - t0)}] {state['stage']}"
        if not changed:
            line += f"  ({stamp(now - state['stage_at'])} in this step)"
        if state["progress"]:
            line += f"  |  {state['progress'][:60]}"
        if on_line:
            on_line(line)
        beat["stage"], beat["at"] = state["stage"], now

    # `_child_env` is not optional: a frozen M110 exports QT_PLUGIN_PATH,
    # QML*_IMPORT_PATH and _MEI* into its children, and Siril's own bundled
    # Python then loads our Qt beside its PyQt6 — two Qt sets in one process,
    # SIGABRT. Same sanitizer the "Process in Siril" launcher uses.
    proc = subprocess.Popen(
        [siril, "-d", str(working), "-s", "-"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, bufsize=1, env=launch._child_env(),
        encoding="utf-8", errors="replace",
    )

    def reader():
        with open(log_path, "w", buffering=1, encoding="utf-8",
                  errors="replace") as log:
            for line in proc.stdout:
                log.write(line)
                s = line.rstrip()
                low = s.lower()
                with lock:
                    if "running command:" in low:
                        state["stage"] = s.split(":")[-1].strip()
                        state["stage_at"] = time.monotonic()
                        state["progress"] = ""
                        if on_raw:
                            announce(state["stage_at"])
                    elif s.startswith("progress:"):
                        state["progress"] = s[len("progress:"):].strip()
                    elif (any(k in low for k in ("error", "failed", "not found"))
                          and "python" not in low):
                        state["errors"].append(s)
                    if on_raw:
                        on_raw(s)

    proc.stdin.write(ssf)
    proc.stdin.close()
    reading = threading.Thread(target=reader, daemon=True)
    reading.start()

    while proc.poll() is None:
        time.sleep(1)
        now = time.monotonic()
        with lock:
            if state["stage"] != beat["stage"] or now - beat["at"] >= heartbeat:
                announce(now)

    proc.wait()
    # Siril has exited, so its pipe is at EOF and this returns at once. Without
    # it the tail of a streamed log could land after "done" — or be lost when
    # the caller reads the log file the instant this returns.
    reading.join(timeout=5)
    if on_line:
        on_line(f"  [{stamp(time.monotonic() - t0)}] done")
    return proc.returncode, state["errors"]


def wrap(text: str, width: int) -> list[str]:
    out, line = [], ""
    for word in text.split():
        if len(line) + len(word) + 1 > width:
            out.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    if line:
        out.append(line)
    return out


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------


@dataclass
class Overrides:
    """Every settings override the CLI exposes, as data.

    `build_plan` takes this rather than an argparse namespace so the assistant
    (which has no argparse) reaches exactly the same proposal path the CLI does.
    Field names match the long flags, so `main` fills it reflectively and the two
    cannot drift.
    """
    drizzle: float | None = None
    pixfrac: float | None = None
    no_drizzle: bool = False
    rejection: str | None = None
    weight: str | None = None
    ov: bool | None = None
    rgb_equal: bool = False
    no_bg_extract: bool = False
    no_filters: bool = False
    filter_pct: float | None = None
    filter_round: float | None = None
    filter_wfwhm: float | None = None
    filter_bkg: float | None = None
    filter_nbstars: float | None = None
    feather: int | None = None
    no_compress: bool = False
    compress_quant: int | None = None
    out: str | None = None
    only_exposure: list | None = None
    only_night: list | None = None
    exclude_night: list | None = None
    no_calibration: bool = False
    max_dark_gap: float | None = None


@dataclass
class StackPlan:
    """A measured dataset plus the settings proposed for it, and the exact Siril
    scripts those settings produce. Read-only: building one writes nothing."""
    survey: Survey
    proposal: Proposal
    working: Path
    lights: Path
    siril: str | None
    solve_ssf: str
    register_ssf: str
    stack_ssf: str
    frames_total: int
    dropped: list
    frames: list = field(default_factory=list)
    group_files: list = field(default_factory=list)   # a split filter's lights, staged at run

    def as_json(self) -> dict:
        """The machine-readable proposal — `--json` and the assistant tool both
        return exactly this, so what a model reads is what the CLI printed."""
        p, s = self.proposal, self.survey
        return {
            "survey": s.public(),
            "settings": {k: v.value for k, v in p.settings.items()},
            "justifications": {k: v.why for k, v in p.settings.items() if v.why},
            "warnings": p.warnings,
            "canvas": list(p.canvas),
            "disk_gb": round(p.disk_gb, 1),
            "disk_gb_compressed": round(p.disk_gb_compressed, 1),
            "free_gb": round(p.free_gb, 1),
            # All three phases, named for what they are. A single "script" key
            # was a half-truth, and so was pairing "register" with "stack": the
            # solve is its own Siril run precisely so a partial plate solve
            # cannot take registration down with it.
            "solve_script": self.solve_ssf,
            "register_script": self.register_ssf,
            "stack_script": self.stack_ssf,
        }


def device_dark_gaps(frames: list[Frame], geom: dict) -> dict:
    """{frame name: (gap °C, AppliedDark)} for frames from a telescope that
    dark-subtracts on the device (calibration.applied_darks, rule v2): each target
    run starts on the library master nearest its starting temperature and switches
    within the device's sticky window as the sensor drifts; a frame's gap is how far
    its own CCD-TEMP sits from the dark in use for it. Empty when the device
    doesn't, or its library holds no darks."""
    if not geom.get("darks_applied"):
        return {}
    device = geom.get("device") or devices.folder_name(geom.get("telescop"))
    masters = [m for m in calibration.library(device).get("darks", []) if not m.raw]
    if not masters:
        return {}
    by_name = {f.name: f for f in frames}
    out: dict = {}
    for run in calibration.split_runs(list(by_name)):
        first = by_name[run[0]]
        used = calibration.applied_darks(
            [(n, by_name[n].temp) for n in run], exptime=first.exposure,
            gain=first.gain, binning=first.binning, masters=masters)
        for n, ad in zip(run, used):
            if ad is not None:
                out[n] = (ad.gap(by_name[n].temp), ad)
    return out


def _dark_gap_warning(kept: list[Frame], gaps: dict) -> str | None:
    over = [(gaps[f.name][0], f) for f in kept
            if f.name in gaps and gaps[f.name][0] is not None
            and gaps[f.name][0] > calibration.DARK_GAP_WARN_C]
    if not over:
        return None
    worst, wf = max(over, key=lambda o: o[0])
    ad = gaps[wf.name][1]
    return (f"{len(over)} of {len(kept)} selected frames were dark-subtracted on the "
            f"telescope with a dark more than {calibration.DARK_GAP_WARN_C:g} °C from "
            f"their own sensor temperature (worst {worst:.1f} °C: "
            f"{ad.master.path.name}, {ad.link}). Their hot pixels are over- or "
            "under-subtracted; --max-dark-gap "
            f"{calibration.DARK_GAP_WARN_C:g} leaves them out.")


def _darks_applied_on_device(working: Path, geom: dict) -> bool:
    """Were these frames already dark-subtracted when saved? Per frame, by capture
    path (capture_profiles): the Seestar app's subs yes, the same S50 under N.I.N.A.
    no. Falls back to the target's sampled subs when the geometry has no header."""
    if geom.get("darks_applied") is not None:
        return bool(geom["darks_applied"])
    target = target_for(working)
    return bool(target and calibration.target_facts(target, sample=3).get("darks_applied"))


def _raw_set_problem(tier: str, files: list[Path], frames: list) -> str | None:
    """Why a job folder's raw calibration frames can't be stacked into ONE master
    for these lights, or None when they can: they must share exposure, gain and
    binning (a dark also the lights' exposure — prep links only matching ones)."""
    facts = [calibration.frame_facts(f) or {} for f in files]
    keys = {(f.get("exptime"), f.get("gain"), f.get("binning")) for f in facts}
    if len(keys) > 1:
        return "mix exposure/gain/binning"
    if tier == "darks" and frames:
        exp = Counter(f.exposure for f in frames).most_common(1)[0][0]
        (dexp, _g, _b), = keys
        if exp is not None and dexp is not None and abs(exp - dexp) > 0.01:
            return f"are {dexp:g} s darks for {exp:g} s lights"
    return None


# A split filter's subsets (siril.job_group) are stacked together from one staged
# folder inside the primary job's scratch — `process/stack_lights/`, hardlinks of
# every member's lights, made by the run step (`stage_group_lights`).
GROUP_LIGHTS = "stack_lights"


def group_files(members: list[Path]) -> list[Path]:
    """Every light of every member job folder, by name (names are unique: they all
    come from the target's one lights/)."""
    out = []
    for m in members:
        out += [p for p in (m / "lights").iterdir()
                if p.is_file() and config.is_fits_file(p.name)]
    return sorted(out, key=lambda p: p.name)


def stage_group_lights(working: Path, files: list[Path]) -> Path:
    """Hardlink (copy across devices) `files` into ``process/stack_lights/`` for the
    solve script. Its own scratch: replaced if a previous run left one."""
    d = working / "process" / GROUP_LIGHTS
    if d.is_dir():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    for f in files:
        try:
            os.link(f, d / f.name)
        except OSError:
            shutil.copyfile(f, d / f.name)
    return d


# Where m110-stack stages a raw calibration set inside process/ and what it calls
# the master it builds from it (tier → (staging dir, master name)).
# The master carries an explicit `.fit` (with `setcompress 0` in the prelude), so
# the name calibrate is given is exactly the file the stack wrote.
_CAL_STAGE = {t: (f"cal_{t}", f"master_{t}.fit") for t in calibration.TIERS}


def _stage_names(tier: str, suffix: str = "") -> tuple[str, str]:
    """(staging dir, master file) for one tier; `suffix` tells calibration subsets
    apart (``cal_darks_2`` / ``master_darks_2.fit``)."""
    return f"cal_{tier}{suffix}", f"master_{tier}{suffix}.fit"


def stage_calibration_sets(working: Path, cal: dict | None, suffix: str = "") -> list[str]:
    """Hardlink (copy across devices) every raw set the plan matched into
    ``process/cal_<tier>/`` for the solve script's master prelude. The run half
    only — `build_plan` still writes nothing. Returns the tiers staged. A stale
    ``cal_<tier>/`` (a previous failed run) is replaced: it is this function's own
    scratch, named so nothing else uses it."""
    staged = []
    for tier, val in (cal or {}).items():
        if not isinstance(val, list):
            continue
        d = working / "process" / _stage_names(tier, suffix)[0]
        if d.is_dir():
            shutil.rmtree(d)
        d.mkdir(parents=True)
        for i, src in enumerate(val, 1):
            dst = d / f"{i:05d}_{Path(src).name}"
            try:
                os.link(src, dst)
            except OSError:
                shutil.copyfile(src, dst)
        staged.append(tier)
    return staged


def _subset_label(key: tuple, n: int) -> str:
    applied, exp, gain, binning = key
    bits = [f"{n} × {exp:g} s" if exp is not None else f"{n} frames"]
    if applied:
        bits.append("dark-subtracted on the telescope")
    elif applied is None:
        bits.append("capture path unknown")
    return ", ".join(bits)


def calibration_subsets(working: Path, all_frames: list, kept: list, geom: dict,
                        job_dir_calibration: bool = True
                        ) -> tuple[list[dict] | None, list[str]]:
    """Split the selected frames into the sets that need DIFFERENT calibration, or
    None when one calibration serves them all (the `calibration_for_stack` path).

    A target can hold frames that no single master suits: a Seestar's app subs
    (dark-subtracted on the telescope) beside the same scope's N.I.N.A. subs (not),
    or two exposures. Frames are grouped by (dark-subtracted, exposure, gain,
    binning); each group is matched on its own (`calibration_for_stack`), and groups
    that came out with the same calibration are rejoined. Each subset is
    ``{"label", "calibration", "frames": [names], "positions": [1-based indices in
    the full lights list]}``, in first-frame order. The job folder's own darks/
    flats/biases (processing prep's link, or the user's) are one set for the whole
    folder, so their presence means no split."""
    groups: dict[tuple, list] = {}
    for f in kept:
        key = (f.darks_applied, f.exposure, f.gain, f.binning)   # None = unknown
        groups.setdefault(key, []).append(f)
    if len(groups) <= 1:
        return None, []
    for tier in (calibration.TIERS if job_dir_calibration else ()):
        d = working / tier
        if d.is_dir() and any(x.is_file() and config.is_fits_file(x.name)
                              for x in d.iterdir()):
            return None, []
    pos = {f.name: i for i, f in enumerate(all_frames, start=1)}
    merged: dict[str, dict] = {}
    notes: list[str] = []
    for key, frs in groups.items():
        cal, _why, sub_notes = calibration_for_stack(working, frs, geom,
                                                     job_dir_calibration)
        label = _subset_label(key, len(frs))
        notes += [n.replace("calibration: ", f"calibration [{label}]: ", 1)
                  for n in sub_notes]
        sub = merged.setdefault(json.dumps(cal, sort_keys=True),
                                {"calibration": cal, "frames": [], "labels": []})
        sub["frames"] += [f.name for f in frs]
        sub["labels"].append(label)
    subs = []
    for sub in merged.values():
        names = sorted(sub["frames"], key=pos.__getitem__)
        subs.append({"label": " + ".join(sub["labels"]),
                     "calibration": sub["calibration"], "frames": names,
                     "positions": [pos[n] for n in names]})
    subs.sort(key=lambda sb: sb["positions"][0])
    return subs, notes


def seq_order(p: "Proposal", n_frames: int) -> list[int]:
    """Lights-list position (1-based) of each frame of the calibrated sequence, in
    its order: subset by subset after a per-subset `merge`, else the lights list
    itself. Maps a solve failure's sequence index back to its frame."""
    subsets = p.get("calibration_subsets") or []
    if subsets:
        return [i for sub in subsets for i in sub["positions"]]
    return list(range(1, n_frames + 1))


def calibration_for_stack(working: Path, frames: list, geom: dict,
                          job_dir_calibration: bool = True
                          ) -> tuple[dict | None, str, list[str]]:
    """The calibration per tier `calibrate` should use, as ({tier: source} |
    None, why, notes). A tier's source is either one abs path (a master) or a
    list of abs paths (a raw set, which the run first stacks into a master via
    `stage_calibration_sets` + `build_master_prelude`). Two sources, in order:

    1. **The job folder itself** — `darks/`/`flats/`/`biases/` beside `lights/`,
       which is where processing prep hardlinks the target's own frames or the
       library match. A folder holding exactly ONE FITS is a master (the same
       rule the Naztronomy script applies); several FITS are a raw set, used
       when they match the selected lights (`_raw_set_problem`), else reported
       in `notes` and skipped.
    2. **The device library** — `Calibration/<device>/`, matched on the
       selected frames' exposure/gain/binning and nearest temperature
       (calibration.py); a tier may again be a master or a raw set. Only when
       the job folder has nothing.
    """
    found: dict[str, str] = {}
    notes: list[str] = []
    for tier in (calibration.TIERS if job_dir_calibration else ()):
        d = working / tier
        if not d.is_dir():
            continue
        fs = sorted(f for f in d.iterdir()
                    if f.is_file() and config.is_fits_file(f.name))
        if len(fs) == 1:
            found[tier] = str(fs[0].resolve())
        elif len(fs) > 1:
            why = _raw_set_problem(tier, fs, frames)
            if why:
                notes.append(f"{len(fs)} raw frames in {tier}/ {why}, so no master "
                             "is built from them; stack one in Siril or leave "
                             "calibration off.")
            else:
                found[tier] = [str(f.resolve()) for f in fs]
                notes.append(f"calibration: {len(fs)} raw {tier[:-1]} frames in "
                             f"{tier}/ — a master is built from them first")
    if "darks" in found and _darks_applied_on_device(working, geom):
        notes.append("calibration: a master dark sits beside lights/, but this "
                     "telescope already dark-subtracted the subs — it will be "
                     "subtracted twice; remove it or pass --no-calibration")
    if found:
        return found, ("masters found beside lights/ in the job folder (linked "
                       "there by processing prep)"), notes

    facts = calibration.facts_from_frames([
        {"exptime": f.exposure, "gain": f.gain, "binning": f.binning,
         "temp_c": f.temp, "filter": None if f.filter == "UNKNOWN" else f.filter,
         "telescop": geom.get("telescop") or None,
         "device": geom.get("device"), "darks_applied": f.darks_applied,
         "bayerpat": f.bayerpat}
        for f in frames])
    device = facts.get("device")
    if not device:
        target = target_for(working)
        if target:
            device = calibration.device_for_target(target)
    match = calibration.match_for_facts(facts, device)
    notes.extend(f"calibration: {n}" for n in match.notes)
    if match:
        got = match.files()
        return ({t: (str(ps[0].resolve()) if len(ps) == 1
                     else [str(p.resolve()) for p in ps]) for t, ps in got.items()},
                f"matched from Calibration/{match.device}/ on the selected frames' "
                "exposure, gain and binning (darks: nearest sensor temperature)",
                notes)
    return None, ("no master darks/flats/biases: nothing beside lights/ and no "
                  "library match — Siril will register and stack uncalibrated "
                  "frames"), notes


def build_plan(directory, ov: Overrides | None = None, *, siril: str | None = None,
               deep_measure: bool = True) -> StackPlan:
    """Measure the data and propose settings. **Writes nothing.**

    `deep_measure=False` skips the two enrichments that shell out to Siril — the
    local-Gaia probe and the per-exposure FWHM measurement — so the whole call is
    pure header reads. That is the mode the assistant uses: it keeps a read-only
    tool genuinely read-only, at the cost of two warnings it cannot raise.
    """
    ov = ov or Overrides()
    # 0 is how both overrides say "off"; below that there is no meaning to guess.
    for flag, value in (("--drizzle", ov.drizzle), ("--feather", ov.feather)):
        if value is not None and value < 0:
            raise StackingError(f"{flag} {value:g} is negative; use 0 to turn it off.")
    working, lights = resolve_layout(resolve_input(directory))
    # A job folder of a filter Siril prep split by calibration (a Seestar's app
    # subs beside its N.I.N.A. subs): stack every subset together, in the first
    # member's folder, calibrating each from the library — not from any member's
    # own darks/, which belong to that subset alone.
    members = siril_mod.job_group(working)
    gfiles: list[Path] = []
    if members:
        working, gfiles = members[0].resolve(), group_files(members)
        lights = working / "process" / GROUP_LIGHTS

    all_frames, geom = read_frames(gfiles or lights)
    gaps = device_dark_gaps(all_frames, geom)
    kept, dropped = select_frames(all_frames, ov.only_exposure, ov.exclude_night,
                                  ov.only_night, max_dark_gap=ov.max_dark_gap,
                                  dark_gaps=gaps)
    if not kept:
        raise StackingError("Frame selection excluded everything — nothing to stack.")
    s = summarize(kept, geom)

    gaia = None
    if deep_measure and siril:
        gaia = gaia_catalogue(siril)
        s.fwhm_by_exposure = measure_fwhm_by_exposure(siril, lights, s)
    p = build_proposal(s, gaia, working, gaia_checked=bool(deep_measure and siril))
    if not deep_measure:
        p.warnings.append(
            "Measured from headers only. Two checks that need to run Siril were "
            "skipped: whether the local Gaia catalogue is present (without it a "
            "mosaic will not assemble) and the per-exposure FWHM comparison. Run "
            "`m110-stack <dir>` for those two."
        )
    if dropped:
        p.warnings.append(
            f"Frame selection: stacking {len(kept)} of {len(all_frames)} frames, "
            f"excluding {len(dropped)}. Everything above — depth, drizzle, "
            "weighting, integration — is computed on the selected set."
        )
    check_preset(load_preset(working), s, p)
    gap_warning = _dark_gap_warning(kept, gaps)
    if gap_warning:
        p.warnings.append(gap_warning)

    # ---- apply overrides -------------------------------------------------
    # A numeric 0 is a value the user typed, never "not given": for drizzle and
    # feather it means off. `--drizzle 0` once meant drizzle ON at scale 0, and
    # `--feather 0` was dropped so a mosaic kept its 30px default (#193).
    if ov.drizzle:
        p.set("drizzle", True, "set on the command line")
        p.set("drizzle_scale", ov.drizzle, "")
        p.set("debayer", False, "drizzle is on, so the CFA must stay raw")
    if ov.pixfrac is not None:
        p.set("pixfrac", ov.pixfrac, "")
    if ov.no_drizzle or ov.drizzle == 0:
        p.set("drizzle", False, "disabled on the command line")
        p.set("drizzle_scale", 1.0, "")
        p.set("debayer", True, "drizzle is off, so the CFA must be debayered here")
    if ov.rejection:
        p.set("rejection", ov.rejection, "set on the command line")
    if ov.weight:
        p.set("weight", None if ov.weight == "none" else ov.weight, "set on the command line")
    if ov.ov is not None:
        p.set("overlap_norm", ov.ov, "set on the command line")
    if ov.rgb_equal:
        p.set("rgb_equal", True, "set on the command line")
    if ov.no_bg_extract:
        p.set("bg_extract", False, "disabled on the command line")
    apply_filter_overrides(p, s, ov)
    if ov.feather is not None:
        p.set("feather", ov.feather or None,
              "set on the command line" if ov.feather else "disabled on the command line")
        if not ov.feather and s.is_mosaic:
            p.warnings.append(
                "Feathering is off on a mosaic: each frame's contribution will end "
                "abruptly at its border, which is what produced visible tiling at "
                "the edges of NGC 7000.")
    if ov.no_compress:
        p.set("compress", False, "disabled on the command line")
    if ov.compress_quant is not None:
        p.set("compress_quant", ov.compress_quant, "set on the command line")
    if ov.out:
        p.set("out", ov.out, "")

    # -- calibration masters (after selection: the match is on the frames that
    #    will actually be stacked, so --only-exposure makes a mixed target
    #    calibratable) ------------------------------------------------------
    if ov.no_calibration:
        p.set("calibration", None, "disabled on the command line")
    else:
        subsets, sub_notes = calibration_subsets(working, all_frames, kept, geom,
                                                 job_dir_calibration=not members)
        if subsets and len(subsets) > 1:
            p.set("calibration", None, "per subset (calibration_subsets)")
            p.set("calibration_subsets", subsets,
                  f"{len(subsets)} sets of frames need different calibration "
                  "(a dark-subtracted-on-device mix, or exposures): each is "
                  "calibrated with its own match, then merged before registration")
            p.warnings.extend(sub_notes)
        elif subsets:                       # every group matched the same thing
            p.set("calibration", subsets[0]["calibration"],
                  "the same match for every exposure in the selection")
            p.warnings.extend(sub_notes)
        else:
            cal, why, notes = calibration_for_stack(working, kept, geom,
                                                    job_dir_calibration=not members)
            p.set("calibration", cal, why)
            p.warnings.extend(notes)
    if members:
        p.warnings.append(
            f"Stacking {' + '.join(m.name for m in members)} together: one filter "
            "that Siril prep split into job folders by the calibration each part "
            "needs (for the Naztronomy script). Here each part is calibrated on its "
            "own, then merged before registration.")
        p.set("job_group", [m.name for m in members],
              "one filter, split into job folders by the calibration each subset "
              "needs (Siril prep, for the Naztronomy script); stacked here together")

    # After overrides, so a hand-picked combination is checked too.
    reconcile(p)
    # And re-project: canvas and scratch size follow the *final* drizzle scale,
    # not the one the engine first proposed.
    project(s, p, working)

    return StackPlan(
        survey=s, proposal=p, working=working, lights=lights, siril=siril,
        solve_ssf=build_ssf_solve(lights.name, p, dropped),
        register_ssf=build_ssf_apply(lights.name, p),
        stack_ssf=build_ssf_stack(lights.name, p,
                                  find_degenerate(working / "process",
                                                  seq_names(lights.name, p)[1])),
        frames_total=len(all_frames), dropped=dropped, frames=all_frames,
        group_files=gfiles,
    )


# --------------------------------------------------------------------------
# handoff to a post-processing workflow
# --------------------------------------------------------------------------

# Where a finished stack goes when handed on. Keyed by workflow, so a second
# post-processing tool is one entry. `siril` is deliberately absent: it is the
# stacker at the head of the chain, not a destination.
_HANDOFF_DIRS = {"astrowizard": config.astrowizard_dir}

SIDECAR_SUFFIX = ".src.json"


def handoff_targets() -> list[str]:
    return sorted(_HANDOFF_DIRS)


# HISTORY substrings that mean the data is no longer linear. Deliberately only
# *stretches* — background extraction, plate solving, SPCC, deconvolution and
# denoise all leave the data linear, and treating them as disqualifying would rule
# out perfectly good inputs. Matched against Siril's own HISTORY cards and the
# ones third-party tools write through it (VeraLux, Seti Astro).
_STRETCH_MARKERS = (
    "stretch", "histogram transf", "asinh", "midtone", "hyperbolic",
    "curves", "autostretch",
)


def _is_stretched(history: list[str]) -> bool:
    """Whether a stack's recorded HISTORY shows a stretch has been applied.

    Read from the header rather than guessed from the filename, because the
    filename is a convention and this is a fact the pipeline recorded. On a real
    library `stacks/` holds `_og`, `_denoise` and `_finished` side by side, and
    only the header separates them reliably: `_denoise` sounds like a linear step
    and is not, its HISTORY carrying "VeraLux v1.5.2 Stretch" three entries back.
    """
    low = " | ".join(history).lower()
    return any(m in low for m in _STRETCH_MARKERS)


def _provenance(stack: Path) -> dict:
    """What this stack *is*, from facts the pipeline recorded in its header.

    Deliberately not mtime and not a content hash: ingest and import both copy
    bytes, so mtime is copy time and lies; and hashing a multi-GB stack to answer
    "is this still current?" is expensive for no extra certainty. A stack's own
    `DATE`, `STACKCNT` and `LIVETIME` are written by Siril when it made the file,
    so a re-stack changes them and the staleness is visible for free. Same
    identity-not-timestamp reasoning as the `hero/<slug>.src` sidecar (#17).
    """
    info = {"source": stack.name, "size_bytes": stack.stat().st_size}
    try:
        h = _fits().getheader(stack)
    except (OSError, ValueError):
        return info
    steps = [str(x).strip() for x in h.get("HISTORY", [])]
    if steps:
        info["stretched"] = _is_stretched(steps)
    for card, key in (("DATE", "stacked_at"), ("STACKCNT", "frames"),
                      ("LIVETIME", "integration_sec"), ("OBJECT", "object"),
                      ("FILTER", "filter")):
        v = h.get(card)
        if v is not None:
            info[key] = str(v).strip() if isinstance(v, str) else v
    return info


@dataclass
class HandoffCandidate:
    """One stack that could be handed to a post-processing workflow."""
    path: Path
    tier: str                      # "stacks" | "device-stacks" | "siril"
    size_bytes: int
    frames: int | None = None
    integration_min: float | None = None
    stacked_at: str | None = None
    filter: str | None = None
    already: bool = False          # a file of this name is already handed over
    stretched: bool | None = None  # None = no HISTORY to judge from

    @property
    def name(self) -> str:
        return self.path.name


def _sandbox_stacks(target: str) -> list[Path]:
    """FITS sitting loose in a Siril job dir — a stack that has been made but not
    yet imported. Only the job roots: `lights/`, `process/`, `presets/` and
    `archive/` are inputs, scratch and history, never a fresh deliverable."""
    from m110 import siril as siril_mod

    out: list[Path] = []
    for job in siril_mod.working_dirs(target):
        out += [q for q in job.iterdir()
                if q.is_file() and config.is_fits_file(q.name)]
    return out


def _candidate_paths(target: str) -> list[tuple[str, Path]]:
    """`(tier, path)` for every stack that could be handed over. Directory reads
    only — no headers — so a caller that just needs "are there any?" does not pay
    for provenance it will throw away. That caller is the object detail pane,
    which asks on every render.

    Intermediates are excluded here, through the shared `hints` vocabulary rather
    than a local rule, so a user's edits to it apply. A `starless_` or `starmask_`
    file carries the same STACKCNT and LIVETIME as the stack it came from, so it
    sorts to the very top on merit and is exactly wrong: those are derived layers,
    not the image. Observed on a real NGC 6543 sandbox, where the two most recent
    files were precisely that pair.
    """
    from m110 import hints

    found: list[tuple[str, Path]] = []
    for tier, d in (("stacks", config.stacks_dir(target)),
                    ("device-stacks", config.device_stacks_dir(target))):
        if d.is_dir():
            found += [(tier, q) for q in d.iterdir()
                      if q.is_file() and config.is_fits_file(q.name)]
    found += [("siril", q) for q in _sandbox_stacks(target)]
    return [(tier, q) for tier, q in found if not hints.is_intermediate_name(q.name)]


def has_handoff_candidates(target: str) -> bool:
    """Cheap "is there anything to hand over?" — see `_candidate_paths`."""
    return bool(_candidate_paths(target))


def handoff_candidates(target: str,
                       tool: str = "astrowizard") -> list[HandoffCandidate]:
    """Stacks that could be handed to `tool`, best first. **Reads only.**

    Three tiers, because a finished stack legitimately lives in any of them: the
    managed `stacks/` tier, the device's own in-app stacks, and a fresh result
    still sitting in the Siril sandbox before it has been imported. That last is
    the common case right after a run, and omitting it would mean the handoff
    could not be used until the user had done an import they may not want yet.

    Ordered newest-stacked first, since the stack someone wants to finish is
    almost always the one they just made. Anything whose header cannot be read
    still appears — it may be perfectly good, and hiding it would be worse than
    showing it without its facts.
    """
    dest_fn = _HANDOFF_DIRS.get(tool)
    if dest_fn is None:
        raise StackingError(
            f"Unknown handoff target {tool!r}. Known: {', '.join(handoff_targets())}.")
    dest = dest_fn(target)
    existing = {q.name for q in dest.iterdir()} if dest.is_dir() else set()

    out: list[HandoffCandidate] = []
    for tier, path in _candidate_paths(target):
        prov = _provenance(path)
        live = prov.get("integration_sec")
        out.append(HandoffCandidate(
            path=path, tier=tier, size_bytes=prov.get("size_bytes", 0),
            frames=prov.get("frames"),
            integration_min=round(float(live) / 60.0, 1) if live else None,
            stacked_at=prov.get("stacked_at"), filter=prov.get("filter"),
            already=path.name in existing, stretched=prov.get("stretched"),
        ))
    # Newest first; undated stacks sort last rather than being dropped.
    out.sort(key=lambda c: (c.stacked_at or "", c.size_bytes), reverse=True)
    return out


def apply_handoff(stack: Path, tool: str = "astrowizard") -> Path:
    """Hardlink a finished stack into its post-processing sandbox. **Writes.**

    This is the sanctioned writer for the handoff: it runs in the CLI the user
    invoked, never from the assistant, and the app's future "Send stack to…"
    action calls the same code so there is one implementation of the convention.

    The stack is hardlinked, so a handoff costs no disk; and the sandbox is a
    sibling of `siril/` rather than a subdir because the two artifacts have
    different lifetimes — see `config.SANDBOX_DIRNAMES`.
    """
    stack = Path(stack).resolve()
    dir_fn = _HANDOFF_DIRS.get(tool)
    if dir_fn is None:
        raise StackingError(
            f"Unknown handoff target {tool!r}. Known: {', '.join(handoff_targets())}.")
    target = target_for(stack.parent)
    if not target:
        raise StackingError(
            f"{stack.parent} is not inside the M110 store, so there is no capture "
            "target to hand off to. Stack inside Images/<target>/siril/ instead.")

    dest_dir = dir_fn(target)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / stack.name
    siril_mod._link_or_copy(str(stack), str(dest))
    (dest_dir / (stack.name + SIDECAR_SUFFIX)).write_text(
        json.dumps(_provenance(stack), indent=2), encoding="utf-8")
    return dest


def _printer(line: str) -> None:
    print(line, flush=True)


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Headless Siril stacking, Naztronomy method. "
                    "Measures and proposes by default; --run executes.")
    ap.add_argument("directory", metavar="DIR|TARGET",
                    help="a working directory, or a capture-folder name in the "
                         "M110 store (e.g. \"NGC 6543\")")
    ap.add_argument("--run", action="store_true", help="execute (default: propose only)")
    ap.add_argument("--json", action="store_true", help="machine-readable proposal")
    ap.add_argument("--ssf", type=Path, metavar="PATH",
                    help="write the generated scripts beside PATH, one per phase "
                         "(PATH.solve.ssf, PATH.register.ssf, PATH.stack.ssf). "
                         "They are separate Siril runs by design — concatenating "
                         "them reinstates the partial-solve abort.")
    ap.add_argument("--out", help="working name for the stack (default: result)")
    ap.add_argument("--restack", action="store_true",
                    help="reuse the registered sequence already in process/ and "
                         "run only the stack — for retrying stack settings without "
                         "repeating registration. Pair with --keep-process to "
                         "iterate further. This is the ONLY way process/ is "
                         "reused: any other run clears it first, because Siril "
                         "will not rebuild a sequence file that already exists, "
                         "so a stale one would silently override the frame "
                         "selection.")
    ap.add_argument("--min-solved", type=float, default=25.0, metavar="PCT",
                    help="minimum %% of frames that must plate-solve before the "
                         "run carries on with the ones that did (default 25). "
                         "Solve failures usually cluster on one bad night, and "
                         "the solved subset still stacks; a rate below this is "
                         "more likely a broken setup than a bad night, so the "
                         "run stops and says so.")
    ap.add_argument("--keep-process", action="store_true",
                    help="keep the process/ scratch dir; by default it is removed "
                         "after a successful stack (tens of GB on a mosaic)")
    ap.add_argument("-v", "--verbose", action="count", default=0,
                    help="say more while running. Default: the current stage "
                         "every 60s (steps can be silent for hours). -v: every "
                         "30s. -vv: every 10s. -vvv: every 10s, plus every line "
                         "Siril prints, live — the same text the log gets")
    ap.add_argument("--heartbeat", type=int, default=None, metavar="SEC",
                    help="print the current stage exactly this often, overriding "
                         "the interval -v picks (-vvv still streams Siril's output)")
    ap.add_argument("--handoff", metavar="TOOL", nargs="?", const="astrowizard",
                    help="after a successful stack, hardlink it into that "
                         "workflow's sandbox (Images/<target>/<tool>/) with a "
                         "provenance sidecar, ready to open. Default: astrowizard")
    ap.add_argument("--plain-name", action="store_true",
                    help="keep --out as the final name instead of renaming to "
                         "Naztronomy's <OBJECT>_<N>x<exp>sec_<date>_drizzle-..._og")

    g = ap.add_argument_group("overrides")
    g.add_argument("--only-exposure", type=float, action="append", metavar="SEC",
                   help="stack only frames at this exposure (repeatable)")
    g.add_argument("--only-night", action="append", metavar="YYYY-MM-DD",
                   help="stack only frames from this night (repeatable)")
    g.add_argument("--exclude-night", action="append", metavar="YYYY-MM-DD",
                   help="drop a night, e.g. one with poor seeing (repeatable)")
    g.add_argument("--drizzle", type=float, metavar="SCALE",
                   help="drizzle at this scale (0 = off, same as --no-drizzle)")
    g.add_argument("--pixfrac", type=float)
    g.add_argument("--no-drizzle", action="store_true")
    g.add_argument("--rejection", help='e.g. "w 3 3", "l 5 5", "p 0.2 0.1", "none"')
    g.add_argument("--weight", choices=["noise", "wfwhm", "nbstars", "nbstack", "none"])
    # Both default to None so "not passed" is distinguishable from "passed false".
    g.add_argument("--overlap-norm", dest="ov", action="store_true", default=None)
    g.add_argument("--no-overlap-norm", dest="ov", action="store_false", default=None)
    g.add_argument("--rgb-equal", action="store_true")
    g.add_argument("--no-bg-extract", action="store_true")
    g.add_argument("--no-filters", action="store_true")
    g.add_argument("--filter-pct", type=float, metavar="PCT",
                   help="set all four quality-filter thresholds to PCT (the share "
                        "of frames each keeps; default: tiered by depth and filter)")
    for flag, name in (("round", "roundness"), ("wfwhm", "wFWHM"),
                       ("bkg", "background"), ("nbstars", "star-count")):
        g.add_argument(f"--filter-{flag}", type=float, metavar="PCT",
                       help=f"set only the {name} threshold (100 = off)")
    g.add_argument("--feather", type=int, metavar="PX",
                   help="blend frame borders over PX pixels (0 = off; mosaics default to 30)")
    g.add_argument("--no-compress", action="store_true")
    g.add_argument("--compress-quant", type=int, metavar="Q",
                   help="Rice quantisation 0-256 (default 16; higher = less loss)")
    g.add_argument("--max-dark-gap", type=float, metavar="C",
                   help="drop frames whose sensor temperature drifted more than C "
                        "from the dark the telescope applied on-device (Seestar)")
    g.add_argument("--no-calibration", action="store_true",
                   help="ignore master darks/flats/biases (the job folder's or the "
                        "telescope's Calibration/ library) and stack raw frames")

    e = ap.add_argument_group(
        "engine", "Siril's own stacker (default), or Stackhammer: Siril calibrates "
        "and plate-solves, Stackhammer stacks. Stackhammer's settings are its own "
        "and are set with --set, not with the overrides above.")
    e.add_argument("--engine", choices=["siril", "stackhammer"], default="siril")
    e.add_argument("--set", action="append", metavar="KEY=VALUE",
                   help="(stackhammer) one Stackhammer setting in its own name, "
                        "e.g. --set weight=noise --set drizzle=true (repeatable). "
                        "The proposal lists every setting with its reason")
    e.add_argument("--no-preset", action="store_true",
                   help="(stackhammer) ignore presets/stackhammer_presets.json in "
                        "the working directory; by default it is applied, as the "
                        "Stackhammer script in Siril applies it")

    a = ap.parse_args()

    if a.engine == "stackhammer":
        from m110 import stackhammer
        # The Siril recipe's overrides share names with Stackhammer's settings
        # (--weight, --rejection, --drizzle) but not meanings, so one quietly
        # ignored would be a run other than the one asked for.
        used = [f"--{f.name.replace('_', '-')}" for f in fields(Overrides)
                if getattr(a, f.name) not in (None, False)]
        used += [flag for flag, on in (("--ssf", a.ssf), ("--plain-name", a.plain_name))
                 if on]
        if used:
            print(f"{', '.join(used)} belong(s) to the Siril engine. With --engine "
                  "stackhammer, set Stackhammer's own options with --set KEY=VALUE.",
                  file=sys.stderr)
            return 2
        return stackhammer.cli(a)
    if a.set or a.no_preset:
        print("--set and --no-preset need --engine stackhammer.", file=sys.stderr)
        return 2

    ov = Overrides(**{f.name: getattr(a, f.name) for f in fields(Overrides)})
    try:
        siril = os.environ.get("SIRIL_CLI") or require_siril()
        plan = build_plan(a.directory, ov, siril=siril)
    except StackingError as e:
        print(f"{e}", file=sys.stderr)
        return 2
    s, p = plan.survey, plan.proposal
    working, lights, dropped = plan.working, plan.lights, plan.dropped
    ssf_solve, ssf_reg, ssf_stack = (plan.solve_ssf, plan.register_ssf,
                                     plan.stack_ssf)

    if a.json:
        print(json.dumps(plan.as_json(), indent=2, default=str))
        return 0

    print(format_report(s, p, siril, working, lights))

    if a.ssf:
        # One file per phase, because one file is exactly the bug: run these as a
        # single script and a partial plate solve aborts it before the frames
        # that did solve are ever registered.
        print("")
        for phase, text in (("solve", ssf_solve), ("register", ssf_reg),
                            ("stack", ssf_stack)):
            ext = a.ssf.suffix or ".ssf"
            dest = a.ssf.with_name(f"{a.ssf.stem}.{phase}{ext}")
            dest.write_text(text, encoding="utf-8")
            print(f"Script written to {dest}")

    if not a.run:
        print("\n--- phase 1: solve " + "-" * 46)
        print(ssf_solve)
        print("--- phase 2: register " + "-" * 43)
        print(ssf_reg)
        print("--- phase 3: stack " + "-" * 46)
        print(ssf_stack)
        print("-" * 65)
        print("Proposal only — nothing written. Re-run with --run to execute.\n")
        return 0

    # ---- execute ---------------------------------------------------------
    # The run marker is what stops an import, autoprep or prune from tidying
    # this folder mid-run (`roundtrip.require_idle` / `sandbox_busy`): an import
    # between phases once swept the solved scratch into archive/ and phase 2
    # died on a sequence that was no longer there. Removed however we leave.
    # A run that died without clearing its marker failed too: file its logs
    # before this run truncates them (#243). Read before `stack_in_progress`,
    # which removes a stale marker.
    stale = roundtrip.stale_run_started(working)
    other = roundtrip.stack_in_progress(working)
    if other:
        print(roundtrip.describe_runs([other]) + " Not starting a second run in "
              "the same folder: it would clear that run's scratch.",
              file=sys.stderr)
        return 2
    if stale is not None:
        roundtrip.file_failed_logs(working, stale or None, "the interrupted run's")
    started = time.time()
    rc = 1
    try:
        roundtrip.write_run_marker(working, "starting", started)
        rc = _execute(a, plan, siril,
                      lambda ph: roundtrip.write_run_marker(working, ph, started))
        return rc
    finally:
        roundtrip.clear_run_marker(working)
        if rc != 0:
            # The retry truncates every log this run wrote (#243).
            roundtrip.file_failed_logs(working, started, "this run's")


def scratch_lost(working: Path, seq: str) -> str | None:
    """Why a phase failed, when the reason is that its input vanished: None while
    `process/` still holds `seq` (the sequence the previous phase produced), else
    a plain sentence saying so — and where it went, if an archive sweep took it.

    Without this the only report was Siril's "No sequence found" buried in a log
    and "Registration failed (exit 1)", which reads as a Siril problem when the
    real cause was M110 itself tidying the sandbox mid-run."""
    proc = working / "process"
    if (proc / f"{seq}.seq").exists():
        return None
    msg = ("process/ was moved or removed during the run — was the sandbox "
           "imported or cleaned up?" if not proc.is_dir() else
           f"process/ no longer holds the {seq} sequence the previous phase "
           "produced — it was moved or removed during the run. Was the sandbox "
           "imported or cleaned up?")
    moved = sorted(working.glob(f"archive/*/process/{seq}.seq"))
    if moved:
        msg += f" It is now in {moved[-1].parent.relative_to(working)}/."
    return msg


def _execute(a, plan, siril: str, mark) -> int:
    """The `--run` half of `main`: the three Siril phases, then the rename,
    handoff and scratch cleanup. `mark(phase)` updates the run marker."""
    p = plan.proposal
    working, lights, dropped = plan.working, plan.lights, plan.dropped
    ssf_solve, ssf_reg, ssf_stack = (plan.solve_ssf, plan.register_ssf,
                                     plan.stack_ssf)
    log_path = working / "siril_stack.log"
    heartbeat, stream = resolve_verbosity(a.verbose, a.heartbeat)
    on_raw = _printer if stream else None
    print(f"\nRunning Siril in {working}")
    print(f"Live log: {log_path}")
    print(f"Reporting the current stage every {heartbeat}s"
          + (", with Siril's full output" if stream
             else " (-v, -vv, -vvv for more)") + ".\n", flush=True)

    pre_seq, reg_seq = seq_names(lights.name, p)
    errors: list[str] = []
    # A process/ that's already here but isn't Siril scratch (no .seq) may be the
    # user's own work: for a loose folder of subs `working` is that folder's
    # *parent*. `clear_scratch` spares it, and so must the final cleanup — by then
    # Siril has written sequences into it, so the .seq test alone can't tell.
    foreign_scratch = _is_foreign_scratch(working / "process")

    if a.restack:
        n = len(sorted((working / "process").glob(f"{reg_seq}*.fit*")))
        print(f"  --restack: reusing {n} registered frames in process/\n", flush=True)
    else:
        # A previous run's sequences would be reused rather than rebuilt, and
        # would carry that run's frame selection — see `clear_scratch`.
        freed = clear_scratch(working / "process")
        if freed:
            # "0 GB" for a small scratch reads as a lie about a delete, and a
            # delete is the one thing that has to report itself honestly.
            size = f"{freed:.0f} GB" if freed >= 1 else f"{freed * 1024:.0f} MB"
            print(f"  Cleared {size} of scratch from a previous run — its "
                  "sequences would otherwise have been reused, carrying that "
                  "run's frame selection (--restack reuses them on purpose).\n",
                  flush=True)

        if plan.group_files:
            stage_group_lights(working, plan.group_files)
            print(f"  Stacking {', '.join(p.get('job_group') or [])} together "
                  f"({len(plan.group_files)} lights staged in process/{GROUP_LIGHTS}/).\n",
                  flush=True)
        # Raw calibration sets the plan matched are staged for the solve script,
        # which builds their masters before calibrating (build_master_prelude).
        staged = stage_calibration_sets(working, p.get("calibration"))
        for k, sub in enumerate(p.get("calibration_subsets") or [], 1):
            staged += stage_calibration_sets(working, sub.get("calibration"), f"_{k}")
        if staged:
            print("  Building master " + ", ".join(t[:-1] for t in staged)
                  + " from raw frames before calibrating.\n", flush=True)

        # ---- phase 1: solve ----------------------------------------------
        mark("solve")
        rc, errors = run_siril(siril, working, ssf_solve, log_path, heartbeat,
                               on_line=_printer, on_raw=on_raw)
        outcome = parse_solve_log(
            log_path.read_text(encoding="utf-8", errors="replace")
            if log_path.exists() else "")

        if outcome.known and not outcome.complete:
            min_solved = max(0.0, min(1.0, a.min_solved / 100.0))
            carry_on = outcome.solved > 0 and outcome.fraction >= min_solved
            print(format_solve_report(
                outcome,
                failures_by_night(_to_lights_positions(
                    outcome.failed, seq_order(p, len(plan.frames))),
                    plan.frames, dropped),
                min_solved, carry_on), flush=True)
            if not carry_on:
                print(f"Log: {log_path}\n")
                return 1
            # Siril fails the *script* on a partial solve, so phase 1's log is
            # full of "...failed" lines describing a situation we have just
            # reported properly and chosen to continue past. Repeating them at
            # the end, next to a successful stack, would only contradict it.
            errors = []
        elif rc != 0:
            print(f"\nPlate solving failed (exit {rc}). Log: {log_path}\n")
            return 1

        # ---- phase 2: apply the registration -----------------------------
        # Its own Siril invocation: phase 1 commits the registration to the .seq
        # before it aborts, so this reads it back regardless of how phase 1 ended.
        mark("register")
        rc, errs_reg = run_siril(siril, working, ssf_reg, log_path.with_name(
            "siril_stack_register.log"), heartbeat, on_line=_printer,
            on_raw=on_raw)
        errors += errs_reg
        if rc != 0:
            lost = scratch_lost(working, pre_seq)
            print(f"\nRegistration failed (exit {rc})"
                  + (f": {lost}" if lost else ".")
                  + f" Log: {log_path.with_name('siril_stack_register.log')}\n")
            return 1

    # Catch empty registered frames before they kill the stack hours from now.
    drop = find_degenerate(working / "process", reg_seq)
    if drop:
        print(f"  Excluding {len(drop)} empty registered frame(s) at sequence "
              f"position(s) {', '.join(map(str, drop))} — whole-image "
              f"normalisation cannot compute statistics on them.\n", flush=True)
        ssf_stack = build_ssf_stack(lights.name, p, drop)

    # Phase 2 just wrote the registered sequence, so if it is missing now it
    # vanished mid-run. Under --restack it only counts if it was here to begin
    # with: nothing to reuse is a different mistake, and Siril's error says so.
    had_reg = not a.restack or (working / "process" / f"{reg_seq}.seq").exists()
    mark("stack")
    rc, errs2 = run_siril(siril, working, ssf_stack, log_path.with_name(
        "siril_stack_stack.log"), heartbeat, on_line=_printer, on_raw=on_raw)
    errors += errs2

    for e in errors[:10]:
        print(f"  ! {e}", flush=True)

    produced = sorted(working.glob(f"{p.get('out')}.fit*"))
    print(f"\nLog: {log_path}")
    if rc != 0 or not produced:
        lost = scratch_lost(working, reg_seq) if had_reg else None
        print(f"FAILED (exit {rc}). " + (lost or "Check the log.") + "\n")
        return 1
    from datetime import datetime
    now = datetime.now()
    fits = _fits()
    stacked: list[Path] = []
    for f in produced:
        h = fits.getheader(f)
        if not a.plain_name:
            new = f.with_name(
                naztronomy_name(h, p.get("drizzle"), p.get("drizzle_scale"), now)
                + f.suffix
            )
            f.rename(new)
            f = new
        stacked.append(f)
        colour = "colour" if h.get("NAXIS3") == 3 else "MONO — check the debayer path"
        print(f"Stacked: {f}")
        print(f"         {f.stat().st_size / 1024**2:.0f} MB, {colour}, "
              f"{h.get('STACKCNT')} frames, {float(h.get('LIVETIME', 0))/60:.0f} min "
              f"integrated")

    if a.handoff:
        for f in stacked:
            try:
                dest = apply_handoff(f, a.handoff)
            except StackingError as e:
                print(f"  ! handoff skipped: {e}")
                break
            print(f"Handed to {a.handoff}: {dest}")

    # Only after a verified stack exists — the scratch is the sole copy of the
    # registered sequence, so never remove it on a failed or partial run.
    scratch = working / "process"
    if scratch.is_dir():
        size_gb = sum(p.stat().st_size for p in scratch.rglob("*") if p.is_file()) / 1024**3
        if a.keep_process:
            print(f"Kept:    {scratch}  ({size_gb:.0f} GB)")
        elif foreign_scratch:
            print(f"Kept:    {scratch}  ({size_gb:.0f} GB) — it was already there "
                  "and wasn't a Siril scratch, so M110 doesn't delete it. Siril's "
                  "files from this run are in it; remove them by hand.")
        else:
            shutil.rmtree(scratch)
            print(f"Cleaned: {scratch}  ({size_gb:.0f} GB freed)")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
