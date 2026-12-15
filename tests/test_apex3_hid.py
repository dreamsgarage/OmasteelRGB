"""The Apex 3 driver: packets byte for byte, and every way it must refuse.

Nothing here opens a device. The system calls are replaced by FakeIO, which
plays the part of an open hidraw node. The expected bytes are the ones sent
to a real Apex 3 (firmware 0.28) on 2026-12-14, docs/v1.1-acceptance.md.
"""

import pytest

from bridge import apex3_hid

# The four report descriptors of the reference keyboard, read from sysfs.
BOOT_KEYBOARD = bytes.fromhex(
    "05010906a101050719e029e71500250175019508810275089501810105071900"
    "2aff00150026ff0075089506810005081901290325017501950391029505910 1c0".replace(" ", ""))
SECOND_KEYBOARD = bytes.fromhex("05010906a1010507190 02aff00150026ff00750895208100c0".replace(" ", ""))
MEDIA = bytes.fromhex(
    "050c0901a1018501050c19002aff0f150026ff0f751095028100c005010902a1"
    "0185020901a100050919012908150025017501950881020501093009311580257f"
    "7508950281060938158025 7f750895018106c0c0".replace(" ", ""))
LIGHTING = bytes.fromhex(
    "06c0ff0901a10106c1ff150026ff00750809f09520810209f19520910209f29602 02b102c0".replace(" ", ""))
# Interface 1 of an Apex 3 TKL on firmware 3.0.4, as gorkemgun/apex-3-tkl
# (MIT) records it. Not read from a keyboard by this project.
TKL_LIGHTING = bytes.fromhex(
    "06 c0 ff 09 01 a1 01 06 c1 ff 15 00 26 ff 00 75 08 "
    "09 f0 95 40 81 02 09 f1 95 40 91 02 09 f2 96 00 01 b1 02 c0".replace(" ", ""))
TKL = apex3_hid.APEX3_TKL

RED, VIOLET = (0xFF, 0x2A, 0x2A), (0x4A, 0x5C, 0xFF)
DAILY = [RED] + [VIOLET] * 6 + [RED, VIOLET, RED]


class FakeIO:
    """An open hidraw node. Records what the driver does to it."""

    def __init__(self, vendor=0x1038, product=0x161A, descriptor=LIGHTING,
                 open_error=None, write_error=None, short=False):
        self.vendor, self.product, self.descriptor_bytes = vendor, product, descriptor
        self.open_error, self.write_error, self.short = open_error, write_error, short
        self.opened, self.closed, self.written = [], [], []

    def open(self, path):
        if self.open_error:
            raise self.open_error
        self.opened.append(path)
        return 7

    def close(self, fd):
        self.closed.append(fd)

    def write(self, fd, data):
        if self.write_error:
            raise self.write_error
        self.written.append(bytes(data))
        return len(data) - 1 if self.short else len(data)

    def ids(self, fd):
        return self.vendor, self.product

    def descriptor(self, fd):
        return self.descriptor_bytes


def device(io, sleeps=None):
    sleeps = [] if sleeps is None else sleeps
    return apex3_hid.Apex3Device("/dev/hidraw5", io=io, sleep=sleeps.append)


# -- packets ------------------------------------------------------------------

def test_colour_report_is_the_frame_validated_on_hardware():
    bands = [(255, 0, 0), (255, 127, 0), (255, 255, 0), (0, 255, 0), (0, 255, 255),
             (0, 0, 255), (128, 0, 255), (255, 0, 255), (255, 255, 255), (0, 0, 0)]
    assert apex3_hid.build_colors_report(bands).hex(" ") == (
        "00 0b 00 ff 00 00 ff 7f 00 ff ff 00 00 ff 00 00 ff ff 00 00 ff "
        "80 00 ff ff 00 ff ff ff ff 00 00 00")


def test_default_map_frame_is_the_one_stored_on_hardware():
    assert apex3_hid.build_colors_report(DAILY).hex(" ") == (
        "00 0b 00 ff 2a 2a 4a 5c ff 4a 5c ff 4a 5c ff 4a 5c ff 4a 5c ff "
        "4a 5c ff ff 2a 2a 4a 5c ff ff 2a 2a")


def test_colour_report_fills_the_output_report_exactly():
    report = apex3_hid.build_colors_report([(1, 2, 3)] * 10)
    assert len(report) == 33
    assert report[0] == 0x00, "hidraw report number: this interface is unnumbered"
    assert report[1:3] == bytes([0x0B, 0x00])
    assert report[3:] == bytes([1, 2, 3]) * 10


