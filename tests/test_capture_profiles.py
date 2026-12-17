"""Capture profiles (m110/capture_profiles.py, #203): which software wrote a frame,
its device key, whether it was dark-subtracted before saving, and its object name.
The header cards here are copied from real frames: a PINS (N.I.N.A. 3.3) S50 night
over Alpaca (2026-11-06) and the same S50's own app subs."""
import pytest

from m110 import capture_profiles as cp

# A PINS light, as written (the cards these rules read).
NINA_LIGHT = {
    "IMAGETYP": "LIGHT", "OBJECT": "M 45 Panel 1", "TELESCOP": "S50 Prime",
    "INSTRUME": "Seestar S50_15e7e390 Telephoto Camera",
    "SWCREATE": "PI N Stars (N.I.N.A. 3.3.0.1058 (arm64))",
}
NINA_DARK = {k: v for k, v in NINA_LIGHT.items() if k != "OBJECT"} | {"IMAGETYP": "DARK"}
# The same telescope's own app sub.
APP_SUB = {"TELESCOP": "S50_15e7e390", "INSTRUME": "Seestar S50",
           "CREATOR": "ZWO Seestar S50", "OBJECT": "IC 434"}


def test_nina_is_recognised_by_swcreate_desktop_and_pins():
    assert cp.profile_for(NINA_LIGHT).id == "nina"
    assert cp.profile_for({"SWCREATE": "N.I.N.A. 3.1.2.9001"}).id == "nina"


def test_the_nina_s50_is_the_same_device_as_its_app_subs():
    """N.I.N.A. over Alpaca says TELESCOP='S50 Prime'; the serial is in INSTRUME."""
    assert cp.device_key(NINA_LIGHT) == "S50_15e7e390"
    assert cp.device_key(NINA_DARK) == "S50_15e7e390"
    assert cp.device_key(APP_SUB) == "S50_15e7e390"


def test_nina_with_other_gear_keys_on_telescop_then_instrume():
    rig = {"SWCREATE": "N.I.N.A. 3.1", "TELESCOP": "Esprit 100",
           "INSTRUME": "ZWO ASI2600MM Pro"}
    assert cp.device_key(rig) == "Esprit 100"
    assert cp.device_key({"SWCREATE": "N.I.N.A. 3.1",
                          "INSTRUME": "ZWO ASI2600MM Pro"}) == "ZWO ASI2600MM Pro"
    assert cp.device_key({"SWCREATE": "N.I.N.A. 3.1"}) is None


def test_darks_applied_follows_the_capture_path_not_the_model():
    """The S50's app subtracts a dark before saving; the same S50 under N.I.N.A.
    does not (hot pixels at full strength in the lights, measured 2026-11-07)."""
    assert cp.darks_applied(APP_SUB) is True
    assert cp.darks_applied(NINA_LIGHT) is False
    # the app is told by CREATOR or its BIAS pedestal card — either alone will do
    assert cp.darks_applied({"TELESCOP": "S50_aaaa0001", "BIAS": 468}) is True
    assert cp.darks_applied({"INSTRUME": "Seestar S50", "BIAS": 468}) is True
    # a Seestar-named frame with none of CREATOR/BIAS/SWCREATE: unknown, never a
    # guess (a TELESCOP match is what once took N.I.N.A.'s frames as darked)
    assert cp.darks_applied({"TELESCOP": "S50_aaaa0001"}) is None
    assert cp.profile_for({"TELESCOP": "S50_aaaa0001"}).id == "generic"
    # other cameras: no on-device dark to be unsure about
    assert cp.darks_applied({"TELESCOP": "DWARF 3"}) is False
    assert cp.darks_applied({"TELESCOP": "Esprit 100"}) is False
    assert cp.darks_applied({}) is False


@pytest.mark.parametrize("name,expected", [
    ("M 45 Panel 1", "M 45_mosaic"),
    ("M 45 Panel 12", "M 45_mosaic"),
    ("Veil Panneau 2", "Veil_mosaic"),      # N.I.N.A. localises "Panel"
    ("M31 Pannello 3", "M31_mosaic"),
    ("M 110", "M 110"),
    ("NGC 2024 IC 434", "NGC 2024 IC 434"),
    ("Panel 1", "Panel 1"),                  # nothing left once the word is gone
])
def test_nina_panels_fold_onto_the_mosaic(name, expected):
    assert cp.object_name(dict(NINA_LIGHT, OBJECT=name)) == expected


def test_object_name_is_none_without_an_object_card():
    assert cp.object_name(NINA_DARK) is None


def test_facts_bundles_the_three_answers():
    assert cp.facts(NINA_LIGHT) == {"device": "S50_15e7e390",
                                    "darks_applied": False, "capture": "nina"}
    assert cp.facts(APP_SUB)["capture"] == "seestar-app"


def test_every_seestar_app_sub_is_darked_and_only_alpaca_is_not():
    """#263 (Mike, 2026-12-17): a Seestar's app subs arrive dark-subtracted
    whatever the model; only frames through the ZWO Alpaca driver don't."""
    from m110 import devices
    from m110.planning_config import DEVICE_PRESETS
    for key, dev in DEVICE_PRESETS.items():          # every Seestar, no list to forget
        assert devices.preset_key(dev.name) == key
        assert devices.darks_applied_on_device(dev.name) is key.startswith("seestar_")
    # the capture cards of a real S50 Pro frame, from the #263 reporter's header
    pro_app = {"CREATOR": "ZWO Seestar S50 Pro", "PRODUCER": "ZWO", "BIAS": 2064,
               "FOCALLEN": 260.0, "XPIXSZ": 2.90000009536743, "WIDECAM": 0,
               "FILTER": "IRCUT", "GAIN": 200, "TELESCOP": "S50 Pro_446fa764",
               "OBJECT": "M 31"}
    assert cp.facts(pro_app) == {"device": "S50 Pro_446fa764", "darks_applied": True,
                                 "capture": "seestar-app"}
    assert devices.preset_key(pro_app["TELESCOP"]) == "seestar_s50_pro"
    assert devices.display_name(pro_app["TELESCOP"]) == "ZWO Seestar S50 Pro · 446fa764"
    pro = DEVICE_PRESETS["seestar_s50_pro"]
    assert (pro.focal_length_mm, pro.pixel_um) == (pro_app["FOCALLEN"],
                                                   round(pro_app["XPIXSZ"], 1))
    pro_alpaca = {"TELESCOP": "S50 Pro Prime", "SWCREATE": "N.I.N.A. 3.1",
                  "INSTRUME": "Seestar S50 Pro_8a9c47f8 Telephoto Camera"}
    assert cp.darks_applied(pro_alpaca) is False
    # a Seestar-named frame with no capture-path cards is still asked, not guessed
    assert cp.darks_applied({"TELESCOP": "S50 Pro_8a9c47f8"}) is None
    assert not devices.darks_applied_on_device("DWARF 3")
