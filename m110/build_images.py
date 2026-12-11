"""Generate gallery thumbnails, hero images, and the images.json manifest.

Focused port of build_site.py's image pipeline + generate_hero.py. Writes into
the hidden internal store: thumbnails to config.RENDERS_DIR, heroes to
config.HERO_DIR (hero/<slug>.jpg), and the images.json manifest (the UI reads)
to config.DERIVED_DIR. Manifest `thumb` paths are relative to RENDERS_DIR.
Thumbnails are cached by content hash (mtime+size), so re-runs are cheap.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from . import config, hints, objects

IMG_EXTS = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".fit", ".fits")
VIEWABLE_EXTS = (".jpg", ".jpeg", ".png", ".tif", ".tiff")
PHOTO_EXTS = (".jpg", ".jpeg", ".png")
THUMB_W = 480
HERO_SIZE = 1200
_IMG_CACHE_VER = b"v5"

_INTERMEDIATE_FIT_RE = re.compile(r"_(og|crop|stretch|stretched|spcc)(_|\.)", re.IGNORECASE)
# A pipeline-step token doesn't make a FITS an intermediate if the name is also
# marked final — the deliverable bakes its steps in (e.g. "…_spcc_processed.fit").
# The finished vocabulary is user-editable and shared — see `hints.py`.
# Hero source preference, best → fallback. Each entry maps to a per-target
# subfolder via the matching config helper in `_tier_dir`.
HERO_TIERS = ["finished", "stacks", "device-stacks"]


def _is_intermediate_fit(path: Path) -> bool:
    if path.suffix.lower() not in (".fit", ".fits"):
        return False
    if hints.is_finished_name(path.name):
        return False
    return bool(_INTERMEDIATE_FIT_RE.search(path.name))


def folders_for_slug(slug: str, by_folder: dict) -> list[str]:
    return [f for f, info in by_folder.items() if slug in info.get("slugs", [])]


def img_hash(path: Path) -> str:
    """Content-based cache key (mtime + size), move-stable."""
    st = path.stat()
    h = hashlib.sha1()
    h.update(str(st.st_mtime).encode())
    h.update(str(st.st_size).encode())
    h.update(_IMG_CACHE_VER)
    return h.hexdigest()[:12]


def _open_image(src: Path):
    """Open a raster / float-TIF / FITS source as a full-res RGB PIL image, or
    None. FITS and float TIF are percentile-stretched so a preview is visible."""
    try:
        from PIL import Image
    except ImportError:
        return None
    # Decompression-bomb ceiling for UNTRUSTED imported rasters: a tiny malicious
    # file can decode to gigapixels and exhaust memory. Astro frames are large but
    # bounded (a Seestar sub is ~2–4 MP; a wide mosaic tens of MP), so a generous
    # cap stops the attack without rejecting real images. Pillow raises
    # DecompressionBombError past this, caught below (SECURITY_ASSESSMENT.md F3).
    Image.MAX_IMAGE_PIXELS = 300_000_000       # ~300 MP
    suffix = src.suffix.lower()
    try:
        if suffix in (".fit", ".fits"):
            from astropy.io import fits
            import numpy as np
            with fits.open(src) as hdul:
                data = next((h.data for h in hdul if h.data is not None), None)
                if data is None:
                    return None
                if data.ndim == 3 and data.shape[0] == 3:
                    data = np.transpose(data, (1, 2, 0))
                arr = data.astype("float32")
                lo, hi = np.percentile(arr, [1, 99.5])
                if hi <= lo:
                    return None
                arr = (np.clip((arr - lo) / (hi - lo), 0, 1) * 255).astype("uint8")
                return (Image.fromarray(arr, "L").convert("RGB")
                        if arr.ndim == 2 else Image.fromarray(arr, "RGB"))
        if suffix in (".tif", ".tiff"):
            import tifffile
            import numpy as np
            arr = tifffile.imread(src)
            if arr.dtype in (np.float32, np.float64):
                lo, hi = np.percentile(arr, [0.5, 99.7])
                if hi <= lo:
                    hi = arr.max() or 1.0
                    lo = arr.min()
                arr = (np.clip((arr - lo) / (hi - lo), 0, 1) * 255).astype("uint8")
            elif arr.dtype == np.uint16:
                arr = (arr / 256).astype("uint8")
            if arr.ndim == 2:
                return Image.fromarray(arr, "L").convert("RGB")
            if arr.ndim == 3 and arr.shape[2] >= 3:
                return Image.fromarray(arr[..., :3], "RGB")
            return None
        img = Image.open(src)
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        return img
    except Exception as e:
        print(f"  image open failed for {src.name}: {e}")
        return None


def make_thumb(src: Path, dest_dir: Path) -> Path | None:
    """JPG thumbnail for src into dest_dir (cached, content-hashed). Handles
    png/jpg, float TIF, and FITS. Returns the output path or None."""
    out = dest_dir / f"{img_hash(src)}.jpg"
    if out.exists():
        return out
    img = _open_image(src)
    if img is None:
        return None
    try:
        img.thumbnail((THUMB_W, THUMB_W * 4))
        img.save(out, "JPEG", quality=85, optimize=True)
        return out
    except Exception as e:
        print(f"  thumb save failed for {src.name}: {e}")
        return None


def discover_images(slug: str, folders: list[str], by_folder: dict) -> list[dict]:
    out = []
    for fname in folders:
        for src_dir, label in [
            (config.finished_dir(fname), "Finished render"),
            (config.stacks_dir(fname), "Siril stack"),
            (config.working_files_dir(fname), "Working file"),
            (config.device_stacks_dir(fname), config.DEVICE_STACK_LABEL),
        ]:
            if not src_dir.is_dir():
                continue
            for f in sorted(src_dir.iterdir()):
                if (not f.is_file() or config.is_hidden_name(f.name)
                        or f.suffix.lower() not in IMG_EXTS):
                    continue
                if "_thn." in f.name or _is_intermediate_fit(f):
                    continue
                st = f.stat()
                out.append({
                    "path": f, "name": f.name,
                    "label": label, "size_mb": round(st.st_size / (1024 * 1024), 1),
                    "mtime": st.st_mtime, "viewable": f.suffix.lower() in VIEWABLE_EXTS,
                })
    out.sort(key=lambda im: -im["mtime"])
    return out


# ── hero selection (tier order: Finished → FITS → Seestar; PNG > JPG, newest) ──

def _photos_in(d: Path) -> list[Path]:
    if not d.is_dir():
        return []
    return [f for f in d.iterdir() if f.is_file() and not config.is_hidden_name(f.name)
            and f.suffix.lower() in PHOTO_EXTS]


def _hero_sort_key(p: Path):
    return (0 if p.suffix.lower() == ".png" else 1, -p.stat().st_mtime)


_TIER_DIR = {
    "finished": config.finished_dir,
    "stacks": config.stacks_dir,
    "device-stacks": config.device_stacks_dir,
}


def _tier_candidates(folders: list[str]) -> list[Path]:
    """Every raster hero candidate, best first: tier by tier, each tier PNG > JPG,
    newest first."""
    out: list[Path] = []
    for tier in HERO_TIERS:
        tier_dir = _TIER_DIR[tier]
        cands = []
        for fname in folders:
            cands += _photos_in(tier_dir(fname))
        cands.sort(key=_hero_sort_key)
        out += cands
    return out


def find_hero_source(folders: list[str]) -> Path | None:
    cands = _tier_candidates(folders)
    return cands[0] if cands else None


def hero_source_path(slug: str) -> Path | None:
    """The source image the current hero was rendered from, per the hero `.src`
    sidecar (its first line = the source path relative to the data root, recorded
    at render time). None if there's no sidecar or the recorded source is gone.
    Lets the UI act on the hero's *original* file, not the rendered hero JPG."""
    sidecar = config.HERO_DIR / f"{slug}.src"
    try:
        first = sidecar.read_text(encoding="utf-8").splitlines()[0].strip()
    except (OSError, IndexError):
        return None
    if not first:
        return None
    p = config.DATA_ROOT / config.upgrade_legacy_rel(first)
    return p if p.is_file() else None


