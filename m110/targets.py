"""Merge and rename capture targets (#241) — the way out of a mis-filed capture.

A capture target is a folder, `Images/<target>/`. Two shapes, one surface:

* **Rename** — the new name is not a folder yet: `Images/C 6/` becomes
  `Images/NGC 6543/` in one directory rename, so every tier *and* every sandbox
  (per-filter job folders, `archive/`, `process/`, hand-edited presets) moves
  intact. Only the absolute paths prep baked into `siril/**/next-steps.md` are
  rewritten.
* **Merge** — the new name is an existing target: every file of the source's
  content tiers (`lights/`, `rejected/`, `stacks/`, `device-stacks/`,
  `finished/`, …) moves to the same place under the destination, keeping both on
  a name collision with different bytes (`roundtrip.resolve_import_dest`). The
  source's sandboxes are stale once their frames live elsewhere:
    - the destination has no such sandbox → the source's moves over whole (its
      links point at the very frames that just moved, so it stays valid);
    - otherwise the source's **linked inputs** are dropped, but only a file whose
      inode (or bytes) is verified to survive in the destination's tiers or the
      calibration library; the tool's **scratch** (`process/`) and the app's own
      guidance files are dropped too; **everything else** (archived runs,
      presets, logs, any file that could not be verified) moves to
      `<dest>/<sandbox>/archive/merged-<source>-<ts>/`, a name `prune_archives`
      never matches. Frames move *first*, so the links are dropped against
      frames already in place — never the "delete the source dir" ordering that
      looks like it destroys them.

Both fold the journals instead of picking one: the orphan stub left behind by a
designation fix (`Objects/C 6/` with the `hero:` pin) folds into the live one
(`Objects/NGC 6543/` with the proper `name:`) key by key, the destination
winning a conflict and the losing value kept in an HTML comment, and the
source's notes appended under a heading. A Library entry that only the source
target fed (an off-catalog object) is retired into the destination's — its pin,
integration goals and custom-list memberships carried over — or, on a rename to
a name no catalog object owns, renamed with it.

Preview-then-confirm like every writer in the store: `plan` is read-only,
`apply` is the one writer and re-checks the gates. Both refuse while a stack is
running in either target (`roundtrip.require_idle`) or Siril's working
directory is inside the folder being moved, and a merge refuses while the
source holds finished work not yet imported. No `.store_version` bump: nothing
here adds a layout, it only moves files between places that already exist.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import catalog, config, ingest, objects, roundtrip, scan_sessions

_log = logging.getLogger("m110")


class Cancelled(Exception):
    """The user cancelled a plan or an apply."""


class Refused(RuntimeError):
    """`apply` found a gate closed (or the store changed since the preview).
    Nothing was written; the message is a sentence for the user."""


# ── the plan (read-only) ──────────────────────────────────────────────────────

@dataclass
class FileMove:
    src: str
    dst: str
    disposition: str             # "new" | "renamed" (kept both) | "duplicate"


@dataclass
class SandboxStep:
    sandbox: str                 # "siril" | "astrowizard"
    action: str                  # "move" (whole, into an absent one) | "fold"
    links_dropped: int = 0       # verified linked inputs to unlink
    links_kept: int = 0          # linked files that could not be verified → archived
    scratch: list[str] = field(default_factory=list)    # scratch dirs to drop
    archive_to: str | None = None    # where the remainder goes (fold)


@dataclass
class JournalFold:
    src: str                     # journal.md to fold (removed after)
    note: str                    # one line for the preview


@dataclass
class TargetPlan:
    kind: str                    # "rename" | "merge" | "none"
    source: str
    dest: str
    moves: list[FileMove] = field(default_factory=list)
    sandboxes: list[SandboxStep] = field(default_factory=list)
    dest_slug: str | None = None         # the object the journals fold into
    dest_entry: dict | None = None       # Library entry to add for dest_slug, if absent
    dest_journal_existed: bool = True
    journals: list[JournalFold] = field(default_factory=list)
    retire: list[str] = field(default_factory=list)      # Library slugs folded away
    path_rewrites: list[str] = field(default_factory=list)
    add_alias: bool = True
    refusals: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.kind in ("rename", "merge") and not self.refusals

    def counts(self) -> dict:
        out = {"new": 0, "renamed": 0, "duplicate": 0}
        for m in self.moves:
            out[m.disposition] += 1
        return out


def _images() -> Path:
    return config.IMAGES_DIR


def capture_targets() -> list[str]:
    """Every folder under `Images/` (hidden names skipped), sorted."""
    d = _images()
    if not d.is_dir():
        return []
    return sorted((p.name for p in d.iterdir()
                   if p.is_dir() and not config.is_hidden_name(p.name)),
                  key=str.lower)


def _norm(name: str) -> str:
    return ingest.fits_object_name(name).lower()


def resolve_dest(source: str, typed: str) -> tuple[str, str | None]:
    """`(dest name, existing folder or None)` for what the user typed.

    The name is reduced to one safe path segment (`ingest._safe_segment`, the
    same guard ingest applies to a FITS `OBJECT`). An existing folder is matched
    exactly, then case-insensitively, then by normalized designation ("M 31" ↔
    "M31"). The source itself never matches, so changing a folder's case or
    spacing is a rename, not a merge into itself."""
    dest = ingest._safe_segment(typed.strip())
    names = [n for n in capture_targets() if n != source]
    for test in (lambda n: n == dest,
                 lambda n: n.lower() == dest.lower(),
                 lambda n: _norm(n) == _norm(dest)):
        hits = [n for n in names if test(n)]
        if hits:
            return dest, hits[0]
    return dest, None


def suggest_name(source: str) -> str | None:
    """The source's primary designation when it is named otherwise ("C 6" →
    "NGC 6543", "M 31_mosaic" → "M31_mosaic"), else None."""
    base = scan_sessions.undecorated_name(source)
    suffix = source[len(base):] if source.startswith(base) else ""
    slug = catalog.slug_for_designation(base)
    ref = catalog.load_reference()
    if not slug:
        nlow = _norm(base)
        slug = next((s for s, e in ref.items()
                     if (e.get("id") or "").lower() == nlow), None)
    if not slug:
        return None
    entry = catalog.library_or_empty().get(slug) or ref.get(slug) or {}
    primary = ingest._safe_segment(entry.get("id") or slug) + suffix
    return primary if primary != source else None


def _check_cancel(should_cancel):
    if should_cancel is not None and should_cancel():
        raise Cancelled


def _sandboxes():
    from . import astrowizard, siril
    return {"siril": siril.SANDBOX, "astrowizard": astrowizard.SANDBOX}


def _unimported(target: str) -> list[str]:
    from . import astrowizard, siril
    out = []
    if siril.has_unimported_output(target):
        out.append("Siril")
    if astrowizard.has_unimported_output(target):
        out.append("AstroWizard")
    return out


def _running(target: str) -> list[dict]:
    runs = []
    for sb in _sandboxes().values():
        runs += roundtrip.active_runs(target, sb)
    return runs


def _recent_scratch(target: str) -> list[str]:
    out = []
    for sb in _sandboxes().values():
        out += roundtrip.active_scratch(target, sb)
    return out


# ── Siril's working directory ────────────────────────────────────────────────

def _siril_cwds() -> list[Path]:
    """The working directories of running Siril processes on this machine —
    best effort: `/proc` on Linux, `lsof` on macOS, nothing on Windows (the
    run marker and the scratch check still apply there)."""
    out: list[Path] = []
    if sys.platform.startswith("linux"):
        proc = Path("/proc")
        try:
            pids = [p for p in proc.iterdir() if p.name.isdigit()]
        except OSError:
            return out
        for p in pids:
            try:
                comm = (p / "comm").read_text(encoding="utf-8").strip().lower()
                if comm.startswith("siril"):
                    out.append(Path(os.readlink(p / "cwd")))
            except OSError:
                continue
    elif sys.platform == "darwin":
        try:
            res = subprocess.run(["lsof", "-a", "-d", "cwd", "-c", "/siril/i", "-Fn"],
                                 capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            return out
        out += [Path(line[1:]) for line in res.stdout.splitlines()
                if line.startswith("n")]
    return out


def siril_inside(folder: Path) -> list[str]:
    """Running-Siril working directories inside `folder` (as strings)."""
    try:
        root = folder.resolve()
    except OSError:
        root = folder
    hits = []
    for cwd in _siril_cwds():
        try:
            c = cwd.resolve()
        except OSError:
            c = cwd
        if c == root or root in c.parents:
            hits.append(str(cwd))
    return hits


# ── library / journal resolution ─────────────────────────────────────────────

def _other_targets_slugs(exclude: set[str], known: set[str]) -> set[str]:
    out: set[str] = set()
    for name in capture_targets():
        if name in exclude:
            continue
        out.update(scan_sessions.folder_to_slugs(name, known))
    return out


def _journal_dir_for(entry_id: str) -> Path:
    return config.OBJECTS_DIR / entry_id.replace("/", "-").strip()


def _plan_objects(plan: TargetPlan, lib: dict, ref: dict) -> None:
    """Which Library entries retire, which object the journals fold into, and
    which journals fold."""
    known = set(lib) | set(ref)
    source, dest = plan.source, plan.dest
    src_slugs = scan_sessions.folder_to_slugs(source, known)
    dst_slugs = scan_sessions.folder_to_slugs(dest, known)
    base_src = scan_sessions.undecorated_name(source)
    base_dst = scan_sessions.undecorated_name(dest)
    exclude = {source} | ({dest} if plan.kind == "merge" else set())
    still_fed = _other_targets_slugs(exclude, known) | set(dst_slugs)

    # An entry retires when only this source fed it and no catalog owns it: the
    # off-catalog object the source doubled as, or the stub a designation fix
    # orphaned ("c-6" with id "C 6").
    retire = []
    for slug, e in lib.items():
        eid = str(e.get("id") or slug)
        named_here = eid in (source, base_src) or slug in src_slugs
        if named_here and slug not in ref and slug not in still_fed:
            retire.append(slug)

    if len(dst_slugs) > 1:
        plan.warnings.append(
            f"{dest} holds more than one object ({', '.join(dst_slugs)}), so no "
            "journal is folded; fold them by hand if needed.")
        return
    if dst_slugs:
        d = dst_slugs[0]
        if d not in lib:
            entry = dict(ref.get(d, {}))
            entry.setdefault("id", d.upper())
            plan.dest_entry = entry
    else:
        # No catalog object owns the new name: the destination is an off-catalog
        # object of its own. Carry the retiring entry's metadata over (a rename
        # of an off-catalog target renames its object), else start one the way
        # `add_captured_objects` would.
        d = scan_sessions.slugify(base_dst)
        if not d:
            return
        if d not in lib:
            src_entry = next((lib[s] for s in retire), None)
            entry = dict(src_entry) if src_entry else {"name": "", "type": "unknown"}
            entry["id"] = base_dst
            plan.dest_entry = entry
    plan.dest_slug = d
    retire = [s for s in retire if s != d]
    plan.retire = retire

    dest_id = (lib.get(d) or plan.dest_entry or {}).get("id") or d
    dest_dir = _journal_dir_for(str(dest_id))
    plan.dest_journal_existed = (dest_dir / "journal.md").is_file()
    owned = {_journal_dir_for(str(e.get("id") or s)) for s, e in
             list(lib.items()) + list(ref.items()) if s not in retire}
    candidates = [_journal_dir_for(n) for n in (source, base_src)]
    candidates += [_journal_dir_for(str(lib[s].get("id") or s)) for s in retire]
    seen = set()
    for jd in candidates:
        if jd in seen or jd == dest_dir:
            continue
        seen.add(jd)
        jf = jd / "journal.md"
        if not jf.is_file() or (jd in owned):
            continue
        fm, _ = _split(jf.read_text(encoding="utf-8"))
        keys = [k for k, _v in _fm_items(fm)]
        notes = _has_prose(jf.read_text(encoding="utf-8"))
        bits = []
        if keys:
            bits.append("frontmatter " + ", ".join(keys))
        if notes:
            bits.append("notes")
        plan.journals.append(JournalFold(
            src=str(jf),
            note=f"{jd.name}/journal.md → {dest_dir.name}/journal.md"
                 + (f" ({' + '.join(bits)})" if bits else "")))


# ── journal folding (pure text) ──────────────────────────────────────────────

_KEY_RE = re.compile(r"^\s*([A-Za-z_][\w-]*)\s*:(.*)$")
_BOILERPLATE = "M110 reads the frontmatter"


def _split(text: str) -> tuple[list[str], str]:
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            return parts[1].strip("\n").splitlines(), parts[2].lstrip("\n")
    return [], text


def _fm_items(lines):
    for line in lines:
        m = _KEY_RE.match(line)
        if m and not line.lstrip().startswith("#"):
            yield m.group(1), m.group(2).strip()


def _unquote(v: str) -> str:
    return v.strip().strip('"').strip("'")


def _clean_body(body: str) -> str:
    """A body without its title heading and the stub's boilerplate comment."""
    body = objects.strip_title_heading(body)
    body = re.sub(r"<!--(?:(?!-->).)*" + re.escape(_BOILERPLATE) + r".*?-->", "",
                  body, flags=re.DOTALL)
    return body.strip("\n")


