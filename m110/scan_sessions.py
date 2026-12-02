#!/usr/bin/env python3
"""Scan Images/<target>/lights/ and emit the session index (sessions.jsonl).

Each line is one (date, object, exposure, filter) tuple from the FITS
filenames — the canonical session record. The scan is idempotent: re-running
overwrites sessions.jsonl with the current view of the FITS folder.

The (date, exposure, filter) key for each sub comes from the Seestar/mosaic
filename convention when it matches, else from the FITS header
(`DATE-OBS`/`EXPTIME`/`FILTER`) — so any device's subs (Dwarf 3, …) produce
sessions regardless of filename convention. Seestar filename convention:
  Light_<object>_<exp>s_<filter>_<YYYYMMDD>-<HHMMSS>.fit
  mosaic_<object>_<exp>s_<filter>_<YYYYMMDD>-<HHMMSS>.fit

Object field maps to the FITS folder name (which may differ from the catalog
slug — e.g. "M81 M82" folder covers both M81 and M82 catalog entries).
The folder name is preserved as `object_dir` and we also emit a list of
catalog slugs the session contributes to under `slugs`.

Mount mode is read from the FITS ``EQMODE`` header card — **both** the Seestar
and the DwarfLab Dwarf 3 write it (int ``1`` = Equatorial, ``0`` = Alt-Az), so it's
device-agnostic and per-user-correct. Only when it's absent (pre-``EQMODE`` firmware
or an unknown device) do we fall back to the legacy date heuristic below, which is
specific to *this* store's Seestar switchover and would mislabel anyone else.
"""
from __future__ import annotations

import json
import os
import re
import sys
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

# Ported into the M110 engine: paths resolve dynamically from config (so a
# changed data root / test monkeypatch takes effect without re-import).
from . import config  # noqa: E402

SKIP_DIRS = {"M42 copy", "M81 M82 orig", "Template"}
NEW_START = date(2026, 4, 4)
# Mount mode cutover: only the very first session (2026-03-13 M42) was Alt-Az.
# Everything from 2026-03-17 onward was EQ — well before the April 4 new-start.
EQ_FROM = date(2026, 3, 17)

PAT = re.compile(
    r"(?:Light|mosaic)_(.+?)_(\d+(?:\.\d+)?)s_(LP|IRCUT|UV|DARK)_"
    r"(\d{8})-(\d{6})\.fit",
    re.I,
)


def _session_key(path: Path,
                 cache: "_HeaderCache | None" = None) -> tuple[str, float, str] | None:
    """(iso_date, exposure_s, filter) for one light sub — the fields a session
    row buckets on. Fast path: the Seestar/mosaic filename convention (no header
    read). Fallback: read the FITS header (``DATE-OBS``/``EXPTIME``/``FILTER``) so
    device layouts with other filename conventions (Dwarf 3, …) still produce
    sessions. Returns None if neither yields a usable date+exposure.
    With `cache`, the header fallback is read once per file, not once per sync —
    a N.I.N.A. sub has no filename fast path, so without it every such sub's
    header was read on every sync."""
    m = PAT.search(path.name)
    if m:
        d = m.group(4)                          # YYYYMMDD
        iso = f"{d[:4]}-{d[4:6]}-{d[6:]}"
        return iso, float(m.group(2)), m.group(3).upper()
    if cache is not None:
        return _key_from(cache.observed(path))
    try:
        from astropy.io import fits
        return _key_from(_key_fields(fits.getheader(str(path))))
    except Exception:
        return None


def _key_fields(hdr) -> dict:
    """The header half of `_session_key`: the date (the site's LOCAL date when the
    header has it — N.I.N.A. writes DATE-LOC — the same convention as the Seestar
    filename clock; else DATE-OBS, UTC, which labels a western-hemisphere evening
    with tomorrow's date), EXPTIME and the profile-renamed filter (N.I.N.A.'s
    Seestar IR → IRCUT)."""
    from . import capture_profiles
    try:
        exp = float(hdr.get("EXPTIME"))
    except (TypeError, ValueError):
        exp = None
    return {"date_local": str(hdr.get("DATE-LOC") or hdr.get("DATE-OBS") or "").strip()
            or None,
            "exptime": exp,
            "filter": (capture_profiles.filter_name(hdr) or "").upper()}