def _hero_candidates(slug: str, folders: list[str], imgs: list[dict]) -> list[Path]:
    """Hero sources in preference order, de-duplicated: frontmatter overrides
    (hero: filename, then hero_image: path), then the raster tier order, then every
    discovered image newest first — which may be a FITS stack. The renderer uses
    the first that actually decodes, so one truncated file can't leave no hero."""
    out: list[Path] = []
    fm, _ = objects.read_journal(slug)
    name = fm.get("hero")
    if name:
        out += [im["path"] for im in imgs if im.get("name") == name][:1]
    hp = fm.get("hero_image")
    if hp:
        # A pre-v6 `hero_image:` may still name the old `seestar-stacks/` tier.
        p = config.DATA_ROOT / config.upgrade_legacy_rel(str(hp))
        if p.is_file():
            out.append(p)
    out += _tier_candidates(folders)
    out += [im["path"] for im in imgs]
    return list(dict.fromkeys(out))


def _hero_identity(src: Path) -> str:
    """Which source produced a hero: path (root-relative when possible) + content
    hash. Changing the *chosen* source (set-hero — even to an older file) or its
    content both change this string, so the cache invalidates on identity — not on
    mtime ordering (an older pick used to leave a stale hero, BUGS #17)."""
    try:
        key = str(src.relative_to(config.DATA_ROOT))
    except ValueError:
        key = src.name
    return f"{key}\n{img_hash(src)}"


