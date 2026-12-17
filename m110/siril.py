"""Processing-prep round-trip: prepare a Siril sandbox, then import the result.

**Prepare-and-guide, not control** — M110 never runs Siril. The round-trip:

  prepare → (you process in Siril) → import finished work → clean up

* **Prepare** arranges a *contained* Siril sandbox `Images/<target>/siril/` with a
  literal `lights/` (Siril needs that exact name), the Naztronomy preset in
  `presets/` (what Naztronomy's *Load Presets* opens), and `next-steps.md`. Lights are placed by **hardlink**
  (no extra disk; reversible). Mixed-filter targets get one job per filter
  (`siril/<FILTER>/`). Set up **automatically on ingest** (`autoprep`).
* Siril runs *inside* the sandbox (it makes its own `process/`, scatters
  intermediates, writes output) — so it never touches the clean content tiers.
* **Import** detects the finished outputs in the sandbox and copies renders →
  `finished/` and the chosen stack → `stacks/`, optionally sets a hero, and
  **cleans up** the sandbox (gated; scoped to `siril/` only).

Mirrors `ingest`'s read-only-plan → gated-apply contract.
"""
from __future__ import annotations

import json
from collections import Counter
import logging
import os
import re
import shutil
import statistics
from dataclasses import dataclass, field
from pathlib import Path

from . import calibration, config, devices, roundtrip

_log = logging.getLogger("m110")

# Filter token in a Seestar light filename:
#   Light_<object>_<exp>s_<FILTER>_<YYYYMMDD>-<HHMMSS>.fit
_FILTER_RE = re.compile(r"_(LP|IRCUT|UV|DARK)_\d{8}-\d{6}\.fit$", re.IGNORECASE)
OTHER_FILTER = "OTHER"

PRESET_NAME = "naztronomy_smart_scope_presets.json"


# One cancellation type across prep and import: `roundtrip` raises it from the
# shared scan, prep raises it directly, and every existing caller catches
# `siril.PrepCancelled`. Aliasing rather than subclassing keeps those catches
# working against the shared raise — a subclass would not.
PrepCancelled = roundtrip.Cancelled


def filter_of(filename: str) -> str:
    m = _FILTER_RE.search(filename)
    return m.group(1).upper() if m else OTHER_FILTER


# A header FILTER value becomes a job folder name (`siril/<FILTER>/`), and headers
# are attacker-controlled like OBJECT — so only a short, plain token is used.
_FILTER_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _+-]{0,31}$")


def frame_filter(path: Path) -> str:
    """The filter a light was shot through: the Seestar filename token as a fast
    path (it mirrors the header), else the header ``FILTER`` card (DwarfLab writes
    ``Astro`` / ``Duo-Band`` / ``VIS``), else `OTHER_FILTER`."""
    tok = filter_of(path.name)
    if tok != OTHER_FILTER:
        return tok
    facts = calibration.frame_facts(path) or {}
    filt = (facts.get("filter") or "").strip()
    return filt if _FILTER_TOKEN_RE.match(filt) else OTHER_FILTER


# ── Naztronomy preset ────────────────────────────────────────────────────────

def drizzle_for(usable_frames: int) -> tuple[bool, float, float]:
    """(drizzle, amount, pixel_fraction) for a usable frame count.

    Ported from workflows/siril_drizzle_guide.md's decision tree:
      <100 → off; 100–300 → 1.5/1.0; 300–500 → 1.5/0.7; ≥500 → 2.0/0.5.
    """
    if usable_frames < 100:
        return False, 1.0, 1.0
    if usable_frames < 300:
        return True, 1.5, 1.0
    if usable_frames < 500:
        return True, 1.5, 0.7
    return True, 2.0, 0.5


#: The four frame-selection filters, under neutral names. `m110-stack` uses
#: these keys as-is; the Naztronomy preset spells two of them differently
#: (`_PRESET_FILTER_KEYS`).
FILTER_KEYS = ("roundness", "fwhm", "star_count", "bg")
_PRESET_FILTER_KEYS = {"roundness": "roundness", "fwhm": "fwhm",
                       "star_count": "star_count_filter", "bg": "bg_filter"}

# (upper frame bound inclusive, {share kept per filter}) — first row whose bound
# holds. Each percentage is the share Siril KEEPS, ranked on that one metric over
# the whole set; the four cuts are ANDed and the drops roughly add (#174).
#
# Measured on M1 (767 LP subs, 732 solved; same frames, only the filters
# varied — DONE.md): roundness 92 / wFWHM 95 kept 675 frames at core SNR 27.89;
# adding background 98 kept 665 at 28.12; 95% on all four kept 660 at 28.66.
# Star size and roundness agreed to within 0.3% across all three. So the
# background and star-count cuts pay for themselves even on a dual-band filter,
# and a roundness cut tighter than 95% only costs signal.
_FILTER_TIERS = (
    (500, {"roundness": 95.0, "fwhm": 98.0, "star_count": 95.0, "bg": 98.0}),
    (None, {"roundness": 95.0, "fwhm": 95.0, "star_count": 95.0, "bg": 95.0}),
)
_FILTER_FLOOR = 100          # below this there are not enough frames to filter


def is_dual_band(filt: str | None) -> bool:
    """True for a dual-band (Hα + OIII) light-pollution filter: the Seestar's
    ``LP`` and the DwarfLab ``Duo-Band``. It picks the Naztronomy filter label
    (`naztronomy_scope`); it no longer changes the frame-selection filters."""
    return re.sub(r"[^a-z]", "", (filt or "").lower()) in {"lp", "duoband", "dualband"}


def filter_quality_for(usable_frames: int, filt: str | None = "") -> tuple[bool, dict]:
    """(filters_on, {roundness, fwhm, star_count, bg}) — the share of frames each
    frame-selection filter keeps, by frame count (#174, revised on the M1 A/B/C
    stacks). `filt` is accepted for callers that key on it; the values are the
    same for every filter.

    * **100–500 frames:** roundness and star count 95%, wFWHM and background 98%
      — 95% across the board cut 21 of 231 frames on M15 with no FWHM gain.
    * **over 500:** 95% on all four, the best of the three M1 runs.
    * **Roundness never goes tighter than 95%.** When elongation is in nearly
      every sub (optics, not wind), a tighter cut drops signal without making
      the stars any rounder.
    * **Background stays on, dual-band included.** wFWHM weighting scores
      sharpness and star count, not sky brightness, so a sharp bright-sky frame
      keeps full weight unless this filter drops it.

    Below 100 frames the filters are off; the values are the first tier's."""
    for bound, quality in _FILTER_TIERS:
        if bound is None or usable_frames <= bound:
            break
    return usable_frames >= _FILTER_FLOOR, dict(quality)


# Naztronomy's `telescope` choice and its two filter labels (broadband, dual-band)
# per `devices.preset_key`. The script sets the telescope first, which refills its
# filter list, then the label — and silently ignores a label that list lacks, so
# the pair must agree. The label drives SPCC (`-oscfilter`, or `-narrowband` with
# Hα/OIII bandwidths for DwarfLab). Unknown devices keep the original S50 default.
_NAZ_SEESTAR = ("No Filter (Broadband)", "LP (Narrowband)")
_NAZ_DWARF = ("Astro filter (UV/IR)", "Dual-Band")
_NAZ_SCOPES = {
    "seestar_s50": ("ZWO Seestar S50", *_NAZ_SEESTAR),
    "seestar_s50_pro": ("ZWO Seestar S50 Pro", *_NAZ_SEESTAR),   # Naztronomy ≥ 2.0.7
    "seestar_s30": ("ZWO Seestar S30", *_NAZ_SEESTAR),
    "seestar_s30_pro": ("ZWO Seestar S30 Pro", *_NAZ_SEESTAR),
    "dwarf_3": ("Dwarf 3", *_NAZ_DWARF),
    "dwarf_mini": ("Dwarf Mini", *_NAZ_DWARF),
}
_NAZ_DEFAULT = _NAZ_SCOPES["seestar_s50"]
#: Every Naztronomy filter label that means a dual-band filter.
DUAL_BAND_LABELS = frozenset({_NAZ_SEESTAR[1], _NAZ_DWARF[1]})


