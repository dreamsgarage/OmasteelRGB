"""Model.js, the panel's pure helpers, run under Node.

The part that matters most is the setup command the panel shows and copies:
it is the only place the plugin tells the user to run something as root. The
marketplace review of 0.1.2 found that it deleted every rule file a scan
matched; a file like that can hold rules for other devices. These tests pin
the fix: only fixed, known file names are ever removed.

Skipped when Node is not installed; the plugin itself does not need it.
"""

import json
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")

RUNNER = """
const fs = require('fs'), vm = require('vm');
const ctx = {};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), ctx);
const [name, args] = JSON.parse(process.argv[2]);
const out = ctx[name].apply(null, args);
process.stdout.write(JSON.stringify(out === undefined ? null : out));
"""


def call(name, *args):
    done = subprocess.run(
        [NODE, "-e", RUNNER, os.path.join(ROOT, "Model.js"), json.dumps([name, list(args)])],
        capture_output=True, text=True, timeout=30, check=True)
    return json.loads(done.stdout)


SHARED = {"path": "/etc/udev/rules.d/50-my-devices.rules",
          "lines": ['SUBSYSTEM=="hidraw", ATTRS{idVendor}=="1038", MODE="0666"']}
PACKAGED = {"path": "/usr/lib/udev/rules.d/60-openrgb.rules", "lines": ["a", "b", "c"]}


# -- the review finding -------------------------------------------------------

def test_a_scanned_rule_file_is_never_deleted():
    device = {"kind": "klc", "broad_rules": [SHARED, PACKAGED], "foreign_rules": [SHARED, PACKAGED],
              "fixable_rules": [], "exposed_nodes": ["/dev/hidraw1"]}
    commands = call("accessCommands", "/plugin", device)
    assert SHARED["path"] not in commands
    assert PACKAGED["path"] not in commands
    assert commands.count("rm -f") == 1
    assert "sudo rm -f '/etc/udev/rules.d/99-msi-rgb.rules' &&" in commands


def test_whatever_the_scan_reports_only_the_fixed_legacy_file_is_removed():
    hostile = {"kind": "klc", "exposed_nodes": [],
               "broad_rules": [{"path": "/etc/passwd", "lines": ["x"]}, {"path": "/etc/udev/rules.d/x; rm -rf ~", "lines": []}],
               "fixable_rules": ["/etc/udev/rules.d/70-steelseries-klc.rules", "/etc/shadow"],
               "foreign_rules": [{"path": "/etc/fstab", "lines": ["x"]}]}
    commands = call("accessCommands", "/plugin", hostile)
    removed = commands.split(" && ")[0]
    assert removed == "sudo rm -f '/etc/udev/rules.d/99-msi-rgb.rules'"
    for path in ("/etc/passwd", "/etc/shadow", "/etc/fstab", "rm -rf"):
        assert path not in commands


def test_the_apex_3_setup_removes_nothing():
    commands = call("accessCommands", "/plugin", {"kind": "apex3", "exposed_nodes": [], "foreign_rules": [PACKAGED]})
    assert "rm " not in commands
    assert commands == (
        "sudo install -m644 -o root -g root '/plugin/udev/70-steelseries-apex3.rules' /etc/udev/rules.d/"
        " && sudo udevadm control --reload"
        " && sudo udevadm trigger --subsystem-match=hidraw --action=add")


def test_the_klc_setup_is_what_it_was_for_a_clean_machine():
    commands = call("accessCommands", "/plugin", {"kind": "klc", "exposed_nodes": []})
    assert commands == (
        "sudo rm -f '/etc/udev/rules.d/99-msi-rgb.rules'"
        " && sudo install -m644 -o root -g root '/plugin/udev/70-steelseries-klc.rules' /etc/udev/rules.d/"
        " && sudo udevadm control --reload"
        " && sudo udevadm trigger --subsystem-match=hidraw --action=add")


def test_the_tkl_setup_installs_its_own_rule_and_removes_nothing():
    commands = call("accessCommands", "/plugin", {"kind": "apex3tkl", "exposed_nodes": []})
    assert "rm " not in commands
    assert commands.startswith(
        "sudo install -m644 -o root -g root '/plugin/udev/70-steelseries-apex3tkl.rules' /etc/udev/rules.d/")


@pytest.mark.parametrize("kind", ["apex", "unknown", "", "__proto__", "constructor", "toString"])
def test_an_unknown_kind_falls_back_to_the_laptop_decks_rule(kind):
    commands = call("accessCommands", "/plugin", {"kind": kind})
    assert "'/plugin/udev/70-steelseries-klc.rules'" in commands
    assert "undefined" not in commands


def test_with_no_device_the_commands_are_the_laptop_decks():
    assert "70-steelseries-klc.rules" in call("accessCommands", "/plugin", None)


def test_open_typing_nodes_are_reset_not_deleted():
    device = {"kind": "apex3", "exposed_nodes": ["/dev/hidraw2", "/dev/hidraw3"]}
    commands = call("accessCommands", "/plugin", device)
    assert commands.endswith(
        "sudo setfacl -b '/dev/hidraw2' && sudo chmod 0600 '/dev/hidraw2'"
        " && sudo setfacl -b '/dev/hidraw3' && sudo chmod 0600 '/dev/hidraw3'")


