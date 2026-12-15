"""The bridge driving an Apex 3. No hardware: the scan is faked and the driver
is replaced by a recorder, so every test sees exactly which ten colours would
have gone to the keyboard and whether a store was asked for.
"""

import json

import pytest

from bridge import apex3_hid, detect, snapshot
from bridge import steelseries_bridge as bridge_mod

RED, VIOLET, GREEN = (0xFF, 0x2A, 0x2A), (0x4A, 0x5C, 0xFF), (0, 0xFF, 0)
DAILY = [RED] + [VIOLET] * 6 + [RED, VIOLET, RED]
BLACK = [(0, 0, 0)] * 10

APEX3 = {"id": "1038:161a", "kind": "apex3", "product_id": 0x161A, "name": "SteelSeries Apex 3",
         "accessible": True, "status": "ready", "control_node": "/dev/hidraw5"}
TKL = {"id": "1038:1622", "kind": "apex3tkl", "product_id": 0x1622, "name": "SteelSeries Apex 3 TKL",
       "accessible": True, "status": "ready", "control_node": "/dev/hidraw3"}
KLC = {"id": "1038:1122", "kind": "klc", "product_id": 0x1122, "name": "SteelSeries KLC",
       "accessible": True, "status": "ready", "control_node": "/dev/hidraw0"}


class Recorder:
    """Stands in for apex3_hid.Apex3Device."""
    calls = []
    keyboards = []

    def __init__(self, path, io=None, sleep=None, keyboard=apex3_hid.APEX3):
        self.path = path
        self.keyboard = keyboard
        Recorder.keyboards.append(keyboard.kind)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def apply(self, zone_colors):
        # The real builder runs too, so a wrong number of colours fails here
        # as it would on the way to the keyboard.
        apex3_hid.build_colors_report(zone_colors, self.keyboard)
        Recorder.calls.append(("apply", self.path, [tuple(c) for c in zone_colors]))
        return 1

    def store(self):
        if not self.keyboard.stores:
            raise apex3_hid.Apex3Error("no onboard memory")
        Recorder.calls.append(("store", self.path))
        return 2


@pytest.fixture
def bridge():
    return bridge_mod.Bridge()


@pytest.fixture
def apex(monkeypatch):
    """One connected, accessible Apex 3 whose writes are recorded."""
    Recorder.calls = []
    Recorder.keyboards = []
    monkeypatch.setattr(detect, "scan", lambda: [dict(APEX3)])
    monkeypatch.setattr(apex3_hid, "Apex3Device", Recorder)
    return Recorder.calls


@pytest.fixture
def both(monkeypatch):
    """A laptop deck and an Apex 3 at once."""
    Recorder.calls = []
    monkeypatch.setattr(detect, "scan", lambda: [dict(KLC), dict(APEX3)])
    monkeypatch.setattr(apex3_hid, "Apex3Device", Recorder)
    return Recorder.calls


def applied(calls):
    return [c[2] for c in calls if c[0] == "apply"]


# -- what the panel is told ---------------------------------------------------

def test_state_describes_the_apex_3(bridge, apex):
    r = bridge.handle({"cmd": "state"})
    assert r["ok"] is True
    assert r["active"] == "1038:161a" and r["kind"] == "apex3"
    assert r["hasSnapshot"] is False and r["resolved"] is None
    assert r["model"] is None and r["modelMessage"] is None, "the model is a laptop-deck notion"
    assert r["startingFrom"] == {"id": "apex3-daily", "name": "Blue-violet and red"}
    assert r["snapshotPath"].endswith("snapshot-apex3.json")
    assert apex == [], "reading the state sends nothing"


def test_keymap_is_the_ten_zones(bridge, apex):
    r = bridge.handle({"cmd": "keymap"})
    assert r["keymap"] == "apex3"
    assert len(r["keys"]) == 10 and "Zone 10" in r["keys"]
    assert r["groups"] == {
        "main": ["Zone %d" % n for n in range(1, 8)],
        "navigation": ["Zone 8"],
        "numpad": ["Zone 9", "Zone 10"]}
    assert "Backspace" in r["notes"]["Zone 7"]
    assert apex == []


def test_a_named_model_still_answers_for_the_laptop_deck(bridge, apex):
    assert bridge.handle({"cmd": "keymap", "model": "GS75"})["keymap"] == "gs75"


def test_presets_are_the_keyboards_own(bridge, apex):
    ids = [p["id"] for p in bridge.handle({"cmd": "presets"})["presets"]]
    assert ids == ["apex3-aurora", "apex3-daily"]