def test_store_reports_are_the_pair_validated_on_hardware():
    prepare, store = apex3_hid.build_store_reports()
    assert prepare == bytes([0x00, 0x06, 0x00, 0x08]) + bytes(29)
    assert store == bytes([0x00, 0x09, 0x00, 0x00]) + bytes(29)


@pytest.mark.parametrize("colors", [
    [],
    [(0, 0, 0)] * 9,
    [(0, 0, 0)] * 11,
    [(0, 0, 0)] * 9 + [(0, 0, 256)],
    [(0, 0, 0)] * 9 + [(-1, 0, 0)],
    [(0, 0, 0)] * 9 + [(0, 0)],
    [(0, 0, 0)] * 9 + [(0.5, 0, 0)],
    [(0, 0, 0)] * 9 + [(True, 0, 0)],
])
def test_bad_colour_lists_are_refused(colors):
    with pytest.raises(apex3_hid.Apex3Error):
        apex3_hid.build_colors_report(colors)


def test_only_colour_and_store_packets_can_be_built():
    """No brightness, no effects, no raw bytes: the opcodes this module can
    emit are the three validated on hardware."""
    opcodes = {apex3_hid.build_colors_report(DAILY)[1]}
    opcodes |= {report[1] for report in apex3_hid.build_store_reports()}
    assert opcodes == {0x0B, 0x06, 0x09}
    assert not hasattr(apex3_hid, "build_brightness_report")
    assert not hasattr(apex3_hid.Apex3Device, "send")


# -- report descriptor --------------------------------------------------------

def test_the_lighting_descriptor_is_read_correctly():
    assert apex3_hid.describe(LIGHTING) == {
        "usage_page": 0xFFC0, "pages": [0xFFC0], "numbered": False,
        "input": 32, "output": 32, "feature": 514}


def test_only_the_vendor_interface_is_the_lighting_interface():
    assert apex3_hid.is_lighting_descriptor(LIGHTING)
    for other in (BOOT_KEYBOARD, SECOND_KEYBOARD, MEDIA, b"", None):
        assert not apex3_hid.is_lighting_descriptor(other)


def test_typing_interfaces_are_recognised_as_such():
    assert apex3_hid.describe(BOOT_KEYBOARD)["usage_page"] == 0x01
    media = apex3_hid.describe(MEDIA)
    assert apex3_hid.describe(SECOND_KEYBOARD) == {
        "usage_page": 0x01, "pages": [0x01], "numbered": False, "input": 32, "output": 0, "feature": 0}
    assert media["pages"] == [0x0C, 0x01], "Consumer Control, then a mouse collection"
    assert media["usage_page"] == 0x0C and media["numbered"] is True


def test_a_vendor_page_with_another_report_size_is_not_ours():
    """The Apex 3 TKL also uses page 0xFFC0, with 64-byte reports and other
    packets. It must not pass for the ten-zone keyboard."""
    tkl_like = LIGHTING.replace(bytes.fromhex("09f19520"), bytes.fromhex("09f19540"))
    assert apex3_hid.describe(tkl_like)["output"] == 64
    assert not apex3_hid.is_lighting_descriptor(tkl_like)


def test_numbered_reports_are_not_ours():
    numbered = bytes.fromhex("06c0ff0901a1018501") + LIGHTING[7:]
    assert apex3_hid.describe(numbered)["numbered"] is True
    assert not apex3_hid.is_lighting_descriptor(numbered)


@pytest.mark.parametrize("junk", [b"\xfe", b"\xfe\x05", b"\x06", b"\x06\xc0", b"\xff" * 40, bytes(64)])
def test_a_malformed_descriptor_is_just_not_ours(junk):
    assert not apex3_hid.is_lighting_descriptor(junk)


# -- the device ---------------------------------------------------------------

def test_apply_sends_one_checked_paced_report():
    io, sleeps = FakeIO(), []
    with device(io, sleeps) as dev:
        assert dev.apply(DAILY) == 1
    assert io.opened == ["/dev/hidraw5"]
    assert io.written == [apex3_hid.build_colors_report(DAILY)]
    assert sleeps == [apex3_hid.REPORT_DELAY]
    assert io.closed == [7]


def test_store_sends_the_pair_in_order_then_lets_the_keyboard_settle():
    io, sleeps = FakeIO(), []
    with device(io, sleeps) as dev:
        assert dev.store() == 2
    assert io.written == apex3_hid.build_store_reports()
    assert sleeps == [apex3_hid.REPORT_DELAY, apex3_hid.REPORT_DELAY, apex3_hid.STORE_SETTLE]


def test_apply_does_not_store():
    io = FakeIO()
    with device(io) as dev:
        dev.apply(DAILY)
    assert all(report[1] == 0x0B for report in io.written)