def test_the_plugin_path_is_quoted():
    commands = call("accessCommands", "/home/it's me/plug in", {"kind": "apex3"})
    assert "'/home/it'\\''s me/plug in/udev/70-steelseries-apex3.rules'" in commands


def test_foreign_rules_are_shown_with_their_line():
    device = {"foreign_rules": [SHARED, PACKAGED, {"path": "", "lines": ["x"]}, {"path": "/run/udev/rules.d/z.rules"}]}
    assert call("foreignRules", device) == [
        SHARED["path"] + ": " + SHARED["lines"][0],
        PACKAGED["path"] + ": a (and 2 more)",
        "/run/udev/rules.d/z.rules",
    ]
    assert call("foreignRules", None) == []
    assert call("foreignRules", {}) == []


# -- keyboards and zones ------------------------------------------------------

@pytest.mark.parametrize("device, expected", [
    ({"kind": "klc", "status": "ready"}, True),
    ({"kind": "apex3", "status": "needs-access"}, True),
    ({"kind": "apex3", "status": "unsupported"}, False),
    ({"kind": "apex3tkl", "status": "ready"}, True),
    ({"kind": "apex3tkl", "status": "unsupported"}, False),
    ({"kind": "apex", "status": "unsupported"}, False),
    ({"kind": "unknown"}, False),
    (None, False),
])
def test_drivable(device, expected):
    assert call("drivable", device) is expected


@pytest.mark.parametrize("value, name", [
    (1, "Zone 1"), (10, "Zone 10"), ("3", "Zone 3"), (" 7 ", "Zone 7"),
    (0, ""), (11, ""), (-1, ""), ("", ""), ("x", ""), (None, ""), ("2; rm", ""),
])
def test_zone_names(value, name):
    assert call("zoneName", value) == name


@pytest.mark.parametrize("value, count, name", [
    (8, 8, "Zone 8"), (9, 8, ""), (10, 8, ""), ("0", 8, ""), (1, 8, "Zone 1"),
    (10, 10, "Zone 10"), (3, 0, ""), (3, "x", ""), (3, None, "Zone 3"),
])
def test_zone_names_stop_at_the_keyboards_own_count(value, count, name):
    assert call("zoneName", value, count) == name


@pytest.mark.parametrize("device, count", [
    ({"zones": 10}, 10), ({"zones": 8}, 8), ({"zones": "8"}, 8), ({}, 0), (None, 0),
    ({"zones": 0}, 0), ({"zones": -3}, 0), ({"zones": 5000}, 0), ({"zones": "many"}, 0),
])
def test_zone_count_is_a_small_whole_number_or_nothing(device, count):
    assert call("zoneCount", device) == count


def test_zone_tooltip_names_the_keys_around_the_band():
    notes = {"Zone 7": "F11 F12, Backspace, Enter"}
    assert call("zoneTooltip", notes, 7) == "Zone 7: around F11 F12, Backspace, Enter"
    assert call("zoneTooltip", notes, 2) == "Zone 2"
    assert call("zoneTooltip", None, 2) == "Zone 2"
    assert call("zoneTooltip", notes, 12) == ""


def test_labels():
    assert call("groupLabel", "main") == "Main keys"
    assert call("groupLabel", "navigation") == "Navigation"
    assert call("groupLabel", "numpad") == "Numpad"
    assert call("groupLabel", "wasd") == "WASD"
    assert call("deviceLabel", {"name": "SteelSeries SteelSeries Apex 3"}) == "SteelSeries Apex 3"
    assert call("deviceLabel", None) == "No SteelSeries keyboard"
    assert call("deviceShortLabel", {"kind": "klc", "model": "KLC"}) == "Laptop deck"
    assert call("deviceShortLabel", {"kind": "apex3", "model": "Apex 3"}) == "Apex 3"


@pytest.mark.parametrize("name", [
    '<img src="https://example.invalid/tracker">',
    "<b>Apex</b> 3",
    "Apex 3</font><a href='x'>click</a>",
    "Apex&nbsp;3\n<script>",
])
def test_markup_in_a_device_name_never_reaches_the_shell(name):
    """A USB device names itself. Whatever it says is shown as plain characters."""
    for label in (call("deviceLabel", {"name": name}),
                  call("deviceShortLabel", {"kind": "apex3", "model": name}),
                  call("plainName", name)):
        assert not any(c in label for c in "<>&\"'/=\n")


def test_a_plain_name_is_kept_and_a_long_one_is_cut():
    assert call("plainName", "SteelSeries Apex 3") == "SteelSeries Apex 3"
    assert call("plainName", "Apex   Pro (TKL) + 2023") == "Apex Pro (TKL) + 2023"
    assert call("plainName", "1038:161a") == "1038:161a"
    assert len(call("plainName", "A" * 200)) == 60
    assert call("deviceLabel", {"name": "<<<>>>"}) == "SteelSeries keyboard"


def test_control_node_prefers_what_the_bridge_identified():
    assert call("controlNode", {"control_node": "/dev/hidraw5", "nodes": [{"interface": 0, "path": "/dev/hidraw2"}]}) == "/dev/hidraw5"
    assert call("controlNode", {"nodes": [{"interface": 1, "path": "/dev/hidraw1"}, {"interface": 0, "path": "/dev/hidraw0"}]}) == "/dev/hidraw0"
    assert call("controlNode", None) == ""
