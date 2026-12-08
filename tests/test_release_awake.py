"""`tools/release.py` keeps the Mac awake for the whole macOS phase (#246).

v0.2.0-beta.8: the Mac slept during the DMG's `notarytool submit --wait`, the
submit was cut off, and the DMG was never notarized. CI can't notarize, so these
test the assertion's command line and that it spans the phase's commands.
"""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "packaging" / "common"))
sys.path.insert(0, str(ROOT / "tools"))
import release  # noqa: E402


def test_caffeinate_holds_idle_and_system_sleep_for_this_process():
    cmd = release.caffeinate_cmd(4242)
    assert cmd[0] == "caffeinate"
    assert "-i" in cmd and "-s" in cmd
    # -w ties the assertion to release.py, so a crash can't leave it held.
    assert cmd[cmd.index("-w") + 1] == "4242"


class _FakeProc:
    def __init__(self, log):
        self.pid = 99
        self.log = log

    def terminate(self):
        self.log.append("terminate")

    def wait(self, timeout=None):
        self.log.append("wait")
        return 0

    def kill(self):  # pragma: no cover - only after a wait timeout
        self.log.append("kill")


@pytest.fixture
def on_mac(monkeypatch):
    """Pretend to be a Mac with caffeinate; record what the phase runs, in order."""
    log: list = []
    monkeypatch.setattr(release.sys, "platform", "darwin")
    monkeypatch.setattr(release.shutil, "which", lambda name: f"/usr/bin/{name}")

    def popen(cmd, **kw):
        log.append(("start", cmd))
        return _FakeProc(log)

    def run(cmd, **kw):
        log.append(("run", cmd[:2]))
        return ""

    monkeypatch.setattr(release.subprocess, "Popen", popen)
    monkeypatch.setattr(release, "run", run)
    return log


def _args():
    return SimpleNamespace(skip_macos=False, dry_run=False)


def test_the_macos_phase_runs_entirely_under_caffeinate(on_mac, monkeypatch, tmp_path):
    monkeypatch.setattr(release, "ROOT", tmp_path)
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "M110-1.0.0-rc.1.dmg").write_bytes(b"")
    release.macos(release.versions("1.0.0rc1"), _args())

    assert on_mac[0] == ("start", release.caffeinate_cmd(release.os.getpid()))
    runs = [e for e in on_mac if isinstance(e, tuple) and e[0] == "run"]
    assert ("run", ["./packaging/macos/build_release.sh"]) in runs
    assert ("run", ["xcrun", "notarytool"]) in runs
    # Released only after the last command (the .app and the DMG both notarize inside).
    last_run = max(i for i, e in enumerate(on_mac) if isinstance(e, tuple) and e[0] == "run")
    assert on_mac.index("terminate") > last_run


def test_the_assertion_is_released_when_the_phase_fails(on_mac):
    with pytest.raises(release.Fail):
        with release.stay_awake():
            raise release.Fail("notarytool failed")
    assert "terminate" in on_mac


def test_skip_macos_takes_no_assertion(on_mac):
    release.macos(release.versions("1.0.0rc1"),
                  SimpleNamespace(skip_macos=True, dry_run=False))
    assert on_mac == []


def test_dry_run_prints_the_assertion_and_starts_nothing(monkeypatch, capsys):
    def boom(*a, **kw):
        raise AssertionError("dry run must not start caffeinate")

    monkeypatch.setattr(release.subprocess, "Popen", boom)
    with release.stay_awake(dry=True):
        pass
    assert "caffeinate -i -s -w" in capsys.readouterr().out


def test_without_caffeinate_the_phase_still_runs_and_says_so(monkeypatch, capsys):
    monkeypatch.setattr(release.sys, "platform", "linux")
    monkeypatch.setattr(release.subprocess, "Popen",
                        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("no Popen")))
    ran = []
    with release.stay_awake():
        ran.append(True)
    assert ran and "no caffeinate" in capsys.readouterr().out
