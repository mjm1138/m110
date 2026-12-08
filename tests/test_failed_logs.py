"""A failed stack's logs survive the retry (#243).

`m110-stack` writes its logs to fixed names in the working dir and truncates them
on every run, so the evidence for *why* a run failed used to last only until the
retry. Now a run that does not succeed copies them into `failed-logs/<ts>/`,
bounded to the newest few, and kept out of backups and the import sweep.
"""
import json
import os
import socket
import subprocess
import sys
import time

import numpy as np
import pytest

from m110 import roundtrip, siril
from m110.backup import scope


def _sub(path, **cards):
    from astropy.io import fits
    path.parent.mkdir(parents=True, exist_ok=True)
    h = fits.PrimaryHDU(np.zeros((2, 2), dtype="float32"))
    h.header["EXPTIME"] = 20.0
    h.header["DATE-OBS"] = "2026-05-25T22:00:00"
    for k, v in cards.items():
        h.header[k] = v
    h.writeto(path)


def _drive(tmp_path, monkeypatch, fail_at=None, tag="run", seed=True):
    """`m110-stack --run` with Siril stubbed: every phase writes its log (with
    `tag` in it, to tell attempts apart), and `fail_at` names the phase that
    exits 1."""
    from m110 import stacking as st
    d = tmp_path / "siril"
    if seed:
        for i in range(3):
            _sub(d / "lights" / f"Light_{i}.fit", OBJECT="M1")

    def fake_run(siril_, working, ssf, log_path, heartbeat, on_line=None,
                 on_raw=None):
        phase = ("solve" if "seqplatesolve" in ssf else
                 "register" if "seqapplyreg" in ssf else "stack")
        log_path.write_text(f"{tag}: {phase}\n" + (
            "3 images successfully platesolved out of 3 included\n"
            if phase == "solve" else ""))
        if phase == fail_at:
            return 1, []
        if phase == "solve":
            (working / "process").mkdir(exist_ok=True)
            (working / "process" / "bkg_pp_lights_.seq").write_text("S")
        elif phase == "register":
            (working / "process" / "r_bkg_pp_lights_.seq").write_text("S")
        else:
            _sub(working / "result.fit", OBJECT="M1", STACKCNT=3, LIVETIME=60.0)
        return 0, []

    monkeypatch.setattr(st, "run_siril", fake_run)
    monkeypatch.setattr(st, "require_siril", lambda: "siril")
    monkeypatch.setattr(st, "find_degenerate", lambda *a, **k: [])
    monkeypatch.delenv("SIRIL_CLI", raising=False)
    monkeypatch.setattr(sys, "argv", ["m110-stack", str(d), "--run",
                                      "--plain-name", "--keep-process"])
    return st.main(), d


def _kept(d):
    root = d / roundtrip.FAILED_LOGS_DIRNAME
    return sorted(root.iterdir()) if root.is_dir() else []


# ── the run ──────────────────────────────────────────────────────────────────

def test_a_failed_run_then_a_retry_leaves_the_failed_runs_logs_readable(
        tmp_path, monkeypatch, capsys):
    """The issue's "done when", replayed."""
    rc, d = _drive(tmp_path, monkeypatch, fail_at="register", tag="first")
    assert rc == 1
    out = capsys.readouterr().out
    assert "Kept this run's logs in" in out
    # The failure message's own path is still the live log: copied, not moved.
    assert (d / "siril_stack.log").read_text().startswith("first: solve")

    (d / "result.fit").unlink(missing_ok=True)
    rc, _ = _drive(tmp_path, monkeypatch, tag="second", seed=False)
    assert rc == 0
    assert (d / "siril_stack.log").read_text().startswith("second: solve")

    [kept] = _kept(d)
    assert roundtrip.ARCHIVE_TS_RE.match(kept.name)
    assert (kept / "siril_stack.log").read_text().startswith("first: solve")
    assert (kept / "siril_stack_register.log").read_text() == "first: register\n"


def test_a_successful_run_keeps_nothing(tmp_path, monkeypatch, capsys):
    rc, d = _drive(tmp_path, monkeypatch)
    assert rc == 0
    assert _kept(d) == []
    assert "Kept this run's logs" not in capsys.readouterr().out


def test_only_the_logs_this_run_wrote_are_kept(tmp_path, monkeypatch):
    """A phase-1 failure must not file an older run's phase-3 log as its own."""
    d = tmp_path / "siril"
    d.mkdir()
    old = d / "siril_stack_stack.log"
    old.write_text("last week's stack\n")
    t = time.time() - 7 * 86400
    os.utime(old, (t, t))
    rc, _ = _drive(tmp_path, monkeypatch, fail_at="solve")
    assert rc == 1
    [kept] = _kept(d)
    assert sorted(p.name for p in kept.iterdir()) == ["siril_stack.log"]


def test_a_run_that_raises_still_keeps_its_logs(tmp_path, monkeypatch):
    from m110 import stacking as st

    def boom(*a, **k):
        raise KeyboardInterrupt

    monkeypatch.setattr(st, "parse_solve_log", boom)
    with pytest.raises(KeyboardInterrupt):
        _drive(tmp_path, monkeypatch)
    [kept] = _kept(tmp_path / "siril")
    assert (kept / "siril_stack.log").exists()


