"""Refresh the live data store: rescan FITS sessions, rebuild derived rollups.

`run_refresh` is the whole Sync, in-process: `catalog.add_captured_objects` →
`catalog.prune_superseded_stubs` → `scan_sessions.scan` → `build_derived.compute`
(in memory) → write `sessions.jsonl` + `derived/*.json` together →
`build_images.render_images` (thumbnails, heroes, `images.json`). `rederive` is
the derive step alone, from the sessions already on disk. `refresh_after_import`
is what an Import finished work needs: derive, then render only that target's
objects.
"""
from __future__ import annotations

import json

from . import scan_sessions, build_derived, catalog


def rederive() -> None:
    """Rebuild only the derived rollups from the sessions already scanned — for a
    preference change that moves statuses (an integration goal, a goal's telescope,
    a telescope's optics). No FITS scan, no rendering: instant."""
    build_derived.main()


class RefreshCancelled(Exception):
    """`should_cancel` turned true at a safe point. Nothing is half-written: the scan
    only reads, and sessions + derived are written together or not at all."""


def run_refresh(render: bool = True, catalog_captures: bool = True,
                should_cancel=None) -> dict:
    """Rescan sessions, rebuild derived rollups, and (re)generate gallery/hero
    images for the data store. Returns a small summary dict for the UI.

    `should_cancel()` is polled at safe points (per object folder and session
    during the scan, per folder while deriving, per object while rendering); when
    it turns true this raises
    `RefreshCancelled`. Quit uses it so it never waits out a whole sync.
    """
    def checkpoint():
        if should_cancel is not None and should_cancel():
            raise RefreshCancelled

    # Promote captured-but-uncatalogued targets to first-class catalog objects
    # *before* scanning, so the session/derived pass picks up their new slug
    # (otherwise they'd show only in folder-derived views, never the catalog).
    added = catalog.add_captured_objects() if catalog_captures else []
    # …then drop any placeholder a real object has taken over. Improving folder
    # resolution promotes the real object but leaves the old stub orphaned — no
    # folder points at it, so it shows as an empty duplicate of the object that
    # now holds its captures.
    superseded = catalog.prune_superseded_stubs() if catalog_captures else []

    rows = scan_sessions.scan(checkpoint=checkpoint)
    # Derive from the rows in memory — exactly what load_sessions would read back
    # from the file — so nothing is written until the last cancel point has passed:
    # sessions + derived land together or not at all.
    outputs = build_derived.compute(sessions=[json.loads(json.dumps(r)) for r in rows],
                                    checkpoint=checkpoint)
    checkpoint()
    scan_sessions.write_jsonl(rows)
    build_derived.write(outputs)
    # NOTE: the prioritizer (astropy observability over all goal members) is NOT run
    # here — that would add seconds to every focus-refresh. The Planning page computes
    # it lazily on a background thread (once/day, cached) and re-ranks live.

    rendered = None
    if render:
        try:
            from . import build_images, derived
            rendered = build_images.render_images(catalog.load_library(),
                                                  derived.load_totals(),
                                                  checkpoint=checkpoint)
        except RefreshCancelled:
            raise
        except Exception as exc:  # never let rendering break a refresh
            print(f"  image render skipped: {exc}")
    return {"sessions": len(rows), "rendered": rendered, "cataloged": added,
            "superseded": superseded}


def refresh_after_import(target: str, slugs=None, should_cancel=None) -> dict:
    """Refresh after **Import finished work** into one capture target.

    That import adds files to the target's `finished/` (or `stacks/`) and archives
    the sandbox run. It changes no lights, so the scan is skipped, and no other
    object's images, so only `target`'s objects are re-rendered (merged into
    `images.json`). The derive pass still runs whole: processing status, stack
    metadata and "ready to import" read the sandboxes, and its stack headers are
    cached. Anything else that changed on disk is picked up by the next full Sync.

    `slugs` adds objects to re-render beyond the ones `target` holds per the
    derived totals (the object the import was started from). Returns the same
    shape of summary as `run_refresh`."""
    def checkpoint():
        if should_cancel is not None and should_cancel():
            raise RefreshCancelled

    from . import build_images
    outputs = build_derived.compute(checkpoint=checkpoint)
    checkpoint()
    build_derived.write(outputs)
    by_folder = outputs["totals"].get("by_folder", {})
    want = list(dict.fromkeys(
        list(by_folder.get(target, {}).get("slugs") or []) + list(slugs or [])))
    rendered = None
    if want:
        try:
            rendered = build_images.render_images(catalog.load_library(),
                                                  outputs["totals"], slugs=want,
                                                  checkpoint=checkpoint)
        except RefreshCancelled:
            raise
        except Exception as exc:  # never let rendering break a refresh
            print(f"  image render skipped: {exc}")
    return {"sessions": None, "rendered": rendered, "cataloged": [],
            "superseded": [], "target": target}