def _key_from(fields: dict) -> tuple[str, float, str] | None:
    iso = (fields.get("date_local") or "").split("T", 1)[0]   # 'YYYY-MM-DD'
    exp = fields.get("exptime")
    if len(iso) != 10 or exp is None or not exp > 0:
        return None
    return iso, exp, fields.get("filter") or ""


def _read_date_obs(path: Path) -> str | None:
    """One sub's ``DATE-OBS`` — the **UTC** instant it was exposed — or None.

    Deliberately not taken from the filename, which carries the same moment in
    *local* time (`…_20260816-221509.fit` is `2026-08-17T04:14Z`). That six-hour
    difference is invisible until you compare a filename-derived time against a
    header-derived one, which is what the session/stack freshness check does.
    """
    try:
        from astropy.io import fits
        obs = str(fits.getheader(str(path)).get("DATE-OBS") or "").strip()
    except Exception:
        return None
    return obs or None


def _session_bounds(files: list[Path],
                    cache: "_HeaderCache | None" = None) -> tuple[str | None, str | None]:
    """(first_obs, last_obs) for one session-segment, as UTC ISO strings.

    Reads **two** headers, not one per frame: subs within a segment are exposed
    in sequence and their device filenames are timestamped, so name order is
    capture order. The names decide *which* files to read — ordering, which is
    what a filename is trustworthy for — while both timestamps still come from
    the headers. Falls back to scanning every header only if an end file has no
    readable ``DATE-OBS``, so an odd file can't silently truncate the window.
    With `cache`, each ``DATE-OBS`` is read once per file, not once per sync.
    """
    if not files:
        return None, None
    read = (lambda f: cache.observed(f)["date_obs"]) if cache is not None else _read_date_obs
    ordered = sorted(files, key=lambda p: p.name)
    first, last = read(ordered[0]), read(ordered[-1])
    if first and last:
        return first, last
    stamps = sorted(s for s in (read(f) for f in ordered) if s)
    return (stamps[0], stamps[-1]) if stamps else (None, None)


# ── per-segment capture facts: telescope, gain, sensor temperature ────────────
# Read from a bounded sample of each segment's subs (first, last and up to
# `_SAMPLE_BETWEEN` evenly spaced between, in capture order) and cached per file.
# Dense on purpose: the on-device dark switch (rule v2) is path-dependent, so a
# sparse sample can step over the window where a switch happened and then never
# make it (≈4 min spacing on a 3 h run ≈ a few tenths of a °C of cooling)
# in derived/ — keyed on name + size, since a raw sub never changes — so an
# unchanged store re-reads no headers on refresh. The cache is derived state:
# safe to delete, rebuilt on the next scan.
_SAMPLE_BETWEEN = 46
_HEADER_CACHE_NAME = "session_headers.json"


def _sample(ordered: list[Path]) -> list[Path]:
    if len(ordered) <= _SAMPLE_BETWEEN + 2:
        return ordered
    step = (len(ordered) - 1) / (_SAMPLE_BETWEEN + 1)
    idx = sorted({round(i * step) for i in range(_SAMPLE_BETWEEN + 2)})
    return [ordered[i] for i in idx]


class _HeaderCache:
    """{"<object_dir>/<file>": {"size", "telescop", "gain", "binning", "temp_c",
    "device", "darks_applied", "capture", "date_obs", "eqmode", "date_local",
    "exptime", "filter"}}.

    The last five (segment bounds, mount mode, and `_session_key` for a sub with
    no Seestar filename) joined the entry later: an entry without them gets them
    on first use (`observed`), one header read, instead of every sampled sub being
    re-read after an upgrade."""

    def __init__(self):
        self.path = config.DERIVED_DIR / _HEADER_CACHE_NAME
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}
        self.used: set[str] = set()
        self.dirty = False

    def facts(self, f: Path) -> dict:
        key = f"{f.parent.parent.name}/{f.name}"
        self.used.add(key)
        try:
            size = f.stat().st_size
        except OSError:
            size = None
        hit = self.data.get(key)
        # An entry from before the capture profiles (#203) has no "capture": read
        # the header again once, so an old cache heals on the next Sync.
        if hit and hit.get("size") == size and "capture" in hit:
            return hit
        facts = {"size": size, **_read_capture_facts(f)}
        self.data[key] = facts
        self.dirty = True
        return facts

    def observed(self, f: Path) -> dict:
        """`facts` with the sub's ``DATE-OBS`` (UTC, or None), ``EQMODE`` (True/False,
        or None when absent) and the `_session_key` fields — header values, cached
        like the rest."""
        facts = self.facts(f)
        if any(k not in facts for k in _OBSERVED_KEYS):
            seen = _read_observed(f)
            if seen is None:                 # unreadable is not absent: don't keep it
                return {**facts, **dict.fromkeys(_OBSERVED_KEYS)}
            facts.update(seen)
            self.dirty = True
        return facts

    def save(self):
        stale = set(self.data) - self.used
        if not (self.dirty or stale):
            return
        for k in stale:
            del self.data[k]
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, sort_keys=True), encoding="utf-8")
        except OSError:
            pass                                 # a cache; the scan result stands


