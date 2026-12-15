"""SteelSeries Apex 3 zone RGB over hidraw: the Apex 3 and the Apex 3 TKL.

Both light vertical bands, left edge to right edge, and both take their
colours as one output report on a vendor-defined interface (usage page
0xFFC0) with no report number. They differ in everything else:

                    Apex 3                    Apex 3 TKL
    USB id          1038:161a                 1038:1622
    interface       3                         1
    output report   32 bytes                  64 bytes
    zones           10                        8
    colours         0B 00 <R G B> x10         21 FF <R G B> x8
    store           06 00 08, then 09 00      none: no onboard memory

hidraw wants the report number first, 0 for these interfaces, so a write is
one byte longer than the report.

The Apex 3 was validated on hardware (firmware 0.28, 2026-12-14): the colour
packet, the zone order, and the store pair surviving an unplug
(docs/v1.1-acceptance.md). Byte layout as described by OpenRGB's
SteelSeriesApexTZoneController (Edbgon, 2021) and MasterKeys'
docs/apex3-protocol.md.

The Apex 3 TKL is NOT validated on hardware: nobody working on this plugin
has one. Its packet is the one OpenRGB's SteelSeriesApex8ZoneController
(Chris M, Paul K. Gerke, 2022) and PCBscanner/RGB_controller describe, and its
interface and report sizes are the ones gorkemgun/apex-3-tkl records for
firmware 3.0.4. The panel says "untested" for it. It keeps no look: an unplug
or a resume brings its own rainbow back.

No code is taken from any of those projects. The keyboards never answer a
report, so the only check a write gets is its return value.

Brightness is deliberately not implemented: the keyboards' own keys do it
(SteelSeries key + F11/F12). Effects are not implemented either; only the
packets above can be built, and there is no way to hand this module raw
bytes. The vendor interface also takes configuration requests as feature
reports (key bindings, firmware); this module never sends a feature report.

Colours are sent live and, on the Apex 3, stored separately. Each store
writes the keyboard's flash memory, so the caller stores once after a burst
of edits, not per write.

Standard library only: os.open, os.write, fcntl.ioctl. The typing and media
interfaces are never opened.
"""

import array
import fcntl
import os
import struct
import time

VENDOR_ID = 0x1038
VENDOR_USAGE_PAGE = 0xFFC0
# Usage pages from here up are vendor-defined. A lighting interface has
# nothing else on it; an interface that also declares a keyboard, a mouse or
# media keys is never treated as one.
VENDOR_PAGES_START = 0xFF00


class Keyboard:
    """What differs between the zone keyboards this module drives."""

    def __init__(self, kind, name, product_ids, interface, payload_size, zones,
                 colors_head, store_heads, tested):
        self.kind = kind
        self.name = name
        self.product_ids = tuple(product_ids)
        # The lighting interface. The others carry keystrokes and media keys.
        self.interface = interface
        self.payload_size = payload_size
        self.report_size = payload_size + 1
        self.zones = zones
        self.colors_head = bytes(colors_head)
        # The reports that store the showing look, or () without onboard memory.
        self.store_heads = tuple(bytes(head) for head in store_heads)
        # False for a keyboard nobody has run this module against.
        self.tested = tested

    @property
    def stores(self):
        return bool(self.store_heads)

    def __repr__(self):
        return "<Keyboard %s: %d zones on interface %d>" % (self.kind, self.zones, self.interface)


APEX3 = Keyboard(
    kind="apex3", name="Apex 3", product_ids=(0x161A,), interface=3, payload_size=32, zones=10,
    colors_head=(0x0B, 0x00), store_heads=((0x06, 0x00, 0x08), (0x09, 0x00, 0x00)), tested=True)

APEX3_TKL = Keyboard(
    kind="apex3tkl", name="Apex 3 TKL", product_ids=(0x1622,), interface=1, payload_size=64, zones=8,
    colors_head=(0x21, 0xFF), store_heads=(), tested=False)

KEYBOARDS = {keyboard.kind: keyboard for keyboard in (APEX3, APEX3_TKL)}


def for_product(product_id):
    """The keyboard with this USB product id, or None."""
    for keyboard in KEYBOARDS.values():
        if product_id in keyboard.product_ids:
            return keyboard
    return None


# The Apex 3's own numbers, by the names 0.2.0 gave them.
PRODUCT_IDS = APEX3.product_ids
CONTROL_INTERFACE = APEX3.interface
ZONES = APEX3.zones
PAYLOAD_SIZE = APEX3.payload_size
REPORT_SIZE = APEX3.report_size

# Pause after every report. Twenty-one writes in a row were accepted at this
# pace on an Apex 3; it is a safe value, not a measured limit.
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

def _padded(head, keyboard):
    report = bytes([0x00]) + bytes(head)
    report += bytes(keyboard.report_size - len(report))
    if len(report) != keyboard.report_size:
        raise Apex3Error("built a %d-byte report, expected %d" % (len(report), keyboard.report_size))
    return report


