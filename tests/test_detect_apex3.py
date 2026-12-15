"""Detection of the Apex 3 and of the other SteelSeries keyboards.

Only the lighting interface (03) counts as access; the other three carry
keystrokes and media keys, and being able to open them is exposure. Rule files
that explain exposure are split into the ones the plugin's commands may touch
and the ones it only shows.
"""

import os

import pytest

from bridge import detect
from test_apex3_hid import BOOT_KEYBOARD, LIGHTING, MEDIA, SECOND_KEYBOARD, TKL_LIGHTING

APEX_RULE = (
    'SUBSYSTEM=="hidraw", ENV{ID_USB_INTERFACE_NUM}=="03", ATTRS{idVendor}=="1038", '
    'ATTRS{idProduct}=="161a", MODE="0660", TAG+="uaccess"\n')
OPENRGB_RULE = (
    'SUBSYSTEMS=="usb|hidraw", ATTRS{idVendor}=="1038", ATTRS{idProduct}=="161a", '
    'TAG+="uaccess", TAG+="SteelSeries_Apex_3"\n')
MASTERKEYS_RULE = 'KERNEL=="hidraw*", ATTRS{idVendor}=="1038", ATTRS{idProduct}=="161a", TAG+="uaccess"\n'
WORLD_RULE = 'SUBSYSTEM=="hidraw", ATTRS{idVendor}=="1038", ATTRS{idProduct}=="161a", MODE="0666"\n'


def apex3_nodes(usb="1-7.2", first=2, product=0x161A, lighting=LIGHTING):
    descriptors = [BOOT_KEYBOARD, SECOND_KEYBOARD, MEDIA, lighting]
    return [{"node": "/dev/hidraw%d" % (first + i), "sysfs": "", "vendor_id": 0x1038,
             "product_id": product, "hid_name": "SteelSeries SteelSeries Apex 3",
             "driver": "hid-generic", "interface": i, "usb": usb, "descriptor": descriptors[i]}
            for i in range(4)]


def tkl_nodes(usb="1-3", first=2, lighting=TKL_LIGHTING):
    """An Apex 3 TKL as the published sources describe it: the lighting
    controller on interface 1. What interfaces 0 and 2 carry is assumed."""
    descriptors = [BOOT_KEYBOARD, lighting, MEDIA]
    return [{"node": "/dev/hidraw%d" % (first + i), "sysfs": "", "vendor_id": 0x1038,
             "product_id": 0x1622, "hid_name": "SteelSeries SteelSeries Apex 3 TKL",
             "driver": "hid-generic", "interface": i, "usb": usb, "descriptor": descriptors[i]}
            for i in range(3)]


def scan(monkeypatch, nodes, open_nodes=(), apex_rules=(), klc_rules=(), tkl_rules=()):
    monkeypatch.setattr(detect, "_hidraw_nodes", lambda: list(nodes))
    monkeypatch.setattr(detect, "_accessible", lambda node: node in open_nodes)
    monkeypatch.setattr(detect, "_node_open_to_user", lambda node: node in open_nodes)
    monkeypatch.setattr(detect, "broad_apex3_rules", lambda: list(apex_rules))
    monkeypatch.setattr(detect, "broad_apex3tkl_rules", lambda: list(tkl_rules))
    monkeypatch.setattr(detect, "broad_klc_rules", lambda: list(klc_rules))
    return detect.scan()


def write_rules(tmp_path, files):
    for name, text in files.items():
        (tmp_path / name).write_text("# 1038 161a uaccess, in a comment\n" + text)
    return [str(tmp_path)]


# -- what the keyboard is -----------------------------------------------------

def test_the_apex_3_is_a_driven_keyboard(monkeypatch):
    device = scan(monkeypatch, apex3_nodes(), {"/dev/hidraw5"})[0]
    assert device["kind"] == "apex3"
    assert device["backend"] == "apex3_hid"
    assert device["model"] == "Apex 3"
    assert device["id"] == "1038:161a"
    assert device["status"] == "ready"
    assert device["accessible"] is True
    assert device["control_node"] == "/dev/hidraw5"
    assert device["interfaces"] == 4


