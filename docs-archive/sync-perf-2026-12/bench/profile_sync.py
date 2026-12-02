"""Time + count filesystem/FITS calls per phase of a GUI-equivalent Sync.

    PYTHONPATH=<worktree>:<bench> python profile_sync.py ROOT [--runs 3] [--prof out.prof]
Phases mirror RefreshWorker.run: run_refresh's steps, then prepare_missing,
reconcile_rejected, rematch_calibration.
"""
import argparse
import builtins
import collections
import cProfile
import io
import json
import os
import pstats
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import seal  # noqa: E402

C = collections.Counter()


def _wrap(mod, name, key):
    orig = getattr(mod, name)

    def w(*a, **k):
        C[key] += 1
        return orig(*a, **k)
    setattr(mod, name, w)


def instrument():
    _wrap(os, "stat", "stat")
    _wrap(os, "lstat", "lstat")
    _wrap(os, "scandir", "scandir")
    _wrap(os, "listdir", "listdir")
    _wrap(builtins, "open", "open")
    _wrap(io, "open", "open")
    _wrap(os, "link", "link")
    _wrap(os, "unlink", "unlink")
    _wrap(os, "replace", "replace")
    from astropy.io import fits
    import astropy.io.fits.convenience as conv
    orig_gh = conv.getheader

    def gh(*a, **k):
        C["fits.getheader"] += 1
        return orig_gh(*a, **k)
    fits.getheader = gh
    conv.getheader = gh
    orig_open = fits.open

    def fo(*a, **k):
        C["fits.open"] += 1
        return orig_open(*a, **k)
    fits.open = fo
    import astropy.io.fits.hdu.hdulist as hl
    hl.fitsopen = fo
    import pathlib
    # Path.stat / is_dir / exists go through os.stat; Path.iterdir through os.scandir/listdir
    return pathlib


def one_sync(phases, label):
    from m110 import catalog, scan_sessions, build_derived, processing, build_images, derived
    res = {}

    def ph(name, fn):
        C.clear()
        t = time.perf_counter()
        v = fn()
        res[name] = {"s": round(time.perf_counter() - t, 3), **dict(C)}
        return v

    ph("add_captured_objects", catalog.add_captured_objects)
    ph("prune_superseded_stubs", catalog.prune_superseded_stubs)
    rows = ph("scan_sessions.scan", scan_sessions.scan)
    outs = ph("build_derived.compute",
              lambda: build_derived.compute(sessions=[json.loads(json.dumps(r)) for r in rows]))
    ph("write sessions+derived", lambda: (scan_sessions.write_jsonl(rows), build_derived.write(outs)))
    ph("render_images", lambda: build_images.render_images(catalog.load_library(), derived.load_totals()))
    ph("prepare_missing", processing.prepare_missing)
    ph("reconcile_rejected", processing.reconcile_rejected)
    ph("rematch_calibration", processing.rematch_calibration)
    tot = round(sum(v["s"] for v in res.values()), 3)
    print(f"\n== {label}: total {tot} s  ({len(rows)} session rows)")
    keys = ["s", "stat", "lstat", "scandir", "listdir", "open", "fits.getheader", "fits.open", "link", "replace"]
    print(f"{'phase':28}" + "".join(f"{k:>15}" for k in keys))
    for n, v in res.items():
        print(f"{n:28}" + "".join(f"{v.get(k, 0):>15}" for k in keys))
    return {"label": label, "total": tot, "phases": res}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--prof", type=Path)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--derive-prof", action="store_true")
    a = ap.parse_args()
    seal.seal(a.root.resolve())
    instrument()
    out = []
    for i in range(a.runs):
        label = f"run{i+1}"
        if a.prof and i == a.runs - 1:
            pr = cProfile.Profile()
            pr.enable()
            out.append(one_sync(None, label))
            pr.disable()
            pr.dump_stats(str(a.prof))
            s = io.StringIO()
            pstats.Stats(pr, stream=s).sort_stats("cumulative").print_stats(45)
            print(s.getvalue())
        else:
            out.append(one_sync(None, label))
    if a.json:
        a.json.write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