def build_colors_report(zone_colors, keyboard=APEX3):
    """One report. zone_colors is one (r, g, b) per zone, zone 1 (leftmost) first."""
    zone_colors = list(zone_colors)
    if len(zone_colors) != keyboard.zones:
        raise Apex3Error("the %s has %d zones, got %d colours"
                         % (keyboard.name, keyboard.zones, len(zone_colors)))
    body = bytearray(keyboard.colors_head)
    for rgb in zone_colors:
        if len(rgb) != 3:
            raise Apex3Error("not a colour: %r" % (rgb,))
        for channel in rgb:
            if isinstance(channel, bool) or not isinstance(channel, int) or not 0 <= channel <= 255:
                raise Apex3Error("colour channel out of range: %r" % (rgb,))
        body += bytes(rgb)
    return _padded(body, keyboard)


def build_store_reports(keyboard=APEX3):
    """The reports that store the look the keyboard is showing; [] for a
    keyboard without onboard memory."""
    return [_padded(head, keyboard) for head in keyboard.store_heads]


# -- report descriptor --------------------------------------------------------

def describe(descriptor):
    """What a HID report descriptor declares.

    Returns {"usage_page": the first top-level usage page or None,
    "pages": the usage page of every top-level collection, "numbered": bool,
    "input": n, "output": n, "feature": n}, sizes in bytes for the largest
    report of each kind, without the report number."""
    data = bytes(descriptor or b"")
    usage_page = None
    pages = []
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
                if depth == 0:
                    pages.append(usage_page)
                depth += 1
            elif tag == 0xC:
                depth = max(0, depth - 1)
            elif tag in main_items:
                table = bits[main_items[tag]]
                table[report_id] = table.get(report_id, 0) + size * count
        i += 1 + length
    out = {"usage_page": pages[0] if pages else None, "pages": pages, "numbered": numbered}
    for name, table in bits.items():
        out[name] = (max(table.values()) + 7) // 8 if table else 0
    return out


def is_lighting_descriptor(descriptor, keyboard=APEX3):
    """True for the keyboard's lighting interface: the vendor usage page,
    nothing but vendor pages, an output report of the keyboard's size, and no
    report numbers."""
    info = describe(descriptor)
    return (info["usage_page"] == VENDOR_USAGE_PAGE
            and all(page is not None and page >= VENDOR_PAGES_START for page in info["pages"])
            and not info["numbered"]
            and info["output"] == keyboard.payload_size)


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
    """A zone keyboard's lighting interface, opened by its hidraw path.

    The path comes from sysfs (bridge/detect.py), where it was picked by USB
    id, interface number and report descriptor. That is not trusted on its
    own: a node number can be reused between the look-up and the open, so the
    open file is asked for its ids and its descriptor again, and nothing is
    sent unless both say "this keyboard's lighting interface".

    `io` and `sleep` exist for the tests; production callers leave them at
    their defaults."""

    def __init__(self, path, io=None, sleep=None, keyboard=APEX3):
        self._keyboard = keyboard
        rule = "udev/70-steelseries-%s.rules" % keyboard.kind
        if os.geteuid() == 0:
            raise Apex3Error("refusing to run as root - install the udev rule instead (%s)" % rule)
        if not path:
            raise Apex3Error(
                "the keyboard's lighting interface (interface %d) was not found; "
                "nothing was sent" % keyboard.interface)
        self._io = io or _HidrawIO
        self._sleep = sleep or time.sleep
        self._path = path
        self._fd = None
        try:
            fd = self._io.open(path)
        except PermissionError as exc:
            raise Apex3Error("%s is not open to you; install %s" % (path, rule)) from exc
        except OSError as exc:
            raise Apex3Error("cannot open %s: %s" % (path, exc.strerror or exc)) from exc
        try:
            self._verify(fd)
        except BaseException:
            self._io.close(fd)
            raise
        self._fd = fd

    def _verify(self, fd):
        keyboard = self._keyboard
        try:
            vendor, product = self._io.ids(fd)
            descriptor = self._io.descriptor(fd)
        except OSError as exc:
            raise Apex3Error(
                "cannot identify %s (%s); nothing was sent" % (self._path, exc.strerror or exc)) from exc
        if vendor != VENDOR_ID or product not in keyboard.product_ids:
            raise Apex3Error(
                "%s is %04x:%04x, not an %s; nothing was sent"
                % (self._path, vendor, product, keyboard.name))
        if not is_lighting_descriptor(descriptor, keyboard):
            raise Apex3Error(
                "%s is not the %s's lighting interface (its report descriptor does not "
                "declare usage page 0xFFC0 with a %d-byte output report); nothing was sent. "
                "If this is an %s, please open an issue with: %s"
                % (self._path, keyboard.name, keyboard.payload_size, keyboard.name,
                   bytes(descriptor).hex(" ")))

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
        """Show one colour per zone. Not stored: an unplug brings the
        keyboard's own look back. Returns the number of reports sent."""
        self._send(build_colors_report(zone_colors, self._keyboard), "colour")
        return 1

    def store(self):
        """Store the look the keyboard is showing in its onboard memory, so it
        comes back after an unplug. Returns the number of reports sent."""
        reports = build_store_reports(self._keyboard)
        if not reports:
            raise Apex3Error("the %s has no onboard memory; nothing was sent" % self._keyboard.name)
        for report in reports:
            self._send(report, "store")
        self._sleep(STORE_SETTLE)
        return len(reports)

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