def naztronomy_scope(telescop: str | None, filt: str | None = "") -> tuple[str, str]:
    """(Naztronomy telescope, filter label) for a ``TELESCOP`` header and a filter
    token."""
    scope, broadband, dual = _NAZ_SCOPES.get(devices.preset_key(telescop) or "",
                                             _NAZ_DEFAULT)
    return scope, dual if is_dual_band(filt) else broadband


def default_preset(usable_frames: int, filt: str | None = "",
                   telescop: str | None = None, darks: bool = False,
                   flats: bool = False, biases: bool = False) -> dict:
    """A sensible *starting* Naztronomy Smart Scope preset (refined in the GUI).
    Constant keys are the empirical modal default across the reference presets;
    drizzle (`drizzle_for`) is set by `usable_frames`, the frame-selection filters
    (`filter_quality_for`) by count and filter, and the telescope and filter label
    by device and filter (`naztronomy_scope`). The `darks`/`flats`/`biases`
    toggles are turned on when the sandbox has those calibration frames
    hardlinked in (#57), so the script calibrates by default when they are present."""
    drizzle, amount, pixel_fraction = drizzle_for(usable_frames)
    filters_on, quality = filter_quality_for(usable_frames, filt)
    telescope, label = naztronomy_scope(telescop, filt)
    return {
        "telescope": telescope,
        "filter": label,
        "darks": darks,
        "flats": flats,
        "biases": biases,
        "cleanup": True,
        "batch_size": 25000,
        "bg_extract": True,
        "drizzle": drizzle,
        "drizzle_amount": amount,
        "pixel_fraction": pixel_fraction,
        "filters": filters_on,
        **{_PRESET_FILTER_KEYS[k]: v for k, v in quality.items()},
        "feather": False,
        "feather_amount": 20,
        "stack_weighting": True,
        "weighting_method": "Weighted FWHM",
        "spcc": False,
        "compression": False,
    }


#: Moved to `roundtrip` when a second sandbox started holding frames — both build
#: their link tree the same way, and `backup.scope` skips exactly those trees.
_link_or_copy = roundtrip.link_or_copy


# ── prepare: plan (read-only) ────────────────────────────────────────────────

@dataclass
class PrepJob:
    filt: str                       # job folder token ("IRCUT", "IRCUT_30s"), or "" for the single-job sandbox root
    job_dir: str                    # working dir Siril opens (has lights/ + presets/)
    preset_path: str
    links: list = field(default_factory=list)  # (src, dst) hardlink ops
    preset: dict = field(default_factory=dict)
    usable_frames: int = 0
    # what writing `preset` would do: "new" (no file yet), "same" (already equal),
    # "differs" (a different preset is there — asks before replacing), or
    # "declined" (differs, but the user already kept theirs against this proposal)
    preset_state: str = "new"
    # what the job holds, for people: the filter, plus why it is its own folder
    # when one filter was split by calibration ("IRCUT · 30 s · N.I.N.A.")
    label: str = ""


@dataclass
class PresetConflict:
    """A job whose preset on disk differs from the one M110 would write. Nothing
    is replaced until the user chooses (`apply_preset_choices`)."""
    target: str
    job: str                        # filter token, or "" for the sandbox root
    preset_path: str
    proposed: dict
    changes: list                   # [(key, on disk, proposed)]; None = absent


@dataclass
class PrepPlan:
    target: str
    siril_dir: str
    jobs: list                      # list[PrepJob]
    star_removal: bool
    total_lights: int = 0
    total_bytes: int = 0
    multi_filter: bool = False
    filters: list = field(default_factory=list)
    # (src, dst) hardlinks for darks/flats/biases → **each job dir** (the
    # Naztronomy script resolves `darks/` against Siril's working directory,
    # which for a mixed-filter target is the per-filter job folder, not the
    # sandbox root). Empty when the target has no calibration frames.
    calib_links: list = field(default_factory=list)
    calib_kinds: list = field(default_factory=list)   # ["darks", …] present
    # "target" (the target's own darks/flats/biases), "library" (one master per
    # tier matched from Calibration/<device>/), or "" (none)
    calib_source: str = ""
    calib_notes: list = field(default_factory=list)   # what the library match said
    # {filter: [job folder tokens]} for a filter split by calibration, the folder
    # that needs no calibration first — written to `JOB_GROUPS_NAME` so m110-stack
    # can stack the subsets together (`job_group`)
    job_groups: dict = field(default_factory=dict)
    # what `CALIBRATION_MANIFEST_NAME` will say (`calibration_manifest`); {} = none
    manifest: dict = field(default_factory=dict)
    # what the calibration was matched against (`calibration.calibration_key`),
    # stamped into the manifest: a sync re-matches a sandbox whose key is stale
    calibration_key: str = ""


def _has_lights(target: str) -> bool:
    """Whether `_lights` would be non-empty — stops at the first genuine sub
    instead of listing and sorting the whole capture."""
    d = config.lights_dir(target)
    try:
        with os.scandir(d) as it:
            return any(config.is_light_frame(e.name) and e.is_file() for e in it)
    except OSError:
        return False


def _lights(target: str) -> list[Path]:
    """Raw subs in the target's ``lights/`` — only genuine light frames (the
    shared `config.is_light_frame`). Any stray processing by-product that
    happens to sit in ``lights/`` is ignored, so it can never
    be misread as an extra filter (the phantom ``OTHER`` job) or padded into a
    stack. Defense-in-depth partner to the import guard that keeps such files
    out of ``lights/`` in the first place."""
    d = config.lights_dir(target)
    if not d.is_dir():
        return []
    with os.scandir(d) as it:                  # the entry's type: no stat per sub
        return sorted(Path(e.path) for e in it
                      if config.is_light_frame(e.name) and e.is_file())


# The calibration tiers, in the order the Naztronomy preset toggles them, and the
# config helper for each source dir.
_CALIB_TIERS = (("darks", config.darks_dir), ("flats", config.flats_dir),
                ("biases", config.biases_dir))


def _calib_frames(target: str) -> dict[str, list[Path]]:
    """Calibration frames (`.fit`/`.fits`) present for `target`, keyed by tier
    (`darks`/`flats`/`biases`); tiers with no frames are omitted."""
    out: dict[str, list[Path]] = {}
    for kind, dir_fn in _CALIB_TIERS:
        d = dir_fn(target)
        if not d.is_dir():
            continue
        frames = sorted(f for f in d.iterdir()
                        if f.is_file() and config.is_fits_file(f.name))
        if frames:
            out[kind] = frames
    return out


_CAPTURE_WORD = {"nina": "N.I.N.A.", "seestar-app": "Seestar app",
                 "dwarf-app": "DwarfLab app", "generic": "other software"}


