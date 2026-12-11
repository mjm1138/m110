#!/usr/bin/env python3
"""Join catalog + sessions into derived rollups.

Outputs (under the hidden internal store, config.DERIVED_DIR):
  totals.json     — per-object integration totals & status
  summary.json    — category roll-ups for the dashboard
  processing.json — per-target processing status / queue
  goals.json      — active goals with per-goal progress
  devices.json    — per-device rollup (calibration.device_rollup)

`compute` builds them in memory and `write` writes them; `refresh.run_refresh`
calls both, `refresh.rederive` (= `main`) re-derives from `sessions.jsonl`.

Target *ranking* is the prioritizer's job (``m110/prioritize.py`` →
``prioritized.json``); the legacy curated ``priorities.toml`` → ``priorities.json``
path was retired (PLANNING_ROADMAP Phase 1.1).
"""
from __future__ import annotations

import json
import os
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

# Ported into the M110 engine.
from . import config  # noqa: E402

try:
    import tomllib
except ImportError:
    import tomli as tomllib  # type: ignore

# Paths resolve dynamically from config (so a changed data root / test
# monkeypatch takes effect without re-import).

# SNR floor (minutes): on a low-cost smart-scope sensor it takes ~90 min just to
# beat down read/thermal noise, so nothing counts as "deep" below this. Also the
# default for clusters/globulars/asterisms and unknown types (bright, but the SNR
# floor still applies).
DEEP_STACK_MIN = 90

# Type-aware deep-stack threshold (minutes) for the types that need *more* than the
# floor. Required integration scales with surface brightness — galaxies want time
# for faint outer arms, diffuse nebulae (incl. Sharpless) want hours. Calibrated to
# S50 experience with the user. Types not listed fall back to DEEP_STACK_MIN. It is
# the *default* integration goal: `integration_goals` scales it by each telescope's
# f-ratio and lets the user override it per object and model, and that one resolver
# drives both the status badge and the prioritizer, so they always agree.
DEEP_MIN_BY_TYPE = {
    "planetary": 180,       # bright core comes fast; faint halo/colour wants more
    "galaxy": 240,
    "galaxy_group": 240,
    "reflection": 360,
    "emission": 360,
    "emission_snr": 360,
    "dark_nebula": 360,
}


def deep_threshold(obj_type: str) -> int:
    """Minutes of integration at which an object of ``obj_type`` reads as a deep
    stack. Falls back to :data:`DEEP_STACK_MIN` for unknown/off-catalog types."""
    return DEEP_MIN_BY_TYPE.get((obj_type or "").lower(), DEEP_STACK_MIN)
PROCESSED_EXTS = (".fit", ".fits", ".tif", ".tiff")
# Hand-finished renders (finished/) are raster exports, not FITS stacks — but
# they're still processed output. An imported library (e.g. the Astronomy
# sibling) often carries only a finished render with no raw Siril stack, and
# must not read as "not processed".
FINISHED_EXTS = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".fit", ".fits")
SKIP_DIRS = {"M42 copy", "M81 M82 orig", "Template"}


def load_toml(path: Path) -> dict:
    with path.open("rb") as f:
        return tomllib.load(f)