def _has_prose(text: str) -> bool:
    _, body = _split(text)
    body = re.sub(r"<!--.*?-->", "", body, flags=re.DOTALL)
    body = re.sub(r"^\s*#.*$", "", body, flags=re.MULTILINE)
    return bool(body.strip())


def fold_journal(dest_text: str, src_text: str, src_label: str) -> str:
    """`dest_text` with `src_text` folded in. Frontmatter key by key: a key only
    the source has is added, an empty destination value is filled, JSON lists
    (curation) are unioned, and on a real conflict the destination wins and the
    source's line is kept in a comment. The source's notes, if it has any, are
    appended under a heading. Lossless: every source line ends up somewhere."""
    d_fm, d_body = _split(dest_text)
    s_fm, s_body = _split(src_text)
    out = list(d_fm)
    index = {}
    for i, line in enumerate(out):
        m = _KEY_RE.match(line)
        if m and not line.lstrip().startswith("#"):
            index.setdefault(m.group(1), i)
    conflicts = []
    for line in s_fm:
        m = _KEY_RE.match(line)
        if not m or line.lstrip().startswith("#"):
            continue
        key, sval = m.group(1), m.group(2).strip()
        if key not in index:
            index[key] = len(out)
            out.append(line)
            continue
        dval = _KEY_RE.match(out[index[key]]).group(2).strip()
        if _unquote(dval) == _unquote(sval) or not _unquote(sval):
            continue
        if not _unquote(dval):
            out[index[key]] = line
            continue
        try:
            dl, sl = json.loads(dval), json.loads(sval)
        except (ValueError, TypeError):
            dl = sl = None
        if isinstance(dl, list) and isinstance(sl, list):
            merged = list(dict.fromkeys([*map(str, dl), *map(str, sl)]))
            out[index[key]] = f"{key}: {json.dumps(merged)}"
            continue
        conflicts.append(line.strip())

    body = d_body.rstrip("\n")
    extra = _clean_body(s_body)
    if _has_prose("---\n---\n" + extra):
        body += f"\n\n## Notes merged from {src_label}\n\n{extra}"
    if conflicts:
        lines = "\n".join(c.replace("--", "- -") for c in conflicts)
        body += (f"\n\n<!-- Merged from {src_label}'s journal; this journal's value "
                 f"was kept for:\n{lines}\n-->")
    return "---\n" + "\n".join(out) + "\n---\n\n" + body.lstrip("\n") + "\n"


