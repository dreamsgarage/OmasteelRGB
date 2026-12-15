# Changelog

## 0.3.1 — 2026-12-15

Words only: what the Apex 3's profile key means for the plugin.

- The Apex 3 holds several looks of its own, and the SteelSeries key with F9 steps through them. The plugin
  colours and stores into the one that is active; the others are left as they are. It cannot tell which is
  active, so after a switch the keyboard may show a look the panel does not. The README says so, with what
  to do about it, and the confirmation before the first write now says "the keyboard's active profile".
  Seen on the reference keyboard: after the plugin's look was stored, the profile key still brought up
  other looks.
- The README names the keyboard's own keys the plugin does not manage: macro recording, brightness, and the
  volume wheel with its media button.

No change to what is sent to any keyboard.

## 0.3.0 — 2026-12-15

The SteelSeries Apex 3 TKL, untested.

- **The Apex 3 TKL is driven** (USB `1038:1622`, eight zones), from what OpenRGB, PCBscanner/RGB_controller
  and gorkemgun/apex-3-tkl publish about it. Nobody working on the plugin has one, so the panel says
  "Untested" while it is connected and the README asks owners for a report. Targets are the board and
  zones 1 to 8; one preset ships. There are no groups and no key lists, because which keys sit over which
  zone is not known here.
- The TKL keeps no look by itself: an unplug, a restart or a resume brings its own rainbow back. Nothing in
  it is ever replaced, so the first write does not ask for confirmation, and nothing is stored. Restore
  with a middle click on the bar icon or `omarchy-shell steelseries.keyboard restore`. The plugin still
  sends nothing by itself at login.
- Its rule, `udev/70-steelseries-apex3tkl.rules`, opens interface `01` only. The panel asks for access only
  after reading that interface's report descriptor, which needs no privileges, and finding a vendor-only
  interface with a 64-byte output report. Otherwise it says "not supported" and asks for nothing.
- A zone keyboard's lighting interface must now carry vendor usage pages only. An interface that also
  declares a keyboard, a mouse or media keys is never treated as a lighting interface, for either Apex 3.
- The driver is one table of what differs between the two keyboards (ids, interface, report size, zone
  count, colour packet, store reports), so the Apex 3's path is the code that was validated on hardware.
  Checked again on the reference Apex 3 after the change.
- `setZone` over IPC follows the keyboard's own zone count. `status` gains `zones` and `untested`.
- 64 tests are new; 378 pass.

Not in this release: groups and key lists for the TKL (they need a report from someone with the keyboard),
re-sending the TKL's look by itself after a restart or replug, its rainbow and brightness packets.

## 0.2.0 — 2026-12-14

The SteelSeries Apex 3, and the open point from the marketplace review of 0.1.2.

- **The Apex 3 is driven** (USB `1038:161a`, full size, ten zones). Targets are the board, three groups (main
  keys, navigation, numpad) and the ten zones, picked from a strip in the panel that shows the keyboard's
  current colours, or with `1`-`9` and `0`. Two presets ship. Lights off, restore, the one-time confirmation
  before the first write and the IPC work as on the laptop deck; `setZone` is new.
- A change shows at once and is stored in the keyboard five seconds after the last one, or when the panel
  closes. Each store writes the keyboard's flash memory, so a burst of edits costs one store. The stored
  look survives an unplug with nothing running.
- The Apex 3 path needs no extra package: the driver writes the hidraw node with Python's standard library.
  `python-hidapi` stays a requirement for the laptop deck only.
- Its udev rule, `udev/70-steelseries-apex3.rules`, opens interface `03`, the lighting controller, and
  nothing else. The three interfaces that carry keystrokes and media keys stay root-only and are never
  opened. Before sending anything the driver asks the open file for its USB ids and report descriptor and
  checks them against the lighting interface.
- **Fixed: "No SteelSeries keyboard" with one plugged in.** The bridge found Apex keyboards and the panel
  discarded them. Any known SteelSeries keyboard is now named. Those that are not driven (the Apex 3 TKL, the
  Apex 5, 7, 9, Pro and M750) say "Not supported yet" instead of pointing at an OpenRGB backend that never
  existed.
