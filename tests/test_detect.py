"""Access detection: only interface 00 counts, and anything broader is flagged.

Before 0.1.1 the udev rule granted every KLC hidraw node, including
interface 01 (the keyboard's Consumer Control input), and msi-perkeyrgb's
99-msi-rgb.rules does the same with MODE="0666". Replacing a rule does not
take an ACL or a mode back, so detection looks at the nodes as well as the
rule files.
"""

import os

import pytest

from bridge import detect

OLD_RULE = (
    'SUBSYSTEM=="hidraw", ATTRS{idVendor}=="1038", ATTRS{idProduct}=="1122", '
    'MODE="0660", TAG+="uaccess"\n')
NEW_RULE = (
    'SUBSYSTEM=="hidraw", ENV{ID_USB_INTERFACE_NUM}=="00", ATTRS{idVendor}=="1038", '
    'ATTRS{idProduct}=="1122", MODE="0660", TAG+="uaccess"\n')
MSI_RULE = 'SUBSYSTEM=="hidraw", ATTRS{idVendor}=="1038", ATTRS{idProduct}=="1122", MODE="0666"\n'


def write_rules(tmp_path, files):
    for name, text in files.items():
        (tmp_path / name).write_text("# comment mentioning 1038 1122 uaccess\n" + text)
    return [str(tmp_path)]


def test_a_file_with_several_broad_lines_is_listed_once(tmp_path):
    both = OLD_RULE + OLD_RULE.replace("1122", "113a")
    found = detect.broad_klc_rules(write_rules(tmp_path, {"70-steelseries-klc.rules": both}))
    assert len(found) == 1 and len(found[0]["lines"]) == 2


def test_current_rule_is_not_flagged(tmp_path):
    assert detect.broad_klc_rules(write_rules(tmp_path, {"70-steelseries-klc.rules": NEW_RULE})) == []


def test_pre_0_1_1_rule_and_msi_rule_are_flagged(tmp_path):
    dirs = write_rules(tmp_path, {"70-steelseries-klc.rules": OLD_RULE, "99-msi-rgb.rules": MSI_RULE})
    paths = [os.path.basename(r["path"]) for r in detect.broad_klc_rules(dirs)]
    assert paths == ["70-steelseries-klc.rules", "99-msi-rgb.rules"]


@pytest.mark.parametrize("line", [
    # vendor-wide rule: covers the KLC too
    'SUBSYSTEM=="hidraw", ATTRS{idVendor}=="1038", TAG+="uaccess"\n',
    # glob on the product id
    'SUBSYSTEM=="hidraw", ATTRS{idVendor}=="1038", ATTRS{idProduct}=="11*", MODE="0666"\n',
    'KERNEL=="hidraw*", ATTRS{idVendor}=="1038", ATTRS{idProduct}=="113a", GROUP="input"\n',
])
def test_broad_variants_are_flagged(tmp_path, line):
    assert len(detect.broad_klc_rules(write_rules(tmp_path, {"50-x.rules": line}))) == 1


@pytest.mark.parametrize("line", [
    # another SteelSeries product
    'SUBSYSTEM=="hidraw", ATTRS{idVendor}=="1038", ATTRS{idProduct}=="1612", TAG+="uaccess"\n',
    # another vendor
    'SUBSYSTEM=="hidraw", ATTRS{idVendor}=="046d", ATTRS{idProduct}=="1122", TAG+="uaccess"\n',
    # grants nothing
    'SUBSYSTEM=="hidraw", ATTRS{idVendor}=="1038", ATTRS{idProduct}=="1122", MODE="0600"\n',
    # not hidraw
    'SUBSYSTEM=="usb", ATTRS{idVendor}=="1038", ATTRS{idProduct}=="1122", MODE="0666"\n',
])
def test_unrelated_or_harmless_rules_are_not_flagged(tmp_path, line):
    assert detect.broad_klc_rules(write_rules(tmp_path, {"50-x.rules": line})) == []


def test_interface_number_is_read_from_the_usb_interface(tmp_path):
    interface = tmp_path / "usb1" / "1-1:1.1"
    hid = interface / "0003:1038:1122.0002"
    hid.mkdir(parents=True)
    (interface / "bInterfaceNumber").write_text("01\n")
    sysfs = tmp_path / "hidraw1"
    sysfs.mkdir()
    (sysfs / "device").symlink_to(hid)
    assert detect._interface_number(str(sysfs)) == 1
    assert detect._interface_number(str(tmp_path / "missing")) is None


def fake_scan(monkeypatch, open_nodes, rules=()):
    monkeypatch.setattr(detect, "_hidraw_nodes", lambda: [
        {"node": "/dev/hidraw0", "sysfs": "", "vendor_id": 0x1038, "product_id": 0x1122,
         "hid_name": "SteelSeries KLC", "driver": "hid-generic", "interface": 0},
        {"node": "/dev/hidraw1", "sysfs": "", "vendor_id": 0x1038, "product_id": 0x1122,
         "hid_name": "SteelSeries KLC", "driver": "hid-generic", "interface": 1},
    ])
    monkeypatch.setattr(detect, "_accessible", lambda node: node in open_nodes)
    monkeypatch.setattr(detect, "_node_open_to_user", lambda node: node in open_nodes)
    monkeypatch.setattr(detect, "broad_klc_rules", lambda: list(rules))
    return detect.scan()[0]


def test_narrow_access_is_ready_and_not_overexposed(monkeypatch):
    device = fake_scan(monkeypatch, {"/dev/hidraw0"})
    assert device["status"] == "ready"
    assert device["accessible"] is True
    assert device["overexposed"] is False
    assert device["exposed_nodes"] == []


def test_old_access_on_interface_1_is_flagged_but_lighting_keeps_working(monkeypatch):
    device = fake_scan(monkeypatch, {"/dev/hidraw0", "/dev/hidraw1"})
    assert device["status"] == "ready"
    assert device["overexposed"] is True
    assert device["exposed_nodes"] == ["/dev/hidraw1"]


def test_a_broad_rule_is_flagged_even_before_the_nodes_show_it(monkeypatch):
    rule = {"path": "/etc/udev/rules.d/99-msi-rgb.rules", "lines": [MSI_RULE.strip()]}
    device = fake_scan(monkeypatch, {"/dev/hidraw0"}, rules=[rule])
    assert device["overexposed"] is True
    assert device["broad_rules"] == [rule]


def test_access_to_interface_1_alone_is_not_access(monkeypatch):
    device = fake_scan(monkeypatch, {"/dev/hidraw1"})
    assert device["accessible"] is False
    assert device["status"] == "needs-access"
    assert device["exposed_nodes"] == ["/dev/hidraw1"]
