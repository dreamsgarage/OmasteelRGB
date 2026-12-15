"""Read-only device discovery.

Enumerates SteelSeries HID devices through sysfs. Nothing here opens a device
or writes a byte - enabling the plugin must not disturb the profile the
keyboard is already replaying from onboard memory.

Devices are matched by vendor:product and interface, never by node index: a
machine can easily have /dev/hidraw2 belong to the touchpad.
"""

import glob
import os
import re

from bridge import apex3_hid

VENDOR_STEELSERIES = 0x1038

KLC_PRODUCT_IDS = {0x1122: "KLC", 0x113A: "KLC"}

# The Apex 3 (ten zones) and the Apex 3 TKL (eight) are driven natively by
# bridge/apex3_hid.py, which holds what differs between them.
APEX3_PRODUCT_IDS = apex3_hid.APEX3.product_ids
APEX3_TKL_PRODUCT_IDS = apex3_hid.APEX3_TKL.product_ids

# Apex family, per OpenRGB's SteelSeriesDevices.h. Apart from the two Apex 3
# keyboards these are not driven; they are reported so the panel can name the
# keyboard and say so, instead of claiming there is none.
APEX_PRODUCT_IDS = {
    0x161A: "Apex 3", 0x1622: "Apex 3 TKL", 0x161C: "Apex 5",
    0x1612: "Apex 7", 0x1618: "Apex 7 TKL", 0x1634: "Apex 9 TKL",
    0x1620: "Apex 9 Mini", 0x1610: "Apex Pro", 0x1614: "Apex Pro TKL",
    0x1628: "Apex Pro TKL 2023", 0x1630: "Apex Pro TKL 2023 WL",
    0x1632: "Apex Pro TKL 2023 WL", 0x1642: "Apex Pro TKL Gen3",
    0x1644: "Apex Pro TKL Gen3 WL", 0x1646: "Apex Pro TKL Gen3 WL",
    0x1640: "Apex Pro 3", 0x0616: "Apex M750", 0x1202: "Apex",
    0x1206: "Apex 350",
}