def _retitle(src_text: str, new_id: str) -> str:
    """A moved journal's text with its `# <id> — <name>` heading renamed."""
    fm, body = _split(src_text)
    lines = body.split("\n")
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        m = re.match(r"^(\s{0,3}#(?!#)\s*)([^—\n]*?)(\s+—.*)?$", line)
        if m:
            lines[i] = f"{m.group(1)}{new_id}{m.group(3) or ''}"
        break
    body = "\n".join(lines)
    return ("---\n" + "\n".join(fm) + "\n---\n\n" + body) if fm else body


# ── planning ─────────────────────────────────────────────────────────────────

def _walk_tier_files(target_dir: Path, skip_top: frozenset):
    """Every file under `target_dir` except the top-level dirs in `skip_top`,
    pruned at the directory. Symlinks are files here, never followed."""
    for dirpath, dirnames, filenames in os.walk(target_dir):
        here = Path(dirpath)
        if here == target_dir:
            dirnames[:] = [d for d in dirnames if d not in skip_top]
        dirnames.sort()
        for fn in sorted(filenames):
            yield here / fn
        for d in dirnames:
            p = here / d
            if p.is_symlink():
                yield p


def _inode(p: Path):
    try:
        st = p.stat()
        return (st.st_dev, st.st_ino)
    except OSError:
        return None