def test_without_the_rule_it_needs_access_and_names_its_own_rule(monkeypatch):
    device = scan(monkeypatch, apex3_nodes())[0]
    assert device["status"] == "needs-access"
    assert device["accessible"] is False
    assert "70-steelseries-apex3.rules" in device["hint"]


def test_a_typing_interface_alone_is_not_access(monkeypatch):
    device = scan(monkeypatch, apex3_nodes(), {"/dev/hidraw2"})[0]
    assert device["accessible"] is False
    assert device["status"] == "needs-access"
    assert device["exposed_nodes"] == ["/dev/hidraw2"]


def test_interface_3_without_the_lighting_descriptor_is_never_the_lighting_node(monkeypatch):
    """A firmware this plugin was not validated against: nothing may be sent."""
    device = scan(monkeypatch, apex3_nodes(lighting=MEDIA), {"/dev/hidraw5"})[0]
    assert device["control_node"] is None
    assert device["accessible"] is False
    assert device["status"] == "unsupported"
    assert "nothing is sent" in device["hint"]


def test_two_apex_3_keyboards_are_two_devices(monkeypatch):
    nodes = apex3_nodes("1-7.2", 2) + apex3_nodes("1-4", 10)
    devices = scan(monkeypatch, nodes, {"/dev/hidraw5"})
    assert [d["usb"] for d in devices] == ["1-7.2", "1-4"]
    assert [d["control_node"] for d in devices] == ["/dev/hidraw5", "/dev/hidraw13"]
    assert [d["accessible"] for d in devices] == [True, False]
    assert all(len(d["nodes"]) == 4 for d in devices)


def test_another_apex_is_named_and_not_driven(monkeypatch):
    nodes = [{"node": "/dev/hidraw2", "sysfs": "", "vendor_id": 0x1038, "product_id": 0x1612,
              "hid_name": "SteelSeries Apex 7", "driver": "hid-generic", "interface": 1, "usb": "1-2"}]
    device = scan(monkeypatch, nodes, {"/dev/hidraw2"})[0]
    assert device["kind"] == "apex"
    assert device["model"] == "Apex 7"
    assert device["backend"] is None
    assert device["status"] == "unsupported"
    assert "OpenRGB" not in device["hint"]


def test_the_apex_3_tkl_is_not_mistaken_for_the_apex_3(monkeypatch):
    """A TKL id on a device laid out like the full-size keyboard: its
    interface 1 is a typing interface, so nothing is opened or asked for."""
    device = scan(monkeypatch, apex3_nodes(product=0x1622), {"/dev/hidraw3", "/dev/hidraw5"})[0]
    assert device["kind"] == "apex3tkl"
    assert device["model"] == "Apex 3 TKL"
    assert device["control_node"] is None
    assert device["accessible"] is False
    assert device["status"] == "unsupported"


def test_the_apex_3_tkl_is_driven_and_marked_untested(monkeypatch):
    device = scan(monkeypatch, tkl_nodes(), {"/dev/hidraw3"})[0]
    assert device["kind"] == "apex3tkl" and device["backend"] == "apex3_hid"
    assert device["id"] == "1038:1622"
    assert device["status"] == "ready" and device["accessible"] is True
    assert device["control_node"] == "/dev/hidraw3", "interface 1"
    assert device["zones"] == 8
    assert device["stores"] is False, "no onboard memory"
    assert device["tested"] is False


def test_the_apex_3_reports_its_ten_zones_and_that_it_is_tested(monkeypatch):
    device = scan(monkeypatch, apex3_nodes(), {"/dev/hidraw5"})[0]
    assert (device["zones"], device["stores"], device["tested"]) == (10, True, True)


def test_a_tkl_without_access_asks_for_its_own_rule(monkeypatch):
    device = scan(monkeypatch, tkl_nodes())[0]
    assert device["status"] == "needs-access"
    assert "70-steelseries-apex3tkl.rules" in device["hint"]


