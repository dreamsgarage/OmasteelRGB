# Changelog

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