def load_sessions() -> list[dict]:
    sessions = config.SESSIONS_JSONL
    if not sessions.exists():
        return []
    rows = []
    with sessions.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def fmt_hm(minutes: float) -> str:
    h = int(minutes // 60)
    m = int(round(minutes - h * 60))
    if m == 60:
        h += 1
        m = 0
    return f"{h}:{m:02d}"


def slug_to_priority_id(slug: str, catalog: dict) -> str:
    """Display id for a slug — prefer catalog id, else uppercase slug."""
    return catalog.get(slug, {}).get("id", slug.upper())


def _device_bucket() -> dict:
    return {"frames": 0, "integration_min": 0.0, "session_dates": set()}


def session_device(s: dict) -> str:
    """A session row's device key (`devices.folder_name`). Rows written before the
    split carry only ``telescop``; a row with neither is ``"unknown"``."""
    from . import devices
    return s.get("device") or devices.folder_name(s.get("telescop"))


def _add_device(by_device: dict, s: dict) -> None:
    d = by_device[session_device(s)]
    d["frames"] += s["frames"]
    d["integration_min"] += s["integration_min"]
    d["session_dates"].add(s["date"])


def _device_totals(by_device: dict) -> dict:
    return {dev: {"frames": d["frames"],
                  "integration_min": round(d["integration_min"], 2),
                  "session_count": len(d["session_dates"])}
            for dev, d in sorted(by_device.items())}


def _by_model(by_device: dict, goal_for, registry: dict) -> dict:
    """Pool a ``by_device`` bucket map by telescope model and grade each model
    against its integration goal. `goal_for(model)` → ``(minutes, source)``."""
    from . import integration_goals as ig
    pooled: dict[str, dict] = {}
    for dev, d in sorted(by_device.items()):
        m = pooled.setdefault(ig.model_key(dev, registry),
                              {"integration_min": 0.0, "frames": 0, "devices": []})
        m["integration_min"] += d["integration_min"]
        m["frames"] += d["frames"]
        m["devices"].append(dev)
    out = {}
    for model, m in sorted(pooled.items()):
        goal, source = goal_for(model)
        out[model] = {
            "integration_min": round(m["integration_min"], 2),
            "frames": m["frames"],
            "devices": m["devices"],
            "goal_min": goal,
            "goal_source": source,
            "fraction": round(ig.fraction(m["integration_min"], goal), 3),
            "status": ig.state(m["integration_min"], goal),
        }
    return out


def _status_fields(by_model: dict) -> dict:
    """The object/folder-level ``status`` — its most advanced model — plus that
    model's ``progress`` (0..1), for the "62% of goal" pill."""
    from . import integration_goals as ig
    best = ig.rollup(by_model)
    if best is None:
        return {"status": ig.INITIAL, "progress": 0.0, "progress_model": None}
    model, entry = best
    return {"status": entry["status"], "progress": entry["fraction"],
            "progress_model": model}


def build_totals(catalog: dict, sessions: list[dict], registry: dict | None = None,
                 goals: dict | None = None) -> dict:
    """For each captured slug, aggregate sessions and compute status.

    A "captured slug" is any catalog slug that appears in at least one
    session's `slugs` list. Status is graded per telescope model against its
    integration goal (`integration_goals`); the object's ``status`` is its most
    advanced model. `registry` / `goals` default to the store's files.
    """
    from . import devices, integration_goals as ig
    registry = devices.load_registry() if registry is None else registry
    goals = ig.load() if goals is None else goals

    def _type(slug):
        return (catalog.get(slug) or {}).get("type")
    by_slug: dict[str, dict] = defaultdict(lambda: {
        "frames": 0,
        "integration_min": 0.0,
        "session_count": 0,
        "session_dates": set(),
        "filters": set(),
        "exposures": set(),
        "first_capture": None,
        "last_capture": None,
        "has_pre_new_start": False,
        "session_refs": [],   # indices into sessions list
        "framings": {},       # {target: {counted, frames, integration_min, …}}
        "by_device": defaultdict(_device_bucket),
    })

    # Also track per-object-folder totals (composite frames like M81/M82
    # count once per shared session, but the slug version doubles them).
    folder_totals: dict[str, dict] = defaultdict(lambda: {
        "frames": 0,
        "integration_min": 0.0,
        "session_dates": set(),
        "filters": set(),
        "exposures": set(),
        "slugs": set(),
        "has_pre_new_start": False,
        "by_device": defaultdict(_device_bucket),
    })

    # An object's sessions, split by the framing they were shot in. A mosaic of
    # M42 is M42's sky, but its frames don't stack with a single-frame capture —
    # so summing them into one "integration" would claim a depth no single stack
    # has, and could promote an object to "deep" when neither framing is. Kept
    # per framing here and resolved after the loop.
    from . import scan_sessions as _scan
    per_framing: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))

    for i, s in enumerate(sessions):
        for slug in s.get("slugs", []):
            per_framing[slug][s["object_dir"]].append(i)

    for slug, framings in per_framing.items():
        plain = [f for f in framings if not _scan.is_decorated_target(f)]
        # Fall back to every framing when there is no plain one: an object
        # captured *only* as a mosaic has that mosaic as its capture, and must
        # not read as zero hours.
        counted = plain or list(framings)
        for folder in counted:
            for i in framings[folder]:
                s = sessions[i]
                t = by_slug[slug]
                t["frames"] += s["frames"]
                t["integration_min"] += s["integration_min"]
                t["session_dates"].add(s["date"])
                t["filters"].add(s["filter"])
                t["exposures"].add(s["exposure_s"])
                if s.get("pre_new_start"):
                    t["has_pre_new_start"] = True
                t["session_refs"].append(i)
                _add_device(t["by_device"], s)
        by_slug[slug]["framings"] = {
            folder: {
                "counted": folder in counted,
                "frames": sum(sessions[i]["frames"] for i in idxs),
                "integration_min": round(
                    sum(sessions[i]["integration_min"] for i in idxs), 2),
                "session_count": len({sessions[i]["date"] for i in idxs}),
            }
            for folder, idxs in framings.items()
        }

    for s in sessions:
        f = folder_totals[s["object_dir"]]
        f["frames"] += s["frames"]
        f["integration_min"] += s["integration_min"]
        f["session_dates"].add(s["date"])
        f["filters"].add(s["filter"])
        f["exposures"].add(s["exposure_s"])
        f["slugs"].update(s.get("slugs", []))
        if s.get("pre_new_start"):
            f["has_pre_new_start"] = True
        _add_device(f["by_device"], s)

    # Targets captured *only* as in-app device stacks have no raw light frames, so
    # they produce no sessions and are absent from the loop above — yet they're real
    # captures (and `add_captured_objects` promotes them on exactly this signal). Add
    # a zero-integration folder/slug entry so they show up in the gallery / status /
    # `targets_for_slug` like any other capture (no subs → 0 min, status "initial").
    from . import scan_sessions
    # Library ∪ bundled reference — a combined folder ("M81 M82") must split into
    # its member objects, which the Library alone can't do before they're captured.
    from .catalog import load_reference
    slugset = set(catalog) | set(load_reference())
    images = config.IMAGES_DIR
    if images.is_dir():
        for d in sorted(p for p in images.iterdir() if p.is_dir()):
            if d.name in folder_totals or not (d / config.DEVICE_STACKS_DIRNAME).is_dir():
                continue
            slugs = (scan_sessions.folder_to_slugs(d.name, slugset)
                     or [scan_sessions.slugify(d.name)])
            folder_totals[d.name]["slugs"].update(slugs)
            for slug in slugs:
                by_slug[slug]                    # touch → default zero entry

    # Finalise — convert sets, compute derived fields, attach status.
    out = {}
    for slug, t in by_slug.items():
        dates = sorted(t["session_dates"])
        by_model = _by_model(
            t["by_device"],
            lambda model, slug=slug: ig.resolve(slug, _type(slug), model, goals, registry),
            registry)
        out[slug] = {
            "id": slug_to_priority_id(slug, catalog),
            "frames": t["frames"],
            "integration_min": round(t["integration_min"], 2),
            "integration_hms": fmt_hm(t["integration_min"]),
            "session_count": len(dates),
            "session_dates": dates,
            "first_capture": dates[0] if dates else None,
            "last_capture": dates[-1] if dates else None,
            "filters": sorted(t["filters"]),
            "exposures": sorted(t["exposures"]),
            "has_pre_new_start": t["has_pre_new_start"],
            # Every framing this object was shot in, and whether it counts toward
            # the integration above (a mosaic beside a plain capture does not).
            "framings": t["framings"],
            # The same counted integration, split by the telescope that shot it.
            "by_device": _device_totals(t["by_device"]),
            # ...and pooled by telescope model, each graded against its own goal.
            "by_model": by_model,
            **_status_fields(by_model),
        }

    def _folder_goal(slugs, model):
        # A folder can feed several objects (e.g. "M81 M82"); per model, use the
        # most demanding of their goals so a faint member isn't marked done early.
        resolved = [ig.resolve(s, _type(s), model, goals, registry) for s in slugs]
        return max(resolved, default=(ig.default_goal(None, model, registry),
                                      ig.SOURCE_DEFAULT))

    folders = {}
    for fname, f in folder_totals.items():
        dates = sorted(f["session_dates"])
        by_model = _by_model(
            f["by_device"],
            lambda model, slugs=sorted(f["slugs"]): _folder_goal(slugs, model),
            registry)
        folders[fname] = {
            "frames": f["frames"],
            "integration_min": round(f["integration_min"], 2),
            "integration_hms": fmt_hm(f["integration_min"]),
            "session_count": len(dates),
            "first_capture": dates[0] if dates else None,
            "last_capture": dates[-1] if dates else None,
            "filters": sorted(f["filters"]),
            "exposures": sorted(f["exposures"]),
            "slugs": sorted(f["slugs"]),
            "has_pre_new_start": f["has_pre_new_start"],
            "by_device": _device_totals(f["by_device"]),
            "by_model": by_model,
            **_status_fields(by_model),
        }

    return {"by_slug": out, "by_folder": folders}