def test_a_tkl_with_an_unknown_interface_1_is_never_asked_for_access(monkeypatch):
    """Access commands are shown for needs-access only. A TKL whose interface
    1 is not the vendor-only lighting interface never reaches that state, so
    the user is never told to open a node that could carry keystrokes."""
    mixed = TKL_LIGHTING + bytes.fromhex("05010906a101c0")
    for lighting in (mixed, BOOT_KEYBOARD, LIGHTING, b""):
        device = scan(monkeypatch, tkl_nodes(lighting=lighting))[0]
        assert device["control_node"] is None
        assert device["status"] == "unsupported"
        assert "Apex 3 TKL" in device["hint"] and "nothing is sent" in device["hint"]


def test_tkl_typing_nodes_open_to_the_user_are_exposure(monkeypatch):
    device = scan(monkeypatch, tkl_nodes(), {"/dev/hidraw2", "/dev/hidraw3", "/dev/hidraw4"})[0]
    assert device["exposed_nodes"] == ["/dev/hidraw2", "/dev/hidraw4"]
    assert device["overexposed"] is True


def test_the_shipped_tkl_rule_is_narrow(tmp_path):
    shipped = os.path.join(os.path.dirname(os.path.dirname(__file__)), "udev", "70-steelseries-apex3tkl.rules")
    with open(shipped, encoding="utf-8") as fh:
        text = fh.read()
    (tmp_path / "70-steelseries-apex3tkl.rules").write_text(text)
    assert detect.broad_apex3tkl_rules([str(tmp_path)]) == []
    rules = [line for line in text.splitlines() if line.strip() and not line.startswith("#")]
    assert len(rules) == 1
    assert 'ENV{ID_USB_INTERFACE_NUM}=="01"' in rules[0] and 'ATTRS{idProduct}=="1622"' in rules[0]
    assert 'MODE="0660"' in rules[0] and 'TAG+="uaccess"' in rules[0]
    assert "UNTESTED" in text


def test_each_keyboards_rule_scan_knows_its_own_interface(tmp_path):
    openrgb_tkl = ('SUBSYSTEMS=="usb|hidraw", ATTRS{idVendor}=="1038", ATTRS{idProduct}=="1622", '
                   'TAG+="uaccess", TAG+="SteelSeries_Apex_3_TKL"\n')
    dirs = write_rules(tmp_path, {"60-openrgb.rules": openrgb_tkl + OPENRGB_RULE})
    assert [r["lines"] for r in detect.broad_apex3tkl_rules(dirs)] == [[openrgb_tkl.strip()]]
    assert [r["lines"] for r in detect.broad_apex3_rules(dirs)] == [[OPENRGB_RULE.strip()]]
    # The full-size keyboard's interface number does not excuse a TKL rule.
    wrong = APEX_RULE.replace("161a", "1622")
    assert len(detect.broad_apex3tkl_rules(write_rules(tmp_path, {"70-x.rules": wrong}))) == 2


def test_a_steelseries_mouse_is_not_a_keyboard(monkeypatch):
    nodes = [{"node": "/dev/hidraw2", "sysfs": "", "vendor_id": 0x1038, "product_id": 0x1824,
              "hid_name": "SteelSeries Rival 3", "driver": "hid-generic", "interface": 0, "usb": "1-2"}]
    device = scan(monkeypatch, nodes)[0]
    assert device["kind"] == "unknown"


def test_the_laptop_deck_sorts_before_an_external_keyboard(monkeypatch):
    klc = [{"node": "/dev/hidraw0", "sysfs": "", "vendor_id": 0x1038, "product_id": 0x1122,
            "hid_name": "SteelSeries KLC", "driver": "hid-generic", "interface": 0, "usb": "1-8"}]
    devices = scan(monkeypatch, apex3_nodes() + klc, {"/dev/hidraw0", "/dev/hidraw5"})
    assert [d["kind"] for d in devices] == ["klc", "apex3"]
    assert devices[0]["control_node"] == "/dev/hidraw0"


# -- exposure -----------------------------------------------------------------

def test_narrow_access_is_not_exposure(monkeypatch):
    device = scan(monkeypatch, apex3_nodes(), {"/dev/hidraw5"})[0]
    assert device["exposed_nodes"] == []
    assert device["overexposed"] is False
    assert device["fixable_rules"] == [] and device["foreign_rules"] == []


