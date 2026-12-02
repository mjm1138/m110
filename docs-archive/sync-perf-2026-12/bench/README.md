# Sync benchmark (point-in-time, 2026-12)

The scripts behind [`../REPORT.md`](../REPORT.md). They build a synthetic store shaped
like a real one and time a GUI-equivalent sync per phase. **Never point them at a
live store.** `seal.py` sets `M110_DATA_ROOT`, `SETTINGS_FILE` and `APP_CONFIG_DIR`
to throwaway paths next to the store and blocks outbound network before anything
runs.

```bash
source ~/Documents/Code/m110/.venv/bin/activate
WT=$PWD                                   # the checkout whose code you measure
BENCH=$WT/docs-archive/sync-perf-2026-12/bench
OUT=/tmp/m110-bench/t75s760/M110-bench    # anywhere outside ~/Documents/M110
export PYTHONPATH=$WT:$BENCH

python $BENCH/gen_scale.py $OUT --targets 75 --subs 760   # corpus + 75 Seestar targets
python $BENCH/add_calibration.py $OUT                     # 1,478 raw darks/flats, 4.15 MB each
python $BENCH/add_working_files.py $OUT                   # imported leftovers in working_files/
python $BENCH/add_nina_lights.py $OUT                     # 8 targets × 420 N.I.N.A. subs
python $BENCH/profile_sync.py $OUT --runs 4               # run1 builds sandboxes; later runs = focus syncs
QT_QPA_PLATFORM=offscreen python $BENCH/profile_ui_reload.py $OUT      # each page's reload()
QT_QPA_PLATFORM=offscreen python $BENCH/profile_apply_refresh.py $OUT  # the freeze as a sync lands, per page
```

To compare two versions, export the other one with
`git archive <rev> m110 tools | tar -x -C /tmp/base-src` and run with
`PYTHONPATH=/tmp/base-src:$BENCH`. Run the two versions alternately, each in a fresh
process, and compare minimums: wall-clock is noisy on a busy machine, while the
per-phase call counts are deterministic.

Running two versions against the **same** store is only fair once both have filled
their caches. An older build's `_HeaderCache.save` drops entries it did not use,
which makes the next run of the newer build look like a launch.
