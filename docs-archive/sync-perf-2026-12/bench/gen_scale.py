"""Build a live-shaped synthetic store: the test corpus + T Seestar-S50 targets x N subs.

    PYTHONPATH=<worktree>:<bench> python gen_scale.py OUT --targets 75 --subs 760
"""
import argparse
import os
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import seal  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--targets", type=int, default=75)
    ap.add_argument("--subs", type=int, default=760)
    ap.add_argument("--per-night", type=int, default=150)
    args = ap.parse_args()
    out = args.out.resolve()
    config = seal.seal(out)

    # 1. the real corpus as the base (all the special cases)
    import importlib.util
    wt = Path(os.environ["PYTHONPATH"].split(":")[0])
    spec = importlib.util.spec_from_file_location("mtc", wt / "tools" / "make_test_corpus.py")
    mtc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mtc)
    mtc.build(out)
    config = seal.seal(out)      # build() may re-apply config

    # 2. scale targets
    from astropy.io import fits
    from m110.catalog import load_reference
    ref = load_reference()
    taken = {p.name for p in config.IMAGES_DIR.iterdir()}
    names = []
    for i in range(1, 111):
        nm = f"M {i}"
        if f"m{i}" in ref and nm not in taken and f"M{i}" not in taken:
            names.append(nm)
    for i in range(1, 8000):
        if len(names) >= args.targets:
            break
        s = f"ngc-{i}"
        if s in ref and f"NGC {i}" not in taken:
            names.append(f"NGC {i}")
    names = names[: args.targets]
    data = np.random.default_rng(0).normal(200, 30, (16, 16)).astype("float32")
    data_bytes = fits.PrimaryHDU(data=data)
    tel = mtc.S50_TELESCOP
    rng = random.Random(1)
    for ti, obj in enumerate(names):
        r = ref.get(obj.replace(" ", "").lower(), {})
        ra, dec = float(r.get("ra_deg", 180.0)), float(r.get("dec_deg", 30.0))
        lights = config.lights_dir(obj)
        lights.mkdir(parents=True, exist_ok=True)
        start = datetime(2026, 3, 20, 21, 0) + timedelta(days=ti * 2)
        filt = "IRCUT" if ti % 3 else "LP"
        n = max(1, int(args.subs * rng.uniform(0.4, 1.6)))
        t0 = rng.uniform(14, 22)
        for i in range(n):
            night, k = divmod(i, args.per_night)
            when = start + timedelta(days=night * 7, seconds=12 * k)
            name = f"Light_{obj}_10.0s_{filt}_{when.strftime('%Y%m%d-%H%M%S')}.fit"
            h = fits.Header()
            h["SIMPLE"] = True
            h["BITPIX"] = -32
            h["NAXIS"] = 2
            h["NAXIS1"] = 16
            h["NAXIS2"] = 16
            for kk, vv in (("OBJECT", obj), ("TELESCOP", tel), ("INSTRUME", "Seestar S50"),
                           ("CREATOR", "ZWO Seestar S50"), ("BIAS", 468), ("GAIN", 80),
                           ("XBINNING", 1), ("EQMODE", 1), ("FILTER", filt), ("EXPTIME", 10.0),
                           ("DATE-OBS", (when + timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M:%S")),
                           ("RA", ra), ("DEC", dec),
                           ("CCD-TEMP", round(t0 - 0.004 * k, 2))):
                h[kk] = vv
            # pad with the ~60 extra cards a real Seestar header carries
            for c in range(60):
                h[f"XTRA{c:03d}"] = (c * 1.5, "synthetic padding card")
            (lights / name).write_bytes(h.tostring().encode("ascii") +
                                        data.byteswap().tobytes().ljust(2880, b"\0"))
        # device stacks + siril stacks + finished renders
        ds = config.target_dir(obj) / config.DEVICE_STACKS_DIRNAME
        ds.mkdir(exist_ok=True)
        nights = (n + args.per_night - 1) // args.per_night
        for j in range(min(nights, 12)):
            when = start + timedelta(days=j * 7)
            mtc._stack_fits(ds / f"Stacked_{min(n, args.per_night)}_{obj}_10.0s_{filt}_"
                                 f"{when.strftime('%Y%m%d-%H%M%S')}.fit",
                            obj, ra, dec, 10.0, filt, when, ti * 100 + j,
                            frames=min(n, args.per_night), history=[])
        st = config.target_dir(obj) / "stacks"
        st.mkdir(exist_ok=True)
        for j in range(6):
            mtc._stack_fits(st / f"{obj.replace(' ', '')}_r_pp_lights_stacked_{j}.fit",
                            obj, ra, dec, 10.0, filt, start, ti * 100 + 50 + j,
                            frames=n, history=["Stacked by Siril"])
        fin = config.target_dir(obj) / "finished"
        fin.mkdir(exist_ok=True)
        for j in range(2):
            mtc._png(fin / f"{obj.replace(' ', '')}_final_{j}.png", seed=ti * 10 + j)
        print(f"  {obj}: {n} subs", flush=True)
    print(f"built {len(names)} scale targets in {out}")


if __name__ == "__main__":
    main()