@pytest.mark.parametrize("vendor, product", [(0x1038, 0x1622), (0x1038, 0x1122), (0x046D, 0x161A)])
def test_another_device_behind_the_path_gets_nothing(vendor, product):
    """The node number was reused between the look-up and the open."""
    io = FakeIO(vendor=vendor, product=product)
    with pytest.raises(apex3_hid.Apex3Error, match="nothing was sent"):
        device(io)
    assert io.written == [] and io.closed == [7]


@pytest.mark.parametrize("descriptor", [BOOT_KEYBOARD, SECOND_KEYBOARD, MEDIA, b""])
def test_a_typing_interface_behind_the_path_gets_nothing(descriptor):
    io = FakeIO(descriptor=descriptor)
    with pytest.raises(apex3_hid.Apex3Error, match="nothing was sent"):
        device(io)
    assert io.written == [] and io.closed == [7]


def test_an_unknown_descriptor_is_quoted_for_the_issue_report():
    io = FakeIO(descriptor=bytes.fromhex("06c0ff0901a101c0"))
    with pytest.raises(apex3_hid.Apex3Error, match="06 c0 ff 09 01 a1 01 c0"):
        device(io)


def test_ids_that_cannot_be_read_get_nothing():
    io = FakeIO()
    io.ids = lambda fd: (_ for _ in ()).throw(OSError(25, "Inappropriate ioctl for device"))
    with pytest.raises(apex3_hid.Apex3Error, match="cannot identify"):
        device(io)
    assert io.written == [] and io.closed == [7]


def test_a_short_write_is_an_error():
    io = FakeIO(short=True)
    with device(io) as dev:
        with pytest.raises(apex3_hid.Apex3Error, match="32 of 33"):
            dev.apply(DAILY)


def test_an_unplug_during_a_write_is_said_plainly():
    io = FakeIO(write_error=OSError(19, "No such device"))
    with device(io) as dev:
        with pytest.raises(apex3_hid.Apex3Error, match="unplugged"):
            dev.apply(DAILY)
    assert io.closed == [7]


def test_a_store_stops_at_the_first_refused_report():
    io = FakeIO(short=True)
    with device(io) as dev:
        with pytest.raises(apex3_hid.Apex3Error):
            dev.store()
    assert len(io.written) == 1


def test_a_locked_node_names_the_rule():
    io = FakeIO(open_error=PermissionError(13, "Permission denied"))
    with pytest.raises(apex3_hid.Apex3Error, match="70-steelseries-apex3.rules"):
        device(io)


def test_a_vanished_node_is_an_error_not_a_crash():
    io = FakeIO(open_error=FileNotFoundError(2, "No such file or directory"))
    with pytest.raises(apex3_hid.Apex3Error, match="cannot open"):
        device(io)


@pytest.mark.parametrize("path", [None, ""])
def test_no_lighting_node_means_nothing_is_opened(path):
    io = FakeIO()
    with pytest.raises(apex3_hid.Apex3Error, match="was not found"):
        apex3_hid.Apex3Device(path, io=io)
    assert io.opened == []


def test_refuses_to_run_as_root(monkeypatch):
    monkeypatch.setattr(apex3_hid.os, "geteuid", lambda: 0)
    io = FakeIO()
    with pytest.raises(apex3_hid.Apex3Error, match="root"):
        device(io)
    assert io.opened == []


def test_close_is_safe_to_repeat_and_a_closed_device_sends_nothing():
    io = FakeIO()
    dev = device(io)
    dev.close()
    dev.close()
    assert io.closed == [7]
    with pytest.raises(apex3_hid.Apex3Error, match="not open"):
        dev.apply(DAILY)
    assert io.written == []


# -- the Apex 3 TKL: eight zones, other packets, untested ---------------------

def test_the_two_keyboards_are_told_apart_by_product_id():
    assert apex3_hid.for_product(0x161A) is apex3_hid.APEX3
    assert apex3_hid.for_product(0x1622) is TKL
    assert apex3_hid.for_product(0x1612) is None, "an Apex 7 is neither"
    assert apex3_hid.APEX3.tested is True and TKL.tested is False
    assert apex3_hid.APEX3.stores is True and TKL.stores is False


def test_tkl_colour_report_is_the_published_one():
    """21 FF, eight RGB triplets, padded to the 64-byte output report: what
    OpenRGB's SteelSeriesApex8ZoneController and PCBscanner/RGB_controller send."""
    colors = [(0xFF, 0, 0)] * 2 + [(0, 0xFF, 0)] * 4 + [(0, 0, 0xFF)] * 2
    report = apex3_hid.build_colors_report(colors, TKL)
    assert len(report) == 65
    assert report[0] == 0x00, "hidraw report number: this interface is unnumbered"
    assert report[1:3] == bytes([0x21, 0xFF])
    assert report[3:27] == bytes([0xFF, 0, 0] * 2 + [0, 0xFF, 0] * 4 + [0, 0, 0xFF] * 2)
    assert report[27:] == bytes(38)