def test_with_no_keyboard_the_presets_are_the_laptop_decks(bridge):
    ids = [p["id"] for p in bridge.handle({"cmd": "presets"})["presets"]]
    assert ids == ["gs75-custom", "gs75-photo"]


def test_every_shipped_preset_resolves_on_its_own_layout(bridge):
    from bridge import model
    for kind in ("klc", "apex3"):
        layout = bridge.layout({"kind": kind})
        presets = bridge.presets(kind)
        assert presets, kind
        assert sum(1 for p in presets if p["default"]) == 1, kind
        for preset in presets:
            assert model.resolve(preset["profile"], layout)


# -- writes -------------------------------------------------------------------

def test_board_colour_paints_all_ten_zones(bridge, apex):
    r = bridge.handle({"cmd": "set_base", "color": "#00ff00"})
    assert r["ok"] is True and r["keys"] == 10 and r["reports"] == 1
    assert apex == [("apply", "/dev/hidraw5", [GREEN] * 10)]
    assert snapshot.load("apex3")["profile"] == {"base": "#00ff00", "groups": {}, "keys": {}}
    assert snapshot.load("apex3")["device"] == "1038:161a"


def test_a_write_does_not_store(bridge, apex):
    bridge.handle({"cmd": "set_base", "color": "#00ff00"})
    assert [c[0] for c in apex] == ["apply"]


def test_the_default_preset_is_the_look_validated_on_hardware(bridge, apex):
    daily = next(p for p in bridge.handle({"cmd": "presets"})["presets"] if p["default"])
    assert bridge.handle({"cmd": "apply", "profile": daily["profile"]})["ok"] is True
    assert applied(apex) == [DAILY]


def test_the_aurora_preset_runs_left_to_right(bridge, apex):
    aurora = next(p for p in bridge.handle({"cmd": "presets"})["presets"] if p["id"] == "apex3-aurora")
    bridge.handle({"cmd": "apply", "profile": aurora["profile"]})
    zones = applied(apex)[0]
    assert zones[0] == (0x7A, 0x2A, 0xFF) and zones[9] == (0x6A, 0xFF, 0x2A)
    assert len(set(zones)) == 10


@pytest.mark.parametrize("typed", ["Zone 3", "zone 3", "ZONE 3", "Z3", "z3"])
def test_first_zone_edit_starts_from_the_default_preset(bridge, apex, typed):
    r = bridge.handle({"cmd": "set_key", "key": typed, "color": "#00ff00"})
    assert r["ok"] is True
    expected = list(DAILY)
    expected[2] = GREEN
    assert applied(apex) == [expected]
    assert snapshot.load("apex3")["profile"]["keys"]["Zone 3"] == "#00ff00"


def test_group_edit_covers_its_zones_and_drops_what_it_covers(bridge, apex):
    bridge.handle({"cmd": "set_key", "key": "Zone 10", "color": "#00ff00"})
    bridge.handle({"cmd": "set_group", "group": "numpad", "color": "#ffffff"})
    zones = applied(apex)[-1]
    assert zones[8] == zones[9] == (255, 255, 255)
    assert zones[7] == RED, "navigation keeps the preset's red"
    assert "Zone 10" not in snapshot.load("apex3")["profile"]["keys"]


def test_edits_compose_on_the_stored_look(bridge, apex):
    bridge.handle({"cmd": "set_base", "color": "#ffffff"})
    bridge.handle({"cmd": "set_key", "key": "Zone 1", "color": "#ff2a2a"})
    assert applied(apex)[-1] == [RED] + [(255, 255, 255)] * 9
    r = bridge.handle({"cmd": "state"})
    assert r["hasSnapshot"] is True
    assert r["resolved"] == ["#ff2a2a"] + ["#ffffff"] * 9


def test_a_zone_no_layer_sets_is_black(bridge, apex):
    bridge.handle({"cmd": "apply", "profile": {"keys": {"Zone 2": "#00ff00"}}})
    assert applied(apex) == [[(0, 0, 0), GREEN] + [(0, 0, 0)] * 8]


def test_off_blacks_the_board_and_keeps_the_look_for_restore(bridge, apex):
    bridge.handle({"cmd": "set_base", "color": "#00ff00"})
    off = bridge.handle({"cmd": "off"})
    assert off["ok"] is True and off["off"] is True
    assert applied(apex)[-1] == BLACK
    assert snapshot.load("apex3")["profile"]["base"] == "#00ff00"
    assert bridge.handle({"cmd": "restore"})["ok"] is True
    assert applied(apex)[-1] == [GREEN] * 10


