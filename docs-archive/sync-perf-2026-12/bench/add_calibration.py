"""Give the bench S50 the live store's calibration-library shape: ~1436 full-size
(4.15 MB) N.I.N.A. raw darks across nights/exposures + 60 raw flats.

    python add_calibration.py ROOT [--scale 1.0]
"""
import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import seal  # noqa: E402

# (night, exposure s, count) — the live library's distribution (counts only)
PLAN = [("2026-11-07", 10.0, 20), ("2026-11-07", 20.0, 20), ("2026-11-07", 30.0, 20),
        ("2026-11-09", 20.0, 20), ("2026-11-10", 20.0, 30),
        ("2026-11-13", 10.0, 64), ("2026-11-13", 20.0, 64), ("2026-11-13", 30.0, 66),
        ("2026-11-14", 10.0, 328), ("2026-11-14", 20.0, 328), ("2026-11-14", 30.0, 328),
        ("2026-11-17", 20.0, 21), ("2026-11-17", 30.0, 32), ("2026-11-18", 20.0, 17)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("--scale", type=float, default=1.0)
    a = ap.parse_args()
    config = seal.seal(a.root.resolve())
    import numpy as np
    from astropy.io import fits
    sys.path.insert(0, str(Path(config.__file__).parent.parent / "tools"))
    S50 = "S50_c0ffee00"
    data = np.random.default_rng(3).integers(400, 600, (1920, 1080), dtype="uint16").astype(">i2")
    raw = data.tobytes()
    pad = (-len(raw)) % 2880
    d = config.calibration_dir(S50, "darks")
    d.mkdir(parents=True, exist_ok=True)
    n = 0
    for night, exp, count in PLAN:
        t = datetime.fromisoformat(night + "T04:00:00")
        temp = 26.0
        for i in range(max(1, int(count * a.scale))):
            temp = max(2.0, temp - 0.03)
            name = f"{t:%Y-%m-%d_%H-%M-%S}_{temp:.2f}_{exp:.2f}s_{i:04d}.fits"
            h = fits.Header()
            h["SIMPLE"] = True
            h["BITPIX"] = 16
            h["NAXIS"] = 2
            h["NAXIS1"] = 1080
            h["NAXIS2"] = 1920
            for k, v in (("IMAGETYP", "DARK"), ("EXPOSURE", exp), ("EXPTIME", exp),
                         ("DATE-LOC", t.strftime("%Y-%m-%dT%H:%M:%S.0")),
                         ("DATE-OBS", (t + timedelta(hours=7)).strftime("%Y-%m-%dT%H:%M:%S.0")),
                         ("XBINNING", 1), ("YBINNING", 1), ("GAIN", 80), ("OFFSET", 0),
                         ("INSTRUME", f"Seestar {S50} Telephoto Camera"),
                         ("CCD-TEMP", round(temp, 2)), ("TELESCOP", "S50 Prime"),
                         ("FILTER", "Dark"), ("BAYERPAT", "GRBG"),
                         ("SWCREATE", "N.I.N.A. 3.1.2.9001 (x64)")):
                h[k] = v
            (d / name).write_bytes(h.tostring().encode("ascii") + raw + b"\0" * pad)
            t += timedelta(seconds=exp + 4)
            n += 1
    f = config.calibration_dir(S50, "flats")
    f.mkdir(parents=True, exist_ok=True)
    t = datetime(2026, 11, 13, 14, 34)
    for filt, exp in (("IR", 0.1), ("LP", 1.2)):
        for i in range(30):
            name = f"{t:%Y-%m-%d_%H-%M-%S}_{filt}_26.19_{exp:.2f}s_{i:04d}.fits"
            h = fits.Header()
            h["SIMPLE"] = True
            h["BITPIX"] = 16
            h["NAXIS"] = 2
            h["NAXIS1"] = 1080
            h["NAXIS2"] = 1920
            for k, v in (("IMAGETYP", "FLAT"), ("EXPTIME", exp), ("EXPOSURE", exp),
                         ("DATE-OBS", (t + timedelta(hours=7)).strftime("%Y-%m-%dT%H:%M:%S.0")),
                         ("XBINNING", 1), ("GAIN", 80), ("FILTER", filt),
                         ("INSTRUME", f"Seestar {S50} Telephoto Camera"),
                         ("CCD-TEMP", 26.19), ("BAYERPAT", "GRBG"),
                         ("SWCREATE", "N.I.N.A. 3.1.2.9001 (x64)")):
                h[k] = v
            (f / name).write_bytes(h.tostring().encode("ascii") + raw + b"\0" * pad)
            t += timedelta(seconds=3)
            n += 1
    print(f"{n} raw calibration frames in Calibration/{S50}")


if __name__ == "__main__":
    main()