# ── stack metadata from FITS headers ─────────────────────────────────────
#
# Siril writes STACKCNT (frames used), LIVETIME (total integration in
# seconds), and EXPTIME (per-frame exposure) into the FITS header of any
# stacked output. We read these to surface the *actual* integration time
# present in the latest stacked image — which is typically less than the
# raw-light total because Siril's roundness/FWHM filters reject 20-40%
# of frames depending on conditions.
#
# This complements the existing raw-integration tracker:
#   - Raw integration  = total light frames × exposure (effort captured)
#   - Stack integration = STACKCNT × EXPTIME (signal in the actual image)
#
# Rejection rate = (raw_frames - stack_frames) / raw_frames is a useful
# data-quality diagnostic.


def _covers_partial_target(obj_header, target: set[str],
                           catalog_slugs: set[str] | None) -> bool:
    """True when a stack's ``OBJECT`` header names a *strict subset* of a combined
    target's objects — an M81-only stack sitting in the `M81 M82` folder.

    False for every no-signal case (no header, an unrecognized name, a
    single-object target, no catalog to resolve against): the absence of evidence
    must never demote a stack. Note an unrelated object is *not* partial either —
    a disjoint OBJECT is a different problem (a misfiled stack rather than a
    partial one) and is left alone deliberately.
    """
    if len(target) < 2 or not obj_header or not catalog_slugs:
        return False
    from .scan_sessions import folder_to_slugs
    covers = set(folder_to_slugs(str(obj_header), catalog_slugs))
    return bool(covers) and covers < target


#: The stack cards `read_latest_stack_metadata` keys on, kept per file in
#: `derived/stack_headers.json` so an unchanged sync opens no stack header (P3 in
#: docs-archive/sync-perf-2026-12/REPORT.md). Keyed on the path relative to
#: `Images/` + stat identity (size, mtime_ns, inode): identity only ever says "this
#: is not the file we read" — the values are always the header's. A header that
#: can't be read is never kept (unreadable ≠ absent). Derived state: safe to
#: delete, rebuilt by reading the headers again. Bump `STACK_CARDS_VERSION` when
#: `_read_stack_cards` records anything new or differently.
_STACK_CACHE_NAME = "stack_headers.json"
STACK_CARDS_VERSION = 2              # 2: + composed, subexps (composite counts)


def _stack_cache_version() -> str:
    from . import __version__
    return f"{__version__}/{STACK_CARDS_VERSION}"


def _card(v):
    """A header value as JSON keeps it (astropy hands back str/int/float/bool;
    anything else — an undefined card — becomes its string, or None)."""
    if v is None or isinstance(v, (str, int, float, bool)):
        return v
    return str(v)


def _read_stack_cards(f: Path) -> dict | None:
    """The cards a stack is judged by, straight from the header; None when the
    file can't be read. A file with no stack count/LIVETIME still returns its
    (empty) cards: "not a stack" is a header fact, cached like any other."""
    try:
        from astropy.io import fits
        with fits.open(f) as hdul:
            hdr = hdul[0].header
            # StackingWizard writes the count as NCOMBINE (and WZNSUBS) rather
            # than Siril's STACKCNT, and no stack DATE at all.
            return {
                "count": _card(hdr.get("STACKCNT") or hdr.get("NCOMBINE")
                               or hdr.get("WZNSUBS")),
                "livetime": _card(hdr.get("LIVETIME")),
                "date": _card(hdr.get("DATE")),
                "wzfprnt": bool(hdr.get("WZFPRNT")),
                "object": _card(hdr.get("OBJECT")),
                "exptime": _card(hdr.get("EXPTIME", 0)),
                # Siril's composition sums its layers' STACKCNT/LIVETIME (see
                # `_summed_signal`); the HISTORY line is how a composite says so.
                "composed": any(_COMPOSITION_RE.search(str(h))
                                for h in (hdr["HISTORY"] if "HISTORY" in hdr else ())),
                "subexps": _card(hdr.get("SUBEXPS")),
            }
    except Exception:
        return None


class StackHeaderCache:
    """One sync's view of `derived/stack_headers.json` (see `_STACK_CACHE_NAME`).
    `cards(f)` reads a header only when the file isn't the one last read; `save()`
    writes what changed and drops entries for files this pass never asked about."""

    def __init__(self):
        self.path = config.DERIVED_DIR / _STACK_CACHE_NAME
        self.data: dict[str, list] = {}
        try:
            blob = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(blob, dict) and blob.get("version") == _stack_cache_version():
                self.data = dict(blob.get("files") or {})
        except (OSError, ValueError):
            pass                                  # a cache: read the headers instead
        self.used: set[str] = set()
        self.dirty = False

    @staticmethod
    def _key(f: Path) -> str:
        try:
            return str(f.relative_to(config.IMAGES_DIR))
        except ValueError:
            return str(f)

    def cards(self, f: Path, st: os.stat_result | None = None) -> dict | None:
        try:
            st = st or f.stat()
        except OSError:
            return None
        ident = [st.st_size, st.st_mtime_ns, st.st_ino]
        key = self._key(f)
        self.used.add(key)
        hit = self.data.get(key)
        if isinstance(hit, list) and len(hit) == 2 and hit[0] == ident \
                and isinstance(hit[1], dict):
            return hit[1]
        cards = _read_stack_cards(f)
        if cards is None:
            self.data.pop(key, None)              # never keep a failed read
            self.dirty = True
            return None
        self.data[key] = [ident, cards]
        self.dirty = True
        return cards

    def save(self) -> None:
        stale = set(self.data) - self.used
        if not (self.dirty or stale):
            return
        for k in stale:
            del self.data[k]
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(json.dumps({"version": _stack_cache_version(),
                                       "files": self.data}, sort_keys=True),
                           encoding="utf-8")
            os.replace(tmp, self.path)
            self.dirty = False
        except OSError:
            pass                                  # a cache; the values in hand stand


# ── composites: a summed STACKCNT/LIVETIME, and the frames really behind it ──
#
# Siril's RGB composition adds up the STACKCNT and LIVETIME of every layer it
# combines. Layers split from one stack (R, G, B) each carry that stack's full
# count, so the same frames are counted once per channel: the live `M81 M82`
# blend of a 3256-frame broadband stack (×3) and a 680-frame LP stack (×2) claims
# 11128 frames — more than were ever captured — and a later blend claims exactly
# 6× its own base stack, with a negative EXPTIME. Its finished derivatives
# inherit the summed cards.
#
# The real count is recovered from headers alone, in order:
#   1. **layers** — the composite's (count, LIVETIME) is matched against the
#      target's other stacks (sandboxes and archives included): one combination
#      of layer stacks × multiplicities that hits *both* totals exactly, and only
#      one, is the composition; its distinct stacks' sum is the integration.
#   2. **SUBEXPS** — a card some stackers write ("1517x20+281x30"), carried into
#      the composite from a layer: when the totals are an exact multiple of it,
#      it is the recorded base, reported as a lower bound (another layer's frames
#      went unrecorded).
#   3. otherwise the composite's counts are unknown, and the next stack whose
#      counts hold is used — last resort, because it understates what was
#      integrated (and so overstates "+ new").
# A count that is merely *larger than the frames captured by its DATE* (no
# composition signal) is tried the same way but kept as read when nothing
# explains it: a stack can legitimately include frames filed under another target.