def test_restore_with_nothing_written_says_so_and_sends_nothing(bridge, apex):
    r = bridge.handle({"cmd": "restore"})
    assert r["ok"] is False and "never written" in r["error"]
    assert apex == []


def test_store_sends_the_store_pair_once(bridge, apex):
    r = bridge.handle({"cmd": "store"})
    assert r["ok"] is True and r["stored"] is True and r["reports"] == 2
    assert apex == [("store", "/dev/hidraw5")]


def test_store_is_a_no_op_without_an_apex_3(bridge, monkeypatch):
    Recorder.calls = []
    monkeypatch.setattr(apex3_hid, "Apex3Device", Recorder)
    assert bridge.handle({"cmd": "store"}) == {"ok": True, "cmd": "store", "stored": False}
    monkeypatch.setattr(detect, "scan", lambda: [dict(KLC)])
    assert bridge.handle({"cmd": "store"})["stored"] is False
    assert Recorder.calls == []


# -- refusals -----------------------------------------------------------------

@pytest.mark.parametrize("request_", [
    {"cmd": "set_key", "key": "Esc", "color": "#ff0000"},
    {"cmd": "set_key", "key": "Zone 11", "color": "#ff0000"},
    {"cmd": "set_key", "key": "Zone 0", "color": "#ff0000"},
    {"cmd": "set_key", "key": "Zone 3", "color": "#zzzzzz"},
    {"cmd": "set_group", "group": "arrows", "color": "#ff0000"},
    {"cmd": "set_base", "color": "red"},
    {"cmd": "apply", "profile": {"keys": {"Esc": "#ff0000"}}},
    {"cmd": "apply", "profile": {"groups": {"wasd": "#ff0000"}}},
])
def test_laptop_names_and_bad_values_never_reach_the_keyboard(bridge, apex, request_):
    r = bridge.handle(request_)
    assert r["ok"] is False and r["error"]
    assert apex == []
    assert snapshot.load("apex3") is None


def test_a_laptop_deck_look_is_never_sent_to_the_apex_3(bridge, apex):
    """Each kind of keyboard has its own stored look."""
    snapshot.save({"base": "#4a5cff", "keys": {"Esc": "#ff2a2a"}}, device_id="1038:1122")
    r = bridge.handle({"cmd": "state"})
    assert r["hasSnapshot"] is False and r["profile"] is None
    assert bridge.handle({"cmd": "restore"})["ok"] is False
    bridge.handle({"cmd": "set_base", "color": "#00ff00"})
    assert snapshot.load()["profile"]["keys"] == {"Esc": "#ff2a2a"}, "the deck's look is untouched"
    assert snapshot.load("apex3")["profile"]["base"] == "#00ff00"


def test_a_locked_apex_3_reports_needs_access_with_its_own_rule(bridge, monkeypatch):
    Recorder.calls = []
    monkeypatch.setattr(apex3_hid, "Apex3Device", Recorder)
    locked = dict(APEX3, accessible=False, status="needs-access",
                  hint="Install udev/70-steelseries-apex3.rules, then udevadm control --reload")
    monkeypatch.setattr(detect, "scan", lambda: [locked])
    for request_ in ({"cmd": "set_base", "color": "#00ff00"}, {"cmd": "off"}, {"cmd": "store"}):
        r = bridge.handle(request_)
        assert r["ok"] is False and r["needsAccess"] is True
        assert "70-steelseries-apex3.rules" in r["error"]
    assert Recorder.calls == [] and snapshot.load("apex3") is None


def test_a_refused_report_is_an_error_and_the_look_is_not_remembered(bridge, monkeypatch):
    class Refusing(Recorder):
        def apply(self, zone_colors):
            raise apex3_hid.Apex3Error("the keyboard did not take the colour report. Was it unplugged?")

    monkeypatch.setattr(detect, "scan", lambda: [dict(APEX3)])
    monkeypatch.setattr(apex3_hid, "Apex3Device", Refusing)
    r = bridge.handle({"cmd": "set_base", "color": "#00ff00"})
    assert r["ok"] is False and "unplugged" in r["error"]
    assert snapshot.load("apex3") is None


def test_an_unrecognised_apex_is_not_written_to(bridge, monkeypatch):
    Recorder.calls = []
    monkeypatch.setattr(apex3_hid, "Apex3Device", Recorder)
    other = {"id": "1038:1612", "kind": "apex", "product_id": 0x1612, "accessible": True,
             "status": "unsupported", "hint": "Detected, but not driven yet."}
    monkeypatch.setattr(detect, "scan", lambda: [other])
    r = bridge.handle({"cmd": "state"})
    assert r["active"] is None and r["kind"] is None
    assert len(r["devices"]) == 1, "it is still reported, so the panel can name it"
    w = bridge.handle({"cmd": "set_base", "color": "#00ff00"})
    assert w["ok"] is False and "no supported SteelSeries keyboard" in w["error"]
    assert Recorder.calls == []


