### Repository URL
https://github.com/dreamsgarage/OmasteelRGB
### Category
Hardware
### Tags
bar, quickshell
### Suggest a missing tag
keyboard
### Maintainer notes
Steady RGB for two SteelSeries keyboards. The internal MSI SteelSeries KLC controller (USB 1038:1122 and 1038:113a), per key, tested on a GS75 Stealth 8SF; keymaps for the GE63 family, GS65 and GS66, chosen from the DMI product name with a panel override. The SteelSeries Apex 3 (USB 1038:161a), ten zones, tested on firmware 0.28. Python 3; the Arch python-hidapi package is needed for the KLC only, and the Apex 3 driver uses the standard library alone. Nothing is downloaded at install or runtime. No sudo or pkexec is required at runtime. The one privileged step is installing the bundled udev rule for the connected keyboard (uaccess, MODE 0660, lighting interface only: 00 on the KLC, 03 on the Apex 3), which the panel prints and the user runs by hand. Those commands delete one file by its fixed name (msi-perkeyrgb's 99-msi-rgb.rules) and never a path found by scanning; other rule files that open more of the keyboard are shown for manual editing. Only packets validated on hardware are sent: on the KLC the steady-colour (0x0e) and commit (0x09) packets, on the Apex 3 the zone-colour (0x0b) and store (0x06, 0x09) packets. Hardware-effect packets are not implemented. The Apex 3's typing interfaces are never opened, and its lighting interface is identified by USB id, interface number and report descriptor, checked again on the open file. The first write replaces the look the keyboard holds in onboard memory, which Linux cannot read back; the panel says so and asks once before that write.
### Submission checklist
- [x] The repository is public and contains installation and removal instructions.
- [x] I have documented the plugin license and any external dependencies.
- [x] I confirm that I own or have permission to submit this plugin and its preview assets.
- [x] The plugin does not overwrite user configuration without explicit consent.
- [x] I understand that approval is for listing and is not a security review.
