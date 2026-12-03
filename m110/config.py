"""Runtime configuration for M110.

The app owns its own data store (default ``~/Documents/M110``), resolved
in order from: the ``M110_DATA_ROOT`` env var, the saved preference
(``~/.m110/settings.json``), then the default. Qt-free so the engine
stays headless — the UI Preferences dialog calls ``save_data_root()`` and
prompts a restart.
"""
from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import threading
import tomllib
from pathlib import Path

_log = logging.getLogger("m110")

APP_CONFIG_DIR = Path.home() / ".m110"
SETTINGS_FILE = APP_CONFIG_DIR / "settings.json"
DEFAULT_DATA_ROOT = Path.home() / "Documents" / "M110"
SEED_DIR = Path(__file__).resolve().parent / "seed"

INTERNAL_DIRNAME = ".m110_internal_data"

# Directory skeleton created under a data root. Two visible axes — Objects/
# (catalog-object journals + future per-object artifacts) and Images/ (per
# capture-target content) — plus Media/, the ingest Inbox/, and the hidden
# .m110_internal_data/ holding all machine state.
_SUBDIRS = [
    "Objects", "Images", "Media", "Inbox", "Plans",
    "Calibration",       # device-level master darks/flats/biases (calibration.py)
    INTERNAL_DIRNAME,
    f"{INTERNAL_DIRNAME}/derived",
    f"{INTERNAL_DIRNAME}/renders/hero",
    f"{INTERNAL_DIRNAME}/profiles",
]

_README_TEXT = """\
M110 — internal application data
================================

This folder holds M110's machine-managed state: the object catalog, capture
session index, generated rollups, and rendered thumbnails/heroes. M110 reads
and rewrites these files automatically.

Don't edit anything in here unless you know what you're doing — hand edits can
be silently overwritten or leave the Library in an inconsistent state. Your
actual images live under Images/, and your notes under Objects/.
"""

# Canonical journal format. The reference copy is written to
# `.m110_internal_data/journal_template.md`; each object's stub is this template
# with {id}/{name} filled in. `{` braces are escaped for str.format below.
JOURNAL_TEMPLATE = """\
---
name: "{name}"
hero_caption: ""
# hero: "<filename of a gallery image to pin as the hero>"   # optional
---

# {id} — {name}

<!--
Your observing & processing notes for this object. This file is yours to edit;
M110 reads the frontmatter above (name / hero_caption / hero) for the gallery.
Everything below the frontmatter is free-form Markdown.
-->
"""


def _object_stub(obj_id: str, name: str) -> str:
    return JOURNAL_TEMPLATE.format(id=obj_id, name=name or obj_id)


# Default observing-site profile. Seeded once into
# `.m110_internal_data/profiles/default.toml` with placeholder coordinates the
# user edits. The [glow] light-pollution layer starts empty — the light-dome
# phase fills it in by looking up the location online. See m110/planning_config.py.
DEFAULT_PROFILE_TOML = """\
# M110 observing-site profile. Edit the coordinates for your location; M110's
# session planning derives twilight, transit altitude, and observability from it.
# Add more locations (e.g. a dark-site trip) as sibling <name>.toml files.

[site]
name = "Home"
# Placeholder: Boulder Public Library (main branch), Colorado. Replace it with
# your own site — every planning number below depends on it.
latitude_deg = 40.014        # decimal degrees, +N
longitude_deg = -105.282     # decimal degrees, +E
elevation_m = 1625           # metres above sea level
timezone = "America/Denver"  # IANA timezone (DST handled automatically)

[horizon]
# Physical skyline obstruction. Point `mask` at a Stellarium/NINA .hrz file
# (e.g. exported from theo.rocks) placed alongside this profile. Empty = open.
mask = ""

[glow]
# Light-pollution layer (the city light-dome). Filled in by the light-dome
# lookup; an azimuth-dependent quality floor layered over the physical horizon.
bortle = 0                   # 0 = unset
sqm_zenith = 0.0             # mag/arcsec^2, 0 = unset
mask = ""                    # broadband glow floor (.hrz)
mask_narrowband = ""         # softer floor for ON/LP (narrowband) filters
"""