def _read(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def _read_bytes(path):
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except OSError:
        return b""


def _uevent(path):
    out = {}
    for line in _read(path).splitlines():
        if "=" in line:
            key, _, value = line.partition("=")
            out[key] = value
    return out


def _hidraw_nodes():
    """Every hidraw node with its parsed vendor/product and driver."""
    found = []
    for sysfs in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        name = os.path.basename(sysfs)
        info = _uevent(os.path.join(sysfs, "device", "uevent"))
        hid_id = info.get("HID_ID", "")
        parts = hid_id.split(":")
        if len(parts) != 3:
            continue
        try:
            vendor = int(parts[1], 16)
            product = int(parts[2], 16)
        except ValueError:
            continue
        found.append({
            "node": "/dev/" + name,
            "sysfs": sysfs,
            "vendor_id": vendor,
            "product_id": product,
            "hid_name": info.get("HID_NAME", ""),
            "driver": info.get("DRIVER", ""),
            "interface": _interface_number(sysfs),
            "usb": _usb_device(sysfs),
        })
    return found


def _usb_device(sysfs):
    """The USB device a hidraw node hangs off, as its sysfs name ("1-7.2"),
    or "". Two keyboards of the same model differ here and nowhere else."""
    try:
        interface_dir = os.path.dirname(os.path.realpath(os.path.join(sysfs, "device")))
    except OSError:
        return ""
    if not os.path.isfile(os.path.join(interface_dir, "bInterfaceNumber")):
        return ""
    return os.path.basename(os.path.dirname(interface_dir))


def _descriptor(entry):
    """A node's HID report descriptor, read-only from sysfs."""
    if "descriptor" in entry:
        return entry["descriptor"]
    if not entry.get("sysfs"):
        return b""
    return _read_bytes(os.path.join(entry["sysfs"], "device", "report_descriptor"))


def _interface_number(sysfs):
    """The USB interface a hidraw node belongs to, from sysfs, or None.

    /sys/class/hidraw/hidrawN/device is the HID device; its parent is the USB
    interface, which carries bInterfaceNumber (hex, "00")."""
    try:
        interface_dir = os.path.dirname(os.path.realpath(os.path.join(sysfs, "device")))
    except OSError:
        return None
    raw = _read(os.path.join(interface_dir, "bInterfaceNumber")).strip()
    try:
        return int(raw, 16)
    except ValueError:
        return None


def _accessible(node):
    return os.access(node, os.R_OK | os.W_OK)


def _node_open_to_user(node):
    """True if this user can read or write the node. Reading alone is the
    exposure that matters on an input interface."""
    return os.access(node, os.R_OK) or os.access(node, os.W_OK)


# The KLC's lighting interface. Interface 1 is a Consumer Control input.
KLC_CONTROL_INTERFACE = 0
# The Apex 3's. Interfaces 0 and 1 carry keystrokes, 2 the media keys.
APEX3_CONTROL_INTERFACE = apex3_hid.APEX3.interface
# The Apex 3 TKL's.
APEX3_TKL_CONTROL_INTERFACE = apex3_hid.APEX3_TKL.interface

# Where udev reads rules from. A package's rules live in /usr/lib; they are
# scanned so the panel can name a rule it will not touch.
RULES_DIRS = ("/etc/udev/rules.d", "/run/udev/rules.d", "/usr/lib/udev/rules.d")

# The only rule files the plugin's setup commands may delete or replace:
# fixed, known names, never a path found by scanning. msi-perkeyrgb installs
# the first with MODE="0666"; the others are this plugin's own.
LEGACY_RULE_FILES = ("/etc/udev/rules.d/99-msi-rgb.rules",)
OWN_RULE_FILES = ("/etc/udev/rules.d/70-steelseries-klc.rules",
                  "/etc/udev/rules.d/70-steelseries-apex3.rules",
                  "/etc/udev/rules.d/70-steelseries-apex3tkl.rules")

_RULE_VENDOR_RE = re.compile(r'ATTRS?\{idVendor\}\s*==\s*"([^"]*)"', re.I)
_RULE_PRODUCT_RE = re.compile(r'ATTRS?\{idProduct\}\s*==\s*"([^"]*)"', re.I)
_RULE_INTERFACE_RE = re.compile(
    r'(ENV\{ID_USB_INTERFACE_NUM\}|ATTRS?\{bInterfaceNumber\})\s*==\s*"([0-9a-fA-F]{1,2})"', re.I)
_RULE_GRANT_RE = re.compile(r'uaccess|MODE\s*:?=\s*"0?[0-7][1-7][0-7]"|MODE\s*:?=\s*"0?[0-7][0-7][1-7]"|GROUP\s*:?=|OWNER\s*:?=', re.I)


def _matches_klc(pattern_value, ids):
    """Does a udev glob such as "1122", "11*" or "113[aA]" cover a KLC id?"""
    import fnmatch
    pattern = pattern_value.lower()
    return any(fnmatch.fnmatchcase("%04x" % i, pattern) for i in ids)


def broad_rules(product_ids, interface, rules_dirs=None):
    """udev rule files that grant a user access to a keyboard's hidraw nodes
    without limiting it to the lighting interface, one entry per file:
    {"path", "lines"}. Read-only; unreadable files are skipped.

    `product_ids` are the keyboard's USB product ids and `interface` its
    lighting interface number. A rule that names that interface is the narrow
    kind and is not listed."""
    found = []
    for directory in rules_dirs or RULES_DIRS:
        for path in sorted(glob.glob(os.path.join(directory, "*.rules"))):
            lines = []
            for line in _read(path).splitlines():
                text = line.strip()
                if not text or text.startswith("#"):
                    continue
                if "hidraw" not in text and "SUBSYSTEM" in text:
                    continue
                vendor = _RULE_VENDOR_RE.search(text)
                if not vendor or not _matches_klc(vendor.group(1), (VENDOR_STEELSERIES,)):
                    continue
                product = _RULE_PRODUCT_RE.search(text)
                if product and not _matches_klc(product.group(1), product_ids):
                    continue
                limit = _RULE_INTERFACE_RE.search(text)
                if limit and int(limit.group(2), 16) == interface:
                    continue
                if not _RULE_GRANT_RE.search(text):
                    continue
                lines.append(text)
            if lines:
                found.append({"path": path, "lines": lines})
    return found


def broad_klc_rules(rules_dirs=None):
    """Rules that grant the KLC without limiting it to interface 00.

    That is OmasteelRGB's own rule before 0.1.1 and msi-perkeyrgb's
    99-msi-rgb.rules (MODE="0666"). Either one also opens interface 1, the
    keyboard's Consumer Control input."""
    return broad_rules(KLC_PRODUCT_IDS, KLC_CONTROL_INTERFACE, rules_dirs)


def broad_apex3_rules(rules_dirs=None):
    """Rules that grant the Apex 3 without limiting it to interface 03, and so
    also open the interfaces that carry its keystrokes. OpenRGB's packaged
    rule is one."""
    return broad_rules(APEX3_PRODUCT_IDS, APEX3_CONTROL_INTERFACE, rules_dirs)


def broad_apex3tkl_rules(rules_dirs=None):
    """The same for the Apex 3 TKL, whose lighting interface is 01."""
    return broad_rules(APEX3_TKL_PRODUCT_IDS, APEX3_TKL_CONTROL_INTERFACE, rules_dirs)


# The rule scan for each kind of keyboard, by name so a test can replace one.
_BROAD_RULES = {"klc": "broad_klc_rules", "apex3": "broad_apex3_rules",
                "apex3tkl": "broad_apex3tkl_rules"}


def _exposure(device, control_interface, rules):
    """Fill in what this user can open beyond the lighting interface, and
    which rule files explain it.

    Only the lighting node counts as access: it is the only node the bridge
    will open. Any other node of the keyboard this user can open is exposure,
    and udev does not take an ACL or a mode back when a rule is replaced, so
    it is checked on the node itself, not only in the rule files.

    The rule files are split in two. `fixable_rules` are the plugin's own and
    the one known legacy file: its setup commands replace or remove those.
    `foreign_rules` belong to something else; the panel shows them and never
    puts them in a command. `overexposed` is true only when the plugin's
    commands can do something about it."""
    device["accessible"] = any(
        n["accessible"] for n in device["nodes"] if n["interface"] == control_interface)
    control = [n["path"] for n in device["nodes"] if n["interface"] == control_interface]
    device["control_node"] = control[0] if len(control) == 1 else None
    device["exposed_nodes"] = [
        n["path"] for n in device["nodes"]
        if n["interface"] != control_interface and n["open_to_user"]]
    device["broad_rules"] = rules
    ours = LEGACY_RULE_FILES + OWN_RULE_FILES
    device["fixable_rules"] = [r["path"] for r in rules if r.get("path") in ours]
    device["foreign_rules"] = [r for r in rules if r.get("path") not in ours]
    device["overexposed"] = bool(
        device["fixable_rules"] or (device["exposed_nodes"] and not device["foreign_rules"]))


def scan():
    """Group SteelSeries hidraw nodes into devices. Read-only."""
    devices = {}
    for entry in _hidraw_nodes():
        if entry["vendor_id"] != VENDOR_STEELSERIES:
            continue
        product = entry["product_id"]

        zone_keyboard = apex3_hid.for_product(product)
        if product in KLC_PRODUCT_IDS:
            kind, backend, model = "klc", "klc_hid", KLC_PRODUCT_IDS[product]
        elif zone_keyboard is not None:
            kind, backend, model = zone_keyboard.kind, "apex3_hid", zone_keyboard.name
        elif product in APEX_PRODUCT_IDS:
            kind, backend, model = "apex", None, APEX_PRODUCT_IDS[product]
        else:
            kind, backend, model = "unknown", None, None

        # One entry per physical keyboard: two of the same model must not
        # have their nodes mixed.
        device = devices.setdefault((product, entry.get("usb") or ""), {
            "id": "%04x:%04x" % (entry["vendor_id"], product),
            "vendor_id": entry["vendor_id"],
            "product_id": product,
            "name": entry["hid_name"] or "SteelSeries device",
            "model": model,
            "kind": kind,
            "backend": backend,
            "driver": entry["driver"],
            "usb": entry.get("usb") or "",
            "nodes": [],
            "lights_known": False,
        })
        if zone_keyboard is not None:
            # What the panel needs to know about a zone keyboard: how many
            # bands, whether it can keep a look by itself, and whether this
            # plugin has ever been run against one.
            device.setdefault("zones", zone_keyboard.zones)
            device.setdefault("stores", zone_keyboard.stores)
            device.setdefault("tested", zone_keyboard.tested)
        interface = entry["interface"]
        if zone_keyboard is not None and interface == zone_keyboard.interface:
            # The interface number alone is not proof. A node that sits on
            # the lighting interface's number without the lighting descriptor
            # is not counted as the lighting interface, so it can never be
            # opened for writing, and the panel never asks for access to it.
            if not apex3_hid.is_lighting_descriptor(_descriptor(entry), zone_keyboard):
                interface = None
        device["nodes"].append({
            "path": entry["node"],
            "interface": interface,
            "accessible": _accessible(entry["node"]),
            "open_to_user": _node_open_to_user(entry["node"]),
        })

    out = []
    for device in devices.values():
        device["nodes"].sort(key=lambda n: n["path"])
        device["interfaces"] = len(device["nodes"])
        zone_keyboard = apex3_hid.KEYBOARDS.get(device["kind"])
        if device["kind"] == "klc":
            # Exposure here is what an older, broader rule left behind:
            # OmasteelRGB before 0.1.1, or msi-perkeyrgb.
            _exposure(device, KLC_CONTROL_INTERFACE, broad_klc_rules())
        elif zone_keyboard is not None:
            _exposure(device, zone_keyboard.interface, globals()[_BROAD_RULES[device["kind"]]]())
        else:
            device["accessible"] = any(n["accessible"] for n in device["nodes"])
        if zone_keyboard is not None and device["control_node"] is None:
            # A keyboard whose lighting interface does not carry the
            # descriptor this plugin knows. Nothing is sent, and the panel
            # does not ask for access to a node it could not identify.
            device["accessible"] = False
            device["status"] = "unsupported"
            device["hint"] = (
                "This %s does not show the lighting interface OmasteelRGB knows "
                "(a firmware difference?), so nothing is sent to it. Please open an issue."
                % zone_keyboard.name)
        elif (device["kind"] == "klc" or zone_keyboard is not None) and not device["accessible"]:
            device["status"] = "needs-access"
            device["hint"] = (
                "Install udev/70-steelseries-%s.rules, then "
                "udevadm control --reload && udevadm trigger --subsystem-match=hidraw --action=add"
                % device["kind"]
            )
        elif device["kind"] == "apex":
            device["status"] = "unsupported"
            device["hint"] = (
                "Detected, but OmasteelRGB does not drive this keyboard's lighting yet. "
                "It drives the MSI SteelSeries KLC deck, the Apex 3 and the Apex 3 TKL.")
        elif device["kind"] == "unknown":
            device["status"] = "unsupported"
            device["hint"] = "Unrecognised SteelSeries product id. A keymap contribution may be needed."
        else:
            device["status"] = "ready"
        out.append(device)

    out.sort(key=lambda d: (d["kind"] != "klc", d["product_id"]))
    return out


# -- machine identity ----------------------------------------------------------
#
# The KLC product id is shared across MSI designs, so the keyboard alone does
# not say which key layout it has. DMI does: product_name reads like
# "GS75 Stealth 8SF" or "Raider GE78HX 13VI". The family token (two letters,
# two digits) is what msi-perkeyrgb keymaps are keyed by.

DMI_DIR = "/sys/class/dmi/id"
MODEL_TOKEN_RE = re.compile(r"\b([A-Z]{2}\d{2})[A-Z]{0,2}\b")


def model_token(product_name):
    """'GS75 Stealth 8SF' -> 'GS75', 'Raider GE78HX 13VI' -> 'GE78', else None."""
    match = MODEL_TOKEN_RE.search(str(product_name or "").upper())
    return match.group(1) if match else None


def machine(dmi_dir=None):
    """Vendor, product, board and the model token, read-only from sysfs."""
    directory = dmi_dir or DMI_DIR
    vendor = _read(os.path.join(directory, "sys_vendor")).strip()
    product = _read(os.path.join(directory, "product_name")).strip()
    return {
        "vendor": vendor,
        "product": product,
        "board": _read(os.path.join(directory, "board_name")).strip(),
        "family": _read(os.path.join(directory, "product_family")).strip(),
        "msi": "micro-star" in vendor.lower() or vendor.strip().upper() == "MSI",
        "model": model_token(product),
    }
