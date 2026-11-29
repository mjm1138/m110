"""The shared TOML basic-string encoder (R-LIBRARY-01)."""
import tomllib

import pytest

from m110 import catalog, devices, goals, integration_goals, pins, planning_config
from m110.tomlstr import basic_string

NASTY = ['plain', 'a "quote"', "back\\slash", "nl\nhere", "cr\r tab\t",
         "bell\x07 nul\x00 esc\x1b del\x7f", "\b\f", "unicode ✓ 12″", ""]


@pytest.mark.parametrize("value", NASTY)
def test_round_trips_through_tomllib(value):
    assert tomllib.loads(f"k = {basic_string(value)}\n")["k"] == value


@pytest.mark.parametrize("quoter", [integration_goals._q, goals._q, catalog._q,
                                    pins._quote, devices._q,
                                    planning_config._toml_str])
def test_every_store_writer_uses_it(quoter):
    for value in NASTY:
        assert tomllib.loads(f"k = {quoter(value)}\n")["k"] == value


# ── R-X-5 / R-X-9: a store file that won't parse is never rewritten ──────────

from m110 import config  # noqa: E402
from m110.tomlstr import StoreFileUnreadable  # noqa: E402
from tests._helpers import seed_root  # noqa: E402

GARBAGE = b'[pins]\n"m31" = "pin"\n"m33 = "deprioritize"\n'      # torn / hand-edit typo


@pytest.fixture
def store(tmp_path, monkeypatch):
    return seed_root(tmp_path, monkeypatch)


def _writers():
    return {
        "goals": (lambda: config.GOALS_TOML,
                  lambda: goals.set_active_goals(["messier", "caldwell"])),
        "goals-custom": (lambda: config.GOALS_TOML,
                         lambda: goals.create_custom_goal("Mine", ["m31"])),
        "goals-scope": (lambda: config.GOALS_TOML,
                        lambda: goals.set_goal_scope("messier", "seestar_s50")),
        "pins": (lambda: config.PINS_TOML, lambda: pins.set_state("m42", pins.PIN)),
        "pins-clear": (lambda: config.PINS_TOML, lambda: pins.set_state("m31", None)),
        "devices": (lambda: config.DEVICES_TOML,
                    lambda: devices.save_device("S50_1", nickname="Scope")),
        "site": (lambda: planning_config.profile_path("default"),
                 lambda: planning_config.save_site(planning_config.Site(name="X"))),
    }


@pytest.mark.parametrize("which", list(_writers()))
def test_a_malformed_store_file_is_never_overwritten(store, which):
    """The tolerant reader sees the file as empty; the whole-file writer must not
    then replace it with only the new entry."""
    path_of, write = _writers()[which]
    path = path_of()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(GARBAGE)
    with pytest.raises(StoreFileUnreadable, match=path.name):
        write()
    assert path.read_bytes() == GARBAGE
    assert not list(path.parent.glob(path.name + ".*.tmp"))


def test_the_integration_goals_error_is_a_store_file_error():
    assert issubclass(integration_goals.GoalsFileUnreadable, StoreFileUnreadable)


def test_store_writes_land_by_replace_and_keep_permissions(store):
    """A reader holding the old file keeps reading the old content (no truncate)."""
    import os
    pins.set_state("m31", pins.PIN)
    os.chmod(config.PINS_TOML, 0o640)
    with open(config.PINS_TOML, "rb") as held:
        pins.set_state("m42", pins.PIN)
        assert b"m42" not in held.read()
    assert pins.load() == {"m31": "pin", "m42": "pin"}
    assert config.PINS_TOML.stat().st_mode & 0o777 == 0o640
    catalog.add_library_entry("foo", {"name": "Foo"})
    with open(config.LIBRARY_TOML, "rb") as held:
        assert catalog.remove_library_entry("foo")
        assert b"[catalog.foo]" in held.read()
    assert "foo" not in catalog.load_library()