def _render_hero(src: Path, dst: Path) -> bool:
    # Cache: skip only when the hero was rendered from this exact source+content.
    # A sidecar records that identity; auto-refresh (launch / focus) stays cheap
    # when nothing changed, but a set-hero to a different image always re-renders.
    sidecar = dst.with_suffix(".src")
    try:
        identity = _hero_identity(src)
    except OSError:
        identity = None
    if identity is not None and dst.exists():
        try:
            if sidecar.read_text(encoding="utf-8") == identity:
                return True
        except OSError:
            pass
    img = _open_image(src)   # handles raster / TIF / FITS
    if img is None:
        return False
    try:
        img.thumbnail((HERO_SIZE, HERO_SIZE))
        dst.parent.mkdir(parents=True, exist_ok=True)
        img.save(dst, "JPEG", quality=90, optimize=True)
        if identity is not None:
            try:
                sidecar.write_text(identity, encoding="utf-8")
            except OSError:
                pass
        return True
    except Exception as e:
        print(f"  hero save failed for {src.name}: {e}")
        return False


def _render_first_hero(cands: list[Path], dst: Path) -> bool:
    """Render the hero from the first candidate that decodes — a truncated or
    placeholder raster falls through to the next. The `.src` sidecar ends up
    naming the file actually used."""
    return any(_render_hero(src, dst) for src in cands)


def rebuild_hero(slug: str) -> bool:
    """Re-render just one object's hero from its current source (honoring a `hero`
    frontmatter override). Fast, synchronous — for an interactive set-hero, so the
    change shows without a full refresh. No-op (False) if the object has no images."""
    from . import derived
    by_folder = derived.load_totals().get("by_folder", {})
    folders = folders_for_slug(slug, by_folder)
    if not folders:
        return False
    imgs = discover_images(slug, folders, by_folder)
    cands = _hero_candidates(slug, folders, imgs)
    if not cands:
        return False
    config.HERO_DIR.mkdir(parents=True, exist_ok=True)
    return _render_first_hero(cands, config.HERO_DIR / f"{slug}.jpg")


