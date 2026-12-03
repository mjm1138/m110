"""A restore never writes outside its target (readability audit R-BACKUP-PUBLISH-8).

A snapshot's manifest is data read from the backup destination. These tests
rewrite a real snapshot's manifest the way someone with write access to that
folder or bucket could, then restore from it. Temp store → temp destination.
"""
import json
import os
import subprocess
import sys

import pytest

from m110 import backup
from m110.backup import contain, mirrored, pooled, recovery
from tests._helpers import seed_capture, seed_root


def _light_rel(tid):
    return f"Images/{tid}/lights/Light_{tid}_30.0s_LP_20260529-010101.fit"


def _hostile(tmp_path):
    """Manifest keys that would land outside the restore folder, and the files
    they aim at (none of which may ever appear)."""
    abs_target = tmp_path / "abs-escape.txt"
    keys = ["../escape.txt", "Images/../../escape2.txt", str(abs_target),
            "Images/./x.fit", "Images//y.fit"]
    aimed = [tmp_path / "escape.txt", tmp_path / "escape2.txt", abs_target]
    return keys, aimed


def _pooled_snapshot(tmp_path, monkeypatch):
    root = seed_root(tmp_path, monkeypatch)
    _slug, tid = seed_capture(root)
    dest = tmp_path / "backups"
    backup.update_slot(backup.SLOT_LOCAL, format=backup.FORMAT_POOLED)
    backup.create_snapshot(backup.BackupOptions(destination=dest))
    return root, tid, dest, backup.list_snapshots(dest)[0]


def _poison_pooled(snap, keys, rel):
    """Add `keys` to the snapshot's manifest, each pointing at a real object."""
    manifest = pooled.read_manifest(snap.path)
    meta = manifest["files"][rel]
    for key in keys:
        manifest["files"][key] = dict(meta)
    snap.path.write_bytes(recovery.gzip_json(manifest))
    return manifest


@pytest.mark.parametrize("rel", [
    "../x", "a/../../x", "/etc/passwd", "", "a//b", "a/./b", "a/", "..", "a\x00b",
    None, 3])
def test_unsafe_rel_refuses(rel):
    assert contain.unsafe_rel(rel)


@pytest.mark.parametrize("rel", [
    "a", "Images/M 31/lights/Light_M 31_10.0s.fit", "Objects/M31/journal.md",
    ".m110_internal_data/library.toml", "a/..b/c", "a/b..fit"])
def test_unsafe_rel_allows_ordinary_store_paths(rel):
    assert not contain.unsafe_rel(rel)


def test_pooled_restore_refuses_paths_outside_the_target(tmp_path, monkeypatch):
    _root, tid, _dest, snap = _pooled_snapshot(tmp_path, monkeypatch)
    rel = _light_rel(tid)
    keys, aimed = _hostile(tmp_path)
    manifest = _poison_pooled(snap, keys, rel)
    out = tmp_path / "out" / "deep"          # two levels: `../..` stays in tmp_path

    everything = list(manifest["files"])
    prev = backup.preview_restore(snap.path, everything, out)
    assert sorted(prev["refused"]) == sorted(keys)
    assert not set(keys) & set(prev["creates"] + prev["overwrites"] + prev["files"])

    res = backup.restore(snap.path, everything, out, overwrite=True)
    assert sorted(res["refused"]) == sorted(keys)
    assert (out / rel).is_file()             # the honest entries still restore
    assert res["written"] == res["total"] == len(everything) - len(keys)
    for path in aimed:
        assert not path.exists()
    # Nothing landed anywhere but under the target.
    assert not list((tmp_path / "out").glob("*.txt"))


def test_pooled_restore_treats_a_non_hash_object_name_as_missing(tmp_path, monkeypatch):
    """The object name is joined into the destination key, so `../../secret` in
    the sha field would read a file from beside the backup."""
    _root, tid, dest, snap = _pooled_snapshot(tmp_path, monkeypatch)
    rel = _light_rel(tid)
    secret = tmp_path / "secret.txt"
    secret.write_text("not part of the backup")
    manifest = pooled.read_manifest(snap.path)
    manifest["files"]["Images/stolen.txt"] = {"sha256": "../../../../secret.txt", "size": 1}
    manifest["files"][rel]["sha256"] = "zz"
    snap.path.write_bytes(recovery.gzip_json(manifest))
    out = tmp_path / "out"

    res = backup.restore(snap.path, ["Images/stolen.txt", rel], out)
    assert sorted(res["missing"]) == sorted(["Images/stolen.txt", rel])
    assert res["written"] == 0 and not (out / "Images" / "stolen.txt").exists()