def test_open_typing_nodes_with_no_rule_behind_them_can_be_reset(monkeypatch):
    """An ACL left on the nodes by a rule that is gone: the commands fix it."""
    open_nodes = {"/dev/hidraw2", "/dev/hidraw3", "/dev/hidraw4", "/dev/hidraw5"}
    device = scan(monkeypatch, apex3_nodes(), open_nodes)[0]
    assert device["status"] == "ready"
    assert device["exposed_nodes"] == ["/dev/hidraw2", "/dev/hidraw3", "/dev/hidraw4"]
    assert device["overexposed"] is True


def test_another_programs_rule_is_shown_and_not_ours_to_fix(monkeypatch):
    """OpenRGB's packaged rule opens all four nodes. The plugin names the
    file; its commands could not make the change stick, so no urgent card."""
    rule = {"path": "/usr/lib/udev/rules.d/60-openrgb.rules", "lines": [OPENRGB_RULE.strip()]}
    open_nodes = {"/dev/hidraw2", "/dev/hidraw3", "/dev/hidraw4", "/dev/hidraw5"}
    device = scan(monkeypatch, apex3_nodes(), open_nodes, apex_rules=[rule])[0]
    assert device["foreign_rules"] == [rule]
    assert device["fixable_rules"] == []
    assert device["overexposed"] is False
    assert device["exposed_nodes"] == ["/dev/hidraw2", "/dev/hidraw3", "/dev/hidraw4"]
    assert device["accessible"] is True, "lighting keeps working"


@pytest.mark.parametrize("path, fixable", [
    ("/etc/udev/rules.d/99-msi-rgb.rules", True),
    ("/etc/udev/rules.d/70-steelseries-klc.rules", True),
    ("/etc/udev/rules.d/70-steelseries-apex3.rules", True),
    ("/etc/udev/rules.d/70-steelseries-apex3tkl.rules", True),
    ("/etc/udev/rules.d/50-my-devices.rules", False),
    ("/etc/udev/rules.d/99-steelseries.rules", False),
    ("/usr/lib/udev/rules.d/60-openrgb.rules", False),
    ("/usr/lib/udev/rules.d/70-steelseries-klc.rules", False),
    ("/run/udev/rules.d/99-msi-rgb.rules", False),
])
def test_only_fixed_known_files_count_as_fixable(monkeypatch, path, fixable):
    """The review finding on 0.1.2: a scanned path must never reach `rm`.
    Only these exact files may be replaced or removed by the commands."""
    klc = [{"node": "/dev/hidraw0", "sysfs": "", "vendor_id": 0x1038, "product_id": 0x1122,
            "hid_name": "SteelSeries KLC", "driver": "hid-generic", "interface": 0}]
    rule = {"path": path, "lines": ["x"]}
    device = scan(monkeypatch, klc, {"/dev/hidraw0"}, klc_rules=[rule])[0]
    assert device["broad_rules"] == [rule]
    assert device["fixable_rules"] == ([path] if fixable else [])
    assert device["foreign_rules"] == ([] if fixable else [rule])
    assert device["overexposed"] is fixable


def test_our_fixable_rule_next_to_a_foreign_one(monkeypatch):
    ours = {"path": "/etc/udev/rules.d/99-msi-rgb.rules", "lines": ["a"]}
    theirs = {"path": "/etc/udev/rules.d/50-shared.rules", "lines": ["b"]}
    klc = [{"node": "/dev/hidraw%d" % i, "sysfs": "", "vendor_id": 0x1038, "product_id": 0x1122,
            "hid_name": "SteelSeries KLC", "driver": "hid-generic", "interface": i} for i in (0, 1)]
    device = scan(monkeypatch, klc, {"/dev/hidraw0", "/dev/hidraw1"}, klc_rules=[ours, theirs])[0]
    assert device["overexposed"] is True
    assert device["fixable_rules"] == [ours["path"]]
    assert device["foreign_rules"] == [theirs]


# -- rule files ---------------------------------------------------------------

