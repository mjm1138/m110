"""Tests for thumbnail/hero/manifest generation (temp fixtures + real PIL).

Renders land in the hidden internal store: thumbnails in RENDERS_DIR, heroes in
HERO_DIR, the manifest in DERIVED_DIR. Sources come from per-target subfolders
(Images/<target>/{finished,stacks,device-stacks}).
"""
import json

import pytest

from m110 import config, build_images

PIL = pytest.importorskip("PIL")
from PIL import Image  # noqa: E402


def _png(path, size=(200, 120), color=(40, 80, 160)):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)


def _setup(tmp_path, monkeypatch):
    root = tmp_path / "M110"
    internal = root / config.INTERNAL_DIRNAME
    monkeypatch.setattr(config, "DATA_ROOT", root)
    monkeypatch.setattr(config, "IMAGES_DIR", root / "Images")
    monkeypatch.setattr(config, "OBJECTS_DIR", root / "Objects")
    monkeypatch.setattr(config, "DERIVED_DIR", internal / "derived")
    monkeypatch.setattr(config, "RENDERS_DIR", internal / "renders")
    monkeypatch.setattr(config, "HERO_DIR", internal / "renders" / "hero")
    monkeypatch.setattr(config, "LIBRARY_TOML", tmp_path / "absent.toml")
    return root, internal


def test_render_generates_thumb_hero_manifest(tmp_path, monkeypatch):
    root, internal = _setup(tmp_path, monkeypatch)
    # a finished render for M99 in the highest hero tier
    _png(config.finished_dir("M99") / "M99_final.png")

    catalog = {"m99": {"id": "M99", "name": "Test"}}
    totals = {"by_folder": {"M99": {"slugs": ["m99"]}}, "by_slug": {}}

    result = build_images.render_images(catalog, totals)
    assert result["slugs"] == 1

    # manifest written with a thumb filename (relative to RENDERS_DIR)
    manifest = json.loads((internal / "derived" / "images.json").read_text())
    assert "m99" in manifest
    entry = manifest["m99"][0]
    assert entry["viewable"] is True
    assert entry["thumb"] and (internal / "renders" / entry["thumb"]).is_file()
    # viewable raster → `full` points at the source (data-root-relative) for the viewer
    assert entry["full"] and (root / entry["full"]).is_file()

    # hero rendered
    assert (internal / "renders" / "hero" / "m99.jpg").is_file()


def test_orphaned_thumb_pruned_on_reprocess(tmp_path, monkeypatch):
    """#14: a reprocessed source gets a new content-hash thumb; the stale one is
    pruned (not left to grow the renders cache)."""
    import time
    root, internal = _setup(tmp_path, monkeypatch)
    src = config.finished_dir("M99") / "M99_final.png"
    _png(src)
    catalog = {"m99": {"id": "M99"}}
    totals = {"by_folder": {"M99": {"slugs": ["m99"]}}, "by_slug": {}}
    build_images.render_images(catalog, totals)
    renders = internal / "renders"
    first = sorted(p.name for p in renders.glob("*.jpg"))
    assert len(first) == 1
    time.sleep(0.01)
    _png(src, size=(240, 160), color=(200, 30, 30))      # reprocess → new hash
    res = build_images.render_images(catalog, totals)
    now = sorted(p.name for p in renders.glob("*.jpg"))
    assert len(now) == 1 and now != first                # old pruned, new present
    assert res["pruned"] == 1


def test_orphaned_hero_pruned_when_slug_drops(tmp_path, monkeypatch):
    root, internal = _setup(tmp_path, monkeypatch)
    _png(config.finished_dir("M99") / "M99_final.png")
    catalog = {"m99": {"id": "M99"}}
    totals = {"by_folder": {"M99": {"slugs": ["m99"]}}, "by_slug": {}}
    build_images.render_images(catalog, totals)
    assert (internal / "renders" / "hero" / "m99.jpg").is_file()
    # object no longer has images → not in the manifest → hero pruned
    res = build_images.render_images(catalog, {"by_folder": {}, "by_slug": {}})
    assert not (internal / "renders" / "hero" / "m99.jpg").exists()
    assert res["pruned"] >= 1