def _job_dirs(sb_dir: Path) -> list[Path]:
    """The sandbox root and each immediate subdir except `archive/`."""
    if not sb_dir.is_dir():
        return []
    return [sb_dir] + sorted(p for p in sb_dir.iterdir()
                             if p.is_dir() and p.name != "archive")


def _linked_files(sb_id: str, sb_dir: Path) -> list[Path]:
    names = config.SANDBOX_LINKED_INPUTS.get(sb_id, frozenset())
    out = []
    for jd in _job_dirs(sb_dir):
        for n in names:
            d = jd / n
            if d.is_dir() and not d.is_symlink():
                out += [p for p in sorted(d.rglob("*")) if p.is_file() or p.is_symlink()]
    return out


def _scratch_dirs(sb_id: str, sb_dir: Path) -> list[Path]:
    names = config.SANDBOX_SCRATCH.get(sb_id, frozenset())
    return [jd / n for jd in _job_dirs(sb_dir) for n in sorted(names)
            if (jd / n).is_dir() and not (jd / n).is_symlink()]


def _kept_index(dirs) -> tuple[set, dict]:
    """(inode set, {name: [paths]}) over every file under `dirs` — what a
    dropped link is verified against."""
    inodes, by_name = set(), {}
    for d in dirs:
        if not d.is_dir():
            continue
        for p in d.rglob("*"):
            if p.is_file():
                ino = _inode(p)
                if ino:
                    inodes.add(ino)
                by_name.setdefault(p.name, []).append(p)
    return inodes, by_name