- **From the review of 0.1.2: the setup commands no longer delete rule files found by scanning.** They
  remove one file by its fixed name, msi-perkeyrgb's `99-msi-rgb.rules`, and replace the plugin's own rule.
  Any other rule file that opens more of the keyboard than its lighting interface is shown in the panel,
  path and line, for you to edit: such a file can hold rules for other devices. The scan now also reads
  `/usr/lib/udev/rules.d` and `/run/udev/rules.d`, so a packaged rule (OpenRGB's, for the Apex 3) is named
  too. The "Narrow device access" card appears only when the plugin's commands can fix the exposure.
- With a laptop deck and an Apex 3 connected, two buttons choose which one the panel and the IPC drive
  (`device klc`, `device apex3`, `device auto`). Each keyboard has its own stored look, so one keyboard's map
  is never sent to the other.
- `status` over IPC gains `id`, `kind`, `supported` and `unsaved`.
- **Fixed: the "Theme accent" swatch never appeared.** The panel read the theme through a bare `Color`,
  which in that file is Qt Quick's own colour helper, not the shell's theme. It now reads `Commons.Color`, as
  the first-party panels do, and `omarchy agent look plugin` loads the widget without warnings.
- A keyboard's name comes from the USB device itself, so it is reduced to plain characters before it is
  shown.
- The laptop-deck driver, `bridge/klc_hid.py`, is unchanged, and the 155 tests of 0.1.2 pass without edits.
  159 tests are new.

Not in this release: a brightness slider (the Apex 3's own keys do it: SteelSeries key with F11 and F12),
animated effects, the Apex 3 TKL and the per-key Apex keyboards, noticing a keyboard the moment it is plugged
in (the panel reads the device list when it opens).

Not tested on hardware for this release: the laptop deck. The reference machine for 0.2.0 has no KLC; that
side rests on the unchanged driver and the existing tests.

## 0.1.2 — 2026-12-06

From the marketplace review of 0.1.1.

- Upgrading no longer leaves the broader access in place. Before 0.1.1 the udev rule granted both of the
  KLC's interfaces, and msi-perkeyrgb's `99-msi-rgb.rules` does the same. With such a rule installed the
  plugin worked, so the setup card never appeared. The bridge now counts only interface `00` as access, and
  flags any other KLC node the user can still open and any rule in `/etc/udev/rules.d` that grants the KLC
  without the interface limit. The panel then shows a "Narrow device access" card: the commands remove the
  broad rules, install the current one, and take back the ACL and mode left on the other node (udev never
  takes those back itself). "Check again" verifies the result. Lighting keeps working meanwhile.
- The bridge opens the controller only after hidapi positively names interface `00` of `1038:1122` or
  `1038:113a`. The fallback to opening by vendor and product id is gone: if interface `00` cannot be
  identified, nothing is sent and the error says so.

## 0.1.1 — 2026-11-15

- The udev rule grants only the KLC's vendor interface (USB interface `00`, the one that takes the colour
  reports). Interface `01` is a Consumer Control input the plugin never touches and now stays root-only.
  Reinstall the rule (the panel's copy button) to pick this up.
- The bridge opens that interface by path rather than by vendor:product, so hidapi's enumeration order
  cannot hand it the wrong node.
- Malformed requests and hand-edited state files get an error response instead of taking the bridge and
  every queued request down. List-form colours must be integers.
- The install command shown in the panel quotes the plugin path safely.

## 0.1.0 — unreleased

First release. Everything below was exercised on an MSI GS75 Stealth 8SF (SteelSeries KLC, USB `1038:1122`)
running Omarchy 4.0.4.

- Bar widget and panel: base colour, eleven named groups, single keys, a swatch palette and a hex field,
  presets, lights off and restore, a one-time confirmation before the first write.
- Layered colour model: base fill, groups (smallest wins where they overlap), per-key overrides. A group edit
  removes the per-key overrides and nested groups it covers so the edit is always visible.
- Keymaps for every MSI model the msi-perkeyrgb ecosystem knows: the GE63 family (GE63, GE73, GE75, GS63,
  GS73, GS75, GX63, GT63, GL63), GS65 (Home and End LEDs) and GS66 (power-key LED). Keymaps can extend one
  another.
- Model detection from the DMI product name, with a panel picker and an IPC override that persists.
- HID driver paced like upstream (10 ms per report, 250 ms after a commit) with every return value checked,
  so a dropped region packet is an error instead of a silently half-lit board.
- Only the steady-colour and commit packets are sent. Hardware effects are deliberately not implemented.
- IPC: `status`, `off`, `restore`, `preset`, `setBase`, `setGroup`, `setKey`, `setModel`, `models`.
- udev rule with `uaccess` so the runtime never needs sudo or pkexec.

Not in this release: theme sync, animated effects, external SteelSeries Apex keyboards (detected, not
driven), software brightness (removed; the chassis `Fn` keys dim in firmware).
