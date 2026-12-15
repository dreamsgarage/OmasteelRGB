// Pure helpers for the keyboard lighting panel. No QML, no I/O.

var PALETTE = [
  { name: "Blue-violet", hex: "#4a5cff" },
  { name: "Red", hex: "#ff2a2a" },
  { name: "White", hex: "#ffffff" },
  { name: "Green", hex: "#2aff5a" },
  { name: "Cyan", hex: "#2ad8ff" },
  { name: "Magenta", hex: "#ff2ad8" },
  { name: "Amber", hex: "#ffb02a" },
  { name: "Off", hex: "#000000" }
]

var GROUP_LABELS = {
  enter_esc: "Esc + Enters",
  wasd: "WASD",
  arrows: "Arrows",
  nav: "Nav",
  numpad_ops: "Numpad ops",
  modifiers: "Modifiers",
  fn: "Fn",
  numpad: "Numpad",
  f_row: "F row",
  num_row: "Number row",
  characters: "Letters",
  power: "Power key",
  main: "Main keys",
  navigation: "Navigation"
}

function urlToPath(url) {
  var s = String(url || "")
  if (s.indexOf("file://") === 0) s = s.substring(7)
  try { s = decodeURIComponent(s) } catch (e) {}
  return s.replace(/\/+$/, "")
}

// "#4a5cff", "4a5cff" and Qt's "#ff4a5cff" all become "#4a5cff"; anything else "".
function normalizeHex(value) {
  var s = String(value || "").trim().toLowerCase()
  if (s.charAt(0) === "#") s = s.substring(1)
  if (s.length === 8) s = s.substring(2)
  if (!/^[0-9a-f]{6}$/.test(s)) return ""
  return "#" + s
}

function textOn(hex) {
  var h = normalizeHex(hex)
  if (!h) return "#ffffff"
  var r = parseInt(h.substring(1, 3), 16)
  var g = parseInt(h.substring(3, 5), 16)
  var b = parseInt(h.substring(5, 7), 16)
  var luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
  return luma > 140 ? "#000000" : "#ffffff"
}

function palette(accentHex) {
  var list = PALETTE.slice()
  var accent = normalizeHex(accentHex)
  if (accent) list.unshift({ name: "Theme accent", hex: accent })
  return list
}

function groupLabel(name) {
  var key = String(name || "")
  if (GROUP_LABELS[key]) return GROUP_LABELS[key]
  return key.replace(/_/g, " ").replace(/^\w/, function(c) { return c.toUpperCase() })
}

// A keyboard's name comes from the device itself, and anything can be plugged
// into a USB port claiming to be a SteelSeries keyboard. The name ends up in
// shell components whose text format this plugin does not control, so it is
// reduced to plain characters first: no markup can survive this.
function plainName(value) {
  return String(value || "").replace(/[^A-Za-z0-9 ._()+:-]/g, "").replace(/ +/g, " ").trim().substring(0, 60)
}

function deviceLabel(device) {
  if (!device) return "No SteelSeries keyboard"
  var name = plainName(device.name) || "SteelSeries keyboard"
  return name.replace(/^SteelSeries SteelSeries\b/, "SteelSeries")
}

// The short name on the keyboard switch, shown only with two keyboards.
function deviceShortLabel(device) {
  if (!device) return ""
  if (device.kind === "klc") return "Laptop deck"
  return plainName(device.model) || deviceLabel(device)
}

// The kinds the bridge can write to: the laptop deck and the zone keyboards.
var DRIVABLE_KINDS = ["klc", "apex3", "apex3tkl"]

function drivableKind(kind) {
  return DRIVABLE_KINDS.indexOf(String(kind || "")) >= 0
}

// True for a keyboard the bridge can write to.
function drivable(device) {
  return !!device && drivableKind(device.kind) && device.status !== "unsupported"
}

// How many zones a keyboard has; 0 for one that is lit key by key.
function zoneCount(device) {
  var n = device ? Math.floor(Number(device.zones)) : 0
  return isFinite(n) && n > 0 && n <= 32 ? n : 0
}

// "Zone 3" for 3; "" for anything that is not one of the keyboard's zones.
// `count` is how many it has, ten when not given.
function zoneName(number, count) {
  var limit = count === undefined || count === null ? 10 : Math.floor(Number(count))
  var n = Math.floor(Number(number))
  if (!isFinite(n) || !isFinite(limit) || n < 1 || n > limit || String(number).trim() === "") return ""
  return "Zone " + n
}

// "Zone 3: around F3 F4, 4 5 6, ..." from the layout's notes.
function zoneTooltip(notes, number, count) {
  var name = zoneName(number, count)
  if (!name) return ""
  var keys = notes && notes[name] ? String(notes[name]) : ""
  return keys ? name + ": around " + keys : name
}

function clamp(value, lo, hi) {
  var n = Number(value)
  if (!isFinite(n)) return lo
  return Math.max(lo, Math.min(hi, n))
}