_OBSERVED_KEYS = ("date_obs", "eqmode", "date_local", "exptime", "filter")


def _observed_fields(h) -> dict:
    obs = str(h.get("DATE-OBS") or "").strip()
    return {"date_obs": obs or None, "eqmode": _eqmode_value(h.get("EQMODE")),
            **_key_fields(h)}


def _read_observed(path: Path) -> dict | None:
    """``date_obs`` / ``eqmode`` from the header, or None when it can't be read."""
    try:
        from astropy.io import fits
        return _observed_fields(fits.getheader(str(path)))
    except Exception:
        return None


def _read_capture_facts(path: Path) -> dict:
    from . import capture_profiles
    out = {"telescop": None, "gain": None, "binning": None, "temp_c": None,
           "device": None, "darks_applied": False, "capture": "generic"}
    try:
        from astropy.io import fits
        h = fits.getheader(str(path))
    except Exception:
        return out                    # no date_obs/eqmode: `observed` asks again
    out.update(capture_profiles.facts(h))
    out.update(_observed_fields(h))
    tel = h.get("TELESCOP")
    temp = h.get("CCD-TEMP") if h.get("CCD-TEMP") is not None else h.get("DET-TEMP")
    for key, val, cast in (("gain", h.get("GAIN"), int), ("binning", h.get("XBINNING"), int),
                           ("temp_c", temp, lambda v: round(float(v), 2))):
        try:
            out[key] = cast(val) if val is not None else None
        except (TypeError, ValueError):
            pass
    out["telescop"] = (str(tel).strip() or None) if tel not in (None, "") else None
    return out


def _capture_fields(files: list[Path], exp: float, cache: "_HeaderCache",
                    libraries: dict) -> dict:
    """The per-session capture facts and, for a device that dark-subtracts on
    board, which library darks it most likely applied (calibration.applied_darks,
    rule v2, simulated over the sampled subs in capture order) and the widest gap
    between a sampled sub's temperature and the dark in use for it."""
    from . import calibration, devices
    ordered = sorted(files, key=lambda p: p.name)        # name order = capture order
    sample = _sample(ordered)
    facts = [cache.facts(f) for f in sample]
    temps = [ff["temp_c"] for ff in facts if ff.get("temp_c") is not None]
    tel = next((ff["telescop"] for ff in facts if ff.get("telescop")), None)
    device = next((ff["device"] for ff in facts if ff.get("device")), None)
    applied = any(ff.get("darks_applied") for ff in facts)
    gain = next((ff["gain"] for ff in facts if ff.get("gain") is not None), None)
    binning = next((ff["binning"] for ff in facts if ff.get("binning") is not None), None)
    out = {
        "telescop": tel, "gain": gain,
        "temp_first": facts[0].get("temp_c") if facts else None,
        "temp_last": facts[-1].get("temp_c") if facts else None,
        "temp_min": min(temps) if temps else None,
        "temp_max": max(temps) if temps else None,
        "dark_ref": None, "dark_temp_c": None, "dark_gap_c": None,
        "dark_link": None, "dark_rule": None, "dark_refs": [],
    }
    # Only frames dark-subtracted when saved (the Seestar app, by capture path —
    # capture_profiles) had a library dark applied on the device to infer.
    if not ordered or not applied or not device:
        return out
    if device not in libraries:
        libraries[device] = calibration.library(device).get("darks", [])
    used = calibration.applied_darks(
        [(f.name, ff.get("temp_c")) for f, ff in zip(sample, facts)],
        exptime=exp, gain=gain, binning=binning, masters=libraries[device])
    if not used or used[0] is None:
        return out
    first = used[0]
    gaps = [g for g in (ad.gap(ff.get("temp_c")) for ad, ff in zip(used, facts))
            if g is not None]
    refs = list(dict.fromkeys(ad.master.path.name for ad in used))
    out.update(dark_ref=first.master.path.name, dark_temp_c=first.master.temp_c,
               dark_gap_c=round(max(gaps), 1) if gaps else None,
               dark_link=first.link, dark_rule=first.rule, dark_refs=refs)
    return out