def render_images(catalog: dict, totals: dict, slugs=None, progress=None,
                  checkpoint=None) -> dict:
    """Generate thumbnails + heroes for captured objects and write images.json.

    `slugs` limits the work to those objects (an import into one capture target):
    their entries are replaced in the existing manifest and every other entry is
    kept as it was.

    `checkpoint()`, when given, is called per object and may raise to abandon the
    render: images.json and the orphan prune only happen at the end, so the
    previous manifest stays intact and still points at files that exist."""
    by_folder = totals.get("by_folder", {})
    manifest_path = config.DERIVED_DIR / "images.json"
    previous: dict = {}
    if slugs is not None and manifest_path.exists():
        # A targeted render rewrites only its own slugs' entries, so it needs the
        # rest of the manifest. One that can't be read is not an empty one:
        # render everything instead, which rebuilds it whole.
        try:
            previous = json.loads(manifest_path.read_text(encoding="utf-8"))
            if not isinstance(previous, dict):
                raise ValueError("images.json is not an object")
        except (OSError, ValueError):
            return render_images(catalog, totals, progress=progress,
                                 checkpoint=checkpoint)
    renders = config.RENDERS_DIR
    hero_dir = config.HERO_DIR
    renders.mkdir(parents=True, exist_ok=True)
    hero_dir.mkdir(parents=True, exist_ok=True)

    manifest: dict[str, list] = {}
    targets = list(slugs) if slugs is not None else list(catalog.keys())
    for i, slug in enumerate(targets, 1):
        if checkpoint:
            checkpoint()
        folders = folders_for_slug(slug, by_folder)
        if not folders:
            continue
        imgs = discover_images(slug, folders, by_folder)
        if not imgs:
            continue
        entries = []
        for im in imgs:
            # Thumbnail every discovered image, including FITS stacks (rendered
            # via a percentile stretch) — so even .fit-only objects show a preview.
            tp = make_thumb(im["path"], renders)
            # `src` = the actual source file (data-root-relative) for **every**
            # image, viewable or not — what Reveal/Open/Export must act on.
            # `full` is the *displayable* full-size raster for the in-app viewer;
            # FITS isn't directly displayable, so it stays None there (the viewer
            # falls back to the thumbnail render). Conflating the two is what sent
            # "Reveal in file manager" on a .fit to the renders folder.
            try:
                src_rel = str(im["path"].relative_to(config.DATA_ROOT))
            except ValueError:
                src_rel = None
            full = src_rel if im["viewable"] else None
            entries.append({"name": im["name"],
                            "label": im["label"], "size_mb": im["size_mb"],
                            "mtime": im["mtime"], "viewable": im["viewable"],
                            "thumb": tp.name if tp else None, "full": full,
                            "src": src_rel})
        manifest[slug] = entries
        _render_first_hero(_hero_candidates(slug, folders, imgs),
                           hero_dir / f"{slug}.jpg")
        if progress:
            progress(i, len(targets))

    if slugs is not None:
        # Merge: the targeted slugs' fresh entries over the previous manifest, and
        # a targeted slug that no longer has images drops out of it.
        redone = set(targets)
        merged = {k: v for k, v in previous.items() if k not in redone}
        merged.update(manifest)
        manifest = merged
    config.DERIVED_DIR.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    # Prune orphaned derivatives — only on a FULL render (a `slugs=` render merged
    # the other slugs' entries unchecked, so their "active" set is only as good as
    # the last full sync left it; that sync prunes what this leaves). Content-hashed
    # thumbnail names change when a source reprocesses, leaving the old file behind
    # (#14: disk hygiene — gallery correctness is unaffected since images.json points
    # at current hashes).
    pruned = _cleanup_orphaned_renders(manifest) if slugs is None else 0
    return {"slugs": len(manifest), "pruned": pruned}


def _cleanup_orphaned_renders(manifest: dict) -> int:
    """Delete thumbnails (`RENDERS_DIR/<hash>.jpg`) and heroes (`HERO_DIR/<slug>.jpg`)
    that the just-written manifest no longer references. `manifest` must be the FULL
    render (every captured slug), or live derivatives would be wrongly removed."""
    active_thumbs = {im["thumb"] for ims in manifest.values()
                     for im in ims if im.get("thumb")}
    active_heroes = set(manifest)            # one hero per slug that has images
    removed = 0
    renders = config.RENDERS_DIR
    if renders.is_dir():
        for f in renders.iterdir():          # HERO_DIR is a subdir → skipped by is_file
            if f.is_file() and f.suffix.lower() == ".jpg" and f.name not in active_thumbs:
                f.unlink()
                removed += 1
    hero_dir = config.HERO_DIR
    if hero_dir.is_dir():
        for f in hero_dir.iterdir():
            # Drop the hero .jpg and its .src identity sidecar for a now-orphaned slug.
            if f.is_file() and f.suffix.lower() in (".jpg", ".src") and f.stem not in active_heroes:
                f.unlink()
                removed += 1
    return removed