_COMPOSITION_RE = re.compile(r"\bL?RGB composition\b", re.IGNORECASE)
_SUBEXPS_PART_RE = re.compile(r"^\s*(\d+)\s*[x×]\s*(\d+(?:\.\d+)?)\s*s?\s*$",
                              re.IGNORECASE)

#: Walk prune for the layer search: the subs and the tool scratch are the bulk of
#: a target folder and never hold a layer stack (see `roundtrip._walk_files`).
_LAYER_SKIP_DIRS = frozenset({"lights", "rejected", "darks", "flats", "biases",
                              "device-stacks", "previews"}) | frozenset().union(
                                  *config.SANDBOX_SCRATCH.values(),
                                  *config.SANDBOX_LINKED_INPUTS.values())
_MAX_LAYER_STACKS = 3      # distinct stacks in one composition (LRGB from ≤3 stacks)
_MAX_LAYER_REPEATS = 6     # times one stack enters (R+G+B, composed twice)


def parse_subexps(value) -> tuple[int, float] | None:
    """``"1517x20+281x30"`` → ``(1798, 38770.0)`` (frames, seconds); None when the
    card is absent or doesn't parse."""
    if not isinstance(value, str) or not value.strip():
        return None
    frames, secs = 0, 0.0
    for part in value.split("+"):
        m = _SUBEXPS_PART_RE.match(part)
        if not m:
            return None
        n, e = int(m.group(1)), float(m.group(2))
        frames += n
        secs += n * e
    return (frames, secs) if frames else None


