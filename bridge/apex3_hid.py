"""SteelSeries Apex 3 ten-zone RGB over hidraw.

The Apex 3 (USB 1038:161a) lights ten vertical bands, left edge to right edge.
It is a four-interface USB device; interface 3 (vendor usage page 0xFFC0) is
the lighting controller and takes 32-byte output reports with no report number:

    0B 00 <R G B> x10       colours of zones 1-10, shown at once, not stored
    06 00 08, then 09 00    store the current look in onboard memory

hidraw wants the report number first, 0 for this interface, so every write is
33 bytes.

Byte layout as described by OpenRGB's SteelSeriesApexTZoneController (Edbgon,
2021) and MasterKeys' docs/apex3-protocol.md; no code is taken from either.
Validated on an Apex 3 with firmware 0.28 on 2026-12-14: the colour packet,
the zone order, and the store pair surviving an unplug
(docs/v1.1-acceptance.md). The keyboard never answers a report, so the only
check a write gets is its return value.

Brightness (0A 00 <0-100>) is deliberately not implemented: the keyboard's own
keys do it (SteelSeries key + F11/F12). Effects are not implemented either;
only the packets above can be built, and there is no way to hand this module
raw bytes.

Colours are sent live and stored separately. Each store writes the keyboard's
flash memory, so the caller stores once after a burst of edits, not per write.

Standard library only: os.open, os.write, fcntl.ioctl. The typing and media
interfaces (0, 1 and 2) are never opened.
"""

import array
import fcntl
import os
import struct
import time

VENDOR_ID = 0x1038
PRODUCT_IDS = (0x161A,)
# The Apex 3's lighting interface. 0 and 1 carry keystrokes, 2 media keys.
CONTROL_INTERFACE = 3
VENDOR_USAGE_PAGE = 0xFFC0

ZONES = 10
PAYLOAD_SIZE = 32
REPORT_SIZE = PAYLOAD_SIZE + 1

OPCODE_COLORS = 0x0B
OPCODE_STORE_PREPARE = 0x06
OPCODE_STORE = 0x09

# Pause after every report. Twenty-one writes in a row were accepted at this
# pace on hardware; it is a safe value, not a measured limit.
REPORT_DELAY = 0.03
# What the keyboard gets to finish a store before anything else is sent.
STORE_SETTLE = 0.25

# linux/hidraw.h
HIDIOCGRDESCSIZE = 0x80044801
HIDIOCGRDESC = 0x90044802
HIDIOCGRAWINFO = 0x80084803
HID_MAX_DESCRIPTOR_SIZE = 4096


class Apex3Error(Exception):
    pass


# -- packets ------------------------------------------------------------------

def _padded(head):
    report = bytes(head) + bytes(REPORT_SIZE - len(head))
    if len(report) != REPORT_SIZE:
        raise Apex3Error("built a %d-byte report, expected %d" % (len(report), REPORT_SIZE))
    return report


def build_colors_report(zone_colors):
    """One 33-byte report. zone_colors is ten (r, g, b), zone 1 (leftmost) first."""
    zone_colors = list(zone_colors)
    if len(zone_colors) != ZONES:
        raise Apex3Error("the Apex 3 has %d zones, got %d colours" % (ZONES, len(zone_colors)))
    report = bytearray([0x00, OPCODE_COLORS, 0x00])
    for rgb in zone_colors:
        if len(rgb) != 3:
            raise Apex3Error("not a colour: %r" % (rgb,))
        for channel in rgb:
            if isinstance(channel, bool) or not isinstance(channel, int) or not 0 <= channel <= 255:
                raise Apex3Error("colour channel out of range: %r" % (rgb,))
        report += bytes(rgb)
    return _padded(report)


def build_store_reports():
    """The two reports that store the look the keyboard is showing."""
    return [_padded([0x00, OPCODE_STORE_PREPARE, 0x00, 0x08]),
            _padded([0x00, OPCODE_STORE, 0x00, 0x00])]


# -- report descriptor --------------------------------------------------------

def describe(descriptor):
    """What a HID report descriptor declares.

    Returns {"usage_page": the top-level usage page or None, "numbered": bool,
    "input": n, "output": n, "feature": n}, sizes in bytes for the largest
    report of each kind, without the report number."""
    data = bytes(descriptor or b"")
    usage_page = top_usage_page = None
    size = count = report_id = depth = 0
    numbered = False
    bits = {"input": {}, "output": {}, "feature": {}}
    main_items = {0x8: "input", 0x9: "output", 0xB: "feature"}
    i = 0
    while i < len(data):
        prefix = data[i]
        if prefix == 0xFE:                       # long item: skip it
            if i + 1 >= len(data):
                break
            i += 3 + data[i + 1]
            continue
        length = (0, 1, 2, 4)[prefix & 3]
        value = int.from_bytes(data[i + 1:i + 1 + length], "little")
        kind, tag = (prefix >> 2) & 3, prefix >> 4
        if kind == 1:                            # global item
            if tag == 0x0:
                usage_page = value
            elif tag == 0x7:
                size = value
            elif tag == 0x8:
                report_id, numbered = value, True
            elif tag == 0x9:
                count = value
        elif kind == 0:                          # main item
            if tag == 0xA:                       # collection
                if depth == 0 and top_usage_page is None:
                    top_usage_page = usage_page
                depth += 1
            elif tag == 0xC:
                depth = max(0, depth - 1)
            elif tag in main_items:
                table = bits[main_items[tag]]
                table[report_id] = table.get(report_id, 0) + size * count
        i += 1 + length
    out = {"usage_page": top_usage_page, "numbered": numbered}
    for name, table in bits.items():
        out[name] = (max(table.values()) + 7) // 8 if table else 0
    return out