def _device_of(subs: list[Path], cache: "_HeaderCache"):
    """A function giving each sub of one target folder its (device key, capture
    profile id). A folder is almost always one telescope's, shot one way, so a
    bounded sample decides: if every sampled sub agrees, the whole folder is that
    and no other header is read. Only when the sample shows two or more does every
    sub's header get read (once — `_HeaderCache` keeps it)."""
    from . import devices

    def key_of(f: Path) -> tuple[str, str]:
        ff = cache.facts(f)
        return (ff.get("device") or devices.folder_name(ff.get("telescop")),
                ff.get("capture") or "generic")

    seen = {key_of(f) for f in _sample(subs)}
    if len(seen) <= 1:
        only = next(iter(seen), (devices.UNKNOWN, "generic"))
        return lambda f: only
    return key_of


def _read_eqmode(path: Path) -> bool | None:
    """Reported mount mode from the FITS ``EQMODE`` card: ``True`` (Equatorial) /
    ``False`` (Alt-Az), or ``None`` when unreadable or absent. **Both** the Seestar
    and the DwarfLab Dwarf 3 write ``EQMODE`` (int ``0``/``1``, comment "Equatorial
    mode"), so this is device-agnostic; ``None`` covers a non-FITS stub or firmware
    predating the card (verified absent on some Dec-2025 Dwarf subs)."""
    try:
        from astropy.io import fits
        val = fits.getheader(str(path)).get("EQMODE")
    except Exception:
        return None
    return _eqmode_value(val)


def _eqmode_value(val) -> bool | None:
    """An ``EQMODE`` card's value as True/False, or None when absent or unparseable."""
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, str):
        s = val.strip().lower()
        if s in ("1", "true", "t", "yes"):
            return True
        if s in ("0", "false", "f", "no"):
            return False
    return None


def _mount_mode(rep_path: Path | None, session_date: date,
                cache: "_HeaderCache | None" = None) -> str:
    """Mount mode for a session — the reported ``EQMODE`` header card if present
    (authoritative, device-agnostic), else the legacy date heuristic. The date rule
    (:data:`EQ_FROM`) is specific to this store's Seestar switchover: a fine last-resort
    guess for pre-``EQMODE`` data, wrong for anyone else — so header truth always wins."""
    if rep_path is not None:
        eq = (cache.observed(rep_path)["eqmode"] if cache is not None
              else _read_eqmode(rep_path))
        if eq is not None:
            return "EQ" if eq else "Alt-Az"
    return "EQ" if session_date >= EQ_FROM else "Alt-Az"


def slugify(name: str) -> str:
    s = name.strip().lower()
    s = re.sub(r"[/\s_]+", "-", s)
    s = re.sub(r"[^a-z0-9\-]", "", s)
    s = re.sub(r"-+", "-", s).strip("-")
    return s


# Words a capture folder adds to an object's name to describe *how* it was shot,
# not *what* was shot. "M42_mosaic" is still M42's frames.
_DECORATIONS = {"mosaic", "panel", "panels", "pane"}


def undecorated_name(folder_name: str) -> str:
    """A capture folder's name with any trailing framing decoration removed
    ("NGC 6888_mosaic" → "NGC 6888").

    The *object* is what was shot; the decoration says how. Used when promoting
    an off-catalog target so a later plain capture of the same thing lands on
    the same object instead of creating a second one.
    """
    name = folder_name.strip()
    while True:
        for sep in ("_", "-", " "):
            head, found, tail = name.rpartition(sep)
            if found and tail.lower() in _DECORATIONS and head.strip():
                name = head.strip()
                break
        else:
            return name


def is_decorated_target(folder_name: str) -> bool:
    """Whether a capture folder names a *framing* of an object rather than the
    object plainly — "M42_mosaic" vs "M42".

    Frames shot as a mosaic aren't co-stackable with a single-frame capture of
    the same object, so they're the same object but a separate dataset.
    """
    s = slugify(folder_name)
    return _undecorated(s) != s