def test_partial_render_does_not_prune(tmp_path, monkeypatch):
    """A targeted `slugs=` render writes a partial manifest, so it must NOT prune
    other slugs' live derivatives."""
    root, internal = _setup(tmp_path, monkeypatch)
    _png(config.finished_dir("M99") / "M99_final.png")
    _png(config.finished_dir("M81") / "M81_final.png")
    catalog = {"m99": {"id": "M99"}, "m81": {"id": "M81"}}
    totals = {"by_folder": {"M99": {"slugs": ["m99"]}, "M81": {"slugs": ["m81"]}},
              "by_slug": {}}
    build_images.render_images(catalog, totals)                 # full
    renders = internal / "renders"
    assert len(list(renders.glob("*.jpg"))) == 2
    res = build_images.render_images(catalog, totals, slugs=["m99"])  # partial
    assert res["pruned"] == 0
    assert len(list(renders.glob("*.jpg"))) == 2                # M81's thumb kept


def test_partial_render_merges_into_the_manifest(tmp_path, monkeypatch):
    """A targeted render replaces only its slugs' entries; every other object's
    entry is kept as it was (an import into one target must not blank the rest
    of the gallery)."""
    root, internal = _setup(tmp_path, monkeypatch)
    _png(config.finished_dir("M99") / "M99_final.png")
    _png(config.finished_dir("M81") / "M81_final.png")
    catalog = {"m99": {"id": "M99"}, "m81": {"id": "M81"}}
    totals = {"by_folder": {"M99": {"slugs": ["m99"]}, "M81": {"slugs": ["m81"]}},
              "by_slug": {}}
    build_images.render_images(catalog, totals)                 # full
    manifest = internal / "derived" / "images.json"
    before = json.loads(manifest.read_text())
    _png(config.finished_dir("M99") / "M99_second.png", color=(200, 10, 10))
    res = build_images.render_images(catalog, totals, slugs=["m99"])
    after = json.loads(manifest.read_text())
    assert res["slugs"] == 2
    assert after["m81"] == before["m81"]                        # untouched
    assert sorted(im["name"] for im in after["m99"]) == ["M99_final.png",
                                                         "M99_second.png"]


def test_partial_render_drops_a_targeted_object_that_lost_its_images(
        tmp_path, monkeypatch):
    root, internal = _setup(tmp_path, monkeypatch)
    only = config.finished_dir("M99") / "M99_final.png"
    _png(only)
    _png(config.finished_dir("M81") / "M81_final.png")
    catalog = {"m99": {"id": "M99"}, "m81": {"id": "M81"}}
    totals = {"by_folder": {"M99": {"slugs": ["m99"]}, "M81": {"slugs": ["m81"]}},
              "by_slug": {}}
    build_images.render_images(catalog, totals)
    only.unlink()
    build_images.render_images(catalog, totals, slugs=["m99"])
    after = json.loads((internal / "derived" / "images.json").read_text())
    assert set(after) == {"m81"}


