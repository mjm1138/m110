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