def _survives(p: Path, inodes: set, by_name: dict) -> bool:
    if p.is_symlink():
        return False                # never "verify" a link by what it points at
    if _inode(p) in inodes:
        return True
    return any(roundtrip.same_bytes(p, q) for q in by_name.get(p.name, ()))


def _frame_tier_dirs(target_dir: Path) -> list[Path]:
    return [target_dir / n for n in ("lights", "rejected", "darks", "flats", "biases")]


def _next_steps_files(target_dir: Path) -> list[Path]:
    sb = target_dir / "siril"
    return sorted(sb.rglob("next-steps.md")) if sb.is_dir() else []


def plan(source: str, typed: str, should_cancel=None) -> TargetPlan:
    """Read-only: what renaming or merging `source` onto `typed` would do."""
    dest, existing = resolve_dest(source, typed)
    src_dir = config.target_dir(source)
    p = TargetPlan(kind="none", source=source, dest=dest)
    if not src_dir.is_dir():
        p.refusals.append(f"{source} is not a capture target any more.")
        return p
    if not typed.strip() or dest == "unknown":
        p.refusals.append("Type a name for the capture target.")
        return p
    if config.is_hidden_name(dest):
        p.refusals.append(f"“{dest}” can't be used: names starting with a dot are hidden.")
        return p
    if dest == source:
        p.refusals.append(f"{source} already has that name.")
        return p
    if existing is None or existing == source:
        p.kind = "rename"
    else:
        p.kind, p.dest = "merge", existing
        dest = existing
    if dest != typed.strip() and p.kind == "rename":
        p.warnings.append(f"The folder will be named “{dest}” (a folder name "
                          "can't contain path separators or start with a dot).")

    # Gates (re-checked by apply).
    for t in ([source, dest] if p.kind == "merge" else [source]):
        runs = _running(t)
        if runs:
            p.refusals.append(roundtrip.describe_runs(runs)
                              + " Wait for it to finish, then try again.")
    inside = siril_inside(src_dir)
    if inside:
        p.refusals.append(
            f"Siril is working in {inside[0]}, inside {source}'s folder. Quit "
            "Siril (or point it somewhere else), then try again.")
    if p.kind == "merge":
        waiting = _unimported(source)
        if waiting:
            p.refusals.append(
                f"{source} has finished {' and '.join(waiting)} work that isn't "
                "imported yet. Import it (Object › Import Finished Work…) first, "
                "so it moves with the frames.")
    scratch = _recent_scratch(source)
    if scratch:
        p.warnings.append(
            "Siril wrote to " + ", ".join(scratch) + " in the last few minutes. "
            "If a stack is running in Siril, let it finish first.")

    lib, ref = catalog.load_library(), catalog.load_reference()
    _check_cancel(should_cancel)
    if p.kind == "rename":
        p.path_rewrites = [str(f) for f in _next_steps_files(src_dir)
                           if str(src_dir) in f.read_text(encoding="utf-8",
                                                          errors="replace")]
    else:
        _plan_merge_files(p, src_dir, config.target_dir(dest), should_cancel)
    _plan_objects(p, lib, ref)
    _overrides_note(p)
    return p