class SettingsUnreadable(ValueError):
    """`settings.json` exists but couldn't be read or parsed, so it must not be
    rewritten: a save starting from ``{}`` would drop every other preference
    (R-X-1). The message is user-facing; ``path`` is the file, for a Reveal button."""

    def __init__(self, message: str, path=None):
        super().__init__(message)
        self.path = path


# Serializes every read-modify-write of settings.json in this process. The GUI
# thread saves on splitter moves and view changes while the backup and update
# workers save from their QThreads; without it two savers lose one update.
# Reentrant so a caller (`backup.slots.update_slot`) can hold it across its own
# read and the `save_setting` it ends in.
SETTINGS_LOCK = threading.RLock()


def _read_settings_strict() -> dict:
    """The saved settings; ``{}`` only when the file is absent. A file that
    exists but can't be read, isn't JSON, or isn't an object raises
    `SettingsUnreadable` — never read as empty by anything about to save."""
    try:
        text = SETTINGS_FILE.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError) as exc:
        raise SettingsUnreadable(_unreadable_msg(exc), SETTINGS_FILE) from exc
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise SettingsUnreadable(_unreadable_msg(exc), SETTINGS_FILE) from exc
    if not isinstance(data, dict):
        raise SettingsUnreadable(_unreadable_msg("not a JSON object"), SETTINGS_FILE)
    return data


def _unreadable_msg(why) -> str:
    return (f"Couldn't read M110's settings file ({SETTINGS_FILE}): {why}. "
            "Nothing was saved; fix the file, then try again. Removing it instead "
            "resets every preference to its default — including a custom data "
            "folder, so M110 would open the default one at the next launch.")


def _read_settings() -> dict:
    """Tolerant read for display/lookup only: an unreadable file reads as ``{}``
    (logged). Writers go through `save_setting`, which reads strictly."""
    try:
        return _read_settings_strict()
    except SettingsUnreadable as exc:
        _log.warning("%s", exc)
        return {}


def save_data_root(path) -> None:
    """Persist the chosen data root (takes effect on next launch)."""
    save_setting("data_root", str(Path(path).expanduser()))


def settings_signature():
    """Which settings file is on disk right now — its path and stat identity
    (size, mtime_ns, ctime_ns, inode); ``(path, None)`` when absent, None when it
    can't be stat'ed. For a memo of something *derived* from the settings, so a
    hot loop can skip re-reading the file: `save_setting` always lands a new inode
    (temp + `os.replace`), so any save changes it. Never a statement about the
    contents themselves."""
    try:
        st = os.stat(SETTINGS_FILE)
    except FileNotFoundError:
        return (str(SETTINGS_FILE), None)
    except OSError:
        return None
    return (str(SETTINGS_FILE), st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_ino)


def get_setting(key: str, default=None):
    """Read a persisted app setting (``~/.m110/settings.json``)."""
    return _read_settings().get(key, default)


