"""Time the UI freeze when a sync lands: `MainWindow._apply_refresh` plus the event
turn that processes its deferred deletes, from each page in turn, then the cost
of opening a page the sync passed over.

    QT_QPA_PLATFORM=offscreen PYTHONPATH=<wt>:<bench> python profile_apply_refresh.py ROOT
"""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import seal  # noqa: E402

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main():
    root = Path(sys.argv[1]).resolve()
    seal.seal(root)
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from m110.ui import main as ui_main
    win = ui_main.MainWindow()
    win._ready = False
    win.resize(1400, 900)
    win.show()
    for _ in range(20):
        app.processEvents()
    win._after_refresh = lambda s: None        # no backup nudge / prep message
    lazy = hasattr(win, "_stale_pages")
    print(f"{'lazy' if lazy else 'eager'} page rebuild")
    for i, page in enumerate(win.pages):
        win.go_to(i)
        app.processEvents()
        best = None
        for _ in range(3):
            t = time.perf_counter()
            win._apply_refresh({})
            app.processEvents()
            dt = time.perf_counter() - t
            best = dt if best is None else min(best, dt)
        print(f"   sync lands on {type(page).__name__:16} {best:.3f} s")
    if lazy:
        win.go_to(0)
        win._apply_refresh({})
        app.processEvents()
        for p in list(win._stale_pages):
            t = time.perf_counter()
            win.go_to(win.pages.index(p))
            app.processEvents()
            print(f"   open stale {type(p).__name__:20} {time.perf_counter() - t:.3f} s")


if __name__ == "__main__":
    main()