def _plan_merge_files(p: TargetPlan, src_dir: Path, dst_dir: Path,
                      should_cancel) -> None:
    sbs = config.SANDBOX_DIRNAMES
    own_cal = [t for t in config.CALIBRATION_TIERS
               if (src_dir / t).is_dir() and any((src_dir / t).iterdir())]
    if own_cal:
        p.warnings.append(
            f"{p.source} has its own {'/'.join(own_cal)}; they join {p.dest}'s, and "
            "Siril prep uses a target's own calibration instead of the device "
            "library. Check they suit both captures.")
    for f in _walk_tier_files(src_dir, sbs):
        _check_cancel(should_cancel)
        rel = f.relative_to(src_dir)
        if f.is_symlink():
            target = _free_name(dst_dir / rel)
            disp = "new" if target == dst_dir / rel else "renamed"
        else:
            target, disp = roundtrip.resolve_import_dest(dst_dir / rel, f)
        p.moves.append(FileMove(str(f), str(target), disp))

    inodes, by_name = _kept_index(_frame_tier_dirs(src_dir) + _frame_tier_dirs(dst_dir)
                                  + [config.CALIBRATION_DIR])
    for sb_id in sorted(sbs):
        s_sb, d_sb = src_dir / sb_id, dst_dir / sb_id
        if not s_sb.is_dir():
            continue
        if not d_sb.exists():
            p.sandboxes.append(SandboxStep(sb_id, "move"))
            continue
        step = SandboxStep(sb_id, "fold")
        for lf in _linked_files(sb_id, s_sb):
            _check_cancel(should_cancel)
            if _survives(lf, inodes, by_name):
                step.links_dropped += 1
            else:
                step.links_kept += 1
        step.scratch = [str(d) for d in _scratch_dirs(sb_id, s_sb)]
        step.archive_to = str(d_sb / "archive" / _merged_name(p.source))
        p.sandboxes.append(step)


def _merged_name(source: str) -> str:
    return f"merged-{source}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"


def _free_name(path: Path) -> Path:
    stem, ext, n = path.stem, path.suffix, 2
    cand = path
    while cand.exists() or cand.is_symlink():
        cand = path.with_name(f"{stem}-{n}{ext}")
        n += 1
    return cand


def _overrides_note(p: TargetPlan) -> None:
    path = config.OVERRIDES_TOML
    if not path.is_file():
        return
    try:
        import tomllib
        with path.open("rb") as f:
            folders = tomllib.load(f).get("folder", {})
    except (OSError, ValueError):
        return
    if isinstance(folders, dict) and p.source in folders:
        p.warnings.append(
            f"processing_overrides.toml has an entry for “{p.source}”; it isn't "
            f"moved. Rename it to “{p.dest}” by hand if you still want it.")


def describe(p: TargetPlan) -> list[str]:
    """The preview, one line per change (plain text)."""
    if p.kind == "none":
        return []
    lines = []
    if p.kind == "rename":
        lines.append(f"Rename the folder Images/{p.source}/ to Images/{p.dest}/ — "
                     "frames, stacks, finished work and working folders move as they are.")
        if p.path_rewrites:
            lines.append(f"Update the folder paths in {len(p.path_rewrites)} "
                         "Siril next-steps.md file(s).")
    else:
        c = p.counts()
        lines.append(f"Move {c['new'] + c['renamed']} file(s) from Images/{p.source}/ "
                     f"into Images/{p.dest}/, then remove the empty Images/{p.source}/.")
        if c["renamed"]:
            lines.append(f"{c['renamed']} file(s) share a name with a different file "
                         f"in {p.dest}; both are kept (the incoming one gets a -2 suffix).")
        if c["duplicate"]:
            lines.append(f"{c['duplicate']} file(s) are already in {p.dest} "
                         "byte for byte; the source copy is dropped.")
        for s in p.sandboxes:
            if s.action == "move":
                lines.append(f"{p.dest} has no {s.sandbox}/ working folder: "
                             f"{p.source}'s moves over as it is.")
                continue
            bits = []
            if s.links_dropped:
                bits.append(f"drop {s.links_dropped} linked frame(s) (still in "
                            f"{p.dest} or the calibration library)")
            if s.scratch:
                bits.append("drop Siril's scratch (process/)")
            bits.append(f"keep everything else under {s.sandbox}/archive/"
                        f"{Path(s.archive_to).name}/")
            lines.append(f"{p.source}'s {s.sandbox}/ working folder: " + "; ".join(bits) + ".")
            if s.links_kept:
                lines.append(f"{s.links_kept} file(s) in {p.source}'s {s.sandbox}/ "
                             "links couldn't be matched to a frame and are archived, not dropped.")
        lines.append(f"Re-prepare {p.dest}'s working folders so they include the moved frames.")
    for j in p.journals:
        lines.append("Fold the journal " + j.note + ".")
    for s in p.retire:
        lines.append(f"Retire the Library entry “{s}” into “{p.dest_slug}” "
                     "(pin, integration goals and list memberships carried over).")
    if p.add_alias:
        lines.append(f"Future imports named “{p.source}” file into {p.dest}.")
    return lines


# ── apply (the one writer) ───────────────────────────────────────────────────