def save_setting(key: str, value) -> None:
    """Persist a single app setting.

    Read-modify-write under `SETTINGS_LOCK`, written to a temp file and
    `os.replace`d in, so a concurrent reader (another thread, or the m110-mcp
    process) never sees a half-written file. Raises `SettingsUnreadable`,
    writing nothing, if the existing file can't be parsed (R-X-1).

    Creates `SETTINGS_FILE`'s own parent, not just `APP_CONFIG_DIR`: the two are
    normally the same place but are separate module-level names, and tests (and
    the conftest seal) point them at different scratch dirs. Assuming they agree
    made the first write to a redirected settings path raise FileNotFoundError.
    """
    with SETTINGS_LOCK:
        APP_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        try:
            s = _read_settings_strict()
        except SettingsUnreadable as exc:
            _log.error("Not saving setting %r: %s", key, exc)
            raise
        s[key] = value
        fd, tmp = tempfile.mkstemp(dir=SETTINGS_FILE.parent,
                                   prefix=SETTINGS_FILE.name + ".", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(json.dumps(s, indent=2))
            os.replace(tmp, SETTINGS_FILE)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise


# Which tier of `_resolve_data_root` won, in words — logged at startup so a bug
# report says *why* the app opened the folder it did. A store nobody meant to
# open (a leftover `data_root` preference pointing at a test corpus, say) is
# invisible otherwise: the status bar shows the path but never its origin.
DATA_ROOT_ENV = "M110_DATA_ROOT env var"
DATA_ROOT_SAVED = "saved preference (~/.m110/settings.json)"
DATA_ROOT_DEFAULT = "default location"
DATA_ROOT_RUNTIME = "set at runtime"
_data_root_source = DATA_ROOT_DEFAULT


def data_root_source() -> str:
    """How the active data root was chosen — one of the `DATA_ROOT_*` strings."""
    return _data_root_source


def _resolve_data_root() -> Path:
    global _data_root_source
    env = os.environ.get("M110_DATA_ROOT")
    if env:
        _data_root_source = DATA_ROOT_ENV
        return Path(env).expanduser()
    saved = _read_settings().get("data_root")
    if saved:
        _data_root_source = DATA_ROOT_SAVED
        return Path(saved).expanduser()
    _data_root_source = DATA_ROOT_DEFAULT
    return DEFAULT_DATA_ROOT


def _apply(root: Path) -> None:
    global DATA_ROOT, IMAGES_DIR, OBJECTS_DIR, MEDIA_DIR, STAGING_DIR
    global INTERNAL_DIR, LIBRARY_TOML, PRIORITIES_TOML, SESSIONS_JSONL
    global OVERRIDES_TOML, DERIVED_DIR, RENDERS_DIR, HERO_DIR, GOALS_TOML
    global MEDIA_RENDERS_DIR
    global PROFILES_DIR, PINS_TOML, PLANS_DIR, ASSISTANT_DIR, ASSISTANT_OUTBOX
    global DEVICES_TOML, INTEGRATION_GOALS_TOML
    global CALIBRATION_DIR
    DATA_ROOT = root
    # Visible content axes
    OBJECTS_DIR = root / "Objects"          # Objects/<catalog id>/journal.md
    IMAGES_DIR = root / "Images"            # Images/<target>/{lights,stacks,…}
    MEDIA_DIR = root / "Media"              # Media/<Category>_photo|_video
    STAGING_DIR = root / "Inbox"            # ingest staging
    PLANS_DIR = root / "Plans"              # saved session-plan field guides (*.md)
    CALIBRATION_DIR = root / "Calibration"  # Calibration/<device>/{darks,flats,biases}
    # Hidden machine state
    INTERNAL_DIR = root / INTERNAL_DIRNAME
    LIBRARY_TOML = INTERNAL_DIR / "library.toml"   # the user's object corpus
    GOALS_TOML = INTERNAL_DIR / "goals.toml"       # per-store active goals
    PRIORITIES_TOML = INTERNAL_DIR / "priorities.toml"
    PINS_TOML = INTERNAL_DIR / "pins.toml"         # manual Pin/Deprioritize overrides (#3)
    DEVICES_TOML = INTERNAL_DIR / "devices.toml"   # the user's edits per telescope (devices.py)
    # per-object, per-telescope-model integration goals (integration_goals.py)
    INTEGRATION_GOALS_TOML = INTERNAL_DIR / "integration_goals.toml"
    SESSIONS_JSONL = INTERNAL_DIR / "sessions.jsonl"
    OVERRIDES_TOML = INTERNAL_DIR / "processing_overrides.toml"
    DERIVED_DIR = INTERNAL_DIR / "derived"
    RENDERS_DIR = INTERNAL_DIR / "renders"  # thumbnails (+ hero/<slug>.jpg)
    HERO_DIR = RENDERS_DIR / "hero"
    # Media posters (Media/ axis previews). A **subdirectory** on purpose:
    # `build_images._cleanup_orphaned_renders` deletes any unreferenced *.jpg
    # sitting directly in RENDERS_DIR, and its loop is `f.is_file()` — which is
    # exactly how HERO_DIR survives. A poster written flat would be reaped on
    # every full render, since images.json only ever names catalog-object slugs.
    MEDIA_RENDERS_DIR = RENDERS_DIR / "media"
    PROFILES_DIR = INTERNAL_DIR / "profiles"  # observing-site / device planning profiles
    # The assistant's outbox: the ONLY place an MCP tool may create a file.
    # Staging, not authoritative — nothing here is load-bearing, and deleting
    # it loses nothing the user authored. Lazily created (see assistant/outbox).
    ASSISTANT_DIR = INTERNAL_DIR / "assistant"
    ASSISTANT_OUTBOX = ASSISTANT_DIR / "outbox"


# ── per-target content paths (Images/<target>/<sub>) ────────────────────────

def capture_folders() -> list[str]:
    """The capture targets that exist: the name of every folder directly under
    `Images/`, sorted. The authority for turning a name from outside the process
    (an assistant's argument, a proposal file) into a target: match it against
    this list rather than joining it to `IMAGES_DIR`, where an absolute name
    replaces the root and `..` walks out of it (R-X-3)."""
    if not IMAGES_DIR.is_dir():
        return []
    return sorted(p.name for p in IMAGES_DIR.iterdir()
                  if p.is_dir() and not is_hidden_name(p.name))


def target_dir(name: str) -> Path:
    return IMAGES_DIR / name


def lights_dir(name: str) -> Path:
    return IMAGES_DIR / name / "lights"


def rejected_dir(name: str) -> Path:
    """Subs the user has excluded from processing (#110) — kept on disk, out of
    the population. A sibling of ``lights/`` rather than a flag file, because the
    tiers that consume subs already read ``lights/`` and nothing else: Siril prep
    (`siril._lights`) won't hardlink them into a sandbox, `scan_sessions` won't
    count them toward integration, and the gallery never looked here. Import
    treats the two tiers as one population (`ingest._light_tier_names`), so a
    rejected sub is **not re-copied** from the telescope on the next import —
    which is the whole point of moving it instead of deleting it."""
    return IMAGES_DIR / name / "rejected"


def stacks_dir(name: str) -> Path:
    """Siril stacks for a capture target."""
    return IMAGES_DIR / name / "stacks"


# The per-target tier holding the telescope's own in-app stacks — Seestar, Dwarf 3,
# Draco alike. Named `seestar-stacks/` before store v6 (`migrate._rename_device_stacks`
# moves it); `upgrade_legacy_rel` maps a path recorded under the old name.
DEVICE_STACKS_DIRNAME = "device-stacks"
LEGACY_DEVICE_STACKS_DIRNAME = "seestar-stacks"
# The gallery "Source" label for that tier (`derived/images.json`), and the label a
# pre-v6 build wrote — readers accept both (`derived.load_images` normalizes).
DEVICE_STACK_LABEL = "Device stack"
LEGACY_DEVICE_STACK_LABEL = "Seestar in-app stack"


def device_stacks_dir(name: str) -> Path:
    """The telescope's own in-app stacks for a capture target (any vendor)."""
    return IMAGES_DIR / name / DEVICE_STACKS_DIRNAME


def upgrade_legacy_rel(rel: str) -> str:
    """A root-relative path recorded before store v6 (`derived/images.json`, a hero
    `.src` sidecar, a journal's `hero_image:`) → where that file lives now. Only the
    tier segment directly under `Images/<target>/` is rewritten; anything else is
    returned unchanged."""
    parts = rel.replace("\\", "/").split("/")
    if (len(parts) >= 4 and parts[0] == "Images"
            and parts[2] == LEGACY_DEVICE_STACKS_DIRNAME):
        parts[2] = DEVICE_STACKS_DIRNAME
        return "/".join(parts)
    return rel


def finished_dir(name: str) -> Path:
    return IMAGES_DIR / name / "finished"


def previews_dir(name: str) -> Path:
    """Optional per-sub JPG previews (#25) — a review archive beside the raw subs,
    kept out of ``lights/`` (sub-only) and out of the gallery tiers. Only populated
    when the ``import_sub_previews`` preference is on."""
    return IMAGES_DIR / name / "previews"


def working_files_dir(name: str) -> Path:
    """Processing by-products for a capture target (stacks' intermediates:
    starless/starmask/crop/stretch/spcc/…). NOT raw subs and NOT the final
    render — a quiet holding tier so these never pollute ``lights/`` (which
    must contain only raw subs) or ``finished/`` (final renders only)."""
    return IMAGES_DIR / name / "working_files"


# FITS extensions we accept. Seestar/Astronomy-port use ``.fit``; the Dwarf 3
# (and most other rigs) write ``.fits``. This single set is the authority so a new
# device's extension is recognized everywhere (import, sessions, prep) at once.
FIT_EXTS = (".fit", ".fits")


def is_hidden_name(name: str) -> bool:
    """True for a leading-dot filename — never content, whatever its extension.

    The case that matters is the AppleDouble sidecar (#161): on a filesystem that
    can't hold an extended attribute (NFS, most SMB exports, FAT), macOS writes
    ``._<name>`` beside every file it creates — and macOS 26+ stamps
    ``com.apple.provenance`` on essentially every file, so a store on NFS grows a
    sidecar per sub, per profile, per guide. Their *names* pass every extension
    test (``._Light_x.fit`` ends in ``.fit``) and their bytes are a binary header,
    so anything that enumerates the store and trusts the suffix then parses
    garbage, double-counts a session, or tries to hardlink a name the NFS client
    reserves. ``.DS_Store``/``.localized`` are the same class. There is no mount
    option that stops them, so the store skips them everywhere it lists files.
    """
    return name.startswith(".")


def is_fits_file(name: str) -> bool:
    """True if ``name`` has a FITS extension (``.fit`` or ``.fits``) and isn't a
    hidden/OS-sidecar name (`is_hidden_name`) — the one authority for "is this a
    FITS file we should look at", so every consumer skips ``._x.fit`` at once."""
    return not is_hidden_name(name) and name.lower().endswith(FIT_EXTS)


# A ``lights/`` folder must hold only raw subs. We identify the enemy — a
# **processing by-product** (stack, starless, crop, …) — rather than trying to
# whitelist every telescope's sub-naming (a Seestar ``Light_*`` allowlist would
# wrongly divert a Dwarf/other-rig sub we don't yet know the naming of). So the
# rule *fails toward "it's a light"*: a ``.fit``/``.fits`` is a sub unless it clearly
# reads as a product. This single shared definition is used by import (route products
# to ``working_files/`` instead of ``lights/``) and Siril prep (don't treat a
# product as a light — the M27 phantom-``OTHER``-filter bug). A ``count×exposure``
# token (``888x20sec``) is the tell-tale of a *stack*; the words are common
# tool/step outputs. (ROADMAP #17 will make this an editable preference.)
_STACK_SIG_RE = re.compile(r"\d+x\d+sec", re.IGNORECASE)
_PRODUCT_MARKERS = (
    "starless", "starmask", "stacked", "drizzle", "processed", "integration",
    "master", "spcc", "denoise", "result", "final", "finished",
)


def is_processing_product(name: str) -> bool:
    """True if ``name`` reads as a processing by-product, not a raw sub."""
    low = name.lower()
    return bool(_STACK_SIG_RE.search(low)) or any(m in low for m in _PRODUCT_MARKERS)


def is_light_frame(name: str) -> bool:
    """True if ``name`` is a raw light sub — a ``.fit``/``.fits`` that isn't a
    processing by-product (`is_processing_product`)."""
    return is_fits_file(name) and not is_processing_product(name)


def darks_dir(name: str) -> Path:
    """Dark calibration frames for a capture target."""
    return IMAGES_DIR / name / "darks"


def flats_dir(name: str) -> Path:
    """Flat calibration frames for a capture target."""
    return IMAGES_DIR / name / "flats"


def biases_dir(name: str) -> Path:
    """Bias/offset calibration frames for a capture target."""
    return IMAGES_DIR / name / "biases"


# ── device-level calibration library (Calibration/<device>/<tier>) ─────────────
# A smart telescope's calibration frames are a property of the *device*, not of
# any one target: a smart telescope keeps master darks spanning exposure × gain ×
# binning × sensor temperature (plus, for some, flats per filter and a bias), and
# the same master serves every target shot with those settings. Per-target
# `darks/`/`flats/`/`biases/` (above) remain as an override for frames a user
# shot for one project. `<device>` is the device key
# (`capture_profiles.device_key`: TELESCOP for app frames, INSTRUME-derived for
# N.I.N.A.; devices.py).
# Additive, lazily populated → no .store_version bump (DATA_MODEL.md).
CALIBRATION_TIERS = ("darks", "flats", "biases")


def calibration_dir(device: str, tier: str) -> Path:
    """``Calibration/<device>/<tier>`` for a tier in `CALIBRATION_TIERS`."""
    if tier not in CALIBRATION_TIERS:
        raise ValueError(f"unknown calibration tier {tier!r}")
    return CALIBRATION_DIR / device / tier


# Per-target tool-workflow sandboxes (``Images/<target>/<name>/``). Each names a
# *workflow*, not a tool: ``siril/`` holds a complete Siril run (literal lights/,
# presets, scratch), ``astrowizard/`` holds an AstroWizard run (a stack in, exports
# out). They stay separate because the artifacts have different **lifetimes** — a
# stack costs hours and is stable, a finish is cheap and iterated — so sharing one
# directory would archive the expensive artifact on every re-finish.
#
# **This mapping is the single authority.** Every walk that must not descend into
# a sandbox reads `SANDBOX_DIRNAMES`, derived from its keys: `siril._ROOT_SKIP_DIRS`,
# `ingest._SKIP_DIRS`, `backup.scope.is_excluded`. A new workflow adds its name here
# and nowhere else. Getting that wrong is silent in three different ways — the other
# workflow claims the output as its own, ingest re-imports the sandbox, and every
# backup snapshot carries a regenerable working area.
#
# The **value** is the question a new workflow has to answer: which of its
# subdirectories hold **linked inputs** — hardlinks to frames that already live in
# the managed tiers (`lights/`, `darks/`, …) — rather than work authored inside the
# sandbox. `backup.scope` excludes exactly those, and nothing else in the sandbox:
# their bytes are already in the snapshot under the real path, and the mirrored
# format dedups by *relative path*, so an un-excluded link tree stores a second full
# copy of every sub (measured on a real 186 GB library: +139 GB, near enough to
# double). Everything else a sandbox holds — archived runs, presets, exports — is
# hand-work that no refresh regenerates, so it is backed up.
#
# Declare `frozenset()` only when a workflow genuinely links nothing. Do **not**
# express that by leaving the workflow out — the keys *are* `SANDBOX_DIRNAMES`, so
# an omission silently un-protects the sandbox from all three walks above.
#
# AstroWizard held `frozenset()` while its only input was a single handed-off
# stack file. It gained `lights/` when StackingWizard joined the same sandbox —
# that app has no CLI and finds frames by walking the folder it is pointed at, so
# the frames have to *be* there. The moment a link tree appears, its name belongs
# here: an undeclared one is a second full copy of every sub in every mirrored
# snapshot, which is the +139 GB measured below.
#
# `frozenset()` answers "what is a hardlink duplicate", which is **not** the same
# question as "what is worth backing up", and AstroWizard is where the two come
# apart. It autosaves one file per user action: a single measured finish left 26
# files / 2.02 GB of `_AW<n>_` steps. AstroWizard does try to clean those up, but
# only from its `WM_DELETE_WINDOW` handler — so on macOS a Cmd+Q orphans the lot,
# and a crash would anyway. None of it is a link, so none of it is excluded — and mirrored dedups by *path*, so each re-finish
# adds another full copy to every snapshot. The fix belongs in the workflow's import
# step, which must archive the chain the way `siril.apply_import` archives a run;
# this mapping stays honest only while something does. If a workflow ever leaves a
# large regenerable tree behind with no import step to sweep it, that tree's
# directory name belongs here.
SANDBOX_LINKED_INPUTS: dict[str, frozenset[str]] = {
    "siril": frozenset({"lights", "darks", "flats", "biases"}),
    "astrowizard": frozenset({"lights"}),
}

# Derived, so the dirnames and their linked-input policy can never drift apart.
SANDBOX_DIRNAMES = frozenset(SANDBOX_LINKED_INPUTS)

# The second question a workflow answers: which of its job-dir subdirectories are
# the **tool's own scratch** — bytes the tool derives from the linked inputs and
# rebuilds on every run, so they are neither authored work nor a deliverable.
# Siril's `process/` is the one there is: the converted, calibrated and registered
# sequences. Two things read this:
#
# * `siril.SANDBOX.archive_keep` leaves it in place on import rather than moving it
#   into `archive/<ts>/`. The tools already own its lifecycle — Naztronomy asks
#   before deleting an old `process/` at the start of a run, `m110-stack` clears it
#   (`stacking.clear_scratch`) unless `--restack` reuses it on purpose — and an
#   archived copy is one nobody will ever re-open in Siril. Measured on a real
#   store: one archived `m110-stack` scratch was 3.5 GB, and keep-N
#   retention multiplies that by N.
# * `backup.scope` excludes it from **every** tier, live (`<sandbox>/[<FILTER>/]
#   process/`) and already archived (`…/archive/<ts>/process/`) alike. It is also
#   skipped by every finished-output walk (`siril._SKIP_DIRS`, `roundtrip.
#   ROOT_SKIP_DIRS`), so nothing M110 imports or shows ever lives there.
SANDBOX_SCRATCH: dict[str, frozenset[str]] = {
    "siril": frozenset({"process"}),
    "astrowizard": frozenset(),
}


def siril_dir(name: str) -> Path:
    """Contained Siril sandbox for a capture target (processing-prep)."""
    return IMAGES_DIR / name / "siril"


def astrowizard_dir(name: str) -> Path:
    """Contained AstroWizard sandbox for a capture target — a stack to finish, plus
    whatever the user exports from it (ROADMAP item 14). A sibling of `siril_dir`,
    not a subdir of it: AstroWizard's output cannot be recognised by filename (it is
    typed into a native save dialog), so the *place* is what classifies it."""
    return IMAGES_DIR / name / "astrowizard"


def siril_job_dir(name: str, filt: str | None = None) -> Path:
    """Working dir for a Siril job. Single-filter targets use the sandbox root;
    mixed-filter targets get one job per filter under it."""
    base = siril_dir(name)
    return base if filt is None else base / filt


_apply(_resolve_data_root())


def set_data_root(path) -> None:
    """Re-point the in-process data root (tests / runtime best-effort).

    The supported *persistent* change is ``save_data_root()`` + restart, because
    a few ported modules bind their paths at import.
    """
    global _data_root_source
    _data_root_source = DATA_ROOT_RUNTIME
    _apply(Path(path).expanduser())


def data_root_ok() -> bool:
    return LIBRARY_TOML.is_file()


def is_first_run() -> bool:
    """True on a genuine first launch — no `M110_DATA_ROOT` env, no saved data-folder
    preference, and no store already sitting at the default location. Lets the app
    show a one-time "choose your data folder" prompt (rather than silently defaulting)
    without ever re-prompting a returning user (who has a store but may not have an
    explicit saved preference — e.g. anyone from before the prompt existed)."""
    if os.environ.get("M110_DATA_ROOT"):
        return False
    try:
        if _read_settings_strict().get("data_root"):
            return False
    except SettingsUnreadable:
        return False        # a settings file exists: not a first launch (R-X-1)
    default_lib = DEFAULT_DATA_ROOT / INTERNAL_DIRNAME / "library.toml"
    return not default_lib.is_file()


def _seed_archive_retention(pre_existing: bool) -> None:
    """Decide the archive-retention default once, on the first launch that sees
    this store, and write it down.

    Retention deletes processing history, so it must never arrive as a surprise
    for someone whose library predates it: an existing store defaults to keeping
    **everything**, exactly the behaviour it has had until now. A brand-new store
    starts at 3, because a fresh library has no history to lose and unbounded
    growth is the thing worth preventing.

    Persisted rather than computed, so the answer can't change under the user
    later — "is this store new?" is only true once, and a setting they can see in
    Preferences is a decision they can change.
    """
    from . import processing
    if get_setting(processing.SETTING_ARCHIVE_KEEP, None) is not None:
        return
    try:
        save_setting(processing.SETTING_ARCHIVE_KEEP,
                     0 if pre_existing else processing.NEW_STORE_ARCHIVE_KEEP)
    except SettingsUnreadable:
        pass                # logged; decided on a launch that can save (R-X-1)


def ensure_data_root(root=None) -> Path:
    """Create the directory skeleton and seed catalog/priorities if missing.

    Migrates an older-layout store in place first, then ensures the skeleton.
    Idempotent — safe to call on every launch.
    """
    r = Path(root).expanduser() if root else DATA_ROOT

    # Whether this store already existed decides one default (below), so read it
    # before anything here creates the skeleton.
    pre_existing = (r / INTERNAL_DIRNAME).is_dir() or (r / "Images").is_dir()

    # Bring a pre-two-axis store up to the current layout before seeding.
    from . import migrate
    migrate.migrate_store(r)

    _seed_archive_retention(pre_existing)

    for sub in _SUBDIRS:
        (r / sub).mkdir(parents=True, exist_ok=True)
    internal = r / INTERNAL_DIRNAME
    # library.toml is generated from the object reference (the retired
    # priorities.toml is no longer seeded — migrate._mark_priorities_retired).
    _seed_library(internal / "library.toml")
    readme = internal / "README.txt"
    if not readme.exists():
        readme.write_text(_README_TEXT, encoding="utf-8")

    # Reference journal template + a per-object stub for every Library object
    # (idempotent — never overwrites an existing journal).
    template = internal / "journal_template.md"
    if not template.exists():
        template.write_text(JOURNAL_TEMPLATE, encoding="utf-8")
    _ensure_object_stubs(r, internal)

    # A default observing-site profile for session planning (idempotent).
    profile = internal / "profiles" / "default.toml"
    if not profile.exists():
        profile.parent.mkdir(parents=True, exist_ok=True)
        profile.write_text(DEFAULT_PROFILE_TOML, encoding="utf-8")

    # Stamp the store version so migrate short-circuits on the next launch.
    from . import migrate
    (internal / migrate.VERSION_FILE).write_text(str(migrate.STORE_VERSION), encoding="utf-8")
    return r


def _seed_library(dst: Path) -> None:
    """Create a fresh, **empty** `library.toml`. As of Phase 5d the Library is the
    user's captured/annotated collection, not the catalog — it grows only by
    capture (`catalog.add_captured_objects`) or the Add-object flow; uncaptured
    catalog members live in the Goals view. Idempotent; never overwrites."""
    if dst.exists():
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(
        "# M110 Library — your object corpus (captured + annotated objects).\n"
        "# Grows by capture / Add-object; M110 reads/writes this file.\n",
        encoding="utf-8")


def _ensure_object_stubs(root: Path, internal: Path) -> None:
    """Create Objects/<id>/journal.md (from the template) for every Library
    object, if missing. Reads the Library directly from `internal` so it's
    correct even when `root` differs from the global DATA_ROOT."""
    cat_path = internal / "library.toml"
    if not cat_path.is_file():
        return
    try:
        with cat_path.open("rb") as f:
            catalog = tomllib.load(f).get("catalog", {})
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError):
        return
    objects_dir = root / "Objects"
    for slug, entry in catalog.items():
        obj_id = (entry.get("id") or slug).replace("/", "-").strip()
        if not obj_id:
            continue
        journal = objects_dir / obj_id / "journal.md"
        if journal.exists():
            continue
        journal.parent.mkdir(parents=True, exist_ok=True)
        journal.write_text(_object_stub(obj_id, entry.get("name", "")), encoding="utf-8")