def _calibration_subsets(filt: str, files: list[Path], device: str | None,
                         should_cancel=None) -> list[tuple[str, str, list[Path], dict, list[str], dict]]:
    """One filter's lights as the job folders they need: ``[(folder token, label,
    files, {tier: [calibration frames]}, notes, info)]`` — ``info`` is what the
    calibration manifest records of the subset (`_subset_info`).

    Frames are grouped by (dark-subtracted when saved, exposure, gain, binning) —
    every header read, since a small N.I.N.A. block among thousands of app subs
    must not be sampled away — and each group is matched on its own frames
    (`calibration.match_for_facts`). Groups that need the same calibration are one
    folder again, so an ordinary target is still ONE job named after its filter.
    When a filter does split, the subset that needs NO calibration keeps the plain
    filter name (an existing job folder of app subs stays valid, and never gains a
    darks/: Naztronomy would subtract it a second time); the others are suffixed by
    exposure, then capture software, until the names are unique."""
    facts: list[tuple[Path, dict]] = []
    for f in files:
        if should_cancel and should_cancel():
            raise PrepCancelled()
        facts.append((f, calibration.frame_facts(f) or {}))
    groups: dict[tuple, list[tuple[Path, dict]]] = {}
    for f, ff in facts:
        key = (ff.get("darks_applied"), ff.get("exptime"), ff.get("gain"),
               ff.get("binning"))
        groups.setdefault(key, []).append((f, ff))
    merged: dict[str, dict] = {}
    for key, members in groups.items():
        fr = [ff for _f, ff in members]
        gfacts = calibration.facts_from_frames(fr)
        match = calibration.match_for_facts(gfacts, gfacts.get("device") or device)
        cal = match.files()
        sig = json.dumps({t: [str(p) for p in ps] for t, ps in cal.items()},
                         sort_keys=True)
        entry = merged.setdefault(sig, {"cal": cal, "files": [], "notes": [],
                                        "keys": [], "capture": Counter(),
                                        "facts": [], "match": match})
        entry["files"] += [f for f, _ff in members]
        entry["facts"] += fr
        entry["keys"].append(key)
        entry["capture"].update(ff.get("capture") or "generic" for ff in fr)
        entry["notes"] += [n for n in match.notes if n not in entry["notes"]]
    entries = list(merged.values())
    if len(entries) == 1:
        e = entries[0]
        return [(filt, filt, sorted(e["files"]), e["cal"], e["notes"], _subset_info(e))]

    def _words(e):
        exps = sorted({k[1] for k in e["keys"] if k[1] is not None})
        exp = "+".join(f"{x:g}s" for x in exps) or "unknown"
        cap = e["capture"].most_common(1)[0][0]
        return exp, cap
    out = []
    used = {filt} if any(not e["cal"] for e in entries) else set()
    plain_taken = False
    for e in sorted(entries, key=lambda e: (bool(e["cal"]), sorted(e["files"])[0].name)):
        exp, cap = _words(e)
        if not e["cal"] and not plain_taken:
            token, plain_taken = filt, True
        else:
            token = f"{filt}_{exp}"
            if token in used:
                token = f"{filt}_{exp}_{cap}"
            n = 2
            base = token
            while token in used:
                token, n = f"{base}_{n}", n + 1
        used.add(token)
        label = " · ".join([filt, exp.replace("s", " s").replace("+", " + "),
                            _CAPTURE_WORD.get(cap, cap)])
        out.append((token, label, sorted(e["files"]), e["cal"], e["notes"],
                    _subset_info(e)))
    return out


def _subset_info(e: dict) -> dict:
    """A calibration subset's facts for the manifest: the capture path, the
    exposure settings it holds (frames per setting), the lights' median sensor
    temperature, and the match (`MatchResult`, for each chosen master's facts)."""
    fr = e["facts"]
    flags = {ff.get("darks_applied") for ff in fr}
    settings: Counter = Counter((ff.get("exptime"), ff.get("gain"), ff.get("binning"))
                                for ff in fr)
    temps = [ff["temp_c"] for ff in fr if ff.get("temp_c") is not None]
    return {
        "darks_applied": next(iter(flags)) if len(flags) == 1 else None,
        "capture": dict(sorted(e["capture"].items())),
        "settings": [{"exptime": k[0], "gain": k[1], "binning": k[2], "frames": n}
                     for k, n in sorted(settings.items(),
                                        key=lambda kv: tuple(-1 if v is None else v
                                                             for v in kv[0]))],
        "temp_c": round(statistics.median(temps), 2) if temps else None,
        "match": e.get("match"),
    }


def _already_split(base: Path) -> bool:
    """True when the sandbox has per-filter job folders holding light links."""
    if not base.is_dir():
        return False
    for p in base.iterdir():
        if p.is_dir() and p.name not in _NOT_JOB_DIRS and (p / "lights").is_dir():
            if any(config.is_light_frame(f.name) for f in (p / "lights").iterdir()):
                return True
    return False


def plan_prep(target: str, usable_frames: int | None = None,
              star_removal: bool = False, should_cancel=None) -> PrepPlan:
    """Read-only plan: lay each filter's lights into a literal `lights/` inside a
    contained Siril sandbox, and hardlink any darks/flats/biases beside them so a
    Siril project imported with calibration is reproduced ready to calibrate (#57).
    `usable_frames` (post-rejection, single-filter only) overrides the raw count
    for the drizzle preset. Reads only."""
    lights = _lights(target)
    # Calibration: the target's own darks/flats/biases win (a user's per-project
    # frames); otherwise ONE matched master — or one matched raw set, which the
    # Naztronomy script stacks into a master itself — per tier from the device library
    # (calibration.py — exposure/gain/binning, nearest temperature). Either way
    # the frames are hardlinked into **every job dir** below, because the
    # Naztronomy script looks for `darks/` next to the `lights/` it is run on.
    calib = _calib_frames(target)
    calib_source = "target" if calib else ""
    calib_notes: list[str] = []
    # The telescope picks the preset's Naztronomy telescope + filter label.
    facts = calibration.target_facts(target, sample=3) if lights else {}
    telescop = facts.get("device")
    if "darks" in calib and facts.get("darks_applied"):
        calib_notes.append("this object's darks/ will be applied, but its telescope "
                           "already dark-subtracted the subs — that subtracts twice; "
                           "remove darks/ unless that is intended")
    by_filter: dict[str, list[Path]] = {}
    total_bytes = 0
    for f in lights:
        if should_cancel and should_cancel():
            raise PrepCancelled()
        by_filter.setdefault(frame_filter(f), []).append(f)
        try:
            total_bytes += f.stat().st_size
        except OSError:
            pass
    filters = sorted(by_filter)

    # One job per (filter, calibration subset). The target's own darks/flats/biases
    # are one set for every job. Otherwise each filter is matched against the
    # device library on its OWN frames (a flat belongs to one filter), and a filter
    # whose frames need different calibration — the Seestar app's subs (already
    # dark-subtracted) beside the same scope's N.I.N.A. subs (not), or two
    # exposures — is split into one job folder per subset: the Naztronomy script
    # calibrates a whole folder with its darks/, so a separate folder is the only
    # way to dark one subset and not the other (`_calibration_subsets`).
    planned: list[tuple[str, str, str, list[Path], dict, list[str], dict]] = []
    for filt in filters:
        if calib_source == "target" or not by_filter[filt]:
            planned.append((filt, filt, filt, by_filter[filt], calib, [], {}))
            continue
        for token, label, files, cal, notes, info in _calibration_subsets(
                filt, by_filter[filt], telescop, should_cancel):
            planned.append((token, label, filt, files, cal, notes, info))
    # A sandbox already split into filter folders stays split even when the target
    # is down to one job (its other filter's subs moved to another target): the
    # job keeps its folder — presets, process/, earlier stacks — instead of moving
    # to the sandbox root, where a leftover sibling folder would hide it.
    multi = len(planned) > 1 or _already_split(config.siril_dir(target))
    jobs: list[PrepJob] = []
    calib_links: list[tuple[str, str]] = []
    kinds: set[str] = set(calib)
    for token, label, filt, files, cal, notes, info in planned:
        job_dir = config.siril_job_dir(target, token if multi else None)
        # single-job target may pass a post-rejection override
        job_usable = (usable_frames if (usable_frames is not None and not multi)
                      else len(files))
        links = [(str(f), str(job_dir / "lights" / f.name)) for f in files]
        calib_links += [(str(f), str(job_dir / kind / f.name))
                        for kind, frames in cal.items() for f in frames]
        if cal and calib_source != "target":
            calib_source = "library"
        kinds |= set(cal)
        calib_notes += [f"{label}: {n}" if multi else n for n in notes]
        jobs.append(PrepJob(
            filt=token if multi else "",
            job_dir=str(job_dir),
            preset_path=str(job_dir / "presets" / PRESET_NAME),
            links=links,
            preset=(preset := default_preset(job_usable, filt, telescop,
                                             darks="darks" in cal,
                                             flats="flats" in cal,
                                             biases="biases" in cal)),
            usable_frames=job_usable,
            preset_state=_preset_state(job_dir / "presets" / PRESET_NAME, preset),
            label=label,
        ))
    calib_kinds = [t for t in ("darks", "flats", "biases") if t in kinds]
    job_groups: dict[str, list[str]] = {}
    for token, _label, filt, *_rest in planned:
        job_groups.setdefault(filt, []).append(token)
    job_groups = {f: ts for f, ts in job_groups.items() if len(ts) > 1}
    key = calibration.calibration_key(target, telescop)
    manifest = calibration_manifest(target, telescop, calib_source, planned, multi,
                                    job_groups, key)

    return PrepPlan(
        target=target,
        siril_dir=str(config.siril_dir(target)),
        jobs=jobs,
        star_removal=star_removal,
        total_lights=len(lights),
        total_bytes=total_bytes,
        multi_filter=multi,
        filters=filters,
        calib_links=calib_links,
        calib_kinds=calib_kinds,
        calib_source=calib_source,
        calib_notes=calib_notes,
        job_groups=job_groups,
        manifest=manifest,
        calibration_key=key,
    )


