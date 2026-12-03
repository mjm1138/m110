"""Direct save keeps the outbox's guarantees (readability audit
R-ASSISTANT-PLANNING-4): with `assistant_direct_save` on, `save_field_guide`
writes into `Plans/`, and that second writer is size-limited, quota'd,
create-only and contained, as the staged one is. Temp store only.
"""
from __future__ import annotations

import os
from datetime import date

import pytest

from m110 import config, fieldguide
from m110.assistant import client_config, outbox, registry, tools  # noqa: F401
from m110.assistant.tools import saving
from tests._helpers import seed_root


@pytest.fixture
def store(tmp_path, monkeypatch):
    root = seed_root(tmp_path, monkeypatch)
    monkeypatch.setattr(config, "ASSISTANT_DIR",
                        root / config.INTERNAL_DIRNAME / "assistant")
    monkeypatch.setattr(config, "ASSISTANT_OUTBOX",
                        root / config.INTERNAL_DIRNAME / "assistant" / "outbox")
    return root


@pytest.fixture
def direct(store, monkeypatch):
    monkeypatch.setattr(saving, "direct_save_enabled", lambda: True)
    return store


def save(**args):
    args.setdefault("title", "Tonight")
    args.setdefault("markdown", "# Tonight\n\nBody.\n")
    args.setdefault("date", "2026-07-13")
    return registry.call("save_field_guide", args)


def _plans():
    d = config.PLANS_DIR
    return sorted(p.name for p in d.iterdir()) if d.is_dir() else []


def test_direct_save_lands_in_plans(direct):
    out = save()
    assert out["saved"] and not out["staged"]
    assert _plans() == ["2026-07-13_tonight.md"] and outbox.count() == 0


@pytest.mark.parametrize("on", [True, False])
def test_an_oversized_guide_is_refused_on_either_path(store, monkeypatch, on):
    monkeypatch.setattr(saving, "direct_save_enabled", lambda: on)
    big = "x" * (3 * 1024 * 1024)
    with pytest.raises(registry.ToolError, match="limited to"):
        save(markdown=big)
    assert _plans() == [] and outbox.count() == 0


def test_size_is_counted_in_bytes_not_characters(direct):
    wide = "é" * (outbox.MAX_BYTES_PER_FILE // 2 + 1)      # 2 bytes each
    assert len(wide) < outbox.MAX_BYTES_PER_FILE
    with pytest.raises(registry.ToolError, match="limited to"):
        save(markdown=wide)


def test_a_looping_model_cannot_fill_plans(direct, monkeypatch):
    """The outbox's promise, for the second writer: past the folder quota a
    guide is staged (under the outbox's own quota), and past that, refused."""
    monkeypatch.setattr(saving, "PLANS_MAX_FILES", 3)
    monkeypatch.setattr(outbox, "MAX_FILES", 3)
    results = [save(title=f"Night {i}") for i in range(6)]
    assert [r["saved"] for r in results] == [True] * 3 + [False] * 3
    assert len(_plans()) == 3 and outbox.count() == 3
    assert "instead of saved directly" in results[3]["message"]
    with pytest.raises(registry.ToolError, match="not saved"):
        save(title="One more")
    assert len(_plans()) == 3 and outbox.count() == 3


def test_the_byte_quota_counts_what_plans_already_holds(direct, monkeypatch):
    monkeypatch.setattr(saving, "PLANS_MAX_TOTAL_BYTES", 100)
    config.PLANS_DIR.mkdir(parents=True, exist_ok=True)
    (config.PLANS_DIR / "mine.md").write_text("u" * 90)       # the user's own guide
    out = save(markdown="# x\n" + "y" * 20)
    assert out["staged"] and _plans() == ["mine.md"]


def test_plans_has_its_own_quota_above_the_outbox(direct, monkeypatch):
    """`Plans/` holds the user's guides too, so its ceiling is its own and far
    above the outbox's: a folder past the outbox's count still saves directly,
    and the staged-instead message states the folder's numbers."""
    assert (saving.PLANS_MAX_FILES, saving.PLANS_MAX_TOTAL_BYTES) == (2000, 512 * 1024 * 1024)
    assert (outbox.MAX_FILES, outbox.MAX_TOTAL_BYTES) == (200, 32 * 1024 * 1024)
    config.PLANS_DIR.mkdir(parents=True, exist_ok=True)
    for i in range(outbox.MAX_FILES + 1):
        (config.PLANS_DIR / f"mine_{i}.md").write_text("u")
    assert save()["saved"]
    monkeypatch.setattr(saving, "PLANS_MAX_FILES", 1)
    out = save(title="Next")
    assert out["staged"] and "2000 files or 512 MB" not in out["message"]
    assert "1 files or 512 MB" in out["message"]


def test_a_hostile_title_cannot_leave_plans(direct, tmp_path):
    for title in ("../../escape", "/etc/cron.d/x", "..", "a/b\\c", "x\x00y", "."):
        out = save(title=title)
        assert os.sep not in out["name"] and out["name"].endswith(".md")
    plans = config.PLANS_DIR
    assert all(p.parent == plans for p in plans.rglob("*") if p.is_file())
    assert len(_plans()) == 6
    assert not list(config.DATA_ROOT.glob("escape*")) and not (tmp_path / "escape.md").exists()


def test_save_never_writes_through_an_existing_name(direct, tmp_path):
    """Exclusive create: `exists()` reads a dangling symlink as absent, and a
    plain write would follow it and create the file it points at."""
    plans = config.PLANS_DIR
    plans.mkdir(parents=True, exist_ok=True)
    outside = tmp_path / "outside.md"
    try:
        (plans / "2026-07-13_tonight.md").symlink_to(outside)
    except OSError:
        pytest.skip("symlinks unavailable")
    out = save()
    assert out["name"] == "2026-07-13_tonight_1.md"
    assert not outside.exists()


def test_fieldguide_save_keeps_both_when_a_name_is_taken(store):
    a = fieldguide.save(date(2026, 7, 13), "Plan", "first")
    b = fieldguide.save(date(2026, 7, 13), "Plan", "second")
    assert (a.name, b.name) == ("2026-07-13_plan.md", "2026-07-13_plan_1.md")
    assert a.read_text() == "first" and b.read_text() == "second"


def test_a_full_outbox_is_a_tool_error_the_model_can_act_on(store, monkeypatch):
    monkeypatch.setattr(outbox, "MAX_FILES", 1)
    save()
    with pytest.raises(registry.ToolError, match="not saved"):
        save(title="Second")


def test_what_the_user_is_told_matches_what_was_enabled():
    """The connect confirmation and the outbox README both said the staging
    folder is the only place the assistant can write. With the setting, it
    isn't; say so wherever the claim is made."""
    assert saving.SETTING_DIRECT_SAVE == "assistant_direct_save"
    for text in (client_config.DISCLOSURE, outbox.README):
        assert "Plans" in text
        assert "save plans straight to Plans/" in text      # the setting, by its label
    assert "cannot change or delete" in client_config.DISCLOSURE.lower()