def _undecorated(slug: str) -> str:
    """`slug` with any trailing capture decoration removed ("ngc-7000-mosaic"
    → "ngc-7000"). Returns it unchanged when there is none."""
    parts = slug.split("-")
    while len(parts) > 1 and parts[-1] in _DECORATIONS:
        parts.pop()
    return "-".join(parts)


def folder_to_slugs(folder_name: str, catalog_slugs: set[str]) -> list[str]:
    """Map an FITS folder name to the catalog slugs it contributes to.

    Multi-object frames like "M81 M82" → ["m81", "m82"].
    Suffix forms like "M42_mosaic" → ["m42"].
    NGC3628 → ["ngc-3628"] via space-before-digit fallback.
    """
    # A folder naming 2+ catalog objects is a *combined capture target* and must
    # ALWAYS split into its members — checked before the whole-slug match below,
    # which would otherwise return a combined pseudo-object slug ("m81-m82") the
    # moment one exists in the Library, silently under-counting the pair (#40c).
    # Order matters: this is what makes the fix self-healing rather than dependent
    # on the Library never containing such an entry.
    # Spaced designations are collapsed first ("M 97 M 108" → "M97 M108") so the
    # split works whichever way the designations are typed.
    # Each part resolves as a designation first: NGC/IC slugs are hyphenated
    # ("NGC2024" → ngc-2024), which a bare slugify ("ngc2024") never finds — so a
    # "NGC 2024 IC 434" target (N.I.N.A., named for a field) split into nothing.
    from .catalog import slug_for_designation
    parts = re.split(r"\s+", re.sub(r"([A-Za-z]+)\s+(\d)", r"\1\2", folder_name))
    out = list(dict.fromkeys(
        ps for ps in ((slug_for_designation(p) or slugify(p)) for p in parts)
        if ps in catalog_slugs))
    if len(out) >= 2:
        return out
    s = slugify(folder_name)
    # A folder named by a *catalog number* ("C 6") names an object the reference
    # keys by its primary designation (ngc-6543), so ask catalog membership.
    by_desig = slug_for_designation(folder_name)
    if by_desig in catalog_slugs:
        return [by_desig]
    # A *spaced* decorated target — "M 31_mosaic", exactly as the Seestar names a
    # mosaic — slugifies to "m-31-mosaic", whose undecorated form "m-31" is not a
    # reference key (that's "m31"); only the designation index knows "M 31" is
    # M31. So strip the decoration from the *name* and ask membership, the same
    # way a plain "M 31" folder already resolves just above. Without this the
    # folder fell through to "no catalog object" and was promoted as a second,
    # coordinate-less "M 31" beside the real M31.
    base_name = undecorated_name(folder_name)
    if base_name != folder_name:
        by_desig = slug_for_designation(base_name)
        if by_desig in catalog_slugs:
            return [by_desig]
    # A decorated capture target ("M42_mosaic") is still that object's frames.
    # This runs *before* the whole-folder match on purpose: once a stray
    # "m42-mosaic" entry exists in the Library it would otherwise match itself
    # forever, and the pollution becomes self-sustaining.
    base = _undecorated(s)
    if base != s and base in catalog_slugs:
        return [base]
    if s in catalog_slugs:
        return [s]
    if out:
        return out
    s2 = slugify(re.sub(r"([A-Za-z]+)(\d)", r"\1 \2", folder_name))
    if s2 in catalog_slugs:
        return [s2]
    stem = s.split("-")[0]
    if stem in catalog_slugs:
        return [stem]
    return []


def load_catalog_slugs() -> set[str]:
    """Slugs a capture folder may map to: the user's Library **plus** the bundled
    reference.

    Including the reference is load-bearing for multi-object folders (#40c): a
    combined capture like "M81 M82" must split into `m81` + `m82` — both real
    catalog objects — so the pair's integration credits *both*. Against the Library
    alone, a fresh store maps it to nothing, which is what let it get promoted into
    a synthetic `m81-m82` "object" that then shadowed the split forever.
    """
    slugs: set[str] = set()
    cat_path = config.LIBRARY_TOML
    if cat_path.exists():
        try:
            import tomllib
        except ImportError:
            import tomli as tomllib  # type: ignore
        with cat_path.open("rb") as f:
            slugs |= set(tomllib.load(f).get("catalog", {}).keys())
    else:
        print(f"warning: {cat_path} not found; Library slugs skipped",
              file=sys.stderr)
    from .catalog import load_reference        # local: avoids an import cycle
    slugs |= set(load_reference())
    return slugs