def _move(src: Path, dst: Path) -> None:
    """Move one file without ever overwriting."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        raise FileExistsError(dst)
    try:
        os.rename(src, dst)
    except OSError as exc:
        if getattr(exc, "errno", None) != 18:          # EXDEV
            raise
        shutil.move(str(src), str(dst))


def _remove_empty_dirs(top: Path) -> bool:
    """rmdir every empty dir under `top` (bottom-up) and `top` itself. Never
    removes a file. True if `top` is gone."""
    if not top.is_dir():
        return not top.exists()
    for dirpath, _dirs, _files in os.walk(top, topdown=False):
        try:
            os.rmdir(dirpath)
        except OSError:
            pass
    return not top.exists()


def _rewrite_paths(files, old_dir: Path, new_dir: Path) -> int:
    pat = re.compile(re.escape(str(old_dir)) + r"(?=$|[\\/`'\"\s)\]>])")
    n = 0
    for f in files:
        try:
            text = Path(f).read_text(encoding="utf-8")
        except OSError:
            continue
        new = pat.sub(lambda _m: str(new_dir), text)
        if new != text:
            Path(f).write_text(new, encoding="utf-8")
            n += 1
    return n


def _gate(p: TargetPlan) -> None:
    src_dir = config.target_dir(p.source)
    if not src_dir.is_dir():
        raise Refused(f"{p.source} is not a capture target any more. Nothing was changed.")
    _dest, existing = resolve_dest(p.source, p.dest)
    want = "merge" if existing not in (None, p.source) else "rename"
    if want != p.kind:
        raise Refused(f"Images/{p.dest}/ changed since the preview. Preview again; "
                      "nothing was changed.")
    for t in ([p.source, p.dest] if p.kind == "merge" else [p.source]):
        for sb in _sandboxes().values():
            roundtrip.require_idle(t, sb)
    inside = siril_inside(src_dir)
    if inside:
        raise Refused(f"Siril is working in {inside[0]}. Quit Siril, then try "
                      "again — nothing was changed.")
    if p.kind == "merge" and _unimported(p.source):
        raise Refused(f"{p.source} has finished work waiting to be imported. "
                      "Import it first — nothing was changed.")
    if p.refusals:
        raise Refused(p.refusals[0])


def apply(p: TargetPlan, progress=None, should_cancel=None) -> dict:
    """Carry out `p`. THE WRITER — callers confirm the preview first.

    Raises `Refused` (nothing written) when a gate is closed, and
    `roundtrip.StackInProgress` when a stack started since the preview. A cancel
    during a merge's file moves stops between files: every file is then in one
    target or the other, and merging again finishes the job."""
    _gate(p)
    src_dir, dst_dir = config.target_dir(p.source), config.target_dir(p.dest)
    result = {"kind": p.kind, "source": p.source, "dest": p.dest, "moved": 0,
              "kept_both": 0, "duplicates": 0, "links_dropped": 0,
              "archived": [], "journals": 0, "retired": [], "cancelled": False,
              "leftover": None, "prep": None}
    if p.kind == "rename":
        _apply_rename(p, src_dir, dst_dir, result)
    else:
        if not _apply_merge(p, src_dir, dst_dir, result, progress, should_cancel):
            result["cancelled"] = True
            return result
    _apply_objects(p, result)
    if p.add_alias:
        _apply_alias(p.source, p.dest)
    if p.kind == "merge":
        from . import processing
        try:
            result["prep"] = processing.run_autoprep([p.dest])
        except Exception as exc:          # prep is a convenience; the merge stands
            _log.warning("Re-prepare %s after merge failed: %s", p.dest, exc)
    _log.info("target %s: %s → %s (%s)", p.kind, p.source, p.dest,
              {k: v for k, v in result.items() if k not in ("prep",)})
    return result


def _apply_rename(p, src_dir: Path, dst_dir: Path, result) -> None:
    if src_dir.name.lower() == dst_dir.name.lower() or (
            dst_dir.exists() and src_dir.samefile(dst_dir)):
        # A case-only change on a case-insensitive volume: go via a free name.
        tmp = _free_name(src_dir.with_name(src_dir.name + ".m110-rename"))
        os.rename(src_dir, tmp)
        os.rename(tmp, dst_dir)
    else:
        if dst_dir.exists():
            raise Refused(f"Images/{p.dest}/ appeared since the preview. Preview "
                          "again; nothing was changed.")
        os.rename(src_dir, dst_dir)
    result["moved"] = 1
    _rewrite_paths(_next_steps_files(dst_dir), src_dir, dst_dir)


def _apply_merge(p, src_dir: Path, dst_dir: Path, result, progress,
                 should_cancel) -> bool:
    sbs = config.SANDBOX_DIRNAMES
    files = list(_walk_tier_files(src_dir, sbs))
    total = len(files)
    for i, f in enumerate(files, 1):
        if should_cancel is not None and should_cancel():
            return False
        rel = f.relative_to(src_dir)
        if f.is_symlink():
            target = _free_name(dst_dir / rel)
            disp = "new" if target == dst_dir / rel else "renamed"
        else:
            target, disp = roundtrip.resolve_import_dest(dst_dir / rel, f)
        if disp == "duplicate":
            f.unlink()                      # byte-identical copy already there
            result["duplicates"] += 1
        else:
            _move(f, target)
            result["moved"] += 1
            result["kept_both"] += disp == "renamed"
        if progress:
            progress(i, total)

    # Frames are in place: now the source's sandboxes can let go of them.
    inodes, by_name = _kept_index(_frame_tier_dirs(dst_dir) + [config.CALIBRATION_DIR])
    for sb_id in sorted(sbs):
        s_sb, d_sb = src_dir / sb_id, dst_dir / sb_id
        if not s_sb.is_dir():
            continue
        if not d_sb.exists():
            os.rename(s_sb, d_sb)
            if sb_id == "siril":
                _rewrite_paths(sorted(d_sb.rglob("next-steps.md")), src_dir, dst_dir)
            continue
        for lf in _linked_files(sb_id, s_sb):
            if _survives(lf, inodes, by_name):
                lf.unlink()
                result["links_dropped"] += 1
        for sd in _scratch_dirs(sb_id, s_sb):
            shutil.rmtree(sd)
        from . import siril
        for jd in _job_dirs(s_sb):
            for name in ("next-steps.md", siril.JOB_GROUPS_NAME,
                         siril.CALIBRATION_MANIFEST_NAME):
                g = jd / name
                if g.is_file() and not g.is_symlink():
                    g.unlink()
        if not _remove_empty_dirs(s_sb):
            dest = _free_name(d_sb / "archive" / _merged_name(p.source))
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.rename(s_sb, dest)
            result["archived"].append(str(dest))
    if not _remove_empty_dirs(src_dir):
        left = sorted(str(x.relative_to(src_dir)) for x in src_dir.rglob("*"))
        result["leftover"] = left[:20]
    return True


def _apply_objects(p: TargetPlan, result) -> None:
    from . import goals, integration_goals, pins
    d = p.dest_slug
    if d is None:
        return
    lib = catalog.load_library()
    retiring = {s: lib[s] for s in p.retire if s in lib}
    if d not in lib and p.dest_entry is not None:
        catalog.add_library_entry(d, p.dest_entry)     # creates the stub journal
    folds = [Path(j.src) for j in p.journals if Path(j.src).is_file()]
    if folds:
        dest_id = (catalog.load_library().get(d) or {}).get("id") or d
        moved_whole = not p.dest_journal_existed and len(folds) == 1
        if moved_whole:
            text = _retitle(folds[0].read_text(encoding="utf-8"), str(dest_id))
        else:
            text = objects.read_journal_text(d) or config._object_stub(
                str(dest_id), (catalog.load_library().get(d) or {}).get("name", ""))
            for jf in folds:
                text = fold_journal(text, jf.read_text(encoding="utf-8"), jf.parent.name)
        objects.write_journal(d, text)
        for jf in folds:
            jf.unlink()
            _remove_empty_dirs(jf.parent)
            result["journals"] += 1

    # Carry the retiring entries' user state over, then retire them.
    state = pins.load()
    gl = integration_goals.load()
    for s in retiring:
        if s in state:
            if d not in state:
                pins.set_state(d, state[s])
            pins.set_state(s, None)
        for model, item in gl.get(s, {}).items():
            if model not in gl.get(d, {}):
                integration_goals.set_goal(d, model, item["min"], item.get("reason"))
            integration_goals.clear_goal(s, model)
        for g in goals.custom_goals():
            if s in g["members"]:
                members = [d if m == s else m for m in g["members"]]
                goals.edit_custom_goal(g["id"], members=list(dict.fromkeys(members)))
        catalog.remove_library_entry(s)
        result["retired"].append(s)


def _apply_alias(source: str, dest: str) -> None:
    for k, v in ingest.load_aliases().items():
        if v == source:
            ingest.add_alias(k, dest)
    if source.lower() != dest.lower():
        ingest.add_alias(source, dest)