# -- two keyboards ------------------------------------------------------------

def test_the_laptop_deck_stays_the_default_with_two_keyboards(bridge, both):
    r = bridge.handle({"cmd": "state"})
    assert r["active"] == "1038:1122" and r["kind"] == "klc"
    assert r["model"] is not None


@pytest.mark.parametrize("wanted", ["apex3", "1038:161a", "APEX3"])
def test_set_device_switches_and_persists(bridge, both, wanted):
    r = bridge.handle({"cmd": "set_device", "device": wanted})
    assert r["ok"] is True and r["active"] == "1038:161a" and r["kind"] == "apex3"
    assert snapshot.load_settings()["device"] == "1038:161a"
    assert bridge_mod.Bridge().handle({"cmd": "state"})["kind"] == "apex3", "a new bridge reads it back"
    bridge.handle({"cmd": "set_base", "color": "#00ff00"})
    assert applied(both) == [[GREEN] * 10]
    assert snapshot.load() is None, "the deck was not written"


def test_set_device_auto_returns_to_the_default(bridge, both):
    bridge.handle({"cmd": "set_device", "device": "apex3"})
    r = bridge.handle({"cmd": "set_device", "device": "auto"})
    assert r["kind"] == "klc"
    assert "device" not in snapshot.load_settings()


def test_set_device_refuses_a_keyboard_that_is_not_connected(bridge, apex):
    r = bridge.handle({"cmd": "set_device", "device": "klc"})
    assert r["ok"] is False and "apex3 (1038:161a)" in r["error"]
    assert "device" not in snapshot.load_settings()


def test_a_chosen_keyboard_that_was_unplugged_falls_back(bridge, both, monkeypatch):
    bridge.handle({"cmd": "set_device", "device": "apex3"})
    monkeypatch.setattr(detect, "scan", lambda: [dict(KLC)])
    assert bridge.handle({"cmd": "state"})["kind"] == "klc"


def test_the_model_override_survives_a_device_choice(bridge, both):
    bridge.handle({"cmd": "set_model", "model": "GS66"})
    bridge.handle({"cmd": "set_device", "device": "apex3"})
    assert snapshot.load_settings() == {"model": "GS66", "device": "1038:161a"}


@pytest.mark.parametrize("bad", [5, ["apex3"], {"a": 1}])
def test_a_malformed_device_choice_is_an_error_not_a_crash(bridge, both, bad):
    r = bridge.handle({"cmd": "set_device", "device": bad})
    assert r["ok"] is False and "internal error" not in r["error"]


def test_a_hand_edited_device_setting_does_not_lock_the_panel(bridge, both):
    with open(snapshot.settings_path(), "w", encoding="utf-8") as fh:
        json.dump({"device": 7}, fh)
    assert bridge.handle({"cmd": "state"})["kind"] == "klc"


# -- the Apex 3 TKL: eight zones, nothing stored, untested --------------------

@pytest.fixture
def tkl(monkeypatch):
    """One connected, accessible Apex 3 TKL whose writes are recorded."""
    Recorder.calls = []
    Recorder.keyboards = []
    monkeypatch.setattr(detect, "scan", lambda: [dict(TKL)])
    monkeypatch.setattr(apex3_hid, "Apex3Device", Recorder)
    return Recorder.calls


def test_state_describes_the_tkl(bridge, tkl):
    r = bridge.handle({"cmd": "state"})
    assert r["active"] == "1038:1622" and r["kind"] == "apex3tkl"
    assert r["model"] is None
    assert r["startingFrom"] is None, "no default preset: a first zone edit starts from a plain fill"
    assert r["snapshotPath"].endswith("snapshot-apex3tkl.json")
    assert tkl == []


def test_tkl_layout_is_eight_zones_and_no_groups(bridge, tkl):
    r = bridge.handle({"cmd": "keymap"})
    assert r["keymap"] == "apex3tkl"
    assert sorted(r["keys"]) == sorted("Zone %d" % n for n in range(1, 9))
    assert r["groups"] == {} and r["notes"] == {}
    assert r["tested"] == []