def test_partial_render_over_an_unreadable_manifest_renders_everything(
        tmp_path, monkeypatch):
    """Unreadable is not empty: merging into it would drop every other object."""
    root, internal = _setup(tmp_path, monkeypatch)
    _png(config.finished_dir("M99") / "M99_final.png")
    _png(config.finished_dir("M81") / "M81_final.png")
    catalog = {"m99": {"id": "M99"}, "m81": {"id": "M81"}}
    totals = {"by_folder": {"M99": {"slugs": ["m99"]}, "M81": {"slugs": ["m81"]}},
              "by_slug": {}}
    manifest = internal / "derived" / "images.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text("{ truncated")
    build_images.render_images(catalog, totals, slugs=["m99"])
    assert set(json.loads(manifest.read_text())) == {"m99", "m81"}


def test_thumb_is_cached(tmp_path, monkeypatch):
    root, internal = _setup(tmp_path, monkeypatch)
    src = config.finished_dir("M99") / "x.png"
    _png(src)
    renders = internal / "renders"
    renders.mkdir(parents=True)
    a = build_images.make_thumb(src, renders)
    b = build_images.make_thumb(src, renders)  # second call hits cache
    assert a == b and a.is_file()


def test_uncaptured_slug_skipped(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    catalog = {"m1": {"id": "M1"}}
    totals = {"by_folder": {}, "by_slug": {}}   # no folders → nothing to render
    result = build_images.render_images(catalog, totals)
    assert result["slugs"] == 0


def test_fit_stack_gets_thumbnail_and_hero(tmp_path, monkeypatch):
    """A FITS-only Seestar stack must still produce a gallery thumbnail + hero
    (bug: nothing displayed for objects with only .fit stacks)."""
    import numpy as np
    from astropy.io import fits
    root, internal = _setup(tmp_path, monkeypatch)
    p = config.device_stacks_dir("M99") / "Stacked_10_M99.fit"
    p.parent.mkdir(parents=True)
    fits.PrimaryHDU((np.random.rand(40, 40) * 1000).astype("float32")).writeto(p)

    catalog = {"m99": {"id": "M99", "name": "Test"}}
    totals = {"by_folder": {"M99": {"slugs": ["m99"]}}, "by_slug": {}}
    res = build_images.render_images(catalog, totals)
    assert res["slugs"] == 1

    entry = json.loads((internal / "derived" / "images.json").read_text())["m99"][0]
    assert entry["viewable"] is False                 # it's a .fit
    assert entry["full"] is None                      # FITS isn't directly viewable
    assert entry["thumb"] and (internal / "renders" / entry["thumb"]).is_file()
    assert (internal / "renders" / "hero" / "m99.jpg").is_file()    # hero from the .fit
    # …but `src` still points at the real .fit, so Reveal/Open/Export act on the
    # file rather than the render (which sent Reveal to the renders folder).
    assert entry["src"] == "Images/M99/device-stacks/Stacked_10_M99.fit"
    assert (root / entry["src"]).is_file() and (root / entry["src"]).suffix == ".fit"


def test_is_intermediate_fit_honors_final_hint():
    """A pipeline-step token doesn't make a FITS an intermediate when it's also
    marked final — the imported deliverable bakes its steps into the name."""
    from pathlib import Path
    assert build_images._is_intermediate_fit(Path("M51_spcc.fit")) is True
    assert build_images._is_intermediate_fit(Path("M51_og.fit")) is True
    assert build_images._is_intermediate_fit(Path("M51_spcc_processed.fit")) is False
    assert build_images._is_intermediate_fit(Path("M51_processed.png")) is False  # raster


def test_discover_images_includes_working_files_render(tmp_path, monkeypatch):
    """A processed render diverted into working_files/ (the M10 case) shows in the
    gallery as a Working file; raw intermediates (og) + starmask stay hidden."""
    import numpy as np
    from astropy.io import fits
    _setup(tmp_path, monkeypatch)
    wf = config.working_files_dir("M99")
    wf.mkdir(parents=True, exist_ok=True)

    def _fit(name):
        fits.PrimaryHDU(np.zeros((2, 2), dtype="uint16")).writeto(wf / name, overwrite=True)
    _fit("M99_301x20sec_processed.fit")   # finished-hint → kept
    _fit("M99_301x20sec_og.fit")          # intermediate → dropped
    _fit("starmask_M99_crop.fit")         # intermediate → dropped

    names = {i["name"]: i["label"] for i in build_images.discover_images("m99", ["M99"], {})}
    assert names.get("M99_301x20sec_processed.fit") == "Working file"
    assert "M99_301x20sec_og.fit" not in names
    assert "starmask_M99_crop.fit" not in names


def test_hero_rerenders_when_a_different_source_is_picked(tmp_path, monkeypatch):
    """#17 hero-cache fix: choosing an *older* image as hero must re-render — the
    old mtime-only cache left a stale hero when the pick was older than the current
    hero.jpg."""
    import os
    root, internal = _setup(tmp_path, monkeypatch)
    fin = config.finished_dir("M99")
    _png(fin / "A_final.png", color=(200, 30, 30))     # red  (newest → auto hero)
    _png(fin / "B_final.png", color=(30, 30, 200))     # blue (older, user's pick)
    old = os.path.getmtime(fin / "A_final.png") - 1000
    os.utime(fin / "B_final.png", (old, old))          # make B older than A

    catalog = {"m99": {"id": "M99", "name": "Test"}}
    totals = {"by_folder": {"M99": {"slugs": ["m99"]}}, "by_slug": {}}
    build_images.render_images(catalog, totals)         # hero = A (newest raster)
    hero = internal / "renders" / "hero" / "m99.jpg"

    def dominant(p):
        return Image.open(p).convert("RGB").resize((1, 1)).getpixel((0, 0))
    assert dominant(hero)[0] > dominant(hero)[2]        # red-dominant (A)

    # user sets the OLDER blue image as hero; rebuild must honour it
    monkeypatch.setattr(config, "DERIVED_DIR", internal / "derived")
    (internal / "derived").mkdir(parents=True, exist_ok=True)
    (internal / "derived" / "totals.json").write_text(
        '{"by_folder": {"M99": {"slugs": ["m99"]}}, "by_slug": {}}')
    from m110 import objects
    objects.set_frontmatter_key("m99", "hero", "B_final.png")
    assert build_images.rebuild_hero("m99") is True
    assert dominant(hero)[2] > dominant(hero)[0]        # now blue-dominant (B)
    # sidecar records the source identity
    assert "B_final.png" in (hero.with_suffix(".src")).read_text()


def _truncated_png(path):
    """A real PNG cut short — the header parses (Image.open succeeds lazily), the
    pixel data doesn't (a partially copied file)."""
    _png(path, size=(300, 200), color=(10, 200, 10))
    data = path.read_bytes()
    path.write_bytes(data[: len(data) // 2])


@pytest.mark.parametrize("corrupt", ["placeholder", "truncated"])
def test_hero_falls_back_past_an_undecodable_raster(tmp_path, monkeypatch, corrupt):
    """The preferred raster (PNG beats JPG) doesn't decode → the hero comes from
    the next candidate instead of leaving the object with none, and the `.src`
    sidecar names the file actually used (the Dwarf `stacked-16_*.png` case)."""
    import numpy as np
    from astropy.io import fits
    root, internal = _setup(tmp_path, monkeypatch)
    d = config.device_stacks_dir("M99")
    d.mkdir(parents=True)
    bad = d / "stacked-16_M99.png"
    if corrupt == "placeholder":
        bad.write_bytes(b"png")
    else:
        _truncated_png(bad)
    _png(d / "stacked.jpg", color=(200, 30, 30))
    fits.PrimaryHDU((np.random.rand(3, 40, 40) * 1000).astype("float32")).writeto(
        d / "stacked-16_M99.fits")

    catalog = {"m99": {"id": "M99", "name": "Test"}}
    totals = {"by_folder": {"M99": {"slugs": ["m99"]}}, "by_slug": {}}
    build_images.render_images(catalog, totals)
    hero = internal / "renders" / "hero" / "m99.jpg"
    assert hero.is_file()
    px = Image.open(hero).convert("RGB").resize((1, 1)).getpixel((0, 0))
    assert px[0] > px[1]                                # the red stacked.jpg
    assert hero.with_suffix(".src").read_text().splitlines()[0] == \
        "Images/M99/device-stacks/stacked.jpg"
    assert build_images.hero_source_path("m99") == d / "stacked.jpg"

    # A second pass is a cache hit on the fallback, not a flip-flop.
    before = hero.stat().st_mtime_ns
    build_images.render_images(catalog, totals)
    assert hero.stat().st_mtime_ns == before


def test_hero_falls_back_to_fits_when_no_raster_decodes(tmp_path, monkeypatch):
    import numpy as np
    from astropy.io import fits
    root, internal = _setup(tmp_path, monkeypatch)
    d = config.device_stacks_dir("M99")
    d.mkdir(parents=True)
    (d / "stacked-16_M99.png").write_bytes(b"png")
    (d / "stacked.jpg").write_bytes(b"jpg")
    fits.PrimaryHDU((np.random.rand(40, 40) * 1000).astype("float32")).writeto(
        d / "stacked-16_M99.fits")

    build_images.render_images({"m99": {"id": "M99"}},
                               {"by_folder": {"M99": {"slugs": ["m99"]}}, "by_slug": {}})
    hero = internal / "renders" / "hero" / "m99.jpg"
    assert hero.is_file()
    assert build_images.hero_source_path("m99") == d / "stacked-16_M99.fits"


def test_rebuild_hero_skips_an_undecodable_override(tmp_path, monkeypatch):
    """A frontmatter `hero` pick that no longer decodes falls back to the tier
    order rather than leaving the hero unrendered."""
    root, internal = _setup(tmp_path, monkeypatch)
    fin = config.finished_dir("M99")
    _png(fin / "good_final.png", color=(30, 30, 200))
    fin.joinpath("broken_final.jpg").write_bytes(b"\xff\xd8\xff")
    (internal / "derived").mkdir(parents=True, exist_ok=True)
    (internal / "derived" / "totals.json").write_text(
        '{"by_folder": {"M99": {"slugs": ["m99"]}}, "by_slug": {}}')
    from m110 import objects
    objects.set_frontmatter_key("m99", "hero", "broken_final.jpg")

    assert build_images.rebuild_hero("m99") is True
    assert build_images.hero_source_path("m99") == fin / "good_final.png"


# ── pre-v6 paths (the tier was `seestar-stacks/`) ────────────────────────────

def test_upgrade_legacy_rel_maps_only_the_tier_segment():
    up = config.upgrade_legacy_rel
    assert up("Images/M42/seestar-stacks/a.jpg") == "Images/M42/device-stacks/a.jpg"
    assert up("Images\\M42\\seestar-stacks\\a.jpg") == "Images/M42/device-stacks/a.jpg"
    assert up("Images/M42/seestar-stacks/sub/a.fit") == "Images/M42/device-stacks/sub/a.fit"
    for keep in ("Images/M42/finished/a.png", "Images/seestar-stacks/x/a.jpg",
                 "Media/seestar-stacks/a/b.jpg", "Images/M42/stacks/seestar-stacks.fit", ""):
        assert up(keep) == keep


def test_hero_source_and_hero_image_resolve_pre_v6_paths(tmp_path, monkeypatch):
    """A hero `.src` sidecar or a journal `hero_image:` written before the rename
    still finds the file at its new home."""
    from m110 import objects
    root, internal = _setup(tmp_path, monkeypatch)
    d = config.device_stacks_dir("M99")
    _png(d / "stacked.jpg")
    config.HERO_DIR.mkdir(parents=True)
    (config.HERO_DIR / "m99.src").write_text("Images/M99/seestar-stacks/stacked.jpg\nx")
    assert build_images.hero_source_path("m99") == d / "stacked.jpg"

    monkeypatch.setattr(objects, "read_journal",
                        lambda slug: ({"hero_image": "Images/M99/seestar-stacks/stacked.jpg"}, ""))
    assert build_images._hero_candidates("m99", [], [])[0] == d / "stacked.jpg"


def test_load_images_normalizes_a_pre_v6_manifest(tmp_path, monkeypatch):
    """`derived/images.json` from the previous version (read at launch before Sync
    rewrites it) points at the old tier with the old label: readers see the new."""
    from m110 import derived
    root, internal = _setup(tmp_path, monkeypatch)
    (internal / "derived").mkdir(parents=True)
    (internal / "derived" / "images.json").write_text(json.dumps({"m99": [
        {"name": "stacked.jpg", "label": "Seestar in-app stack",
         "src": "Images/M99/seestar-stacks/stacked.jpg",
         "full": "Images/M99/seestar-stacks/stacked.jpg", "thumb": "abc.jpg"},
        {"name": "f.png", "label": "Finished render", "src": "Images/M99/finished/f.png",
         "full": None, "thumb": "def.jpg"},
    ]}))
    rows = derived.images_for("m99")
    assert rows[0]["label"] == config.DEVICE_STACK_LABEL
    assert rows[0]["src"] == rows[0]["full"] == "Images/M99/device-stacks/stacked.jpg"
    assert rows[1]["label"] == "Finished render" and rows[1]["full"] is None
