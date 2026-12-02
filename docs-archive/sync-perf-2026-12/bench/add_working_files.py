"""Give K targets the live store's working_files/ shape: processed FITS + PNGs that
were also imported (byte-identical copies) into stacks/ and finished/.

    python add_working_files.py ROOT --targets 8 --fits 3 --fits-mb 36 --pngs 2
"""
import argparse
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import seal  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("--targets", type=int, default=8)
    ap.add_argument("--fits", type=int, default=3)
    ap.add_argument("--fits-mb", type=int, default=36)
    ap.add_argument("--pngs", type=int, default=2)
    a = ap.parse_args()
    config = seal.seal(a.root.resolve())
    from astropy.io import fits
    import numpy as np
    targets = sorted(p.name for p in config.IMAGES_DIR.iterdir() if p.name.startswith("M "))[: a.targets]
    side = int((a.fits_mb * 1024 * 1024 / 4) ** 0.5)
    total = 0
    for ti, t in enumerate(targets):
        wf = config.target_dir(t) / "working_files"
        wf.mkdir(exist_ok=True)
        st = config.stacks_dir(t)
        fin = config.finished_dir(t)
        st.mkdir(exist_ok=True)
        fin.mkdir(exist_ok=True)
        for j in range(a.fits):
            p = wf / f"{t.replace(' ', '_')}_2026-0{j + 4}-1{ti % 9}_processed.fit"
            h = fits.Header()
            h["STACKCNT"] = 500
            h["LIVETIME"] = 5000.0
            h["EXPTIME"] = 10.0
            h["DATE"] = f"2026-0{j + 4}-1{ti % 9}T22:00:00"
            h["OBJECT"] = t
            data = np.random.default_rng(ti * 10 + j).random((side, side), dtype="float32")
            fits.PrimaryHDU(data=data, header=h).writeto(p, overwrite=True)
            shutil.copyfile(p, st / p.name)
            total += 2 * p.stat().st_size
        for j in range(a.pngs):
            p = wf / f"{t.replace(' ', '_')}_v{j}_processed.png"
            p.write_bytes(os.urandom(5 * 1024 * 1024))
            shutil.copyfile(p, fin / p.name)
            total += 2 * p.stat().st_size
    print(f"working_files on {len(targets)} targets, {total / 1e9:.2f} GB on disk")


if __name__ == "__main__":
    main()
