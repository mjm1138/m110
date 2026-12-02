"""Add N.I.N.A.-named S50 lights (no Seestar filename fast path) to new targets:
the live store holds 3,359 such subs across 10 targets.

    python add_nina_lights.py ROOT --targets 8 --subs 420
"""
import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import seal  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("--targets", type=int, default=8)
    ap.add_argument("--subs", type=int, default=420)
    a = ap.parse_args()
    config = seal.seal(a.root.resolve())
    from astropy.io import fits
    from m110.catalog import load_reference
    ref = load_reference()
    taken = {p.name for p in config.IMAGES_DIR.iterdir()}
    names = [f"NGC {i}" for i in range(7000, 7900)
             if f"ngc-{i}" in ref and f"NGC {i}" not in taken][: a.targets]
    data = np.zeros((16, 16), dtype=">f4").tobytes().ljust(2880, b"\0")
    S50 = "S50_c0ffee00"
    for ti, obj in enumerate(names):
        lights = config.lights_dir(obj)
        lights.mkdir(parents=True, exist_ok=True)
        t = datetime(2026, 11, 14, 19, 0) + timedelta(days=ti)
        for i in range(a.subs):
            temp = round(14.0 - 0.01 * i, 2)
            name = f"{t:%Y-%m-%d_%H-%M-%S}_IR_{temp:.2f}_30.00s_{i:04d}.fits"
            h = fits.Header()
            h["SIMPLE"] = True
            h["BITPIX"] = -32
            h["NAXIS"] = 2
            h["NAXIS1"] = 16
            h["NAXIS2"] = 16
            for k, v in (("IMAGETYP", "LIGHT"), ("EXPOSURE", 30.0), ("EXPTIME", 30.0),
                         ("DATE-LOC", t.strftime("%Y-%m-%dT%H:%M:%S.0")),
                         ("DATE-OBS", (t + timedelta(hours=7)).strftime("%Y-%m-%dT%H:%M:%S.0")),
                         ("XBINNING", 1), ("YBINNING", 1), ("GAIN", 80), ("OFFSET", 0),
                         ("INSTRUME", f"Seestar {S50} Telephoto Camera"),
                         ("CCD-TEMP", temp), ("TELESCOP", "S50 Prime"), ("FILTER", "IR"),
                         ("OBJECT", obj), ("BAYERPAT", "GRBG"),
                         ("SWCREATE", "N.I.N.A. 3.1.2.9001 (x64)")):
                h[k] = v
            for c in range(60):
                h[f"XTRA{c:03d}"] = (c * 1.5, "synthetic padding card")
            (lights / name).write_bytes(h.tostring().encode("ascii") + data)
            t += timedelta(seconds=34)
    print(f"{len(names)} N.I.N.A. targets x {a.subs} subs")


if __name__ == "__main__":
    main()