def test_mirrored_restore_refuses_paths_outside_the_target(tmp_path, monkeypatch):
    root = seed_root(tmp_path, monkeypatch)
    _slug, tid = seed_capture(root)
    dest = tmp_path / "backups"
    backup.create_snapshot(backup.BackupOptions(destination=dest))
    snap = backup.list_snapshots(dest)[0]
    assert snap.format == backup.FORMAT_MIRRORED
    rel = _light_rel(tid)
    keys, aimed = _hostile(tmp_path)
    # A mirrored restore copies `snapshot/<rel>`, so give each escaping key a
    # real source file: without the check these copies succeed.
    bait = tmp_path / "bait.txt"
    bait.write_text("bait")
    mf = snap.path / mirrored.MANIFEST_NAME
    manifest = json.loads(mf.read_text())
    for key in keys:
        manifest["files"][key] = {"size": 4, "mtime": 0, "sha256": ""}
        src = (snap.path / key) if not os.path.isabs(key) else None
        if src is not None and not src.exists():
            src.parent.mkdir(parents=True, exist_ok=True)
            src.write_text("bait")
    mf.write_text(json.dumps(manifest))
    out = tmp_path / "out" / "deep"

    everything = list(manifest["files"])
    prev = backup.preview_restore(snap.path, everything, out)
    assert sorted(prev["refused"]) == sorted(keys)
    res = backup.restore(snap.path, everything, out, overwrite=True)
    assert sorted(res["refused"]) == sorted(keys)
    assert (out / rel).is_file()
    for path in aimed:
        assert not path.exists()
    assert not list((tmp_path / "out").glob("*.txt"))


def test_restore_into_store_reports_refused_paths(tmp_path, monkeypatch):
    root, tid, _dest, snap = _pooled_snapshot(tmp_path, monkeypatch)
    keys, aimed = _hostile(tmp_path)
    _poison_pooled(snap, keys, _light_rel(tid))
    snap = backup.list_snapshots(_dest)[0]
    res = backup.restore_into_store(snap, keys + [_light_rel(tid)], root=root)
    assert sorted(res["refused"]) == sorted(keys)
    for path in aimed + [root.parent / "escape.txt"]:
        assert not path.exists()


def test_restore_script_refuses_paths_outside_the_target(tmp_path, monkeypatch):
    """The stdlib-only `restore.py` is run by hand against the same manifest, so
    it carries the same rule."""
    _root, tid, dest, snap = _pooled_snapshot(tmp_path, monkeypatch)
    rel = _light_rel(tid)
    keys, aimed = _hostile(tmp_path)
    manifest = _poison_pooled(snap, keys, rel)
    store = backup.store_backup_root(dest)
    (store / "latest-manifest.json.gz").write_bytes(recovery.gzip_json(manifest))
    out = tmp_path / "out" / "deep"

    proc = subprocess.run(
        [sys.executable, "-S", str(store / "restore.py"),
         str(store / "latest-manifest.json.gz"), str(out)],
        capture_output=True, text=True, cwd=tmp_path, env={"PATH": os.environ["PATH"]})
    assert proc.returncode != 0
    assert proc.stdout.count("REFUSED") == len(keys)
    assert "outside the restore folder" in proc.stderr
    assert (out / rel).is_file()             # the rest is still recovered
    for path in aimed:
        assert not path.exists()
    assert not list((tmp_path / "out").glob("*.txt"))


def test_restore_dialog_tells_the_user_about_refused_entries(tmp_path, monkeypatch, qapp):
    from m110.ui import restore_dialog
    seed_root(tmp_path, monkeypatch)
    dlg = restore_dialog.RestoreDialog(str(tmp_path / "backups"))
    try:
        said = []
        monkeypatch.setattr(restore_dialog.QMessageBox, "information",
                            staticmethod(lambda *a, **k: said.append(a[2])))
        dlg._on_restore_done({"written": 2, "refused": ["../x"]})
        assert "outside the restore folder" in said[0]
        dlg._on_restore_done({"written": 2, "refused": []})
        assert "outside the restore folder" not in said[1]
    finally:
        dlg.deleteLater()
        qapp.processEvents()
