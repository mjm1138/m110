"""Merge and rename a capture target (#241) — `m110.targets`, on temp fixtures.

The fixture is the shape the 2026-08-02 hand repair had: a target with a
hardlinked, split-filter `siril/` sandbox (IRCUT + LP, an archived run, a
hand-edited preset, a scratch `process/`), and two journals that each hold half
of what matters (the orphan has the `hero:` pin, the live one the proper name).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from m110 import catalog, config, ingest, objects, pins, roundtrip, siril, targets
from tests._helpers import add_library, seed_root


@pytest.fixture
def root(tmp_path, monkeypatch):
    r = seed_root(tmp_path, monkeypatch)
    monkeypatch.setattr(config, "OVERRIDES_TOML",
                        r / config.INTERNAL_DIRNAME / "processing_overrides.toml")
    monkeypatch.setattr(targets, "_siril_cwds", lambda: [])
    return r


def _lights(name, n_ircut=3, n_lp=2, tag="x"):
    d = config.lights_dir(name)
    d.mkdir(parents=True, exist_ok=True)
    out = []
    for i in range(n_ircut):
        f = d / f"Light_{name}_10s_IRCUT_20260801-0101{i:02d}.fit"
        f.write_text(f"{tag}-ircut-{i}")
        out.append(f)
    for i in range(n_lp):
        f = d / f"Light_{name}_10s_LP_20260802-0101{i:02d}.fit"
        f.write_text(f"{tag}-lp-{i}")
        out.append(f)
    return out


def _prep(name):
    res = siril.autoprep([name])
    assert name in res["prepared"], res
    sb = config.siril_dir(name)
    assert list(sb.rglob("lights/*.fit"))
    return sb


def _journal(folder, text):
    p = config.OBJECTS_DIR / folder / "journal.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


ORPHAN = """---
name: "C 6"
hero_caption: ""
hero: "Stacked_C 6_best.fit"
finished_extra: ["a.jpg"]
---

# C 6 — C 6

<!--
Your observing & processing notes for this object. This file is yours to edit;
M110 reads the frontmatter above (name / hero_caption / hero) for the gallery.
Everything below the frontmatter is free-form Markdown.
-->

First light on the Cat's Eye, 2026-08-01. Seeing was poor.
"""

LIVE = """---
name: "Cat's Eye Nebula"
hero_caption: ""
finished_extra: ["b.jpg"]
---

# NGC 6543 — Cat's Eye Nebula