# ── Seestar device detection ────────────────────────────────────────────────

# Where mounted volumes appear. macOS only today — a Linux user's Seestar shows up
# under /media/<user>/ or /mnt, and Windows uses drive letters, so neither gets the
# device source button (they can still Import → Browse… to the mount). Module-level
# so it can be pointed at a scratch dir: a telescope is *just a mounted filesystem*,
# which is what lets the tests exercise the real probe against a fake mount instead
# of stubbing `find_seestar_myworks` out (see `tests/_helpers.mount_seestar`).
VOLUMES_DIR = Path("/Volumes")


def find_seestar_myworks() -> Path | None:
    """Locate the Seestar's ``MyWorks`` dir across possible mounts.

    Handles USB (``/Volumes/Seestar``) and SMB (``/Volumes/EMMC Images``, etc.)
    by scanning `VOLUMES_DIR` for any volume containing a ``MyWorks`` directory,
    preferring obviously-named ones.
    """
    vol = VOLUMES_DIR
    if not vol.is_dir():
        return None
    try:
        volumes = list(vol.iterdir())
    except (PermissionError, OSError):
        return None
    volumes.sort(key=lambda p: (0 if ("seestar" in p.name.lower()
                                      or "emmc" in p.name.lower()) else 1, p.name))
    for d in volumes:
        try:
            mw = d / "MyWorks"
            if mw.is_dir():
                return mw
        except (PermissionError, OSError):
            continue
    return None