def _dead_pid() -> int:
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


def test_a_killed_runs_logs_are_kept_before_the_next_run_truncates_them(
        tmp_path, monkeypatch, capsys):
    """Killed, or the machine slept and the app was quit: no cleanup ran, so the
    stale marker is the only sign, and the next run files its logs first."""
    d = tmp_path / "siril"
    d.mkdir()
    (d / "siril_stack.log").write_text("killed: solve\n")
    (d / roundtrip.RUN_MARKER).write_text(json.dumps({
        "pid": _dead_pid(), "host": socket.gethostname(),
        "started": time.time() - 60, "phase": "solve"}))
    rc, _ = _drive(tmp_path, monkeypatch)
    assert rc == 0
    assert "Kept the interrupted run's logs in" in capsys.readouterr().out
    [kept] = _kept(d)
    assert (kept / "siril_stack.log").read_text() == "killed: solve\n"
    assert (d / "siril_stack.log").read_text().startswith("run: solve")


def test_a_live_run_elsewhere_is_left_alone(tmp_path):
    d = tmp_path / "siril"
    d.mkdir()
    (d / roundtrip.RUN_MARKER).write_text(json.dumps({
        "pid": os.getpid(), "host": socket.gethostname(),
        "started": time.time(), "phase": "solve"}))
    assert roundtrip.stale_run_started(d) is None
    (d / roundtrip.RUN_MARKER).write_text(json.dumps({
        "pid": _dead_pid(), "host": "another-mac", "started": 1.0}))
    assert roundtrip.stale_run_started(d) is None     # can't probe: counts as live
    (d / roundtrip.RUN_MARKER).unlink()
    assert roundtrip.stale_run_started(d) is None


# ── retention ────────────────────────────────────────────────────────────────

def test_retention_keeps_the_newest_few_and_never_a_folder_of_the_users(tmp_path):
    d = tmp_path / "job"
    root = d / roundtrip.FAILED_LOGS_DIRNAME
    for i in range(7):
        (root / f"2026120{i}-120000").mkdir(parents=True)
    (root / "keep me").mkdir()
    (d / "siril_stack.log").write_text("x")
    new = roundtrip.keep_failed_logs(d, keep=3)
    names = sorted(p.name for p in root.iterdir())
    assert names == ["20261205-120000", "20261206-120000", new.name, "keep me"]


def test_two_failures_in_one_second_get_their_own_folders(tmp_path):
    d = tmp_path / "job"
    d.mkdir()
    (d / "siril_stack.log").write_text("x")
    a = roundtrip.keep_failed_logs(d)
    b = roundtrip.keep_failed_logs(d)
    assert a != b and a.is_dir() and b.is_dir()


def test_nothing_to_keep_makes_no_folder(tmp_path):
    assert roundtrip.keep_failed_logs(tmp_path) is None
    assert not (tmp_path / roundtrip.FAILED_LOGS_DIRNAME).exists()


def test_stackhammer_logs_are_kept_too(tmp_path):
    (tmp_path / "stackhammer_run.log").write_text("x")
    (tmp_path / "stackhammer_siril_1_plate_solve.log").write_text("y")
    (tmp_path / "notes.log").write_text("not ours")
    kept = roundtrip.keep_failed_logs(tmp_path)
    assert sorted(p.name for p in kept.iterdir()) == [
        "stackhammer_run.log", "stackhammer_siril_1_plate_solve.log"]


def test_keep_zero_keeps_everything(tmp_path):
    root = tmp_path / roundtrip.FAILED_LOGS_DIRNAME
    for i in range(3):
        (root / f"2026120{i}-120000").mkdir(parents=True)
    assert roundtrip.prune_failed_logs(tmp_path, 0) == 0
    assert len(list(root.iterdir())) == 3


# ── where they live: out of backups, the import sweep and import ────────────

@pytest.mark.parametrize("rel", [
    "Images/M1/siril/failed-logs",
    "Images/M1/siril/failed-logs/20261208-120000/siril_stack.log",
    "Images/M1/siril/IRCUT/failed-logs/20261208-120000/siril_stack.log",
    "Images/M1/astrowizard/failed-logs/20261208-120000/stackhammer_run.log",
])
def test_kept_logs_are_not_backed_up(rel):
    for tier in scope.SCOPES:
        assert scope.is_excluded(rel, tier)


@pytest.mark.parametrize("rel", [
    "Images/M1/finished/failed-logs/x.log",          # not a sandbox
    "Images/M1/siril/archive/failed-logs/x.log",     # not a job root
    "Images/M1/siril/siril_stack.log",               # the live log, as before
])
def test_only_the_sandbox_shape_is_excluded(rel):
    assert not scope.is_excluded(rel)


def test_the_import_sweep_leaves_kept_logs_in_place(tmp_path):
    """They are filed by their own keep-N, not multiplied into every archived run."""
    assert siril.SANDBOX.archive_keep(tmp_path / roundtrip.FAILED_LOGS_DIRNAME)
    assert roundtrip.FAILED_LOGS_DIRNAME in siril.SANDBOX.skip_dirs