def scan(checkpoint=None) -> list[dict]:
    """`checkpoint()`, when given, is called per object folder and per session
    segment and may raise to abandon the scan (it only reads, so that's safe)."""
    images = config.IMAGES_DIR
    if not images.is_dir():
        print(f"Images dir not found: {images}", file=sys.stderr)
        sys.exit(1)

    catalog_slugs = load_catalog_slugs()
    rows: list[dict] = []
    cache = _HeaderCache()
    libraries: dict = {}                     # device → its library darks (one read)

    for obj_dir in sorted(images.iterdir()):
        if checkpoint:
            checkpoint()
        if not obj_dir.is_dir() or obj_dir.name in SKIP_DIRS:
            continue
        lights = obj_dir / "lights"
        if not lights.is_dir():
            continue

        # Bucket by (iso-date, exp, filt, device) to compress to one row per
        # session-segment. Each light's (date, exp, filter) comes from the filename
        # (Seestar fast path) or its FITS header (device-agnostic fallback — see
        # `_session_key`); its device from `_device_of` (one TELESCOP for the
        # whole folder unless a sample shows two scopes shot it).
        bucket: dict[tuple, int] = defaultdict(int)
        rep: dict[tuple, Path] = {}                      # one sub per bucket → EQMODE read
        members: dict[tuple, list[Path]] = defaultdict(list)
        with os.scandir(lights) as it:       # the entry's type: no stat per sub
            subs = sorted(Path(e.path) for e in it
                          if config.is_fits_file(e.name) and e.is_file())
        device_of = _device_of(subs, cache)
        for f in subs:
            key = _session_key(f, cache)
            if key is None:
                continue
            key = (*key, *device_of(f))
            bucket[key] += 1
            rep.setdefault(key, f)
            members[key].append(f)

        slugs = folder_to_slugs(obj_dir.name, catalog_slugs)
        for (iso, exp, filt, device, capture), n in sorted(bucket.items()):
            if checkpoint:
                checkpoint()
            session_date = datetime.strptime(iso, "%Y-%m-%d").date()
            # One header per session-segment (mount mode is constant within a
            # capture run), read once and then kept in the header cache.
            mount_mode = _mount_mode(rep.get((iso, exp, filt, device, capture)), session_date,
                                     cache)
            # The segment's real UTC window. `date` is each sub's *local*
            # calendar date (the filename clock or DATE-LOC; UTC on the DATE-OBS
            # fallback), not a UTC day and not an observing-night label: an
            # evening sub dated the 16th can carry a DATE-OBS on the 17th, and a
            # run crossing local midnight splits into two rows. Anything
            # comparing a session to a timestamped event (a stack's FITS `DATE`)
            # has to use these.
            first_obs, last_obs = _session_bounds(members[(iso, exp, filt, device, capture)],
                                                  cache)
            row = {
                "date": iso,
                "object_dir": obj_dir.name,
                "slugs": slugs,
                "frames": n,
                "exposure_s": exp if exp != int(exp) else int(exp),
                "filter": filt,
                "integration_min": round(n * exp / 60.0, 2),
                "mount_mode": mount_mode,
                "pre_new_start": session_date < NEW_START,
                "first_obs": first_obs,      # UTC DATE-OBS of the segment's
                "last_obs": last_obs,        # earliest / latest sub (None if unreadable)
                **_capture_fields(members[(iso, exp, filt, device, capture)], exp, cache, libraries),
                "device": device,            # capture_profiles.device_key, or "unknown"
                "capture": capture,          # capture profile id (seestar-app, nina, …)
            }
            rows.append(row)
    cache.save()
    rows.sort(key=lambda r: (r["date"], r["object_dir"], r["exposure_s"]))
    return rows


def write_jsonl(rows: list[dict]):
    out = config.SESSIONS_JSONL
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def main():
    rows = scan()
    write_jsonl(rows)
    by_dir: dict[str, dict] = {}
    for r in rows:
        d = by_dir.setdefault(r["object_dir"],
                              {"frames": 0, "min": 0.0, "sessions": set()})
        d["frames"] += r["frames"]
        d["min"] += r["integration_min"]
        d["sessions"].add(r["date"])
    print(f"Wrote {len(rows)} session rows to {config.SESSIONS_JSONL}")
    print(f"  {len(by_dir)} object folders, "
          f"{sum(d['frames'] for d in by_dir.values())} total frames")


if __name__ == "__main__":
    main()