def test_the_shipped_apex_rule_is_narrow(tmp_path):
    shipped = os.path.join(os.path.dirname(os.path.dirname(__file__)), "udev", "70-steelseries-apex3.rules")
    with open(shipped, encoding="utf-8") as fh:
        text = fh.read()
    (tmp_path / "70-steelseries-apex3.rules").write_text(text)
    assert detect.broad_apex3_rules([str(tmp_path)]) == []
    rules = [line for line in text.splitlines() if line.strip() and not line.startswith("#")]
    assert len(rules) == 1
    assert 'ENV{ID_USB_INTERFACE_NUM}=="03"' in rules[0]
    assert 'MODE="0660"' in rules[0] and 'TAG+="uaccess"' in rules[0]
    assert "0666" not in rules[0]


@pytest.mark.parametrize("line", [OPENRGB_RULE, MASTERKEYS_RULE, WORLD_RULE,
    # vendor-wide
    'SUBSYSTEM=="hidraw", ATTRS{idVendor}=="1038", TAG+="uaccess"\n',
    # limited to an interface, but a typing one
    'SUBSYSTEM=="hidraw", ENV{ID_USB_INTERFACE_NUM}=="00", ATTRS{idVendor}=="1038", '
    'ATTRS{idProduct}=="161a", MODE="0660", TAG+="uaccess"\n',
])
def test_rules_that_open_the_typing_interfaces_are_listed(tmp_path, line):
    found = detect.broad_apex3_rules(write_rules(tmp_path, {"60-x.rules": line}))
    assert len(found) == 1 and found[0]["lines"] == [line.strip()]


@pytest.mark.parametrize("line", [
    APEX_RULE,
    APEX_RULE.replace('ENV{ID_USB_INTERFACE_NUM}=="03"', 'ATTRS{bInterfaceNumber}=="03"'),
    # the laptop deck's rule, and another keyboard's
    'SUBSYSTEM=="hidraw", ATTRS{idVendor}=="1038", ATTRS{idProduct}=="1122", TAG+="uaccess"\n',
    'SUBSYSTEM=="hidraw", ATTRS{idVendor}=="1038", ATTRS{idProduct}=="1622", TAG+="uaccess"\n',
    # grants nothing
    'SUBSYSTEM=="hidraw", ATTRS{idVendor}=="1038", ATTRS{idProduct}=="161a", MODE="0600"\n',
    # the USB device node, not hidraw
    'SUBSYSTEM=="usb", ATTRS{idVendor}=="1038", ATTRS{idProduct}=="161a", MODE="0666"\n',
])
def test_narrow_or_unrelated_rules_are_not_listed(tmp_path, line):
    assert detect.broad_apex3_rules(write_rules(tmp_path, {"60-x.rules": line})) == []


def test_the_klc_rule_for_interface_00_does_not_excuse_the_apex(tmp_path):
    """Each keyboard has its own lighting interface number."""
    klc_narrow = ('SUBSYSTEM=="hidraw", ENV{ID_USB_INTERFACE_NUM}=="00", ATTRS{idVendor}=="1038", '
                  'ATTRS{idProduct}=="1122", MODE="0660", TAG+="uaccess"\n')
    dirs = write_rules(tmp_path, {"70-steelseries-klc.rules": klc_narrow})
    assert detect.broad_klc_rules(dirs) == []
    assert detect.broad_apex3_rules(dirs) == []
    wrong = klc_narrow.replace('"00"', '"03"')
    assert len(detect.broad_klc_rules(write_rules(tmp_path, {"70-x.rules": wrong}))) == 1


def test_every_rules_folder_is_scanned_and_a_missing_one_is_skipped(tmp_path, monkeypatch):
    """A package's rule lives in /usr/lib; it has to be found to be named."""
    etc, lib = tmp_path / "etc", tmp_path / "lib"
    etc.mkdir()
    lib.mkdir()
    (etc / "70-steelseries-apex3.rules").write_text(APEX_RULE)
    (lib / "60-openrgb.rules").write_text(OPENRGB_RULE)
    monkeypatch.setattr(detect, "RULES_DIRS", (str(etc), str(tmp_path / "missing"), str(lib)))
    found = detect.broad_apex3_rules()
    assert [os.path.basename(r["path"]) for r in found] == ["60-openrgb.rules"]
