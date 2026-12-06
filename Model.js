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
  power: "Power key"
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

function deviceLabel(device) {
  if (!device) return "No SteelSeries keyboard"
  var name = String(device.name || "SteelSeries keyboard")
  return name.replace(/^SteelSeries SteelSeries\b/, "SteelSeries")
}

function clamp(value, lo, hi) {
  var n = Number(value)
  if (!isFinite(n)) return lo
  return Math.max(lo, Math.min(hi, n))
}

function shellQuote(text) {
  return "'" + String(text).replace(/'/g, "'\\''") + "'"
}

// The one-time setup, which also narrows access left by an older rule:
// removes any rule that grants the KLC without limiting it to interface 00
// (OmasteelRGB before 0.1.1, msi-perkeyrgb's 99-msi-rgb.rules), installs the
// current rule, and takes back the ACL and mode an old rule left on the
// keyboard's other interface. udev never takes those back itself when a rule
// is replaced, so without the last step the node stays open until a reboot.
function accessCommands(pluginDir, device) {
  var rule = String(pluginDir || ".") + "/udev/70-steelseries-klc.rules"
  var remove = ["/etc/udev/rules.d/99-msi-rgb.rules"]
  var broad = device && device.broad_rules ? device.broad_rules : []
  for (var i = 0; i < broad.length; i++) {
    var path = String(broad[i].path || "")
    if (path && remove.indexOf(path) < 0) remove.push(path)
  }
  var parts = [
    "sudo rm -f " + remove.map(shellQuote).join(" "),
    "sudo install -m644 -o root -g root " + shellQuote(rule) + " /etc/udev/rules.d/",
    "sudo udevadm control --reload",
    "sudo udevadm trigger --subsystem-match=hidraw --action=add"
  ]
  var exposed = device && device.exposed_nodes ? device.exposed_nodes : []
  for (var j = 0; j < exposed.length; j++) {
    var node = shellQuote(exposed[j])
    parts.push("sudo setfacl -b " + node + " && sudo chmod 0600 " + node)
  }
  return parts.join(" && ")
}

// The lighting node (interface 00), for the verify line.
function controlNode(device) {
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
