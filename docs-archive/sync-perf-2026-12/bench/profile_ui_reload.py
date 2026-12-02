"""Time the UI-thread half of a sync: MainWindow page reloads after RefreshWorker.done.

    QT_QPA_PLATFORM=offscreen PYTHONPATH=<wt>:<bench> python profile_ui_reload.py ROOT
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
    t = time.perf_counter()
    win = ui_main.MainWindow()
    win._ready = False
    print(f"MainWindow() {time.perf_counter() - t:.3f} s")
    win.resize(1400, 900)
    win.show()
    for _ in range(20):
        app.processEvents()
    for rnd in range(2):
        tot = 0.0
        rows = []
        for p in win.pages:
            t = time.perf_counter()
            p.reload()
            app.processEvents()
            dt = time.perf_counter() - t
            tot += dt
            rows.append((type(p).__name__, dt))
        print(f"-- reload round {rnd + 1}: {tot:.3f} s")
        for n, dt in rows:
            print(f"   {n:28} {dt:.3f}")


if __name__ == "__main__":
    main()


def profile_pages(root, names=("OverviewPage", "JournalPage", "ImportPage", "DevicesPage")):
    import cProfile, pstats, io
    seal.seal(Path(root).resolve())
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from m110.ui import main as ui_main
    win = ui_main.MainWindow()
    win._ready = False
    win.resize(1400, 900); win.show()
    for _ in range(20):
        app.processEvents()
    for p in win.pages:
        if type(p).__name__ in names:
            pr = cProfile.Profile(); pr.enable(); p.reload(); app.processEvents(); pr.disable()
            s = io.StringIO()
            pstats.Stats(pr, stream=s).sort_stats("cumulative").print_stats("m110", 22)
            print("=====", type(p).__name__); print(s.getvalue())
