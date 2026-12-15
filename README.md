# OmasteelRGB

RGB for SteelSeries keyboards, from the Omarchy bar: the MSI laptop deck key by key, the Apex 3 in its ten
zones, and the Apex 3 TKL in its eight (untested).

![OmasteelRGB panel](preview.png)

Pick a target, pick a colour, apply. Targets are the whole board, a named group (arrows, WASD, F row,
numpad, modifiers and more) or a single key, and they stack: a base colour, groups over it, individual keys
over those. Each layer stays editable on its own, so "make the arrows red" later does not undo "make the
board blue". Colours are steady, many at once, and the controller keeps them in onboard memory after the
shell, the plugin or the machine is gone.

On a SteelSeries Apex 3 the targets are the board, three groups (main keys, navigation, numpad) and the ten
zones, picked from a strip that shows the keyboard's current colours.

Plugin id `steelseries.keyboard`. MIT licensed.

## Compatibility

Three keyboards are driven, one of them untested. Any other SteelSeries Apex keyboard is named in the panel
as "not supported yet".

| Keyboard | USB id | Lighting | Status |
|---|---|---|---|
| MSI laptop deck (SteelSeries KLC) | `1038:1122`, `1038:113a` | Per key | Tested on a GS75 Stealth 8SF; models below |
| SteelSeries Apex 3, full size | `1038:161a` | Ten zones | Tested on firmware 0.28 |
| SteelSeries Apex 3 TKL | `1038:1622` | Eight zones | **Untested.** Built from published descriptions; see below |

### MSI laptop deck

The plugin drives the internal SteelSeries KLC controller found in MSI per-key RGB laptops, USB
`1038:1122` and `1038:113a`. It reads the machine's DMI product name, picks the matching keymap and shows
the result at the top of the panel; you can override it there or with
`omarchy-shell steelseries.keyboard setModel GS66`.

| Keymap | Models | Status |
|---|---|---|
| GE63 family, 102 keys | GS75 | Tested with this plugin on a GS75 Stealth 8SF |
| | GE63, GE73, GE75, GS63, GS73, GX63, GT63, GL63 | Same table in msi-perkeyrgb, from user reports there; untested here |
| GS65, 104 keys | GS65 | Family table plus Home and End LEDs, from msi-perkeyrgb; untested here |
| GS66, 105 keys | GS66 | GS65 table plus the power-key LED, from the Bergmann89 fork; untested here |

Any other MSI laptop with the KLC gets the GE63 family table and a warning in the panel. If the keys light in
the right places on yours, open an issue and it joins the list; if not, a new `keymaps/*.json` that
`extends` one of these is the fix. Not supported: zone-based MSI keyboards (three zones, a different
controller).

### SteelSeries Apex 3

Ten zones, vertical bands from the left edge of the board to the right. One LED group lights each band and
the light spills onto its neighbours, so a zone is "around these keys", not an exact set. The groups are
Main keys (zones 1-7), Navigation (zone 8: the block from PrtSc to the arrows) and Numpad (zones 9-10).

The keyboard shows a colour the moment it is sent and forgets it at the next unplug unless it is stored. The
plugin stores the look in the keyboard a few seconds after your last change, so it comes back at boot and
on any other machine with nothing running. Storing replaces the look the keyboard held before.

**Profiles.** The keyboard holds several looks of its own, and the SteelSeries key with F9 (the key marked
P) steps through them. The plugin colours, and stores into, whichever one is active at that moment; the
others are left as they are. It cannot tell which profile is active. So after you press P the keyboard may
show a look the panel does not. To put the plugin's look on
the profile you are now on, middle-click the bar icon (restore); a few seconds later it is stored there,
replacing that profile's look. To leave that profile alone, press P until your look is back.

The keyboard's other keys are its own business and work without the plugin: the SteelSeries key with F10
(M) records a macro inside the keyboard, with F11 and F12 it dims and brightens, and the wheel and the
button under it are volume and play/pause (two presses next track, three previous).

### SteelSeries Apex 3 TKL (untested)