def _num(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _summed_signal(cards: dict) -> bool:
    """The header says its counts are a sum of layers: a composition HISTORY
    line, or the negative EXPTIME Siril leaves when it merges layer headers."""
    exp = _num(cards.get("exptime"))
    return bool(cards.get("composed")) or (exp is not None and exp < 0)


def _same(a: float, b: float) -> bool:
    return abs(a - b) <= 0.5 + 1e-9 * abs(b)


def decompose_counts(count: int, live: float,
                     layers: list[tuple[int, float, str]]) -> list[tuple[int, float, str]] | None:
    """The one set of layer stacks whose counts, each taken 1–`_MAX_LAYER_REPEATS`
    times, add up to *both* ``count`` and ``live`` — or None when no set does, or
    when two sets with different totals both do (ambiguous: claim nothing).

    ``layers`` are ``(count, livetime, name)``; identical (count, livetime) pairs
    are one stack (a stack and its processing derivatives share the cards), the
    first name kept. A lone stack taken once isn't a composition, so at least two
    layer entries are required."""
    uniq: dict[tuple[int, float], str] = {}
    for c, l, name in layers:
        if 0 < c <= count and 0 < l <= live + 0.5:
            uniq.setdefault((int(c), round(float(l), 3)), name)
    pairs = sorted(uniq.items(), key=lambda kv: -kv[0][0])
    found: dict[tuple[int, float], list] = {}

    def search(start: int, chosen: list, rem_c: int, rem_l: float, entries: int):
        if rem_c == 0:
            if entries >= 2 and _same(rem_l, 0.0) and chosen:
                tot = (sum(k[0] for k, _n in chosen),
                       round(sum(k[1] for k, _n in chosen), 3))
                found.setdefault(tot, list(chosen))
            return
        if len(chosen) == _MAX_LAYER_STACKS or len(found) > 1:
            return
        for i in range(start, len(pairs)):
            (c, l), name = pairs[i]
            for m in range(1, _MAX_LAYER_REPEATS + 1):
                if m * c > rem_c or m * l > rem_l + 0.5:
                    break
                search(i + 1, chosen + [((c, l), name)],
                       rem_c - m * c, rem_l - m * l, entries + m)

    search(0, [], int(count), float(live), 0)
    if len(found) != 1:
        return None
    (_tot, chosen), = found.items()
    return [(c, l, name) for (c, l), name in chosen]


def _layer_pool(folder: Path, before: str, captured_by, cache) -> list[tuple[int, float, str]]:
    """Every stack under the target folder whose own counts hold — not summed,
    not more frames than were captured by its DATE, made no later than ``before``
    — as ``(count, livetime, path relative to the folder)``. Reads through the
    sync's header cache, so only a new file is ever opened."""
    pool = []
    stack = [folder]
    while stack:
        d = stack.pop()
        try:
            entries = sorted(os.scandir(d), key=lambda e: e.name)
        except OSError:
            continue
        for ent in entries:
            try:
                if ent.is_dir(follow_symlinks=False):
                    if ent.name not in _LAYER_SKIP_DIRS and not config.is_hidden_name(ent.name):
                        stack.append(Path(ent.path))
                    continue
                if not ent.is_file() or not config.is_fits_file(ent.name):
                    continue
                f = Path(ent.path)
                cards = cache.cards(f) if cache is not None else _read_stack_cards(f)
            except OSError:
                continue
            if not cards or _summed_signal(cards):
                continue
            c, l = _num(cards.get("count")), _num(cards.get("livetime"))
            if not (c and l):
                continue
            made = str(cards.get("date") or "")
            if before and made and made > before:
                continue                      # made after the composite: not a layer
            if captured_by and made and c > captured_by(made):
                continue                      # itself impossible
            pool.append((int(c), float(l), str(f.relative_to(folder))))
    return pool


def _resolve_counts(s: dict, folder: Path, captured_by, cache) -> dict | None:
    """``s``'s counts as the frames really behind them (see the section comment).
    Returns the fields to use, or None when a summed header can't be resolved —
    the caller then moves on to the next stack."""
    cnt, live = s["stack_frames"], s["live_s"]
    summed = s["summed"]
    impossible = bool(captured_by and s["date"] and cnt > captured_by(s["date"]))
    if not (summed or impossible):
        return {}
    layers = decompose_counts(cnt, live, _layer_pool(folder, s["date"], captured_by, cache))
    if layers:
        frames = sum(c for c, _l, _n in layers)
        secs = sum(l for _c, l, _n in layers)
        return {"stack_frames": frames, "live_s": secs, "stack_exposure_s": 0.0,
                "stack_count_basis": "layers",
                "stack_layers": sorted(n for _c, _l, n in layers)}
    sub = parse_subexps(s.get("subexps"))
    if sub:
        frames, secs = sub
        k = cnt / frames
        if k >= 1 and k == int(k) and _same(live, secs * k):
            return {"stack_frames": frames, "live_s": secs, "stack_exposure_s": 0.0,
                    "stack_count_basis": "subexps", "stack_count_lower_bound": True}
    return None if summed else {}


def read_latest_stack_metadata(folder: Path,
                               target_slugs: list[str] | None = None,
                               catalog_slugs: set[str] | None = None,
                               cache: StackHeaderCache | None = None,
                               captured_by=None) -> dict | None:
    """Read STACKCNT / LIVETIME / EXPTIME from the latest .fit/.fits stack file
    in `folder` (root), `folder/stacks/` (post-migration), or
    `folder/working_files/`.

    The last case matters because the ingest lights-guard diverts any non-sub
    `.fit` (a stack or a processing product — they carry a `NxEXPsec`/`_processed`
    token) into `working_files/`; the real Siril stack, with an authoritative
    STACKCNT/LIVETIME/DATE header, often ends up there. Reading it fixes the
    Processing view's In-stack / "+ new" / rejection for such objects (root/stacks
    take precedence when a canonical stack is present).

    "Latest" is the stack's own FITS ``DATE`` — when the stacker *made* it — not
    the file mtime. Ingest and Siril-import copy bytes (mtime = copy time), so a
    superseded stack re-copied into `stacks/` later carries the newest mtime while
    being months old by content; picking it understated In-stack and inflated
    "+ new"/rejection across the library. This is the same rule `build_processing`
    already applies downstream when it splits captured frames against the stack
    DATE — the selection here was the odd one out. mtime is only a fallback for a
    stack whose header has no DATE, and a dated candidate always beats an undated
    one.

    On a **combined** capture target (``target_slugs`` naming 2+ objects, e.g.
    "M81 M82"), a stack whose ``OBJECT`` header covers only *part* of the target
    is demoted below the stacks that cover all of it. A single-object stack made
    from a combined folder's frames is not a stack *of that target*: it would
    report its own frame count against the pair's whole capture history, which
    reads as an absurd rejection% (the live `M81 M82` case — an `OBJECT = "M 81"`
    271-frame stack against 4799 captured frames, i.e. 94% "rejected"). ``OBJECT``
    is header truth, mapped by the same `scan_sessions.folder_to_slugs` used for
    folder names, so this needs no filename convention. Demote-don't-drop: if
    *every* candidate is partial we still return one rather than regressing to no
    stack metadata at all. Only ever fires on multi-object targets — for a
    single-object target no non-empty proper subset exists — and an absent or
    unrecognized ``OBJECT`` is treated as no signal, never as a partial match.

    Returns a dict with stack_frames, stack_integration_min,
    stack_integration_hms, stack_exposure_s, stack_file, and stacked_at,
    or None if no eligible file found (no .fit/.fits with STACKCNT header).

    Headers are read through `cache` (a `StackHeaderCache`) when given — a sync
    passes one, so an unchanged stack is never re-opened.

    A **composite** (Siril's RGB composition sums its layers' counts) reports the
    frames really behind it — see `_resolve_counts`: decomposed against its layer
    stacks, else its SUBEXPS card as a lower bound (``stack_count_lower_bound``),
    else it is passed over for the next stack. ``captured_by(date)`` — the frames
    captured by a DATE — flags a count no capture history could produce; without
    it only the header's own composition signals are checked.
    ``stack_count_basis`` says which: ``header``, ``layers`` or ``subexps``.
    """

    target = set(target_slugs or ())
    if len(target) > 1 and catalog_slugs is None:
        from .scan_sessions import load_catalog_slugs
        catalog_slugs = load_catalog_slugs()

    # Read every candidate's header up front: "latest" is a header value, so it
    # can't be decided by a cheap stat() the way the old mtime sort could.
    # Deliberately *not* filtered by filename (no starless_/_crop/_stretch
    # exclusion): a processing derivative inherits its parent's STACKCNT and
    # LIVETIME, so it yields identical arithmetic, and the DATE sort already
    # lands on the final product because the last processing step is written
    # last. Filename hints are for display decisions (see hints.py), not for
    # numbers.
    stacks: list[dict] = []
    for d in [folder, folder / "stacks", folder / "working_files"]:
        pr = 1 if d == folder / "working_files" else 0
        if not d.is_dir():
            continue
        for f in d.iterdir():
            if not f.is_file():
                continue
            if not config.is_fits_file(f.name):
                continue
            try:
                st = f.stat()
            except OSError:
                continue                          # vanished mid-pass
            cards = cache.cards(f, st) if cache is not None else _read_stack_cards(f)
            if cards is None:
                continue                          # unreadable: no evidence either way
            try:
                cnt, live = cards.get("count"), cards.get("livetime")
                if not (cnt and live):
                    continue
                made = cards.get("date")
                mtime = st.st_mtime
                if not made and cards.get("wzfprnt"):
                    # Its DATE-OBS is the first frame's, not the stack's. The
                    # file's own mtime is when it was written — trusted only
                    # because import preserves the source's (a copy's would lie).
                    made = datetime.fromtimestamp(
                        mtime, timezone.utc
                    ).strftime("%Y-%m-%dT%H:%M:%S")
                stacks.append({
                    "partial": _covers_partial_target(
                        cards.get("object"), target, catalog_slugs),
                    "dir_priority": pr,
                    "date": made or "",
                    "mtime": mtime,
                    "stack_file": f.name,
                    "stack_frames": int(cnt),
                    "live_s": float(live),
                    "stack_exposure_s": float(cards.get("exptime") or 0),
                    "stacked_at": made,
                    "summed": _summed_signal(cards),
                    "subexps": cards.get("subexps"),
                })
            except Exception:
                continue

    if not stacks:
        return None

    # Two stable passes: newest DATE first (an undated stack sorts last, since
    # "" is lexicographically smallest, and falls back to mtime among its
    # peers), then a stack covering the whole target ahead of a partial one, and
    # a canonical root/stacks/ location ahead of working_files/. Sorting rather
    # than filtering is what makes the partial rule demote-don't-drop.
    stacks.sort(key=lambda s: (s["date"], s["mtime"]), reverse=True)
    stacks.sort(key=lambda s: (s["partial"], s["dir_priority"]))

    for s in stacks:
        fix = _resolve_counts(s, folder, captured_by, cache)
        if fix is None:
            continue                  # a sum nothing explains: the next stack's counts hold
        s = {**s, **fix}
        out = {k: s[k] for k in ("stack_file", "stack_frames", "stack_exposure_s",
                                 "stacked_at")}
        out["stack_integration_min"] = round(s["live_s"] / 60, 1)
        out["stack_integration_hms"] = fmt_hm(s["live_s"] / 60)
        out["stack_count_basis"] = s.get("stack_count_basis", "header")
        if s.get("stack_count_lower_bound"):
            out["stack_count_lower_bound"] = True
        if s.get("stack_layers"):
            out["stack_layers"] = s["stack_layers"]
        return out
    return None


# ── star-removal recommendation ──────────────────────────────────────────
#
# Star removal (e.g. via StarNet++ or StarXTerminator) benefits extended-
# surface-brightness targets — large galaxies, nebulae — where the star
# field competes with delicate detail. Small/distant galaxies, point-source
# clusters (globular, open) don't benefit. Threshold below picks the
# inflection point empirically: catches M51-class and larger; skips small
# Virgo Cluster galaxies and tiny planetaries.

STAR_REMOVAL_MIN_ARCMIN = 8.0   # default size threshold (longer axis)

_SIZE_RE = re.compile(r"([\d.]+)\s*([°'])")
_SIZE_DIMS_RE = re.compile(r"([\d.]+)\s*([°'\"])")


def parse_size_dims(size_str: str) -> tuple[float, float] | None:
    """``(major, minor)`` in arcminutes from a catalog size string — "27'×14'",
    "3°×1°", or an arcsecond form like '49"'. A single dimension reads as circular
    (minor = major). ``None`` when nothing parses (missing/None size)."""
    if not size_str:
        return None
    dims = []
    for num, unit in _SIZE_DIMS_RE.findall(size_str):
        val = float(num)
        if unit == "°":
            val *= 60.0
        elif unit == '"':
            val /= 60.0
        dims.append(val)
    if not dims:
        return None
    return max(dims), min(dims)


def parse_size_arcmin(size_str: str) -> float:
    """Extract the longest dimension from a catalog size string in arcminutes.

    Accepts forms like "11'×7'", "3°×1°", "8'×6'". Degrees are converted to
    arcminutes (×60). Returns 0 if no dimensions found.
    """
    if not size_str:
        return 0.0
    dims = []
    for num, unit in _SIZE_RE.findall(size_str):
        val = float(num)
        if unit == "°":
            val *= 60.0
        dims.append(val)
    return max(dims) if dims else 0.0


def default_star_removal_recommended(catalog_entry: dict) -> bool:
    """True if this object's type and size suggest star removal is worthwhile.

    Default rule:
      - Type is one of the extended-surface-brightness classes (galaxy,
        nebula in any flavor: planetary, emission, reflection, supernova
        remnant, etc.)
      - AND longest dimension >= STAR_REMOVAL_MIN_ARCMIN arcmin

    Catalog type strings observed: galaxy, galaxy_group, globular,
    open_cluster, emission, emission_snr, planetary, reflection. The first
    set wants star removal; the cluster types don't.
    """
    t = (catalog_entry.get("type") or "").lower()
    # Match keywords that indicate an extended-surface-brightness object.
    # Excludes "globular" and "open_cluster" by virtue of not matching.
    extended_keywords = (
        "galaxy", "nebula", "planetary", "emission", "reflection",
        "snr", "remnant",
    )
    if not any(k in t for k in extended_keywords):
        return False
    return parse_size_arcmin(catalog_entry.get("size", "")) >= STAR_REMOVAL_MIN_ARCMIN


def recommend_star_removal_for_folder(slugs: list[str],
                                      catalog: dict,
                                      override) -> bool:
    """Per-folder recommendation. Override (if not None) wins.

    For multi-slug folders (M81 M82), recommend if ANY of the contained
    objects qualifies — the capture image will contain all of them and
    the most demanding one drives the decision.
    """
    if override is not None:
        return bool(override)
    return any(default_star_removal_recommended(catalog.get(s, {})) for s in slugs)


def _parse_ts(value: str):
    """An ISO timestamp from a FITS header → datetime, or None. Tolerates a
    trailing 'Z' and fractional seconds; both `DATE-OBS` and a stack's `DATE`
    are UTC, so the two are directly comparable."""
    v = (value or "").strip().rstrip("Z")
    if not v:
        return None
    try:
        return datetime.fromisoformat(v)
    except ValueError:
        return None


def _split_session(s: dict, stacked_at: str) -> tuple[int, int]:
    """One session's frames as (present when stacked, captured since).

    Prefers the session's real UTC window (`first_obs`/`last_obs`, written by
    `scan_sessions`) over its `date`, which is the subs' **local** calendar date
    (UTC only on the DATE-OBS fallback), not the UTC day of those timestamps: an
    evening session dated `2026-08-17` can be made entirely of frames whose UTC
    `DATE-OBS` is `2026-08-18`. Comparing that date to a stack's UTC `DATE` once
    hid 202 unintegrated frames behind "up to date".

    A segment straddling the stack instant can't be split without per-frame
    timestamps; it counts as captured-since, so the backlog is surfaced rather
    than rounded away. Falls back to the day comparison when a session predates
    these fields or its headers were unreadable.
    """
    frames = s.get("frames", 0)
    cut = _parse_ts(stacked_at)
    first, last = _parse_ts(s.get("first_obs")), _parse_ts(s.get("last_obs"))
    if cut and first and last:
        if last <= cut:
            return frames, 0                  # wholly before the stack
        return 0, frames                      # wholly after, or straddling it
    return (frames, 0) if s.get("date", "") <= stacked_at[:10] else (0, frames)


def build_processing(totals: dict, overrides: dict | None,
                     catalog: dict | None = None,
                     sessions: list[dict] | None = None,
                     checkpoint=None) -> dict:
    """For each captured FITS folder, derive processing status. `checkpoint()`,
    when given, is polled per folder (this pass byte-compares sandbox outputs).

    Statuses:
      not_processed — no processed output (stack or finished render) yet
      out_of_date   — frames were captured after the latest stack (unintegrated)
      up_to_date    — the latest stack already includes everything captured
      dismissed     — explicitly dismissed in overrides

    Freshness is judged by **capture date vs. the stack's FITS `DATE`** — the
    frames shot after the stack was made are the unintegrated ones. Capture
    dates come from the FITS headers (via `scan_sessions`), so this is reliable
    even when file mtimes were flattened by a bulk import (e.g. the Astronomy
    port copied lights + renders with fresh/clustered mtimes, which defeated the
    older mtime comparison). When no stack `DATE` is available (finished-render-
    only objects, or a stack whose header lacks DATE) it falls back to the
    newest-light-vs-newest-processed mtime comparison.
    """
    from . import processing    # Qt-free engine module; the per-workflow ready flag
    overrides = (overrides or {}).get("folder", {}) if isinstance(overrides, dict) else {}
    by_folder = totals["by_folder"]
    now_iso = datetime.now().isoformat(timespec="seconds")
    out: dict[str, dict] = {}

    # Per-folder capture (date, frames) from sessions — the basis for splitting
    # frames into "present when stacked" vs. "captured since".
    sess_by_folder: dict[str, list[dict]] = defaultdict(list)
    for s in (sessions or []):
        sess_by_folder[s["object_dir"]].append(s)

    # Resolved once, not per folder: only combined targets need it, and it reads
    # the Library + bundled reference.
    cat_slugs: set[str] | None = None
    if any(len(t.get("slugs") or ()) > 1 for t in by_folder.values()):
        from .scan_sessions import load_catalog_slugs
        cat_slugs = load_catalog_slugs()

    if not config.IMAGES_DIR.is_dir():
        return {"folders": {}, "queue": [], "generated_at": now_iso}

    stack_cache = StackHeaderCache()
    for fname, t in by_folder.items():
        if checkpoint:
            checkpoint()
        folder = config.target_dir(fname)
        if not folder.is_dir():
            continue

        lights = folder / "lights"
        # (name, mtime) per sub, one stat each from the directory entry — the
        # display date and the no-stack-DATE fallback below both read these.
        light_files: list[tuple[str, float]] = []
        if lights.is_dir():
            with os.scandir(lights) as it:
                for e in it:
                    if config.is_fits_file(e.name) and e.is_file():
                        light_files.append((e.name, e.stat().st_mtime))
        newest_light_mtime = (max(m for _n, m in light_files)
                              if light_files else 0.0)

        # Processed output = .fit / .tif / .tiff in the folder root OR in the
        # stacks/ subdir (newer location — see migrate_to_stacks.py), PLUS any
        # hand-finished render in finished/ (raster or FITS). Excludes anything
        # inside lights/, darks/, biases/, flats/, process/, device-stacks/.
        processed = []
        search_dirs = [(folder, PROCESSED_EXTS)]
        stacks_subdir = folder / "stacks"
        if stacks_subdir.is_dir():
            search_dirs.append((stacks_subdir, PROCESSED_EXTS))
        finished_subdir = folder / "finished"
        if finished_subdir.is_dir():
            search_dirs.append((finished_subdir, FINISHED_EXTS))
        for d, exts in search_dirs:
            for f in d.iterdir():
                if not f.is_file() or config.is_hidden_name(f.name):
                    continue
                if f.suffix.lower() not in exts:
                    continue
                m = f.stat().st_mtime
                processed.append({
                    "name": f.name,
                    "mtime": m,
                    "size_mb": round(f.stat().st_size / (1024 * 1024), 1),
                })
        processed.sort(key=lambda p: -p["mtime"])
        newest_processed_mtime = processed[0]["mtime"] if processed else 0.0

        # Read STACKCNT / LIVETIME / DATE from the most recent stack file's
        # FITS header (post-Siril). DATE = when the stack was made; the frames
        # captured after it are the unintegrated ones.
        sess = sess_by_folder.get(fname) or []

        def captured_by(date: str, sess=sess) -> int:
            return sum(_split_session(x, date)[0] for x in sess)

        stack_meta = (read_latest_stack_metadata(folder, t.get("slugs"), cat_slugs,
                                                 cache=stack_cache,
                                                 captured_by=captured_by if sess else None)
                      if processed else None)
        stacked_at = (stack_meta.get("stacked_at") or "") if stack_meta else ""
        stack_date = stacked_at[:10]

        # Split captured frames by the stack's DATE. `frames_before` = frames
        # available when the stack was made (the rejection denominator);
        # `frames_after` = frames captured since (the unintegrated backlog).
        frames_before = frames_after = 0
        have_date_signal = bool(stack_date) and bool(sess_by_folder.get(fname))
        if have_date_signal:
            for s in sess_by_folder[fname]:
                frames_before_n, frames_after_n = _split_session(s, stacked_at)
                frames_before += frames_before_n
                frames_after += frames_after_n

        # Determine status
        ov = overrides.get(fname, {})
        if ov.get("dismissed"):
            status = "dismissed"
        elif not processed:
            status = "not_processed"
        elif have_date_signal:
            # Authoritative: any frames shot after the latest stack are unintegrated.
            status = "out_of_date" if frames_after > 0 else "up_to_date"
        elif newest_light_mtime > newest_processed_mtime:
            status = "out_of_date"       # fallback: no stack DATE to compare against
        else:
            status = "up_to_date"

        # "New lights since last stack": prefer the capture-date frame count
        # (frames shot after the stack); else the mtime-based light-file count.
        if have_date_signal:
            new_lights = frames_after
        else:
            new_lights = (
                sum(1 for _n, m in light_files if m > newest_processed_mtime)
                if processed else len(light_files)
            )

        # Format helpers
        def fmt_mtime(m):
            if not m:
                return None
            return datetime.fromtimestamp(m).strftime("%Y-%m-%d")

        # Rejection% = frames dropped by Siril's quality filters, measured
        # against the frames available *when the stack was made* (frames_before)
        # — NOT the running capture total, which would miscount later,
        # unintegrated frames as "rejected" (the ~/Astronomy bug).
        # A lower bound (a composite's recorded base only) has no rejection rate:
        # the unrecorded layer's frames are in the denominator but not the count.
        if stack_meta and stack_meta.get("stack_count_lower_bound"):
            stack_meta = {**stack_meta, "frames_at_stack":
                          frames_before if have_date_signal else t["frames"]}
        elif stack_meta:
            denom = frames_before if (have_date_signal and frames_before > 0) else t["frames"]
            if denom > 0:
                rejection_pct = round((1 - stack_meta["stack_frames"] / denom) * 100)
                # Clip to [0, 100] in case of weird inputs (multi-session stacks
                # where STACKCNT exceeds the denominator, etc.).
                rejection_pct = max(0, min(100, rejection_pct))
                stack_meta = {**stack_meta,
                              "stack_rejection_pct": rejection_pct,
                              "frames_at_stack": denom}

        # Asked once per folder: it walks each workflow's sandbox and byte-compares
        # anything already imported, so it is the costliest read in this pass.
        ready = processing.workflows_with_output(fname)
        out[fname] = {
            "folder": fname,
            "status": status,
            "integration_min": t["integration_min"],
            "integration_hms": t["integration_hms"],
            "frames": t["frames"],
            "session_count": t["session_count"],
            "last_capture": t.get("last_capture"),
            "latest_processed": (processed[0]["name"]
                                 if processed else None),
            "latest_processed_at": fmt_mtime(newest_processed_mtime),
            "latest_light_at": fmt_mtime(newest_light_mtime),
            "new_lights_since_stack": new_lights,
            "processed_files": processed[:6],   # cap for display
            "processed_count": len(processed),
            "stack_meta": stack_meta,    # None if no FITS stack found
            # Finished output sitting in a workflow sandbox, not yet imported
            # (#beta): drives the Processing page's "Ready to import" group.
            # `ready_for_import` stays a boolean so every existing reader keeps
            # working; `ready_workflows` is what answers "which tool?", which a
            # single flag cannot once there is more than one (ROADMAP 14b).
            "ready_for_import": bool(ready),
            "ready_workflows": [w.id for w in ready],
            "star_removal": recommend_star_removal_for_folder(
                t.get("slugs", []), catalog or {}, ov.get("star_removal")),
            "note": ov.get("note"),
            "priority": ov.get("priority"),
            "slugs": t.get("slugs", []),
        }
    # Only after a whole pass: `save` drops the entries this pass never asked
    # about, and a cancelled pass never gets here.
    stack_cache.save()

    # Build a queue ordered by what most needs attention.
    priority_score = {
        "out_of_date":   0,
        "not_processed": 1,
        "up_to_date":    2,
        "dismissed":     3,
    }
    queue = sorted(
        out.values(),
        key=lambda f: (priority_score.get(f["status"], 9),
                       -f["new_lights_since_stack"],
                       -f["integration_min"]),
    )
    return {
        "folders": out,
        "queue": queue,
        "counts": {
            "out_of_date":   sum(1 for f in out.values() if f["status"] == "out_of_date"),
            "not_processed": sum(1 for f in out.values() if f["status"] == "not_processed"),
            "up_to_date":    sum(1 for f in out.values() if f["status"] == "up_to_date"),
            "dismissed":     sum(1 for f in out.values() if f["status"] == "dismissed"),
        },
        "generated_at": now_iso,
    }


def build_summary(catalog: dict, totals: dict) -> dict:
    """Roll up by category for the dashboard."""
    by_slug = totals["by_slug"]
    cats: dict[str, dict] = defaultdict(lambda: {
        "total": 0, "captured": 0, "deep_stack": 0,
        "captured_ids": [], "deep_ids": [],
    })

    for slug, entry in catalog.items():
        cat = entry.get("type", "unknown")
        cats[cat]["total"] += 1
        if slug in by_slug:
            cats[cat]["captured"] += 1
            cats[cat]["captured_ids"].append(entry["id"])
            if by_slug[slug]["status"] == "deep_stack":
                cats[cat]["deep_stack"] += 1
                cats[cat]["deep_ids"].append(entry["id"])

    # Totals roll-up
    grand = {
        "total":      sum(c["total"]      for c in cats.values()),
        "captured":   sum(c["captured"]   for c in cats.values()),
        "deep_stack": sum(c["deep_stack"] for c in cats.values()),
    }
    return {"by_category": dict(cats), "grand": grand}


def build_goals(totals: dict, active_ids: list[str]) -> list[dict]:
    """Per active goal (bundled catalog *or* custom list), progress over its
    members: {id, name, scope, total, captured, deep, percent, in_progress}.
    Captured/deep come from the object-level rollup (by_slug) — or, for a goal
    scoped to one telescope model, from that model's captures only
    (`goals.scoped_totals`). `in_progress` is the short list of members captured
    but still below their integration goal — {slug, name} — for the "in-progress
    captures" view."""
    from . import catalog, goals as goals_mod
    ref = catalog.load_reference()
    out = []
    for gid in active_ids:
        members = goals_mod.goal_members(gid)
        if not members:
            continue
        scope = goals_mod.goal_scope(gid)
        by_slug = goals_mod.scoped_totals(totals["by_slug"], scope)
        name = goals_mod.goal_name(gid)
        captured = [s for s in members if s in by_slug]
        deep = [s for s in captured if by_slug[s].get("status") == "deep_stack"]
        in_progress = [
            {"slug": s, "name": (ref.get(s, {}).get("name") or members[s] or s)}
            for s in captured if by_slug[s].get("status") != "deep_stack"
        ]
        total = len(members)
        out.append({
            "id": gid, "name": name, "scope": scope, "total": total,
            "captured": len(captured), "deep": len(deep),
            "percent": round(100 * len(captured) / total, 1) if total else 0.0,
            "in_progress": in_progress,
        })
    return out


def compute(sessions: list[dict] | None = None, checkpoint=None) -> dict:
    """Every derived rollup, in memory — nothing is written. `sessions` defaults to
    `sessions.jsonl`; a refresh passes the rows it just scanned so it can write
    sessions and derived together after its last cancel point. `checkpoint()` is
    polled between rollups and per folder in the processing pass (the slow one)."""
    tick = checkpoint or (lambda: None)
    overrides_path = config.OVERRIDES_TOML
    # A fresh store seeds an empty library.toml with no [catalog] table (5d), so a
    # brand-new user's first launch has an empty catalog — default to {} rather than
    # KeyError (which surfaced as "Sync failed" on first launch).
    catalog = load_toml(config.LIBRARY_TOML).get("catalog", {})
    if sessions is None:
        sessions = load_sessions()
    overrides = load_toml(overrides_path) if overrides_path.exists() else None

    from . import goals as goals_mod
    totals = build_totals(catalog, sessions)
    summary = build_summary(catalog, totals)
    tick()
    processing = build_processing(totals, overrides, catalog, sessions, checkpoint=tick)
    tick()
    goals = build_goals(totals, goals_mod.active_goal_ids())
    from . import calibration
    device_info = calibration.device_rollup(sessions, totals)
    return {"totals": totals, "summary": summary, "processing": processing,
            "goals": goals, "devices": device_info}


def write(outputs: dict) -> None:
    """Write what `compute` built to `derived/*.json`."""
    totals, summary, processing = (outputs["totals"], outputs["summary"],
                                   outputs["processing"])
    goals, device_info = outputs["goals"], outputs["devices"]
    out_dir = config.DERIVED_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "totals.json").write_text(
        json.dumps(totals, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    (out_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "processing.json").write_text(
        json.dumps(processing, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "goals.json").write_text(
        json.dumps(goals, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "devices.json").write_text(
        json.dumps(device_info, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"  totals:     {len(totals['by_slug'])} slugs, "
          f"{len(totals['by_folder'])} folders")
    print(f"  summary:    {summary['grand']['captured']}/"
          f"{summary['grand']['total']} captured "
          f"({summary['grand']['deep_stack']} deep stack)")
    pc = processing["counts"]
    print(f"  processing: {pc['out_of_date']} out-of-date, "
          f"{pc['not_processed']} not processed, "
          f"{pc['up_to_date']} up-to-date"
          + (f", {pc['dismissed']} dismissed" if pc['dismissed'] else ""))


def main():
    write(compute())


if __name__ == "__main__":
    main()
