"""`tools/release.py` runs its commands with the interpreter's own `bin` on PATH.

Cutting 1.0.0b2 as `.venv/bin/python tools/release.py …` (venv not activated),
the macOS phase failed with "pyinstaller not found": `bump` had installed it into
`.venv/bin`, but `build_app.sh` looks it up by name and that directory wasn't on
PATH. By then the tag and the Linux/Windows Release already existed.
"""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "packaging" / "common"))
sys.path.insert(0, str(ROOT / "tools"))
import release  # noqa: E402


@pytest.fixture
def fake_venv(tmp_path, monkeypatch):
    """A `bin/` holding a python and a build tool, neither reachable via PATH."""
    bindir = tmp_path / "venv" / "bin"
    bindir.mkdir(parents=True)
    tool = bindir / "m110-fake-builder"
    tool.write_text("#!/bin/sh\necho built\n")
    tool.chmod(0o755)
    monkeypatch.setattr(sys, "executable", str(bindir / "python"))
    monkeypatch.setenv("PATH", os.pathsep.join(["/usr/bin", "/bin"]))
    return bindir


def test_child_env_puts_the_interpreters_bin_first(fake_venv):
    path = release.child_env()["PATH"].split(os.pathsep)
    assert path[0] == str(fake_venv)
    assert path[1:] == ["/usr/bin", "/bin"]


def test_child_env_does_not_resolve_the_venv_symlink(tmp_path, monkeypatch):
    # A venv's python is a symlink to the base interpreter; resolving it would put
    # the base install's bin (no pyinstaller) on PATH instead of the venv's.
    real = tmp_path / "base" / "bin"
    real.mkdir(parents=True)
    (real / "python3").write_text("")
    venv_bin = tmp_path / "venv" / "bin"
    venv_bin.mkdir(parents=True)
    (venv_bin / "python").symlink_to(real / "python3")
    monkeypatch.setattr(sys, "executable", str(venv_bin / "python"))
    assert release.child_env()["PATH"].split(os.pathsep)[0] == str(venv_bin)


@pytest.mark.skipif(sys.platform == "win32", reason="uses /bin/sh")
def test_run_finds_a_tool_installed_next_to_the_interpreter(fake_venv):
    out = release.run(["/bin/sh", "-c", "command -v m110-fake-builder"], capture=True)
    assert out == str(fake_venv / "m110-fake-builder")