Planetary nebula in Draco.
"""


# ── naming ───────────────────────────────────────────────────────────────────

def test_suggest_name_is_the_primary_designation(root):
    assert targets.suggest_name("C 6") == "NGC 6543"
    assert targets.suggest_name("NGC 6543") is None
    assert targets.suggest_name("Some Comet") is None


def test_resolve_dest_matches_existing_folders_loosely_but_never_the_source(root):
    config.lights_dir("M31").mkdir(parents=True)
    config.lights_dir("M 33").mkdir(parents=True)
    assert targets.resolve_dest("M 33", "m31") == ("m31", "M31")
    assert targets.resolve_dest("M 33", "M 31") == ("M 31", "M31")
    assert targets.resolve_dest("M 33", "M33") == ("M33", None)     # respacing = rename
    dest, existing = targets.resolve_dest("M 33", "../../etc")
    assert "/" not in dest and ".." not in dest and existing is None


# ── rename ───────────────────────────────────────────────────────────────────

def test_rename_moves_everything_and_rewrites_next_steps(root):
    frames = _lights("C 6")
    sb = _prep("C 6")
    (sb / "IRCUT" / "archive" / "20260801-120000").mkdir(parents=True)
    (sb / "IRCUT" / "archive" / "20260801-120000" / "result.fit").write_text("r")
    (sb / "LP" / "process").mkdir()
    (sb / "LP" / "process" / "pp_1.fit").write_text("p")
    old = str(config.target_dir("C 6"))
    assert any(old in f.read_text() for f in sb.rglob("next-steps.md"))

    p = targets.plan("C 6", "NGC 6543")
    assert p.kind == "rename" and p.ok, p.refusals
    assert p.path_rewrites
    res = targets.apply(p)
    assert res["kind"] == "rename"

    new = config.target_dir("NGC 6543")
    assert not config.target_dir("C 6").exists()
    for f in frames:
        assert (new / "lights" / f.name).read_text() == f.read_text() if f.exists() \
            else (new / "lights" / f.name).is_file()
    nsb = new / "siril"
    # per-filter sandboxes, the archived run and the scratch survive untouched
    assert len(list((nsb / "IRCUT" / "lights").iterdir())) == 3
    assert len(list((nsb / "LP" / "lights").iterdir())) == 2
    assert (nsb / "IRCUT" / "archive" / "20260801-120000" / "result.fit").is_file()
    assert (nsb / "LP" / "process" / "pp_1.fit").is_file()
    # the sandbox links are still the very frames (hardlinks survive a dir rename)
    lf = next((nsb / "IRCUT" / "lights").iterdir())
    assert os.path.samefile(lf, new / "lights" / lf.name)
    # paths baked into next-steps.md now point at the new folder
    for f in nsb.rglob("next-steps.md"):
        text = f.read_text()
        assert old + os.sep not in text and old + "`" not in text
        assert str(new) in text
    # future imports of the old name land here
    assert ingest.canonical_target("C 6") == "NGC 6543"


def test_rename_folds_the_orphan_journal_into_the_live_one(root):
    _lights("C 6", n_lp=0)
    add_library(root, {"ngc-6543": {"id": "NGC 6543", "name": "Cat's Eye Nebula",
                                    "type": "planetary nebula"}})
    _journal("C 6", ORPHAN)
    live = _journal("NGC 6543", LIVE)

    p = targets.plan("C 6", "NGC 6543")
    assert p.dest_slug == "ngc-6543"
    assert [Path(j.src).parent.name for j in p.journals] == ["C 6"]
    targets.apply(p)

    text = live.read_text()
    fm, body = objects.read_journal("ngc-6543")
    assert fm["name"] == "Cat's Eye Nebula"                 # the live name wins
    assert fm["hero"] == "Stacked_C 6_best.fit"             # the orphan's pin comes over
    assert json.loads(fm["finished_extra"]) == ["b.jpg", "a.jpg"]   # lists union
    assert "Planetary nebula in Draco." in body
    assert "First light on the Cat's Eye" in body           # the orphan's notes too
    assert 'name: "C 6"' in text                            # the losing value is kept
    assert "M110 reads the frontmatter" not in body.split("## Notes merged")[1]
    assert not (config.OBJECTS_DIR / "C 6").exists()


def test_rename_retires_the_stub_a_designation_fix_orphaned(root):
    _lights("C 6", n_lp=0)
    add_library(root, {"c-6": {"id": "C 6", "name": "", "type": "unknown"}})
    _journal("C 6", ORPHAN)
    pins.set_state("c-6", "pin")

    p = targets.plan("C 6", "NGC 6543")
    assert p.retire == ["c-6"] and p.dest_slug == "ngc-6543"
    targets.apply(p)
    lib = catalog.load_library()
    assert "c-6" not in lib and "ngc-6543" in lib
    assert pins.get_state("ngc-6543") == "pin" and pins.get_state("c-6") is None
    fm, _ = objects.read_journal("ngc-6543")
    assert fm["hero"] == "Stacked_C 6_best.fit"


def test_rename_of_an_off_catalog_target_renames_its_object(root):
    _lights("Comet Thing", n_lp=0)
    add_library(root, {"comet-thing": {"id": "Comet Thing", "name": "My comet",
                                       "type": "comet"}})
    _journal("Comet Thing", "---\nname: \"My comet\"\n---\n\n# Comet Thing — My comet\n\nTail!\n")
    p = targets.plan("Comet Thing", "C2026 A1")
    assert p.kind == "rename" and p.dest_slug == "c2026-a1"
    targets.apply(p)
    lib = catalog.load_library()
    assert "comet-thing" not in lib
    assert lib["c2026-a1"]["id"] == "C2026 A1" and lib["c2026-a1"]["type"] == "comet"
    text = (config.OBJECTS_DIR / "C2026 A1" / "journal.md").read_text()
    assert text.splitlines()[4] == "# C2026 A1 — My comet" and "Tail!" in text
    assert not (config.OBJECTS_DIR / "Comet Thing").exists()


def test_case_only_rename(root):
    _lights("m31", n_lp=0)
    p = targets.plan("m31", "M31")
    assert p.kind == "rename" and p.ok
    targets.apply(p)
    assert [d.name for d in config.IMAGES_DIR.iterdir()] == ["M31"]


# ── merge ────────────────────────────────────────────────────────────────────

def test_merge_moves_frames_first_then_drops_only_verified_links(root):
    src = _lights("M 31", tag="src")
    _lights("M31", n_ircut=2, n_lp=0, tag="dst")
    s_sb = _prep("M 31")
    assert (s_sb / "IRCUT" / "lights").is_dir() and (s_sb / "LP" / "lights").is_dir()
    _prep("M31")
    (config.stacks_dir("M 31")).mkdir()
    (config.stacks_dir("M 31") / "r.fit").write_text("stack")
    # a hand-edited preset and an archived run: authored, must survive
    (s_sb / "IRCUT" / "presets" / "mine.json").write_text("{}")
    (s_sb / "IRCUT" / "archive" / "20260801-120000").mkdir(parents=True)
    (s_sb / "IRCUT" / "archive" / "20260801-120000" / "old.fit").write_text("o")
    (s_sb / "LP" / "process").mkdir()
    (s_sb / "LP" / "process" / "pp.fit").write_text("p")
    # a link that is NOT a hardlink of any frame (a stray copy): never dropped
    (s_sb / "LP" / "lights" / "stray.fit").write_text("only copy")

    p = targets.plan("M 31", "M31")
    assert p.kind == "merge" and p.ok, p.refusals
    step = next(s for s in p.sandboxes if s.sandbox == "siril")
    assert step.action == "fold" and step.links_dropped == 5 and step.links_kept == 1
    res = targets.apply(p)

    assert not config.target_dir("M 31").exists()
    d = config.target_dir("M31")
    for f in src:
        assert (d / "lights" / f.name).read_text().startswith("src-")
    assert (d / "stacks" / "r.fit").read_text() == "stack"
    assert res["links_dropped"] == 5
    arch = next((d / "siril" / "archive").iterdir())
    assert arch.name.startswith("merged-M 31-")
    assert not roundtrip.ARCHIVE_TS_RE.match(arch.name)      # never pruned
    assert (arch / "IRCUT" / "presets" / "mine.json").is_file()
    assert (arch / "IRCUT" / "archive" / "20260801-120000" / "old.fit").is_file()
    assert (arch / "LP" / "lights" / "stray.fit").read_text() == "only copy"
    assert not (arch / "LP" / "process").exists()            # scratch dropped
    # re-prep linked the merged frames into the destination's sandbox
    linked = {f.name for f in (d / "siril").rglob("lights/*")
              if "archive" not in f.parts}
    assert {f.name for f in src} <= linked


def test_merge_into_a_target_without_a_sandbox_moves_the_sandbox_over(root):
    src = _lights("M 31", tag="src")
    _prep("M 31")
    config.device_stacks_dir("M31").mkdir(parents=True)
    (config.device_stacks_dir("M31") / "Stacked_M31.fit").write_text("dev")
    p = targets.plan("M 31", "M31")
    assert [s.action for s in p.sandboxes] == ["move"]
    targets.apply(p)
    sb = config.siril_dir("M31")
    lf = sb / "IRCUT" / "lights" / src[0].name
    assert os.path.samefile(lf, config.lights_dir("M31") / src[0].name)
    old = str(config.target_dir("M 31"))
    assert all(old + os.sep not in f.read_text() for f in sb.rglob("next-steps.md"))


def test_merge_keeps_both_on_a_name_collision_and_drops_exact_duplicates(root):
    for t, body in (("M 31", "A"), ("M31", "B")):
        d = config.finished_dir(t)
        d.mkdir(parents=True)
        (d / "final.jpg").write_text(body)
        (d / "same.jpg").write_text("same")
    p = targets.plan("M 31", "M31")
    assert p.counts() == {"new": 0, "renamed": 1, "duplicate": 1}
    targets.apply(p)
    fin = config.finished_dir("M31")
    assert (fin / "final.jpg").read_text() == "B"
    assert (fin / "final-2.jpg").read_text() == "A"
    assert (fin / "same.jpg").read_text() == "same"
    assert not config.target_dir("M 31").exists()


def test_merge_refuses_with_unimported_output(root):
    _lights("M 31", n_lp=0)
    _lights("M31", n_lp=0)
    sb = _prep("M 31")
    (sb / "M 31_2026_processed.png").write_text("PNG")
    assert siril.has_unimported_output("M 31")
    p = targets.plan("M 31", "M31")
    assert not p.ok and "isn't imported" in p.refusals[0]
    with pytest.raises(targets.Refused):
        targets.apply(p)
    assert config.target_dir("M 31").is_dir()


def test_refuses_while_a_stack_runs(root):
    _lights("C 6", n_lp=0)
    sb = _prep("C 6")
    roundtrip.write_run_marker(sb, "solve")
    p = targets.plan("C 6", "NGC 6543")
    assert not p.ok and "m110-stack is running" in p.refusals[0]
    with pytest.raises(roundtrip.StackInProgress):
        targets.apply(p)
    roundtrip.clear_run_marker(sb)
    assert config.target_dir("C 6").is_dir()


def test_refuses_when_siril_works_inside_the_folder(root, monkeypatch):
    _lights("C 6", n_lp=0)
    sb = _prep("C 6")
    p = targets.plan("C 6", "NGC 6543")
    assert p.ok
    monkeypatch.setattr(targets, "_siril_cwds", lambda: [sb])
    assert not targets.plan("C 6", "NGC 6543").ok
    with pytest.raises(targets.Refused, match="Siril is working"):
        targets.apply(p)                       # a stale preview is re-gated
    assert config.target_dir("C 6").is_dir()


def test_apply_refuses_when_the_store_changed_since_the_preview(root):
    _lights("C 6", n_lp=0)
    p = targets.plan("C 6", "NGC 6543")
    config.lights_dir("NGC 6543").mkdir(parents=True)     # now it would be a merge
    with pytest.raises(targets.Refused, match="changed since the preview"):
        targets.apply(p)


def test_plan_writes_nothing(root):
    _lights("M 31")
    _lights("M31", n_lp=0)
    _prep("M 31")
    _journal("M 31", ORPHAN)

    def snapshot():
        return sorted((str(p), p.stat().st_mtime_ns) for p in root.rglob("*"))
    before = snapshot()
    targets.plan("M 31", "M31")
    targets.plan("M 31", "NGC 6543")
    assert snapshot() == before


def test_merge_carries_integration_goals_and_list_membership(root):
    from m110 import goals, integration_goals
    _lights("Blob A", n_lp=0)
    _lights("Blob B", n_lp=0, tag="b")
    add_library(root, {"blob-a": {"id": "Blob A", "name": "", "type": "unknown"},
                       "blob-b": {"id": "Blob B", "name": "", "type": "unknown"}})
    integration_goals.set_goal("blob-a", "s50", 300)
    gid = goals.create_custom_goal("Blobs", ["blob-a"])
    p = targets.plan("Blob A", "Blob B")
    assert p.kind == "merge" and p.retire == ["blob-a"] and p.dest_slug == "blob-b"
    targets.apply(p)
    assert integration_goals.load() == {"blob-b": {"s50": {"min": 300.0}}}
    assert list(goals.goal_members(gid)) == ["blob-b"]
    assert "blob-a" not in catalog.load_library()


def test_fold_journal_is_lossless():
    out = targets.fold_journal(LIVE, ORPHAN, "C 6")
    assert out.startswith("---\n") and out.count("\n---\n") == 1
    for needle in ('hero: "Stacked_C 6_best.fit"', 'name: "C 6"',
                   "First light on the Cat's Eye", "Planetary nebula in Draco."):
        assert needle in out


def test_a_merge_then_sync_counts_the_frames_once_under_the_destination(root):
    from m110 import derived, refresh
    _lights("C 6", n_lp=0)
    _lights("NGC 6543", n_ircut=2, n_lp=0, tag="dst")
    targets.apply(targets.plan("C 6", "NGC 6543"))
    refresh.run_refresh(render=False)
    by_folder = derived.load_totals()["by_folder"]
    assert "C 6" not in by_folder
    assert by_folder["NGC 6543"]["slugs"] == ["ngc-6543"]


# ── UI ───────────────────────────────────────────────────────────────────────

def test_the_dialog_previews_then_applies(root, qtbot):
    from PySide6.QtCore import Qt
    from m110.ui.target_dialog import TargetDialog
    _lights("C 6", n_lp=0)
    _prep("C 6")
    dlg = TargetDialog("C 6")
    qtbot.addWidget(dlg)
    assert dlg._name.currentText() == "NGC 6543"          # the primary designation
    qtbot.waitUntil(lambda: dlg._apply_btn.isEnabled(), timeout=10000)
    assert dlg._apply_btn.text() == "Rename"
    assert "next-steps.md" in dlg._info.text()
    assert config.target_dir("C 6").is_dir()             # the preview wrote nothing
    dlg._name.setEditText("Something else")
    assert not dlg._apply_btn.isEnabled()                # an edit withdraws it
    dlg._name.setEditText("NGC 6543")
    qtbot.mouseClick(dlg._preview_btn, Qt.LeftButton)
    qtbot.waitUntil(lambda: dlg._apply_btn.isEnabled(), timeout=10000)
    dlg._alias.setChecked(False)
    with qtbot.waitSignal(dlg.changed, timeout=10000) as sig:
        qtbot.mouseClick(dlg._apply_btn, Qt.LeftButton)
    assert sig.args == ["NGC 6543"]
    assert config.target_dir("NGC 6543").is_dir() and not config.target_dir("C 6").exists()
    assert ingest.load_aliases() == {}                    # the box was unticked
    assert "Renamed C 6 to NGC 6543" in dlg._info.text()
    qtbot.mouseClick(dlg._close_btn, Qt.LeftButton)


def test_the_dialog_says_merge_and_shows_a_refusal(root, qtbot):
    from m110.ui.target_dialog import TargetDialog
    _lights("M 31", n_lp=0)
    _lights("M31", n_lp=0)
    sb = _prep("M 31")
    roundtrip.write_run_marker(sb, "stack")
    dlg = TargetDialog("M 31")
    qtbot.addWidget(dlg)
    assert dlg._name.currentText() == "M31"
    qtbot.waitUntil(lambda: dlg._plan is not None, timeout=10000)
    assert dlg._apply_btn.text() == "Merge" and not dlg._apply_btn.isEnabled()
    assert "m110-stack is running" in dlg._info.text()
    roundtrip.clear_run_marker(sb)


def test_the_right_click_menu_and_object_menu_offer_it(root, monkeypatch, qtbot):
    from m110.ui import target_dialog, widgets
    from m110.ui.pages import catalog as catalog_page
    add_library(root, {"ngc-6543": {"id": "NGC 6543", "name": "Cat's Eye",
                                    "type": "planetary nebula"},
                       "m31": {"id": "M31", "name": "Andromeda", "type": "galaxy"}})
    monkeypatch.setattr(catalog_page, "targets_for_slug",
                        lambda slug: ["C 6"] if slug == "ngc-6543" else [])
    opened = []
    monkeypatch.setattr(target_dialog.TargetDialog, "exec",
                        lambda self: opened.append(self._source))
    page = catalog_page.CatalogPage()
    qtbot.addWidget(page)
    menu, act = page._object_menu("ngc-6543")
    (action, target), = act["target"].items()
    assert action.text() == widgets.TARGET_ACTION and target == "C 6"
    page.open_target(target)
    assert opened == ["C 6"]
    menu.deleteLater()
    bare, act2 = page._object_menu("m31")
    assert act2["target"] == {}
    bare.deleteLater()


def test_two_targets_make_a_submenu(qapp):
    from PySide6.QtWidgets import QMenu
    from m110.ui.widgets import TARGET_MENU, add_target_actions
    menu = QMenu()
    acts = add_target_actions(menu, ["M42", "M42_mosaic"])
    assert [a.text() for a in menu.actions()] == [TARGET_MENU]
    assert sorted(acts.values()) == ["M42", "M42_mosaic"]