def test_tkl_takes_eight_colours_and_the_apex_3_ten():
    with pytest.raises(apex3_hid.Apex3Error, match="8 zones, got 10"):
        apex3_hid.build_colors_report([(0, 0, 0)] * 10, TKL)
    with pytest.raises(apex3_hid.Apex3Error, match="10 zones, got 8"):
        apex3_hid.build_colors_report([(0, 0, 0)] * 8)


def test_tkl_has_nothing_to_store():
    assert apex3_hid.build_store_reports(TKL) == []
    io = FakeIO(product=0x1622, descriptor=TKL_LIGHTING)
    with apex3_hid.Apex3Device("/dev/hidraw3", io=io, sleep=lambda s: None, keyboard=TKL) as dev:
        with pytest.raises(apex3_hid.Apex3Error, match="no onboard memory"):
            dev.store()
    assert io.written == []


def test_the_only_packets_the_module_can_build():
    """Three opcodes for the Apex 3, one for the TKL. The TKL's rainbow (22)
    and brightness (23) packets and every configuration request stay out."""
    heads = {apex3_hid.build_colors_report([(0, 0, 0)] * 10)[1]}
    heads |= {report[1] for report in apex3_hid.build_store_reports()}
    heads |= {apex3_hid.build_colors_report([(0, 0, 0)] * 8, TKL)[1]}
    assert heads == {0x0B, 0x06, 0x09, 0x21}


def test_each_keyboard_accepts_only_its_own_lighting_descriptor():
    assert apex3_hid.describe(TKL_LIGHTING) == {
        "usage_page": 0xFFC0, "pages": [0xFFC0], "numbered": False,
        "input": 64, "output": 64, "feature": 256}
    assert apex3_hid.is_lighting_descriptor(TKL_LIGHTING, TKL)
    assert not apex3_hid.is_lighting_descriptor(TKL_LIGHTING)
    assert not apex3_hid.is_lighting_descriptor(LIGHTING, TKL)


def test_an_interface_that_also_carries_input_is_never_a_lighting_interface():
    """A vendor collection followed by a keyboard or media collection: opening
    that node would mean opening keystrokes."""
    mixed = TKL_LIGHTING + bytes.fromhex("05010906a101c0")
    assert apex3_hid.describe(mixed)["pages"] == [0xFFC0, 0x01]
    assert not apex3_hid.is_lighting_descriptor(mixed, TKL)
    mixed = LIGHTING + bytes.fromhex("050c0901a101c0")
    assert not apex3_hid.is_lighting_descriptor(mixed)


def test_tkl_apply_sends_one_report_to_its_own_node():
    io, sleeps = FakeIO(product=0x1622, descriptor=TKL_LIGHTING), []
    with apex3_hid.Apex3Device("/dev/hidraw3", io=io, sleep=sleeps.append, keyboard=TKL) as dev:
        assert dev.apply([(1, 2, 3)] * 8) == 1
    assert io.written == [apex3_hid.build_colors_report([(1, 2, 3)] * 8, TKL)]
    assert sleeps == [apex3_hid.REPORT_DELAY]


@pytest.mark.parametrize("product, descriptor, keyboard", [
    (0x161A, LIGHTING, TKL),                 # an Apex 3 where a TKL was expected
    (0x1622, TKL_LIGHTING, apex3_hid.APEX3),  # and the other way round
    (0x1622, LIGHTING, TKL),                 # the right id with the wrong interface
    (0x1622, BOOT_KEYBOARD, TKL),
])
def test_a_mismatched_keyboard_gets_nothing(product, descriptor, keyboard):
    io = FakeIO(product=product, descriptor=descriptor)
    with pytest.raises(apex3_hid.Apex3Error, match="nothing was sent"):
        apex3_hid.Apex3Device("/dev/hidraw3", io=io, sleep=lambda s: None, keyboard=keyboard)
    assert io.written == [] and io.closed == [7]


def test_a_locked_tkl_names_its_own_rule():
    io = FakeIO(open_error=PermissionError(13, "Permission denied"))
    with pytest.raises(apex3_hid.Apex3Error, match="70-steelseries-apex3tkl.rules"):
        apex3_hid.Apex3Device("/dev/hidraw3", io=io, keyboard=TKL)