Nobody working on this plugin has an Apex 3 TKL. It is driven from what other projects publish about it:
the colour packet from [OpenRGB](https://gitlab.com/CalcProgrammer1/OpenRGB) and
[PCBscanner/RGB_controller](https://github.com/PCBscanner/RGB_controller), and the lighting interface and
its report sizes from [gorkemgun/apex-3-tkl](https://github.com/gorkemgun/apex-3-tkl). The panel says
"Untested" while one is connected. **If you have this keyboard, an issue saying whether the colours land
where they should is the most useful thing you can send.**

What is different from the full-size Apex 3:

- Eight zones. Which keys sit over which zone is not known here, so there are no groups and no key lists in
  the tooltips: the targets are the board and zones 1 to 8.
- **It keeps no look by itself.** It has no onboard memory for colours: after a restart, a replug or a
  resume its own rainbow is back. Nothing in the keyboard is ever replaced, so there is no confirmation
  before the first write. To get your look back, middle-click the bar icon, or run
  `omarchy-shell steelseries.keyboard restore`. The plugin does not send it by itself at login.
- Its lighting interface is USB interface `01`. Before the panel asks for access it reads that interface's
  report descriptor, which needs no privileges, and checks that it is vendor-only with a 64-byte output
  report. On a keyboard where it is anything else the panel says "not supported" and asks for nothing.

Not driven: the Apex 5, 7, 9, Pro and M750, which light each key and speak another protocol. The panel
names them and says so.

If you want one colour across the board with theme sync, the marketplace already lists
[Keyboard RGB](https://github.com/bruno-g-soares/omarchy-keyboard-rgb) for the same controller. OmasteelRGB
is for the many-colours case.

## Requirements

- Omarchy 4 (Quattro).
- Python 3. Nothing is downloaded at install or runtime.
- For the MSI laptop deck only, the `python-hidapi` package: `omarchy pkg add python-hidapi`. The Apex 3
  and the Apex 3 TKL need nothing beyond Python's standard library.

## Install

```bash
omarchy plugin add https://github.com/dreamsgarage/OmasteelRGB.git --enable
```

Then give your session user access to the keyboard's lighting node. This is the only privileged step; the
plugin itself never calls sudo or pkexec. The panel shows the exact commands for your keyboard, with a copy
button, while access is missing.

For the MSI laptop deck:

```bash
sudo rm -f /etc/udev/rules.d/99-msi-rgb.rules     # msi-perkeyrgb's world-writable rule, if present
sudo install -m644 -o root -g root ~/.config/omarchy/plugins/steelseries.keyboard/udev/70-steelseries-klc.rules /etc/udev/rules.d/
sudo udevadm control --reload
sudo udevadm trigger --subsystem-match=hidraw --action=add
```

For the Apex 3:

```bash
sudo install -m644 -o root -g root ~/.config/omarchy/plugins/steelseries.keyboard/udev/70-steelseries-apex3.rules /etc/udev/rules.d/
sudo udevadm control --reload
sudo udevadm trigger --subsystem-match=hidraw --action=add
```

For the Apex 3 TKL the file is `70-steelseries-apex3tkl.rules`, with the same three commands.

Each rule uses `TAG+="uaccess"` with `MODE="0660"`; the comments in the rule files explain why both matter.
Each grants only the keyboard's lighting interface: USB interface `00` on the laptop deck, `03` on the
Apex 3, `01` on the Apex 3 TKL. The laptop deck's other interface carries media and hotkey input. The Apex 3's other three carry
its keystrokes and media keys. They all stay root-only, and the plugin never opens them.

Check it with `getfacl -p /dev/hidraw*`: your user should appear on exactly one node of the keyboard, the
one whose `udevadm info` shows `ID_USB_INTERFACE_NUM=00` (laptop deck), `03` (Apex 3) or `01` (Apex 3 TKL).

The only file these commands ever delete is `99-msi-rgb.rules`, by its fixed name. If some other rule file
also opens more of the keyboard than its lighting interface (OpenRGB's packaged rule does, for the
Apex 3), the panel names the file and the line and leaves it alone: such a file can hold rules for other
devices, so removing the line is yours to do.

Updates: `omarchy plugin update steelseries.keyboard`.

### Upgrading from 0.1.0, or from msi-perkeyrgb

Those rules grant both of the keyboard's interfaces. Everything keeps working with them, so nothing forces
you to replace them. The panel checks for this and shows a **Narrow device access** card with the exact
commands for your machine. Copy them, run them, and press **Check again**; the card is replaced by a line
confirming that only the lighting controller is open to you. Besides replacing the rule, the commands
reset the other interface's node (`sudo setfacl -b /dev/hidrawN && sudo chmod 0600 /dev/hidrawN`),
because udev does not take back an ACL or a mode when a rule changes. A reboot does the same.

## Before your first write

Enabling the plugin sends nothing to the keyboard. Your keyboard is probably replaying a profile saved from
Windows in onboard memory, and Linux cannot read that profile back. The first colour you apply replaces it
for good. The panel says so and asks once before that write. If you want to keep the Windows look, note it
down or photograph it first; the shipped `gs75-photo` preset is a reconstruction of one such look.

The same goes for the Apex 3 and the look stored in its active profile, which out of the box is a moving
gradient. The plugin writes steady colours only, so once its look is stored there, a moving one can only be
brought back on that profile with SteelSeries GG on Windows. The keyboard's other profiles are not touched.

## Use

- Left-click the bar icon for the panel, right-click for lights off, middle-click to restore.
- In the panel: choose Board, a group, or Key… and type a key name (`Esc`, `KP_Enter`, `PrtSc`; suggestions
  appear as you type, case does not matter). Pick a swatch or enter a hex colour, then Apply.
- On an Apex 3: choose Board, a group, or click one of the ten segments of the strip (or press `1`-`9`,
  `0` for the tenth). The strip shows what the keyboard shows. A change appears at once and is saved in the
  keyboard five seconds after the last one, or when the panel closes.
- Presets load a whole map at once. Two ship for the GS75: the daily map and the photo fixture. Two ship for
  the Apex 3: "Blue-violet and red", the daily map on ten zones, and "Aurora", a gradient.
- With a laptop deck and an Apex 3 connected, two buttons at the top of the panel choose which one you are
  colouring. Each keeps its own look.
- The switch in the header turns the lights off and back on. Off is a stored blackout; on restores the
  last map this plugin wrote.
- Keys while the panel is open: `o` power, `r` restore, `p` photo preset, `b` board target, `e` edit a key,
  `Esc` close.
- Brightness is the keyboard's own job: the chassis `Fn` keys on the laptop, the SteelSeries key with F11
  and F12 on the Apex 3. The plugin does not scale colours.

Scripts and keybindings can use the IPC:

```
omarchy-shell steelseries.keyboard status
omarchy-shell steelseries.keyboard off | restore
omarchy-shell steelseries.keyboard preset gs75-custom
omarchy-shell steelseries.keyboard setBase "#4a5cff"
omarchy-shell steelseries.keyboard setGroup arrows "#ff2a2a"
omarchy-shell steelseries.keyboard setKey Esc "#ff2a2a"
omarchy-shell steelseries.keyboard setZone 3 "#ff2a2a"   # Apex 3: zones 1-10; TKL: 1-8; 1 at the left edge
omarchy-shell steelseries.keyboard preset apex3-daily
omarchy-shell steelseries.keyboard setGroup navigation "#ff2a2a"
omarchy-shell steelseries.keyboard device apex3      # with two keyboards: klc, apex3, apex3tkl or auto
omarchy-shell steelseries.keyboard setModel GS66     # or: auto
omarchy-shell steelseries.keyboard models
```

IPC writes skip the panel confirmation; a script is explicit.

## Safety

- On the laptop deck and the Apex 3, only packets validated on hardware are sent. On the laptop deck:
  steady colours (`0x0e`) and commit (`0x09`); its hardware effects (`0x0b`) are deliberately not
  implemented, because a malformed effect packet bricked a backlight in the upstream project. On the
  Apex 3: zone colours (`0x0b`) and the store pair (`0x06`, `0x09`).
- The Apex 3 TKL is the exception, and the panel says so: its one packet, zone colours (`0x21`), is the one
  OpenRGB has sent to that keyboard since 2022, but this plugin has not been run against one. Its rainbow
  (`0x22`) and brightness (`0x23`) packets are not implemented.
- For every keyboard: no effects, no brightness, no feature reports, and no way to hand a driver raw bytes.
- A zone keyboard's lighting interface is identified by USB id, interface number and report descriptor
  (vendor pages only, the expected output report size), and the open file is asked for its ids and
  descriptor again before anything is sent. The interfaces that carry keystrokes are never opened.
- Each store writes the Apex 3's flash memory, so a burst of changes costs one store, not one per change.
- Reports are paced the way msi-perkeyrgb does it, and every return value is checked, so a report the
  controller drops is an error in the panel rather than a half-lit board.
- The udev rule grants the active session user only, through `uaccess`. Nothing runs as root.
- State lives in `~/.local/state/omarchy/steelseries-keyboard/` (last written map per keyboard, model
  override, chosen keyboard). The plugin does not touch any other configuration.

## Remove

```bash
omarchy plugin remove steelseries.keyboard
```

That deletes the plugin folder and its bar entry. The keyboard keeps whatever map was last written, since the
controller stores it in onboard memory. Optional clean-up:

```bash
sudo rm -f /etc/udev/rules.d/70-steelseries-klc.rules /etc/udev/rules.d/70-steelseries-apex3.rules \
           /etc/udev/rules.d/70-steelseries-apex3tkl.rules                                              # the device rules
sudo udevadm control --reload
rm -rf ~/.local/state/omarchy/steelseries-keyboard                                       # saved maps and choices
```

## How it works

| Path | Role |
|---|---|
| `manifest.json` | Plugin manifest: `kinds: ["bar-widget"]`, entry point `Panel.qml` |
| `Panel.qml` | Bar icon and popup panel |
| `Service.qml` | Owns the bridge process; JSON lines over stdin/stdout, re-reads state after every write |
| `Model.js` | Pure helpers: hex validation, palette, labels, the udev install commands |
| `bridge/` | Python: device and machine detection, keymaps, colour model, the KLC and Apex 3 drivers, snapshot, JSON IPC |
| `keymaps/` | Per-model key names, X11 to HID translation and groups. Data, not code; a map can `extends` another |
| `layouts/` | The same for keyboards known by their USB id: the Apex 3's ten zones and three groups, the TKL's eight zones |
| `presets/` | Shipped colour maps, listed in the panel for the keyboard they belong to |
| `udev/` | The hidraw access rules, one per keyboard |
| `tests/` | `python3 -m pytest`; nothing here opens the keyboard |
| `docs/` | Spec, design, acceptance, implementation guide, publish guide |

The protocol is the one msi-perkeyrgb (MIT, Askannz) reverse-engineered: four 524-byte feature reports,
one per keyboard region, then a 64-byte commit. The packet builders are tested byte for byte against
upstream when it is installed. QML never touches HID; the Python bridge does, in a process the shell can
kill on its own.

The Apex 3 takes 32-byte reports on its vendor interface: `0B 00` and ten RGB triplets for the zones, then
`06 00 08` and `09` to store the look. The driver writes them to the hidraw node with the standard library
alone. The bytes are tested against the frames sent to the reference keyboard. The Apex 3 TKL takes one
64-byte report, `21 FF` and eight RGB triplets, and has nothing to store.

## Development

```bash
python3 -m pytest -q
rsync -a --delete --exclude .git --exclude '.venv*' --exclude .pytest_cache --exclude __pycache__ \
  ./ ~/.config/omarchy/plugins/steelseries.keyboard/
omarchy restart shell        # after changing a .qml file
```

The shell hot-reloads the plugin directory but keeps serving an already compiled `.qml`, so restart after
QML edits. `omarchy plugin validate` refuses any folder containing a symlink, which a Python virtualenv
has; validate a clean export (`git archive HEAD | tar -x -C /tmp/x`), not the working folder. Shell log:
`journalctl --user _COMM=quickshell`. Release and marketplace steps: [docs/Publish-Guide.md](docs/Publish-Guide.md).
Changes: [CHANGELOG.md](CHANGELOG.md).

## Credits and license

MIT, see [LICENSE](LICENSE). The KLC protocol, keymaps and packet layout come from
[msi-perkeyrgb](https://github.com/Askannz/msi-perkeyrgb) by Askannz (MIT); the GS66 table from the
[Bergmann89 fork](https://github.com/Bergmann89/msi-perkeyrgb). The Apex 3's packets are described by
[OpenRGB](https://gitlab.com/CalcProgrammer1/OpenRGB)'s SteelSeries Apex 3 controller (Edbgon) and by
[MasterKeys](https://github.com/I-MnM-I/MasterKeys) (MIT, imnmi), whose key-to-zone table the zone tooltips
follow. No code is taken from either; the driver was written from those descriptions and checked on a
keyboard. The Apex 3 TKL's packet is described by OpenRGB's eight-zone controller (Chris M, Paul K. Gerke)
and [PCBscanner/RGB_controller](https://github.com/PCBscanner/RGB_controller) (MIT); its interface and
report sizes by [gorkemgun/apex-3-tkl](https://github.com/gorkemgun/apex-3-tkl) (MIT).