def is_lighting_descriptor(descriptor):
    """True for the Apex 3's lighting interface: the vendor usage page, a
    32-byte output report, no report numbers."""
    info = describe(descriptor)
    return (info["usage_page"] == VENDOR_USAGE_PAGE and not info["numbered"]
            and info["output"] == PAYLOAD_SIZE)


# -- the device ---------------------------------------------------------------

class _HidrawIO:
    """The system calls, in one place so the tests can stand in for them."""

    @staticmethod
    def open(path):
        return os.open(path, os.O_RDWR)

    @staticmethod
    def close(fd):
        os.close(fd)

    @staticmethod
    def write(fd, data):
        return os.write(fd, data)

    @staticmethod
    def ids(fd):
        """(vendor, product) of the open node."""
        raw = fcntl.ioctl(fd, HIDIOCGRAWINFO, bytes(8))
        _bus, vendor, product = struct.unpack("=Ihh", raw)
        return vendor & 0xFFFF, product & 0xFFFF

    @staticmethod
    def descriptor(fd):
        """The report descriptor of the open node."""
        size = array.array("i", [0])
        fcntl.ioctl(fd, HIDIOCGRDESCSIZE, size, True)
        length = max(0, min(size[0], HID_MAX_DESCRIPTOR_SIZE))
        buf = bytearray(struct.pack("=I", length) + bytes(HID_MAX_DESCRIPTOR_SIZE))
        fcntl.ioctl(fd, HIDIOCGRDESC, buf, True)
        return bytes(buf[4:4 + length])


class Apex3Device:
    """The Apex 3's lighting interface, opened by its hidraw path.

    The path comes from sysfs (bridge/detect.py), where it was picked by USB
    id, interface number and report descriptor. That is not trusted on its
    own: a node number can be reused between the look-up and the open, so the
    open file is asked for its ids and its descriptor again, and nothing is
    sent unless both say "the Apex 3's lighting interface".

    `io` and `sleep` exist for the tests; production callers leave them at
    their defaults."""

    def __init__(self, path, io=None, sleep=None):
        if os.geteuid() == 0:
            raise Apex3Error(
                "refusing to run as root - install the udev rule instead "
                "(udev/70-steelseries-apex3.rules)")
        if not path:
            raise Apex3Error(
                "the keyboard's lighting interface (interface %d) was not found; "
                "nothing was sent" % CONTROL_INTERFACE)
        self._io = io or _HidrawIO
        self._sleep = sleep or time.sleep
        self._path = path
        self._fd = None
        try:
            fd = self._io.open(path)
        except PermissionError as exc:
            raise Apex3Error(
                "%s is not open to you; install udev/70-steelseries-apex3.rules" % path) from exc
        except OSError as exc:
            raise Apex3Error("cannot open %s: %s" % (path, exc.strerror or exc)) from exc
        try:
            self._verify(fd)
        except BaseException:
            self._io.close(fd)
            raise
        self._fd = fd

    def _verify(self, fd):
        try:
            vendor, product = self._io.ids(fd)
            descriptor = self._io.descriptor(fd)
        except OSError as exc:
            raise Apex3Error(
                "cannot identify %s (%s); nothing was sent" % (self._path, exc.strerror or exc)) from exc
        if vendor != VENDOR_ID or product not in PRODUCT_IDS:
            raise Apex3Error(
                "%s is %04x:%04x, not an Apex 3; nothing was sent" % (self._path, vendor, product))
        if not is_lighting_descriptor(descriptor):
            raise Apex3Error(
                "%s is not the Apex 3's lighting interface (its report descriptor does not "
                "declare usage page 0xFFC0 with a 32-byte output report); nothing was sent. "
                "If this is an Apex 3, please open an issue with: %s"
                % (self._path, bytes(descriptor).hex(" ")))

    def _send(self, report, label):
        if self._fd is None:
            raise Apex3Error("the keyboard is not open")
        try:
            written = self._io.write(self._fd, report)
        except OSError as exc:
            raise Apex3Error(
                "the keyboard did not take the %s report (%s). Was it unplugged?"
                % (label, exc.strerror or exc)) from exc
        self._sleep(REPORT_DELAY)
        if written != len(report):
            raise Apex3Error(
                "the keyboard did not take the %s report (%r of %d bytes written)"
                % (label, written, len(report)))

    def apply(self, zone_colors):
        """Show ten colours. Not stored: an unplug brings the stored look back.
        Returns the number of reports sent."""
        self._send(build_colors_report(zone_colors), "colour")
        return 1

    def store(self):
        """Store the look the keyboard is showing in its onboard memory, so it
        comes back after an unplug. Returns the number of reports sent."""
        prepare, store = build_store_reports()
        self._send(prepare, "store")
        self._send(store, "store")
        self._sleep(STORE_SETTLE)
        return 2

    def close(self):
        if self._fd is not None:
            try:
                self._io.close(self._fd)
            except OSError:  # pragma: no cover - best effort
                pass
            self._fd = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False