def test_tkl_board_colour_goes_out_as_eight_zones_to_its_own_driver(bridge, tkl):
    r = bridge.handle({"cmd": "set_base", "color": "#00ff00"})
    assert r["ok"] is True and r["keys"] == 8
    assert tkl == [("apply", "/dev/hidraw3", [GREEN] * 8)]
    assert Recorder.keyboards == ["apex3tkl"]
    assert snapshot.load("apex3tkl")["profile"]["base"] == "#00ff00"
    assert snapshot.load("apex3") is None and snapshot.load() is None


def test_the_apex_3_still_goes_to_its_own_driver(bridge, apex):
    bridge.handle({"cmd": "set_base", "color": "#00ff00"})
    assert Recorder.keyboards == ["apex3"]


def test_tkl_first_zone_edit_starts_from_a_plain_fill(bridge, tkl):
    r = bridge.handle({"cmd": "set_key", "key": "zone 8", "color": "#00ff00"})
    assert r["ok"] is True
    assert applied(tkl) == [[VIOLET] * 7 + [GREEN]]


@pytest.mark.parametrize("request_", [
    {"cmd": "set_key", "key": "Zone 9", "color": "#ff0000"},
    {"cmd": "set_key", "key": "Zone 10", "color": "#ff0000"},
    {"cmd": "set_group", "group": "numpad", "color": "#ff0000"},
    {"cmd": "set_group", "group": "navigation", "color": "#ff0000"},
    {"cmd": "apply", "profile": {"keys": {"Zone 9": "#ff0000"}}},
])
def test_tkl_refuses_zones_and_groups_it_does_not_have(bridge, tkl, request_):
    r = bridge.handle(request_)
    assert r["ok"] is False and r["error"]
    assert tkl == []


def test_tkl_presets_are_its_own_and_resolve(bridge, tkl):
    presets = bridge.handle({"cmd": "presets"})["presets"]
    assert [p["id"] for p in presets] == ["apex3tkl-aurora"]
    assert bridge.handle({"cmd": "apply", "profile": presets[0]["profile"]})["ok"] is True
    zones = applied(tkl)[0]
    assert len(zones) == 8 and len(set(zones)) == 8


def test_tkl_never_gets_a_store(bridge, tkl):
    """It has no onboard memory. The bridge answers without opening the keyboard."""
    bridge.handle({"cmd": "set_base", "color": "#00ff00"})
    r = bridge.handle({"cmd": "store"})
    assert r["ok"] is True and r["stored"] is False
    assert [c[0] for c in tkl] == ["apply"]
    assert Recorder.keyboards == ["apex3tkl"], "the store did not even open the keyboard"


def test_tkl_off_and_restore(bridge, tkl):
    bridge.handle({"cmd": "set_base", "color": "#00ff00"})
    assert bridge.handle({"cmd": "off"})["keys"] == 8
    assert applied(tkl)[-1] == [(0, 0, 0)] * 8
    assert bridge.handle({"cmd": "restore"})["ok"] is True
    assert applied(tkl)[-1] == [GREEN] * 8
    assert bridge.handle({"cmd": "state"})["resolved"] == ["#00ff00"] * 8


def test_an_apex_3_look_is_never_sent_to_a_tkl(bridge, tkl):
    snapshot.save({"base": "#4a5cff", "keys": {"Zone 10": "#ff2a2a"}}, device_id="1038:161a", kind="apex3")
    r = bridge.handle({"cmd": "state"})
    assert r["hasSnapshot"] is False
    assert bridge.handle({"cmd": "restore"})["ok"] is False
    assert tkl == []


def test_a_locked_tkl_reports_needs_access_with_its_own_rule(bridge, monkeypatch):
    Recorder.calls = []
    monkeypatch.setattr(apex3_hid, "Apex3Device", Recorder)
    locked = dict(TKL, accessible=False, status="needs-access",
                  hint="Install udev/70-steelseries-apex3tkl.rules, then udevadm control --reload")
    monkeypatch.setattr(detect, "scan", lambda: [locked])
    r = bridge.handle({"cmd": "set_base", "color": "#00ff00"})
    assert r["ok"] is False and r["needsAccess"] is True
    assert "70-steelseries-apex3tkl.rules" in r["error"]
    assert Recorder.calls == []


def test_every_zone_keyboard_has_a_layout_that_fits_its_driver(bridge):
    """The layout's zone indexes must be exactly the packet's slots."""
    for kind, keyboard in apex3_hid.KEYBOARDS.items():
        layout = bridge.layout({"kind": kind})
        indexes = sorted(layout.hid_for(name) for name in layout.keys)
        assert indexes == list(range(keyboard.zones)), kind
        assert bridge.presets(kind), kind