function shellQuote(text) {
  return "'" + String(text).replace(/'/g, "'\\''") + "'"
}

// The udev rule each kind of keyboard needs, by its file name in udev/.
var RULE_FILES = {
  klc: "70-steelseries-klc.rules",
  apex3: "70-steelseries-apex3.rules",
  apex3tkl: "70-steelseries-apex3tkl.rules"
}

// The only files the setup commands delete: fixed, known names. A path found
// by scanning the rule folders never goes into a command, because a file that
// holds a matching line can hold rules for other devices too. Rule files that
// belong to something else are shown to the user instead (foreignRules).
//   99-msi-rgb.rules  msi-perkeyrgb's rule for the KLC, MODE="0666"
// The plugin's own rule files are replaced by `install`, never removed.
var LEGACY_RULES = {
  klc: ["/etc/udev/rules.d/99-msi-rgb.rules"],
  apex3: [],
  apex3tkl: []
}

function ruleKind(device) {
  var kind = device ? String(device.kind || "") : ""
  return RULE_FILES.hasOwnProperty(kind) ? kind : "klc"
}

// The one-time setup, which also narrows access left by an older rule:
// removes the known legacy rule, installs the current one, and takes back the
// ACL and mode an old rule left on the keyboard's other interfaces. udev never
// takes those back itself when a rule is replaced, so without the last step
// the nodes stay open until a reboot.
function accessCommands(pluginDir, device) {
  var kind = ruleKind(device)
  var rule = String(pluginDir || ".") + "/udev/" + RULE_FILES[kind]
  var parts = []
  var remove = LEGACY_RULES[kind]
  if (remove.length) parts.push("sudo rm -f " + remove.map(shellQuote).join(" "))
  parts.push("sudo install -m644 -o root -g root " + shellQuote(rule) + " /etc/udev/rules.d/")
  parts.push("sudo udevadm control --reload")
  parts.push("sudo udevadm trigger --subsystem-match=hidraw --action=add")
  var exposed = device && device.exposed_nodes ? device.exposed_nodes : []
  for (var j = 0; j < exposed.length; j++) {
    var node = shellQuote(exposed[j])
    parts.push("sudo setfacl -b " + node + " && sudo chmod 0600 " + node)
  }
  return parts.join(" && ")
}

// Rule files that open more than the lighting interface and are not the
// plugin's to change, as "path: the matching line" for the user to edit.
function foreignRules(device) {
  var rules = device && device.foreign_rules ? device.foreign_rules : []
  var out = []
  for (var i = 0; i < rules.length; i++) {
    var path = String(rules[i].path || "")
    if (!path) continue
    var lines = rules[i].lines || []
    out.push(lines.length ? path + ": " + String(lines[0]) + (lines.length > 1 ? " (and " + (lines.length - 1) + " more)" : "") : path)
  }
  return out
}

// The lighting node, for the verify line.
function controlNode(device) {
  if (device && device.control_node) return String(device.control_node)
  var nodes = device && device.nodes ? device.nodes : []
  for (var i = 0; i < nodes.length; i++) if (nodes[i].interface === 0) return String(nodes[i].path)
  return ""
}

// "getfacl -p /dev/hidraw0 /dev/hidraw1": what the user runs to see it.
function verifyCommand(device) {
  var nodes = device && device.nodes ? device.nodes : []
  if (!nodes.length) return ""
  return "getfacl -p " + nodes.map(function (n) { return shellQuote(n.path) }).join(" ")
}

// Key names matching what the user has typed so far, exact prefix matches
// first, then substring matches, canonical names before aliases. Empty input
// lists nothing: 130 chips is noise, not help.
function keySuggestions(typed, keyNames, aliasNames, limit) {
  var q = String(typed || "").trim().toLowerCase()
  if (!q) return []
  var names = (keyNames || []).concat(aliasNames || [])
  var prefix = [], inside = []
  for (var i = 0; i < names.length; i++) {
    var n = String(names[i])
    var l = n.toLowerCase()
    if (l === q) return [n]
    if (l.indexOf(q) === 0) prefix.push(n)
    else if (l.indexOf(q) >= 0) inside.push(n)
  }
  return prefix.concat(inside).slice(0, limit || 12)
}

function knownKey(typed, keyNames, aliasNames) {
  var q = String(typed || "").trim().toLowerCase()
  if (!q) return false
  var names = (keyNames || []).concat(aliasNames || [])
  for (var i = 0; i < names.length; i++) if (String(names[i]).toLowerCase() === q) return true
  return false
}

// "GS75 Stealth 8SF · GS75 map, detected" for the model line under the hero.
function modelLine(machine, info) {
  if (!info) return ""
  var product = machine && machine.product ? String(machine.product) : ""
  var how = info.source === "override" ? "chosen by you"
    : info.source === "dmi" ? (info.tested ? "detected, tested" : "detected, untested")
    : "layout unknown, using default"
  var map = String(info.selected || "") + " map"
  return (product ? product + " · " : "") + map + ", " + how
}