# ── prepare: apply (writes the sandbox) ──────────────────────────────────────

# Beside the job folders: which of them are one filter split by calibration
# ({"groups": {"IRCUT": ["IRCUT", "IRCUT_30s"]}}). App-written, rewritten by every
# prep, and read by m110-stack — names are never parsed for this.
JOB_GROUPS_NAME = ".m110_jobs.json"


def _write_job_groups(siril_dir: Path, groups: dict) -> None:
    path = siril_dir / JOB_GROUPS_NAME
    if groups:
        siril_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"version": 1, "groups": groups}, indent=2,
                                   sort_keys=True) + "\n", encoding="utf-8")
    else:
        path.unlink(missing_ok=True)


def job_group(job_dir: Path) -> list[Path] | None:
    """The job folders stacked together with `job_dir` — every subset of its split
    filter, the one needing no calibration first — or None when it isn't part of a
    split (or a member has gone)."""
    job_dir = Path(job_dir)
    try:
        data = json.loads((job_dir.parent / JOB_GROUPS_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    groups = data.get("groups") if isinstance(data, dict) else None
    if not isinstance(groups, dict):
        return None
    for tokens in groups.values():
        if (isinstance(tokens, list) and job_dir.name in tokens and len(tokens) > 1
                and all(isinstance(t, str) and t and "/" not in t and t not in (".", "..")
                        for t in tokens)):
            members = [job_dir.parent / t for t in tokens]
            if all((m / "lights").is_dir() for m in members):
                return members
    return None


# Beside the job folders: which calibration goes with which lights, per job — the
# masters manifest Stackhammer's `prepare` reads (agreed with its calibration spike,
# mjm1138/stackhammer#22, 2026-11-07). M110 is the source of truth for the MASTERS
# (it owns Calibration/<device>/ and matches it); the frames' headers stay the
# source of truth for the SUBSETS: a reader recomputes them from the lights with
# the capture rule (capture_profiles) and refuses when they disagree with
# ``lights`` here, then checks each master against its subset itself. Rewritten by
# every prep; app-written, never hand-edited. Schema: DATA_MODEL.md.
CALIBRATION_MANIFEST_NAME = ".m110_calibration.json"
CALIBRATION_MANIFEST_VERSION = 1


def _master_entry(tier: str, m, files: list[Path], job_dir: Path, sandbox: Path) -> dict:
    """One tier of a job's calibration, as the manifest says it."""
    def rel(p: Path, base: Path) -> str:
        try:
            return Path(p).relative_to(base).as_posix()
        except ValueError:
            return Path(p).name
    linked = [rel(job_dir / tier / Path(f).name, sandbox) for f in files]
    out: dict = {"files": linked, "library": [rel(f, config.DATA_ROOT) for f in files]}
    if m is None:                                  # the target's own frames
        out["kind"] = "target"
        return out
    out.update({
        "kind": "raw-set" if m.is_set else "master",
        "frames": len(m.frames) if m.is_set else 1,
        "exptime": m.exptime, "gain": m.gain, "binning": m.binning,
        "temp_c": m.temp_c, "filter": m.filter,
    })
    if m.is_set:
        out["night"] = m.night
    if m.ncombine is not None and not m.is_set:
        out["ncombine"] = m.ncombine
    return out


def calibration_manifest(target: str, device: str | None, source: str,
                         planned: list, multi: bool, job_groups: dict,
                         key: str = "") -> dict:
    """The masters manifest for a prep plan (pure: builds, never writes). One entry
    per job folder: its lights (by name, in ``<folder>/lights/``), the subset's
    capture path and settings, each tier's master or raw set (paths relative to
    the ``siril/`` sandbox, as linked into the job's ``darks/`` etc.; the library
    file it came from relative to the data root; and its header facts), and the
    match's notes — the reasons, refusals included. {} when there are no jobs."""
    if not planned:
        return {}
    sandbox = config.siril_dir(target)
    group_of = {t: ts for ts in job_groups.values() for t in ts}
    jobs = []
    for token, label, filt, files, cal, notes, info in planned:
        job_dir = config.siril_job_dir(target, token if multi else None)
        match = info.get("match")
        chosen = getattr(match, "chosen", {}) if match is not None else {}
        jobs.append({
            "folder": token if multi else ".",
            "filter": filt,
            "label": label,
            "group": group_of.get(token) if multi else None,
            "lights": [Path(f).name for f in files],
            "darks_applied": info.get("darks_applied"),
            "capture": info.get("capture", {}),
            "settings": info.get("settings", []),
            "temp_c": info.get("temp_c"),
            "calibration": {t: _master_entry(t, chosen.get(t), fs, job_dir, sandbox)
                            for t, fs in cal.items()},
            "notes": list(notes),
        })
    return {"version": CALIBRATION_MANIFEST_VERSION, "target": target,
            "device": device, "source": source or None,
            "calibration_key": key or None, "jobs": jobs}


def _write_manifest(siril_dir: Path, manifest: dict) -> None:
    path = siril_dir / CALIBRATION_MANIFEST_NAME
    if manifest:
        siril_dir.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.part")
        tmp.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    else:
        path.unlink(missing_ok=True)


def read_manifest(siril_dir: Path) -> dict | None:
    """The manifest a prep wrote (`calibration_manifest`), or None when absent,
    unreadable or of another version."""
    try:
        data = json.loads((Path(siril_dir) / CALIBRATION_MANIFEST_NAME)
                          .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("version") != CALIBRATION_MANIFEST_VERSION:
        return None
    return data


def _filters_md(preset: dict) -> str:
    if not preset.get("filters"):
        return "frame filters off"
    names = (("roundness", "roundness"), ("fwhm", "wFWHM"),
             ("bg_filter", "background"), ("star_count_filter", "star count"))
    on = [f"{label} {preset[k]:g}%" for k, label in names if preset.get(k, 100) < 100]
    return "keep " + " · ".join(on) if on else "frame filters off"


def _next_steps_md(plan: PrepPlan) -> str:
    lines = [
        f"# Processing {plan.target} — Siril sandbox",
        "",
        "M110 set this up so Siril has a clean, self-contained working folder "
        "(your content tiers stay tidy). M110 does not run Siril for you.",
        "",
        f"> ⚠ **Set Siril's working directory to `{plan.siril_dir}` (or a job "
        "folder below) — not the folder above it.** Output saved above this "
        "folder won't be found when you import. (If you did already, no harm: "
        "M110 also scans the object folder as a fallback.)",
        "",
        "## Jobs",
    ]
    for job in plan.jobs:
        p = job.preset
        drizz = (f"drizzle {p['drizzle_amount']}× / pixel {p['pixel_fraction']}"
                 if p["drizzle"] else "no drizzle (1.0×)")
        where = job.job_dir
        label = job.label if job.filt else "all frames"
        lines.append(f"- **{label}** → open Siril in `{where}` "
                     f"({len(job.links)} subs, {drizz}, {_filters_md(p)}; "
                     f"{p['telescope']} · {p['filter']})")
        if job.preset_state in ("differs", "declined"):
            lines.append("  - the preset in this folder differs from these "
                         "suggestions and was kept as it is")
    if plan.calib_kinds:
        src = ("this object's own frames" if plan.calib_source == "target"
               else "one matching master per tier from the telescope's "
                    "calibration library (`Calibration/<device>/`)")
        lines += [
            "",
            f"Calibration ({', '.join(plan.calib_kinds)}/) was hardlinked into each "
            f"job folder — {src} — and the preset's matching toggles are on. A "
            "folder holding a single file is treated by the script as a master.",
        ]
    split = [j for j in plan.jobs if j.label and j.label != j.filt]
    if split:
        lines += [
            "",
            "Some of one filter's subs need different calibration (a Seestar's own "
            "app subs come off the telescope already dark-subtracted; the same "
            "telescope's N.I.N.A. subs don't), so they are separate job folders: "
            "stack each one, then combine the stacks in Siril. The folder with no "
            "`darks/` must stay that way. To calibrate and stack them in one go, "
            "use `m110-stack` (it calibrates each set separately, then merges them).",
        ]
    if plan.calib_notes:
        lines += [""] + [f"- Calibration note: {n}" for n in plan.calib_notes]
    lines += [
        "",
        "## Steps",
        "1. Open **Siril** with a job folder above as the working directory "
        "(it contains a literal `lights/` and a `presets/` the script auto-loads). "
        "Tip: in M110, **Process in Siril** does this for you.",
        "2. Run the **Naztronomy Smart Telescope Processing** script → Load preset.",
        "3. Save your stack and finished render anywhere in this sandbox.",
        "4. Back in M110, reopen this object and click **Import finished work** — "
        "M110 brings your renders into the gallery, the stack into `stacks/`, and "
        "offers to clean the sandbox up.",
        "5. **Quit Siril before processing the next object.** M110 sets the working "
        "directory only when Siril *starts* — if Siril is already open, launching it "
        "for another object won't switch folders, and you'd process in the wrong place.",
        "",
        "_The preset is a starting point — refine it in the script's GUI._",
    ]
    return "\n".join(lines) + "\n"


def _read_preset(path: Path) -> dict:
    """On-disk preset as a dict, or {} if missing/unreadable (an unreadable file
    differs from any proposal, so it is never replaced without asking)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


# Beside the preset: the proposal the user last answered "Keep existing" to, so
# the same question is not asked on every ingest — only once the proposal itself
# changes (a frame-count tier crossed, a new device or filter rule).
_DECLINED_NAME = ".m110_declined_preset.json"
PRESET_ARCHIVE_DIR = "archive"          # presets/archive/<name>.<stamp>.json


def _proposal_hash(preset: dict) -> str:
    import hashlib
    return hashlib.sha256(json.dumps(preset, sort_keys=True).encode()).hexdigest()


def _declined_hash(preset_path: Path) -> str | None:
    try:
        data = json.loads((preset_path.parent / _DECLINED_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data.get("proposal_sha256") if isinstance(data, dict) else None


def _preset_state(preset_path: Path, proposed: dict) -> str:
    if not preset_path.exists():
        return "new"
    if _read_preset(preset_path) == proposed:
        return "same"
    if _declined_hash(preset_path) == _proposal_hash(proposed):
        return "declined"
    return "differs"


def _preset_changes(existing: dict, proposed: dict) -> list:
    keys = list(proposed) + [k for k in existing if k not in proposed]
    return [(k, existing.get(k), proposed.get(k)) for k in keys
            if existing.get(k) != proposed.get(k)]


def _write_preset(path: Path, preset: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(preset, indent=4) + "\n", encoding="utf-8")


def archive_preset(preset_path: Path) -> Path | None:
    """Move the preset at `preset_path` into ``presets/archive/``, stamped with
    the time, and return where it went (None if there was nothing there).
    Naztronomy's Load Presets opens only the exact preset name, so an archived
    copy is never picked up by accident."""
    if not preset_path.exists():
        return None
    from datetime import datetime
    adir = preset_path.parent / PRESET_ARCHIVE_DIR
    adir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = adir / f"{preset_path.stem}.{stamp}{preset_path.suffix}"
    n = 1
    while dest.exists():
        n += 1
        dest = adir / f"{preset_path.stem}.{stamp}-{n}{preset_path.suffix}"
    os.replace(preset_path, dest)
    return dest


def apply_preset_choices(conflicts, replace) -> dict:
    """Settle the conflicts `apply_prep` reported. Each one whose `preset_path` is
    in `replace` has its preset archived and the proposal written; every other one
    records that the user kept theirs against this proposal, so it is not asked
    again until the proposal changes. THE WRITER for presets that already exist —
    the caller has shown the user the conflicts and taken their answer."""
    replace = set(replace)
    replaced, kept = [], []
    for c in conflicts:
        pp = Path(c.preset_path)
        side = pp.parent / _DECLINED_NAME
        if c.preset_path in replace:
            archive_preset(pp)
            _write_preset(pp, c.proposed)
            side.unlink(missing_ok=True)
            replaced.append(c.preset_path)
        else:
            pp.parent.mkdir(parents=True, exist_ok=True)
            side.write_text(json.dumps({"proposal_sha256": _proposal_hash(c.proposed)})
                            + "\n", encoding="utf-8")
            kept.append(c.preset_path)
    if replaced or kept:
        _log.info("presets: replaced %d, kept %d", len(replaced), len(kept))
    return {"replaced": replaced, "kept": kept}


def apply_prep(plan: PrepPlan, progress=None, should_cancel=None,
               rematch: bool = False) -> dict:
    """Make the sandbox match `plan`: hardlink lights per job and each job's
    darks/flats/biases, then retire the links the plan no longer wants
    (`_retire_stale_links`), and write presets, job groups, the manifest and
    next-steps. THE WRITER — callers confirm (or it runs via `autoprep` after
    ingest, or `apply_rematch` on sync). Idempotent: existing links are skipped.

    Presets: a missing one is written; an existing one whose darks/flats/biases
    switches disagree with what is now linked has **only those switches** patched
    (a hand-edited preset keeps every other edit). Any other difference from the
    proposal comes back in ``preset_conflicts`` for `apply_preset_choices` —
    except when `rematch` (the background re-match), which never asks."""
    old_manifest = read_manifest(Path(plan.siril_dir))
    ops = [(src, dst) for job in plan.jobs for (src, dst) in job.links]
    ops += list(plan.calib_links)          # calibration → sandbox root (shared)
    linked = skipped = 0
    cancelled = False
    total = len(ops)
    for i, (src, dst) in enumerate(ops, 1):
        if should_cancel and should_cancel():
            cancelled = True
            break
        dp = Path(dst)
        dp.parent.mkdir(parents=True, exist_ok=True)
        if dp.exists():
            skipped += 1
        else:
            _link_or_copy(src, dst)
            linked += 1
        if progress:
            progress(i, total)

    conflicts: list[PresetConflict] = []
    retired = {"removed": 0, "notes": []}
    if not cancelled:
        retired = _retire_stale_links(plan, old_manifest)
        for job in plan.jobs:
            pp = Path(job.preset_path)
            pp.parent.mkdir(parents=True, exist_ok=True)
            _patch_calibration_switches(pp, job.preset)
            # Only a missing preset is written here. One that differs — the user
            # saved their own from Naztronomy, or M110's proposal moved on — is
            # reported, and replaced only when the user says so.
            state = _preset_state(pp, job.preset)
            if state == "new":
                _write_preset(pp, job.preset)
            elif state == "differs" and not rematch:
                conflicts.append(PresetConflict(
                    target=plan.target, job=job.filt, preset_path=str(pp),
                    proposed=job.preset,
                    changes=_preset_changes(_read_preset(pp), job.preset)))
        Path(plan.siril_dir).mkdir(parents=True, exist_ok=True)
        _write_job_groups(Path(plan.siril_dir), plan.job_groups)
        _write_manifest(Path(plan.siril_dir), plan.manifest)
        # next-steps.md is app guidance (not user-owned) — always refreshed so the
        # recommended drizzle/filters for the current count stay visible.
        (Path(plan.siril_dir) / "next-steps.md").write_text(_next_steps_md(plan), encoding="utf-8")

    return {"linked": linked, "skipped": skipped, "cancelled": cancelled,
            "preset_conflicts": conflicts, "removed": retired["removed"],
            "notes": retired["notes"]}


_CALIB_SWITCHES = ("darks", "flats", "biases")
# Sandbox subdirs that are never a job folder (a job folder holds lights/).
_NOT_JOB_DIRS = {"lights", "darks", "flats", "biases", "presets", "archive",
                 "process", "stackhammer"}


def _patch_calibration_switches(preset_path: Path, proposed: dict) -> bool:
    """Set an existing preset's darks/flats/biases switches to the proposal's —
    what is linked beside its lights — and touch nothing else. True if written."""
    if not preset_path.exists():
        return False
    existing = _read_preset(preset_path)
    if not existing:
        return False                     # unreadable: never rewritten unasked
    wrong = {k: proposed[k] for k in _CALIB_SWITCHES
             if k in proposed and existing.get(k) != proposed[k]}
    if not wrong:
        return False
    _write_preset(preset_path, {**existing, **wrong})
    return True


def _drop_if_empty(d: Path) -> None:
    """Remove `d` if nothing but Finder litter (`.DS_Store`, ``._*``) is left."""
    try:
        rest = [e for e in d.iterdir() if not config.is_hidden_name(e.name)]
        if rest:
            return
        for e in d.iterdir():
            if e.is_file():
                e.unlink()
        d.rmdir()
    except OSError:
        pass


def _inodes(paths) -> set:
    out = set()
    for f in paths:
        try:
            st = os.stat(f)
        except OSError:
            continue
        out.add((st.st_dev, st.st_ino))
    return out


def _retire_stale_links(plan: PrepPlan, old_manifest: dict | None) -> dict:
    """Unlink what the sandbox holds that `plan` no longer puts there — only
    links M110 made, never data:

    * a **light** in any ``lights/`` the plan doesn't put it in, and only when the
      same name is still in the target's ``lights/`` (a redundant hardlink, the
      `prune_rejected` rule — a vanished sub is never unlinked: it may be the last
      copy). A ``lights/`` left empty is removed, so a job the plan retired (the
      filter's split changed) stops being offered (`Sandbox.job_dirs`);
    * a **calibration** file in a job's ``darks/``/``flats/``/``biases/`` the plan
      doesn't link there, when M110 put it there: named in the previous manifest,
      or the same inode as a library or target calibration frame. Anything else
      is the user's: kept, and noted. An emptied tier dir is removed.

    Presets, ``process/``, ``archive/`` and every other file are left alone."""
    base = Path(plan.siril_dir)
    if not base.is_dir():
        return {"removed": 0, "notes": []}
    want: dict[Path, set] = {}
    for job in plan.jobs:
        for _src, dst in job.links:
            want.setdefault(Path(dst).parent, set()).add(Path(dst).name)
    for _src, dst in plan.calib_links:
        want.setdefault(Path(dst).parent, set()).add(Path(dst).name)
    live = {f.name for f in _lights(plan.target)}

    # what M110 linked before: the previous manifest's files, and anything that
    # is one of the library's / the target's own calibration frames
    owned_rel: set[str] = set()
    for job in (old_manifest or {}).get("jobs", []):
        for entry in (job.get("calibration") or {}).values():
            owned_rel.update(entry.get("files") or [])
    device = ((plan.manifest or {}).get("device")
              or (old_manifest or {}).get("device"))
    sources = [f for fs in _calib_frames(plan.target).values() for f in fs]
    if device:
        for tier in calibration.TIERS:
            d = config.calibration_dir(_safe_device_segment(device), tier)
            if d.is_dir():
                sources += [f for f in d.iterdir() if config.is_fits_file(f.name)]
    source_inodes = _inodes(sources)

    jobs = [base] + [p for p in sorted(base.iterdir())
                     if p.is_dir() and p.name not in _NOT_JOB_DIRS]
    removed, notes = 0, []
    for jd in jobs:
        ldir = jd / "lights"
        if ldir.is_dir():
            keep = want.get(ldir, set())
            for f in sorted(ldir.iterdir()):
                if (f.is_file() and config.is_light_frame(f.name)
                        and f.name not in keep and f.name in live):
                    f.unlink()
                    removed += 1
            _drop_if_empty(ldir)
        for tier in calibration.TIERS:
            tdir = jd / tier
            if not tdir.is_dir():
                continue
            keep = want.get(tdir, set())
            foreign = []
            for f in sorted(tdir.iterdir()):
                if not f.is_file() or not config.is_fits_file(f.name) or f.name in keep:
                    continue
                rel = f.relative_to(base).as_posix()
                if rel in owned_rel or _inodes([f]) & source_inodes:
                    f.unlink()
                    removed += 1
                else:
                    foreign.append(f.name)
            if foreign:
                where = tdir.relative_to(base).as_posix()
                notes.append(f"{where}/ also holds {len(foreign)} file(s) M110 did not "
                             f"link ({', '.join(foreign[:3])}"
                             f"{', …' if len(foreign) > 3 else ''}); left in place — "
                             "they are calibrated with too")
            _drop_if_empty(tdir)
    if removed:
        _log.info("prep %s: retired %d stale link(s)", plan.target, removed)
    return {"removed": removed, "notes": notes}


def _safe_device_segment(device: str) -> str:
    from .ingest import _safe_segment
    return _safe_segment(device)


# ── re-match: bring an existing sandbox's calibration up to date ─────────────
#
# A sandbox's calibration is matched at prep time. When the device library gains
# or loses frames, the target's own calibration changes, or the matching rules do
# (`calibration.MATCH_RULES`), the manifest's `calibration_key` goes stale and the
# next sync re-matches (`processing.rematch_calibration`): `plan_rematch` reads,
# `apply_rematch` writes through `apply_prep(rematch=True)`.

@dataclass
class RematchPlan:
    target: str
    # "none" (no sandbox / no lights), "skipped" (busy, or finished output waiting
    # to be imported — the next sync retries), "current" (key unchanged), or
    # "unchanged" / "changes" (re-planned: the links are already right, or not)
    status: str
    plan: PrepPlan | None = None
    changes: list = field(default_factory=list)
    key: str = ""

    @property
    def due(self) -> bool:
        """True when `apply_rematch` has something to write (links, or the stamp)."""
        return self.status in ("changes", "unchanged")


def _tier_desc(entry: dict | None) -> str:
    if not entry:
        return "none"
    if entry.get("kind") == "target":
        return f"this object's own ({len(entry.get('files') or [])} file(s))"
    temp = f", {entry['temp_c']:g} °C" if entry.get("temp_c") is not None else ""
    if entry.get("kind") == "raw-set":
        return f"{entry.get('frames')} raw frames{', ' + entry['night'] if entry.get('night') else ''}{temp}"
    lib = (entry.get("library") or [""])[0]
    return f"master {Path(lib).name}{temp}"


def _on_disk(base: Path) -> dict:
    """{folder: {"lights": set, tier: set}} for every job folder now on disk."""
    out = {}
    for jd in [base] + [p for p in sorted(base.iterdir())
                        if p.is_dir() and p.name not in _NOT_JOB_DIRS]:
        rec = {}
        for sub_ in ("lights", *calibration.TIERS):
            d = jd / sub_
            if d.is_dir():
                rec[sub_] = {f.name for f in d.iterdir()
                             if f.is_file() and config.is_fits_file(f.name)}
        if rec:
            out["." if jd == base else jd.name] = rec
    return out


def _describe_changes(plan: PrepPlan, old_manifest: dict | None) -> list[str]:
    base = Path(plan.siril_dir)
    disk = _on_disk(base)
    live = {f.name for f in _lights(plan.target)}
    old_jobs = {j["folder"]: j for j in (old_manifest or {}).get("jobs", [])}
    new_jobs = {j["folder"]: j for j in (plan.manifest or {}).get("jobs", [])}
    out: list[str] = []
    before = sorted(f for f, rec in disk.items() if rec.get("lights"))
    # a folder whose lights/ still holds links to subs no longer in the target is
    # kept (they may be the last copies — `_retire_stale_links`), so it stays
    after = sorted(set(new_jobs) | {f for f, rec in disk.items()
                                    if rec.get("lights", set()) - live})
    if before != after:
        out.append(f"job folders: {', '.join(before) or 'none'} → {', '.join(after)}")
    for folder, nj in sorted(new_jobs.items()):
        here = disk.get(folder, {})
        jd = base if folder == "." else base / folder
        for tier in calibration.TIERS:
            entry = (nj.get("calibration") or {}).get(tier)
            want = {Path(f).name for f in (entry or {}).get("files", [])}
            have = here.get(tier, set())
            if want == have:
                continue
            oe = (old_jobs.get(folder, {}).get("calibration") or {}).get(tier)
            old = (_tier_desc(oe) if oe and {Path(f).name for f in oe.get("files", [])} == have
                   else (f"{len(have)} file(s)" if have else "none"))
            out.append(f"{folder if folder != '.' else 'sandbox'}: {tier[:-1]} "
                       f"{old} → {_tier_desc(entry)}")
        want_l = {Path(d).name for job in plan.jobs if Path(job.job_dir) == jd
                  for _s, d in job.links}
        have_l = here.get("lights", set())
        # only what `_retire_stale_links` would really unlink: a link whose sub is
        # still in the target's lights/ (a vanished one is left for prune_rejected)
        gone_l = (have_l - want_l) & live
        if before == after and (want_l - have_l or gone_l):
            add, gone = len(want_l - have_l), len(gone_l)
            out.append(f"{folder if folder != '.' else 'sandbox'}: lights "
                       f"{'+' + str(add) if add else ''}{' ' if add and gone else ''}"
                       f"{'−' + str(gone) if gone else ''}")
        pp = jd / "presets" / PRESET_NAME
        job = next((j for j in plan.jobs if Path(j.job_dir) == jd), None)
        if job is not None and pp.exists():
            cur = _read_preset(pp)
            flips = [k for k in _CALIB_SWITCHES
                     if cur and k in job.preset and cur.get(k) != job.preset[k]]
            if flips and not any(l.startswith(f"{folder if folder != '.' else 'sandbox'}: ")
                                 and "lights" not in l for l in out):
                out.append(f"{folder if folder != '.' else 'sandbox'}: preset "
                           f"{', '.join(flips)} switch(es) to match what is linked")
    return out


def plan_rematch(target: str, force: bool = False, should_cancel=None) -> RematchPlan:
    """Read-only: is the target's sandbox calibration current, and if not, what
    would re-matching change? `force` re-plans even when the stamp matches."""
    base = config.siril_dir(target)
    if not base.is_dir() or not _has_lights(target):
        return RematchPlan(target, "none")
    old = read_manifest(base)
    device = calibration.target_facts(target, sample=3).get("device")
    key = calibration.calibration_key(target, device)
    # A current stamp is the common case and needs nothing, so it is decided
    # before the guards: `has_unimported_output` byte-compares every finished file
    # still sitting beside its imported copy, on every target, on every sync.
    if not force and old and old.get("calibration_key") == key:
        return RematchPlan(target, "current", key=key)
    if has_unimported_output(target) or roundtrip.sandbox_busy(target, SANDBOX):
        return RematchPlan(target, "skipped")
    plan = plan_prep(target, should_cancel=should_cancel)
    if not plan.total_lights:
        return RematchPlan(target, "none")
    changes = _describe_changes(plan, old)
    return RematchPlan(target, "changes" if changes else "unchanged", plan, changes,
                       plan.calibration_key)


def apply_rematch(rp: RematchPlan, user: bool = False, should_cancel=None) -> dict:
    """Write a `plan_rematch` result: retire stale links, link the new match,
    patch the preset switches, stamp the manifest. `user` = a person asked
    (raises `roundtrip.StackInProgress` while a stack runs); otherwise a busy
    sandbox or one with finished output to import is left for the next sync
    (``"busy": True``, nothing written)."""
    if not rp.due or rp.plan is None:
        return {"written": False, "busy": rp.status == "skipped"}
    t = rp.target
    if user:
        roundtrip.require_idle(t, SANDBOX)
    elif roundtrip.sandbox_busy(t, SANDBOX):
        return {"written": False, "busy": True}
    if has_unimported_output(t):
        return {"written": False, "busy": True}
    res = apply_prep(rp.plan, should_cancel=should_cancel, rematch=True)
    if rp.changes:
        _log.info("rematch %s: %s", t, "; ".join(rp.changes))
    # apply_prep's own "skipped" counts links already in place; "busy" is ours
    return {**res, "written": not res["cancelled"], "busy": False}


def autoprep(targets, should_cancel=None, only_missing: bool = False) -> dict:
    """Set up sandboxes for the given targets — idempotent, and **skips** any
    target whose sandbox already holds un-imported finished output or has a stack
    running in it (`roundtrip.sandbox_busy`: never disturbs in-progress/finished
    processing — the next sync retries). Qt-free.

    `only_missing=True` additionally skips any target that already has a `siril/`
    sandbox — so a refresh-time backfill creates only the absent ones and never
    rewrites an existing (possibly hand-edited) preset. The default (ingest) path
    re-runs the full prep so new lights get linked; a preset that no longer
    matches the proposal for the current frame count is returned in
    ``preset_conflicts`` for the caller to put to the user."""
    prepared, skipped, conflicts = [], [], []
    for target in targets:
        if should_cancel and should_cancel():
            break
        # Existence first: it is one stat, and on the refresh-time backfill nearly
        # every target already has its sandbox — listing its lights just to skip
        # it re-walked the whole store on every sync.
        if only_missing and config.siril_dir(target).exists():
            continue
        if not _lights(target):
            continue
        if has_unimported_output(target) or roundtrip.sandbox_busy(target, SANDBOX):
            skipped.append(target)
            continue
        plan = plan_prep(target, should_cancel=should_cancel)
        if plan.total_lights:
            res = apply_prep(plan, should_cancel=should_cancel)
            conflicts += res["preset_conflicts"]
            prepared.append(target)
    return {"prepared": prepared, "skipped": skipped, "preset_conflicts": conflicts}


def _sandbox_lights_dirs(base: Path) -> list[Path]:
    """Every ``lights/`` inside a sandbox — the root's *and* each per-filter job's.

    Deliberately wider than `_job_dirs`, which returns the per-filter dirs *instead
    of* the root once a target splits. A target that became multi-filter leaves its
    earlier single-filter ``siril/lights/`` behind (BUGS #28), and a stale job dir is
    exactly where a frame the user thinks they excluded would go on being stacked."""
    out = [base / "lights"] if (base / "lights").is_dir() else []
    out += [p / "lights" for p in sorted(base.iterdir())
            if p.is_dir() and (p / "lights").is_dir()]
    return out


def prune_rejected(target: str) -> dict:
    """Drop sandbox hardlinks for subs the user has since moved to ``rejected/`` (#110).

    `apply_prep` is add-only, so a sub rejected *after* prep keeps its hardlink in
    ``siril/[<FILTER>/]lights/`` and Siril goes on stacking it — without this the
    exclusion would only ever work on a target that had never been prepped, i.e. on
    none of the targets a user actually wants it for.

    Narrow on purpose, because the sandbox's posture is **never deletes**:

    * only files directly inside a job's ``lights/`` are considered — never the
      archive, the presets, the calibration links, or anything else the user put there;
    * a file is unlinked **only** when that same name is present in ``rejected/`` —
      the store still holds the frame and we are dropping a redundant link, not data.
      A sub that merely vanished from ``lights/`` is left alone and counted as an
      orphan: it may be the *last* copy (on a filesystem where `_link_or_copy` fell
      back to a byte copy it certainly is);
    * a target holding un-imported finished output, or with a stack running in it
      (a live m110-stack marker, or `process/` written in the last few minutes —
      Siril's `link` points its scratch at these very files), is skipped whole —
      the same guards `autoprep` uses, so an in-progress run is never disturbed.
    """
    base = config.siril_dir(target)
    if not base.is_dir():
        return {"pruned": 0, "orphans": 0, "skipped": False}
    if has_unimported_output(target) or roundtrip.sandbox_busy(target, SANDBOX):
        return {"pruned": 0, "orphans": 0, "skipped": True}

    rdir = config.rejected_dir(target)
    rejected = ({f.name for f in rdir.iterdir() if f.is_file()}
                if rdir.is_dir() else set())
    live = {f.name for f in _lights(target)}
    pruned = orphans = 0
    for ldir in _sandbox_lights_dirs(base):
        for f in sorted(ldir.iterdir()):
            if not f.is_file() or not config.is_light_frame(f.name) or f.name in live:
                continue
            if f.name in rejected:
                f.unlink()
                pruned += 1
            else:
                orphans += 1
    if pruned or orphans:
        _log.info("prune_rejected %s: unlinked %d rejected, left %d orphan(s)",
                  target, pruned, orphans)
    return {"pruned": pruned, "orphans": orphans, "skipped": False}

# ── import: the shared round-trip, wearing Siril's sandbox ───────────────────
#
# Detection, classification, collision handling, the import copy and the archive
# sweep all live in `roundtrip.py` — none of that was ever Siril-specific, and a
# second workflow (AstroWizard, ROADMAP 14b) needs exactly the same behaviour.
# What is Siril-specific is the descriptor below, and it is the whole difference:
# a sandbox holding literal `lights/` hardlinks, a Naztronomy preset and Siril's
# own `process/` scratch; per-filter job dirs; and a willingness to claim output
# left loose in the object dir, which is the mis-pointed-working-directory
# recovery (`-d` set to `Images/<target>/` instead of `Images/<target>/siril/`).
#
# The names below are re-exported rather than renamed at the call sites: the UI,
# `build_derived` and the test-suite all reach for `siril.scan_finished` /
# `siril.apply_import` / `siril.has_unimported_output`, and an extraction that is
# behaviour-preserving should not also be an API break.

# Kept in each job dir on cleanup, so the sandbox is ready for another run. Siril's
# `process/` scratch stays too: the tools manage it, and an archived copy is
# regenerable bytes multiplied by keep-N (see `config.SANDBOX_SCRATCH`).
# The prep's own records (the job groups, the masters manifest) are app guidance
# like next-steps.md: a run doesn't make them stale, the next prep rewrites them.
_ARCHIVE_KEEP = ({"lights", "darks", "flats", "biases",
                  "presets", "archive", "next-steps.md",
                  roundtrip.FAILED_LOGS_DIRNAME,
                  JOB_GROUPS_NAME, CALIBRATION_MANIFEST_NAME}
                 | config.SANDBOX_SCRATCH["siril"])

# Sandbox subdirs that never hold fresh, importable output: the hardlinked
# inputs, Siril's scratch, the preset, and prior archived runs.
# `stackhammer/` (`m110.stackhammer.MAPS_DIR`) is a Stackhammer stack's
# companions — its depth and rejection maps, FITS files that are not images to
# import. The stack itself sits at the top of the job folder like any other.
_SKIP_DIRS = {"lights", "process", "presets", "archive", "stackhammer",
              roundtrip.FAILED_LOGS_DIRNAME}

SANDBOX = roundtrip.Sandbox(
    id="siril",
    skip_dirs=frozenset(_SKIP_DIRS),
    scan_root=True,
    split_jobs=True,
    archive_keep=lambda child: child.name in _ARCHIVE_KEEP,
)

# Re-exports so `siril.X` keeps working for every existing caller and test.
FinishedItem = roundtrip.FinishedItem
ImportPlan = roundtrip.ImportPlan
_ROOT_SKIP_DIRS = roundtrip.ROOT_SKIP_DIRS
_OUTPUT_TIERS = roundtrip._OUTPUT_TIERS
_tier_of = roundtrip.tier_of
_classify = roundtrip.classify
_same_bytes = roundtrip.same_bytes
_resolve_import_dest = roundtrip.resolve_import_dest


def _sandbox_outputs(target: str):
    return roundtrip.sandbox_outputs(target, SANDBOX)


def _root_outputs(target: str):
    return roundtrip.root_outputs(target)


def _finished_outputs(target: str):
    return roundtrip.finished_outputs(target, SANDBOX)


def has_unimported_output(target: str) -> bool:
    """True if Siril left a finished output that isn't imported yet."""
    return roundtrip.has_unimported_output(target, SANDBOX)


def scan_finished(target: str, should_cancel=None) -> roundtrip.ImportPlan:
    """Read-only: finished outputs in the Siril sandbox (and loose in the object
    dir), classified + routed."""
    return roundtrip.scan_finished(target, SANDBOX, should_cancel)


def apply_import(target: str, selected_srcs, hero_src: str | None = None,
                 hero_slug: str | None = None, cleanup: str = "archive",
                 progress=None, should_cancel=None) -> dict:
    """Copy the selected finished outputs into the content tiers, optionally set
    a hero, and tidy the Siril sandbox. THE WRITER — callers confirm."""
    return roundtrip.apply_import(
        target, SANDBOX, selected_srcs, hero_src=hero_src, hero_slug=hero_slug,
        cleanup=cleanup, progress=progress, should_cancel=should_cancel)


def _job_dirs(base: Path) -> list[Path]:
    """The working dirs to tidy: per-filter subdirs (each has lights/) if mixed,
    else the sandbox root."""
    return SANDBOX.job_dirs(base)


def working_dirs(target: str) -> list[Path]:
    """The Siril working directories to offer for a target: the per-filter job
    dirs if the sandbox is split by filter, else the sandbox root. Empty when no
    sandbox exists yet. This is what "Process in Siril" points `-d` at."""
    base = config.siril_dir(target)
    if not base.is_dir():
        return []
    return _job_dirs(base)


def _archive_run(target: str) -> str:
    return roundtrip.archive_run(target, SANDBOX)
