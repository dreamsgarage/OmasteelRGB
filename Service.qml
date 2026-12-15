import QtQuick
import Quickshell
import Quickshell.Io
import "Model.js" as Model

// Owns the Python bridge. QML never touches HID: every read and write goes
// through one long-lived process speaking JSON lines, and state is re-read
// after each write so the panel shows what the bridge stored, not what the
// UI hoped.
Item {
  id: root

  readonly property string pluginDir: Model.urlToPath(Qt.resolvedUrl("."))
  readonly property string bridgePath: pluginDir + "/bridge/steelseries_bridge.py"
  readonly property bool bridgeRunning: bridge.running

  property var devices: []
  // The keyboard the panel shows: the active one the bridge writes to, or,
  // when there is none, a SteelSeries keyboard that is known but not driven,
  // so the panel can name it instead of claiming there is no keyboard.
  property var device: null
  // Every keyboard the bridge can write to. More than one shows the switch.
  property var drivable: []
  readonly property bool hasDevice: device !== null
  readonly property string kind: device ? String(device.kind || "") : ""
  readonly property bool supported: Model.drivable(device)
  // Vertical bands instead of keys: ten on the Apex 3, eight on the TKL.
  readonly property int zoneCount: supported ? Model.zoneCount(device) : 0
  readonly property bool zoned: zoneCount > 0
  // The keyboard keeps a look by itself once it is written (laptop deck) or
  // stored (Apex 3). The Apex 3 TKL does not: an unplug or a resume brings
  // its own rainbow back, and nothing in it is ever replaced.
  readonly property bool keepsLook: supported && (!zoned || device.stores === true)
  // Stores separately from showing: the Apex 3.
  readonly property bool stores: zoned && device.stores === true
  // Built from published descriptions; never run against this keyboard.
  readonly property bool untested: supported && device.tested === false
  readonly property bool accessible: supported && device.accessible === true
  readonly property bool needsAccess: supported && device.status === "needs-access"
  // An older, broader rule still lets this user open more than the lighting
  // interface (see bridge/detect.py), and the plugin's commands can fix it.
  // Lighting keeps working; the panel asks to narrow it.
  readonly property bool overexposed: supported && device.overexposed === true
  readonly property var exposedNodes: device && device.exposed_nodes ? device.exposed_nodes : []
  // Rule files of other software that open more than the lighting interface.
  // Shown, never touched.
  readonly property var foreignRules: supported ? Model.foreignRules(device) : []
  readonly property string deviceName: Model.deviceLabel(device)
  readonly property string deviceHint: device && device.hint ? String(device.hint) : ""

  property bool hasSnapshot: false
  property var profile: null
  property string snapshotMessage: ""
  // The preset a first group/key edit fills the rest of the board
  // with, as {id, name}, or null when no preset is flagged default.
  property var startingFrom: null
  readonly property string baseColor: profile && profile.base ? String(profile.base) : ""
  // On a zone keyboard, the colours the stored profile resolves to, one per zone.
  property var resolved: []
  // The controller cannot be read back. The board boots lit, and only an
  // `off` this plugin sent turns this false. Kept per keyboard.
  property var _lightsOff: ({})
  readonly property bool lightsOn: !(device && _lightsOff[String(device.id)] === true)

  // Which keymap the bridge chose for this machine, and the machine itself.
  // Only the laptop deck has a model; for a USB keyboard these stay empty.
  property var modelInfo: null
  property var machine: null
  property string modelMessage: ""
  property var models: []
  readonly property string modelLine: Model.modelLine(machine, modelInfo)
  readonly property bool modelKnown: !!modelInfo && modelInfo.known === true
  readonly property bool modelOverridden: !!modelInfo && modelInfo.source === "override"
  readonly property string selectedModel: modelInfo ? String(modelInfo.selected || "") : ""

  property var groups: ({})
  property var groupNames: []
  property var keyNames: []
  property var aliasNames: []
  property var notes: ({})
  property var presets: []

  property bool busy: false
  property string lastError: ""
  property string actionStatus: ""

  property var _pending: ({})
  property var _queue: []
  property int _serial: 0
  property bool _ready: false
  property string _stderr: ""
  // A zone keyboard shows a colour at once and stores it separately. Each
  // store writes the keyboard's flash memory, so one is sent after a burst of
  // edits, not per edit.
  property bool _storePending: false
  // True between a change on a zone keyboard and its store.
  readonly property bool unsaved: _storePending

  function send(request, callback) {
    _serial += 1
    request.id = _serial
    _pending[_serial] = callback || null
    busy = true
    var line = JSON.stringify(request) + "\n"
    if (bridge.running && _ready) bridge.write(line)
    else {
      _queue.push(line)
      if (!bridge.running) {
        _stderr = ""
        bridge.running = true
      }
    }
  }

  function _flush() {
    var lines = _queue
    _queue = []
    for (var i = 0; i < lines.length; i++) bridge.write(lines[i])
  }

  function _pendingCount() {
    var n = 0
    for (var id in _pending) n += 1
    return n
  }

  function _fail(message) {
    var waiting = _pending
    _pending = ({})
    _queue = []
    busy = false
    lastError = message
    for (var id in waiting) if (waiting[id]) waiting[id]({ ok: false, error: message })
  }

  function handleLine(line) {
    var text = String(line || "").trim()
    if (text === "") return
    var response
    try { response = JSON.parse(text) } catch (e) {
      lastError = "bridge sent something that is not JSON"
      return
    }
    if (response.event === "ready") {
      _ready = true
      _flush()
      return
    }
    var callback = response.id !== undefined ? _pending[response.id] : null
    if (response.id !== undefined) delete _pending[response.id]
    busy = _pendingCount() > 0
    if (response.ok) lastError = ""
    else {
      lastError = String(response.error || "bridge error")
      if (response.needsAccess) refresh()
    }
    if (callback) callback(response)
  }

  function applyState(r) {
    devices = r.devices || []
    var list = []
    var chosen = null
    var named = null
    for (var i = 0; i < devices.length; i++) {
      var d = devices[i]
      if (!d) continue
      if (Model.drivableKind(d.kind)) {
        if (Model.drivable(d)) list.push(d)
        if (!chosen && r.active && d.id === r.active && Model.drivable(d)) chosen = d
        if (!named) named = d
      } else if (d.kind === "apex" && !named) named = d
    }
    if (!chosen && list.length) chosen = list[0]
    if (!chosen) chosen = named
    var before = device ? String(device.id) + "/" + String(device.kind) : ""
    var after = chosen ? String(chosen.id) + "/" + String(chosen.kind) : ""
    drivable = list
    device = chosen
    hasSnapshot = r.hasSnapshot === true
    profile = r.profile || null
    resolved = r.resolved || []
    snapshotMessage = r.message ? String(r.message) : ""
    startingFrom = r.startingFrom || null
    modelInfo = r.model || null
    machine = r.machine || null
    modelMessage = r.modelMessage ? String(r.modelMessage) : ""
    // Groups, key or zone names and presets belong to the keyboard.
    if (before !== after) {
      loadKeymap()
      loadPresets()
    }
  }

  function refresh() {
    send({ cmd: "state" }, function(r) { if (r.ok) root.applyState(r) })
  }

  function loadKeymap() {
    send({ cmd: "keymap" }, function(r) {
      if (!r.ok) return
      root.groups = r.groups || {}
      root.groupNames = Object.keys(r.groups || {})
      root.keyNames = r.keys || []
      root.aliasNames = Object.keys(r.aliases || {})
      root.notes = r.notes || {}
    })
  }

  function loadModels() {
    send({ cmd: "models" }, function(r) { if (r.ok) root.models = r.models || [] })
  }

  // Pick a keymap by model token ("GS66") or "auto" to detect again. The
  // groups and key names come from the map, so reload them afterwards.
  function setModel(model) {
    send({ cmd: "set_model", model: model }, function(r) {
      if (!r.ok) return
      root.refresh()
      root.loadKeymap()
      root.flash(model === "auto" ? "Model detection restored" : "Using the " + String(r.model.selected) + " map")
    })
  }

  // With two keyboards connected, choose which one the panel and the IPC
  // drive: a kind ("klc", "apex3", "apex3tkl"), an id ("1038:161a") or "auto".
  function setDevice(id) {
    storeNow()
    send({ cmd: "set_device", device: id }, function(r) { if (r.ok) root.refresh() })
  }

  function loadPresets() {
    send({ cmd: "presets" }, function(r) { if (r.ok) root.presets = r.presets || [] })
  }

  function flash(text) {
    actionStatus = text
    statusTimer.restart()
  }

  function _setLights(on) {
    if (!device) return
    var next = {}
    for (var id in _lightsOff) next[id] = _lightsOff[id]
    next[String(device.id)] = !on
    _lightsOff = next
  }

  function _write(request, onOk) {
    send(request, function(r) {
      if (!r.ok) return
      if (onOk) onOk(r)
      if (root.stores) {
        root._storePending = true
        storeTimer.restart()
      }
      root.refresh()
    })
  }

  // Store what a zone keyboard is showing, so it survives an unplug. Called
  // by the timer a few seconds after the last change, and at once when the
  // panel closes or the keyboard is switched.
  function storeNow() {
    storeTimer.stop()
    if (!_storePending) return
    _storePending = false
    send({ cmd: "store" }, function(r) {
      if (r.ok && r.stored) root.flash("Saved in the keyboard")
    })
  }

  function apply(profile) {
    _write({ cmd: "apply", profile: profile }, function(r) {
      root._setLights(true)
      root.flash("Applied " + r.keys + (root.zoned ? " zones" : " keys"))
    })
  }

  function setBase(color) {
    _write({ cmd: "set_base", color: color }, function() {
      root._setLights(true)
      root.flash("Board set to " + color)
    })
  }

  function setGroup(group, color) {
    _write({ cmd: "set_group", group: group, color: color }, function() {
      root._setLights(true)
      root.flash(Model.groupLabel(group) + " set to " + color)
    })
  }

  function setKey(key, color) {
    _write({ cmd: "set_key", key: key, color: color }, function() {
      root._setLights(true)
      root.flash(key + " set to " + color)
    })
  }

  function off() {
    _write({ cmd: "off" }, function() {
      root._setLights(false)
      root.flash("Lights off")
    })
  }

  function restore() {
    _write({ cmd: "restore" }, function() {
      root._setLights(true)
      root.flash("Restored the plugin profile")
    })
  }

  function loadPreset(id) {
    for (var i = 0; i < presets.length; i++) {
      if (presets[i].id === id) {
        apply(presets[i].profile)
        return true
      }
    }
    return false
  }

  Timer {
    id: statusTimer
    interval: 2600
    repeat: false
    onTriggered: root.actionStatus = ""
  }

  Timer {
    id: storeTimer
    interval: 5000
    repeat: false
    onTriggered: root.storeNow()
  }

  Process {
    id: bridge
    command: ["python3", root.bridgePath, "--ready"]
    running: false
    stdinEnabled: true
    stdout: SplitParser { onRead: function(data) { root.handleLine(data) } }
    stderr: SplitParser { onRead: function(data) { root._stderr = String(data) } }
    onExited: function(exitCode, exitStatus) {
      root._ready = false
      root._fail(root._stderr !== "" ? root._stderr : ("bridge exited with status " + exitCode))
    }
  }

  Component.onCompleted: {
    refresh()
    loadKeymap()
    loadPresets()
    loadModels()
  }
}
