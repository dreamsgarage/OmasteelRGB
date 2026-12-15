import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "Model.js" as Model

Panel {
  id: root
  moduleName: "steelseries.keyboard"
  ipcTarget: "steelseries.keyboard"
  manageIpc: false

  // The theme's colours are Commons.Color. A bare `Color` here is Qt Quick's
  // own colour helper, which has no foreground, urgent or accent.
  readonly property color foreground: bar ? bar.foreground : Commons.Color.foreground
  readonly property color urgent: bar ? bar.urgent : Commons.Color.urgent
  readonly property color dim: Qt.darker(foreground, 1.55)
  readonly property string fontFamily: bar ? bar.fontFamily : Style.font.family

  readonly property bool ready: keyboard.hasDevice && keyboard.accessible
  readonly property bool canEdit: ready && !keyboard.busy
  readonly property string startingName: keyboard.startingFrom ? String(keyboard.startingFrom.name) : ""
  readonly property var keySuggestions: Model.keySuggestions(keyField.text, keyboard.keyNames, keyboard.aliasNames, 12)
  readonly property string accentHex: Model.normalizeHex(String(Commons.Color.accent))
  readonly property var swatches: Model.palette(accentHex)
  readonly property string accessCommands: Model.accessCommands(keyboard.pluginDir, keyboard.device)
  readonly property string verifyCommand: Model.verifyCommand(keyboard.device)
  readonly property string controlNode: Model.controlNode(keyboard.device)
  // Set by "Check again" on the narrowing card, so the panel can say the
  // narrower access was verified rather than just dropping the card.
  property bool narrowingChecked: false

  // What the selected target is called on the Apply button.
  readonly property string targetLabel: target === "board" ? "board"
    : target === "key" ? (keyboard.zoned && keyField.text.trim() !== "" ? keyField.text.trim().toLowerCase() : "key")
    : Model.groupLabel(target)

  // PanelHero upper-cases and elides its meta line; keep these short.
  readonly property string statusLine: !keyboard.hasDevice ? "No keyboard found"
    : !keyboard.supported ? "Not supported yet"
    : keyboard.needsAccess ? "Needs device access"
    : keyboard.overexposed ? "Device access too broad"
    : !keyboard.hasSnapshot ? "Onboard profile, untouched"
    : keyboard.lightsOn ? "Plugin profile · " + keyboard.baseColor
    : "Lights off"

  readonly property color barIconColor: ready && keyboard.lightsOn && keyboard.baseColor !== ""
    ? keyboard.baseColor
    : (ready ? barForeground : Qt.darker(barForeground, 1.55))

  // "board", a group name, or "key" (with keyField naming the key).
  property string target: "board"
  property bool confirmPending: false
  property var pendingWrite: null
  // True while the pending first write is a partial edit (group or key)
  // that the bridge seeds from the default preset.
  property bool pendingIsPartial: false
  // The model chips fold away once detection has a known match; a click on
  // the model line brings them back to correct a wrong guess.
  property bool showModelPicker: false

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  onOpenedChanged: if (opened) {
    confirmPending = false
    pendingWrite = null
    keyboard.refresh()
    if (panelFlick) panelFlick.contentY = 0
    Qt.callLater(function() { keyCatcher.forceActiveFocus() })
  } else {
    // A zone keyboard stores its look a few seconds after the last change;
    // closing the panel is a good moment not to wait for.
    keyboard.storeNow()
  }

  // A target names a group or a key of one keyboard. When the keyboard
  // changes, fall back to the whole board.
  Connections {
    target: keyboard
    function onKindChanged() {
      root.target = "board"
      keyField.text = ""
      root.cancelWrite()
    }
  }

  Service { id: keyboard }

  // The first write destroys the profile the controller replays from Windows,
  // and nothing on Linux can read it back. Ask once, inline, before that write.
  // A keyboard that keeps no look by itself (the Apex 3 TKL) loses nothing: an
  // unplug brings its own look back, so there is nothing to ask about.
  function requestWrite(fn, partial) {
    if (!ready) return
    if (!keyboard.hasSnapshot && keyboard.keepsLook) {
      pendingWrite = fn
      pendingIsPartial = partial === true
      confirmPending = true
      return
    }
    fn()
  }

  function confirmWrite() {
    var fn = pendingWrite
    pendingWrite = null
    confirmPending = false
    if (fn) fn()
  }

  function cancelWrite() {
    pendingWrite = null
    confirmPending = false
  }

  function selectKey(name) {
    target = "key"
    keyField.text = name
    Qt.callLater(function() { hexField.forceActiveFocus(); hexField.selectAll() })
  }

  // A zone is a key as far as the bridge is concerned: "Zone 3".
  function selectZone(number) {
    var name = Model.zoneName(number, keyboard.zoneCount)
    if (!name || !keyboard.zoned) return
    target = "key"
    keyField.text = name
  }

  // The first preset flagged default for this keyboard, else the first one.
  function defaultPresetId() {
    var list = keyboard.presets
    for (var i = 0; i < list.length; i++) if (list[i]["default"] === true) return String(list[i].id)
    return list.length ? String(list[0].id) : ""
  }

  function applyColor() {
    var hex = Model.normalizeHex(hexField.text)
    if (!hex) {
      keyboard.lastError = "Enter a 6-digit hex colour, like #4a5cff"
      return
    }
    hexField.text = hex
    if (target === "board") {
      requestWrite(function() { keyboard.setBase(hex) })
    } else if (target === "key") {
      var key = keyField.text.trim()
      if (!key) {
        keyboard.lastError = keyboard.zoned ? "Pick a zone first" : "Name a key first, like Esc or KP_Delete"
        return
      }
      requestWrite(function() { keyboard.setKey(key, hex) }, true)
    } else {
      var group = target
      requestWrite(function() { keyboard.setGroup(group, hex) }, true)
    }
  }

  // `off` commits a blackout to onboard memory, so it is a first write like
  // any other and goes through the same confirmation.
  function togglePower() {
    if (!ready || keyboard.busy) return
    if (keyboard.lightsOn) requestWrite(function() { keyboard.off() })
    else if (keyboard.hasSnapshot) keyboard.restore()
  }

  function loadPreset(id) {
    requestWrite(function() { keyboard.loadPreset(id) })
  }

  IpcHandler {
    target: root.ipcTarget
    function open(): void { root.open() }
    function close(): void { root.close() }
    function show(): void { root.open() }
    function hide(): void { root.close() }
    function toggle(): void { root.toggle() }
    function off(): string { keyboard.off(); return "ok" }
    function restore(): string { keyboard.restore(); return "ok" }
    // IPC callers are explicit, like `off` and `preset` above: no panel
    // confirmation, the bridge seeds a first partial edit from the default preset.
    function setBase(color: string): string {
      var hex = Model.normalizeHex(color)
      if (!hex) return "bad colour, want #rrggbb"
      keyboard.setBase(hex); return "ok"
    }
    function setGroup(group: string, color: string): string {
      var hex = Model.normalizeHex(color)
      if (!hex) return "bad colour, want #rrggbb"
      keyboard.setGroup(group, hex); return "ok"
    }
    function setKey(key: string, color: string): string {
      var hex = Model.normalizeHex(color)
      if (!hex) return "bad colour, want #rrggbb"
      keyboard.setKey(key, hex); return "ok"
    }
    // One zone of an Apex 3 (ten) or an Apex 3 TKL (eight), 1 at the left
    // edge: setZone 3 "#ff2a2a".
    function setZone(zone: string, color: string): string {
      var hex = Model.normalizeHex(color)
      if (!hex) return "bad colour, want #rrggbb"
      if (!keyboard.zoned) return "this keyboard has no zones"
      var name = Model.zoneName(zone, keyboard.zoneCount)
      if (!name) return "bad zone, want 1-" + keyboard.zoneCount
      keyboard.setKey(name, hex); return "ok"
    }
    // With two keyboards connected: device klc, device apex3, or device auto.
    function device(id: string): string { keyboard.setDevice(id); return "ok" }
    function preset(id: string): string { return keyboard.loadPreset(id) ? "ok" : "unknown preset" }
    // Keymap by model token, e.g. setModel GS66; "auto" returns to DMI detection.
    function setModel(model: string): string { keyboard.setModel(model); return "ok" }
    function models(): string {
      return JSON.stringify({ machine: keyboard.machine, model: keyboard.modelInfo, keymaps: keyboard.models })
    }
    function status(): string {
      return JSON.stringify({
        device: keyboard.deviceName,
        id: keyboard.device ? String(keyboard.device.id) : "",
        kind: keyboard.kind,
        supported: keyboard.supported,
        zones: keyboard.zoneCount,
        untested: keyboard.untested,
        accessible: keyboard.accessible,
        hasSnapshot: keyboard.hasSnapshot,
        // On a zone keyboard: a change is showing that is not stored in the keyboard yet.
        unsaved: keyboard.unsaved,
        lightsOn: keyboard.lightsOn,
        base: keyboard.baseColor,
        model: keyboard.selectedModel,
        modelSource: keyboard.modelInfo ? keyboard.modelInfo.source : ""
      })
    }
  }

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    iconComponent: Component {
      Item {
        Text {
          anchors.centerIn: parent
          textFormat: Text.PlainText
          text: "󰌌"
          color: root.barIconColor
          font.family: root.fontFamily
          font.pixelSize: Style.font.icon
        }
      }
    }
    onPressed: function(buttonCode) {
      if (buttonCode === Qt.RightButton) {
        if (!root.ready) return
        if (keyboard.hasSnapshot || !keyboard.keepsLook) keyboard.off()
        else {
          // The confirmation lives in the panel; a silent blackout from the
          // bar would be the destructive first write with no warning shown.
          root.requestWrite(function() { keyboard.off() })
          root.open()
        }
      }
      else if (buttonCode === Qt.MiddleButton) { if (root.ready && keyboard.hasSnapshot) keyboard.restore() }
      else root.toggle()
    }
  }

  KeyboardPanel {
    id: panel
    anchorItem: button
    owner: root
    bar: root.bar
    open: root.opened
    focusTarget: keyCatcher
    contentWidth: panel.fittedContentWidth(Style.space(400))
    contentHeight: panel.fittedContentHeight(column.implicitHeight, Style.space(620))

    PanelKeyCatcher {
      id: keyCatcher
      anchors.fill: parent
      blocked: hexField.activeFocus || keyField.activeFocus
      onCloseRequested: root.close()
      onTabRequested: function(direction) { root.switchPanel(direction) }
      // h/j/k/l and the arrows never reach textKey: the catcher turns them
      // into moves, which this panel does not use.
      onTextKey: function(t) {
        if (t === "o" || t === "O") root.togglePower()
        else if (t === "r" || t === "R") { if (root.ready && keyboard.hasSnapshot) keyboard.restore() }
        else if (t === "p" || t === "P") {
          var preset = keyboard.zoned ? root.defaultPresetId() : "gs75-photo"
          if (preset !== "") root.loadPreset(preset)
        }
        else if (t === "b" || t === "B") root.target = "board"
        else if (keyboard.zoned && t.length === 1 && t >= "0" && t <= "9") {
          // 1-9 pick a zone, 0 the tenth where there is one.
          root.selectZone(t === "0" ? 10 : parseInt(t))
        }
        else if (!keyboard.zoned && (t === "e" || t === "E")) {
          // Edit one key: jump to the key target and start typing its name.
          root.target = "key"
          Qt.callLater(function() { keyField.forceActiveFocus(); keyField.selectAll() })
        }
      }

      Flickable {
        id: panelFlick
        anchors.fill: parent
        contentWidth: width
        contentHeight: column.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        flickableDirection: Flickable.VerticalFlick
        interactive: contentHeight > height
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        Column {
          id: column
          width: panelFlick.width
          spacing: Style.space(12)

          PanelHero {
            id: hero
            width: parent.width
            title: keyboard.deviceName
            meta: root.statusLine
            foreground: root.foreground
            fontFamily: root.fontFamily
            iconOpacity: root.ready && keyboard.lightsOn ? 1.0 : 0.5
            iconComponent: Component {
              Text {
                textFormat: Text.PlainText
                text: "󰌌"
                color: root.ready && keyboard.lightsOn && keyboard.baseColor !== "" ? keyboard.baseColor : root.foreground
                font.family: root.fontFamily
                font.pixelSize: Style.font.display
              }
            }
            trailingControl: Component {
              ToggleSwitch {
                id: powerSwitch
                visible: root.ready
                checked: keyboard.lightsOn
                busy: keyboard.busy
                // Without a snapshot there is nothing to switch back on.
                interactive: keyboard.lightsOn || keyboard.hasSnapshot
                foreground: hero.foreground
                onToggled: root.togglePower()

                PanelToolTip {
                  visible: powerSwitch.containsMouse
                  text: keyboard.lightsOn ? "Lights off" : (keyboard.hasSnapshot ? "Restore the plugin profile" : "Nothing to restore yet")
                  fontFamily: hero.fontFamily
                }
              }
            }
          }

          Text {
            textFormat: Text.PlainText
            visible: keyboard.actionStatus !== "" || keyboard.lastError !== ""
            width: parent.width
            text: keyboard.actionStatus !== "" ? keyboard.actionStatus : keyboard.lastError
            color: keyboard.lastError !== "" && keyboard.actionStatus === "" ? root.urgent : root.dim
            font.family: root.fontFamily
            font.pixelSize: Style.font.bodySmall
            wrapMode: Text.WordWrap
          }

          // ---------- a keyboard this plugin does not drive ----------
          Text {
            visible: keyboard.hasDevice && !keyboard.supported
            textFormat: Text.PlainText
            width: parent.width
            text: (keyboard.deviceHint !== "" ? keyboard.deviceHint
                : "Detected, but OmasteelRGB does not drive this keyboard's lighting yet.")
              + (keyboard.device ? " (USB " + Model.plainName(keyboard.device.id) + ")" : "")
            color: root.dim
            font.family: root.fontFamily
            font.pixelSize: Style.font.bodySmall
            wrapMode: Text.WordWrap
          }

          // ---------- built from published descriptions, never run on one ----------
          Text {
            visible: keyboard.untested
            textFormat: Text.PlainText
            width: parent.width
            text: "Untested: nobody working on OmasteelRGB has this keyboard. It is driven from published descriptions of its lighting commands. If the colours land where they should, or do not, please open an issue."
              + (keyboard.keepsLook ? "" : " It keeps no look by itself: after a restart, a replug or a resume its own rainbow is back until you restore (middle click on the bar icon).")
            color: root.dim
            font.family: root.fontFamily
            font.pixelSize: Style.font.caption
            wrapMode: Text.WordWrap
          }

          // ---------- which keyboard, with two connected ----------
          Flow {
            visible: keyboard.drivable.length > 1
            width: parent.width
            spacing: Style.space(6)

            Repeater {
              model: keyboard.drivable
              Button {
                required property var modelData
                text: Model.deviceShortLabel(modelData)
                selected: !!keyboard.device && keyboard.device.id === modelData.id
                enabled: !keyboard.busy
                tooltipText: Model.deviceLabel(modelData) + ", USB " + Model.plainName(modelData.id)
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                onClicked: keyboard.setDevice(String(modelData.id))
              }
            }
          }

          // ---------- model ----------
          Column {
            visible: keyboard.supported && !keyboard.zoned && keyboard.modelLine !== ""
            width: parent.width
            spacing: Style.space(6)

            Item {
              width: parent.width
              height: modelText.implicitHeight

              Text {
                id: modelText
                textFormat: Text.PlainText
                width: parent.width
                text: keyboard.modelLine
                color: keyboard.modelKnown ? root.dim : root.urgent
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.WordWrap
              }

              MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: root.showModelPicker = !root.showModelPicker
              }
            }

            Text {
              visible: keyboard.modelMessage !== ""
              textFormat: Text.PlainText
              width: parent.width
              text: keyboard.modelMessage
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.WordWrap
            }

            Flow {
              visible: !keyboard.modelKnown || keyboard.modelOverridden || root.showModelPicker
              width: parent.width
              spacing: Style.space(6)

              Button {
                text: "Auto"
                selected: !keyboard.modelOverridden
                enabled: root.ready && !keyboard.busy
                tooltipText: "Detect the model from the machine's DMI product name"
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                onClicked: keyboard.setModel("auto")
              }

              Repeater {
                model: keyboard.models
                Repeater {
                  id: perKeymap
                  required property var modelData
                  model: modelData.models
                  Button {
                    required property var modelData
                    text: modelData
                    selected: keyboard.modelOverridden && keyboard.selectedModel === modelData
                    enabled: root.ready && !keyboard.busy
                    tooltipText: perKeymap.modelData.name + " map, " + perKeymap.modelData.keys + " keys"
                      + (perKeymap.modelData.tested.indexOf(modelData) >= 0 ? ", tested" : ", untested")
                    foreground: root.foreground
                    fontFamily: root.fontFamily
                    fontSize: Style.font.bodySmall
                    onClicked: keyboard.setModel(modelData)
                  }
                }
              }
            }
          }

          // ---------- needs access ----------
          Column {
            visible: keyboard.needsAccess
            width: parent.width
            spacing: Style.space(8)

            PanelSectionHeader {
              text: "DEVICE ACCESS"
              foreground: root.foreground
              fontFamily: root.fontFamily
            }

            Text {
              textFormat: Text.PlainText
              width: parent.width
              text: keyboard.zoned
                ? "The keyboard's lighting node is root-only. Install the plugin's udev rule once; it opens the lighting interface only, to the active session user, with an ACL. The interfaces that carry your keystrokes stay root-only, and nothing needs sudo at runtime."
                : "The keyboard's HID node is root-only. Install the plugin's udev rule once; it grants the active session user access with an ACL, no sudo at runtime and no world-readable keystrokes."
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.bodySmall
              wrapMode: Text.WordWrap
            }

            Text {
              textFormat: Text.PlainText
              width: parent.width
              text: root.accessCommands
              color: root.foreground
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.WrapAnywhere
            }

            Row {
              spacing: Style.space(8)

              Button {
                text: "Copy commands"
                iconText: "󰆏"
                foreground: root.foreground
                fontFamily: root.fontFamily
                onClicked: if (root.bar) root.bar.run("wl-copy " + root.bar.shellQuote(root.accessCommands))
              }

              Button {
                text: "Check again"
                iconText: "󰑐"
                foreground: root.foreground
                fontFamily: root.fontFamily
                onClicked: keyboard.refresh()
              }
            }
          }

          // ---------- access broader than the lighting interface ----------
          Column {
            visible: keyboard.supported && !keyboard.needsAccess && keyboard.overexposed
            width: parent.width
            spacing: Style.space(8)

            PanelSectionHeader {
              text: "NARROW DEVICE ACCESS"
              foreground: root.urgent
              fontFamily: root.fontFamily
            }

            Text {
              textFormat: Text.PlainText
              width: parent.width
              text: "An older udev rule gives you more than the lighting controller. "
                + (keyboard.exposedNodes.length
                  ? "You can still open " + keyboard.exposedNodes.join(", ")
                    + (keyboard.zoned ? ", which carry the keyboard's keystrokes and media keys. " : ", the keyboard's media and hotkey input. ")
                  : "")
                + "Lighting keeps working. Run these once to replace the rule and take that access back, then check again."
              color: root.foreground
              font.family: root.fontFamily
              font.pixelSize: Style.font.bodySmall
              wrapMode: Text.WordWrap
            }

            Text {
              textFormat: Text.PlainText
              width: parent.width
              text: root.accessCommands
              color: root.foreground
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.WrapAnywhere
            }

            Row {
              spacing: Style.space(8)

              Button {
                text: "Copy commands"
                iconText: "󰆏"
                foreground: root.foreground
                fontFamily: root.fontFamily
                onClicked: if (root.bar) root.bar.run("wl-copy " + root.bar.shellQuote(root.accessCommands))
              }

              Button {
                text: "Check again"
                iconText: "󰑐"
                foreground: root.foreground
                fontFamily: root.fontFamily
                onClicked: {
                  root.narrowingChecked = true
                  keyboard.refresh()
                }
              }
            }
          }

          // ---------- rule files that are not the plugin's to change ----------
          Text {
            visible: keyboard.supported && keyboard.foreignRules.length > 0
            textFormat: Text.PlainText
            width: parent.width
            text: (keyboard.foreignRules.length > 1 ? "Other udev rules open" : "Another udev rule opens")
              + " more of this keyboard than its lighting controller. OmasteelRGB does not need that access and will not delete "
              + (keyboard.foreignRules.length > 1 ? "these files" : "this file")
              + ", which may hold rules for other devices. If you do not use the program it belongs to, remove the matching line yourself:\n"
              + keyboard.foreignRules.join("\n")
            color: root.foreground
            font.family: root.fontFamily
            font.pixelSize: Style.font.caption
            wrapMode: Text.WrapAnywhere
          }

          Text {
            visible: root.narrowingChecked && keyboard.supported && keyboard.accessible && !keyboard.overexposed
              && keyboard.exposedNodes.length === 0
            textFormat: Text.PlainText
            width: parent.width
            text: "Verified: only the lighting controller (" + root.controlNode + ") is open to you. To see it yourself: " + root.verifyCommand
            color: root.dim
            font.family: root.fontFamily
            font.pixelSize: Style.font.caption
            wrapMode: Text.WordWrap
          }

          // ---------- first-write confirmation ----------
          Column {
            visible: root.confirmPending
            width: parent.width
            spacing: Style.space(8)

            Text {
              textFormat: Text.PlainText
              width: parent.width
              text: keyboard.zoned
                ? "This replaces the look stored in the keyboard's active profile. Linux cannot read it back, and this plugin writes steady colours only, so a moving look can only be brought back there with SteelSeries GG on Windows. The keyboard's other profiles (SteelSeries key + F9 steps through them) are left alone."
                : "This replaces the profile saved from Windows. Linux cannot read it back, so the only way to get that look again is SteelSeries Engine on Windows or rebuilding it here."
              color: root.urgent
              font.family: root.fontFamily
              font.pixelSize: Style.font.bodySmall
              wrapMode: Text.WordWrap
            }

            Text {
              visible: root.pendingIsPartial
              textFormat: Text.PlainText
              width: parent.width
              text: root.startingName !== ""
                ? "Everything you have not set starts from the \"" + root.startingName + "\" preset. Change the rest afterwards, key by key or with Board."
                : "Everything you have not set starts as the plugin's default blue-violet fill."
              color: root.dim
              font.family: root.fontFamily
              font.pixelSize: Style.font.bodySmall
              wrapMode: Text.WordWrap
            }

            Row {
              spacing: Style.space(8)

              Button {
                text: "Replace it"
                foreground: root.urgent
                fontFamily: root.fontFamily
                onClicked: root.confirmWrite()
              }

              Button {
                text: "Cancel"
                foreground: root.foreground
                fontFamily: root.fontFamily
                onClicked: root.cancelWrite()
              }
            }
          }

          PanelSeparator {
            visible: root.ready
            foreground: root.foreground
          }

          // ---------- target ----------
          Column {
            visible: root.ready
            width: parent.width
            spacing: Style.space(8)

            PanelSectionHeader {
              text: "TARGET"
              foreground: root.foreground
              fontFamily: root.fontFamily
            }

            Flow {
              width: parent.width
              spacing: Style.space(6)

              Button {
                text: "Board"
                selected: root.target === "board"
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                onClicked: root.target = "board"
              }

              Repeater {
                model: keyboard.groupNames
                Button {
                  required property var modelData
                  text: Model.groupLabel(modelData)
                  selected: root.target === modelData
                  enabled: root.ready
                  opacity: enabled ? 1.0 : 0.45
                  tooltipText: (keyboard.groups[modelData] || []).join(", ")
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.bodySmall
                  onClicked: root.target = modelData
                }
              }

              Button {
                visible: !keyboard.zoned
                text: "Key…"
                selected: root.target === "key"
                enabled: root.ready
                opacity: enabled ? 1.0 : 0.45
                foreground: root.foreground
                fontFamily: root.fontFamily
                fontSize: Style.font.bodySmall
                onClicked: {
                  root.target = "key"
                  Qt.callLater(function() { keyField.forceActiveFocus() })
                }
              }
            }

            // The zones, as the keyboard lies on the desk: 1 at the left edge.
            // Each segment shows its zone's colour; click one to pick it.
            Row {
              id: zoneStrip
              visible: keyboard.zoned
              width: parent.width
              spacing: Style.space(3)

              Repeater {
                model: keyboard.zoneCount
                Rectangle {
                  id: zoneCell
                  required property int index
                  readonly property string zone: Model.zoneName(index + 1, keyboard.zoneCount)
                  // Known only once this plugin has written a look, and dark while the lights are off.
                  readonly property string hex: keyboard.hasSnapshot && keyboard.resolved.length > index
                    ? (keyboard.lightsOn ? String(keyboard.resolved[index]) : "#000000") : ""
                  readonly property bool current: root.target === "key" && keyField.text === zone
                  width: (zoneStrip.width - zoneStrip.spacing * (keyboard.zoneCount - 1)) / Math.max(1, keyboard.zoneCount)
                  height: Style.space(34)
                  radius: Style.cornerRadius > 0 ? Style.space(5) : 0
                  color: hex !== "" ? hex : "transparent"
                  border.width: current ? 3 : 1
                  border.color: current ? root.foreground : root.dim

                  Text {
                    anchors.centerIn: parent
                    textFormat: Text.PlainText
                    text: String(zoneCell.index + 1)
                    color: zoneCell.hex !== "" ? Model.textOn(zoneCell.hex) : root.dim
                    font.family: root.fontFamily
                    font.pixelSize: Style.font.bodySmall
                    font.bold: zoneCell.current
                  }

                  MouseArea {
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.selectZone(zoneCell.index + 1)
                    onEntered: if (root.bar) root.bar.showTooltip(zoneCell, Model.zoneTooltip(keyboard.notes, zoneCell.index + 1, keyboard.zoneCount))
                    onExited: if (root.bar) root.bar.hideTooltip(zoneCell)
                  }
                }
              }
            }

            TextField {
              id: keyField
              visible: root.target === "key" && !keyboard.zoned
              width: parent.width
              placeholderText: "Key name — esc, tab, f5, kp_delete, super…"
              foreground: root.foreground
              onAccepted: {
                // Enter on a partial name picks the first suggestion, so
                // "es" + Enter targets Esc instead of failing as unknown.
                if (root.keySuggestions.length > 0 && !Model.knownKey(text, keyboard.keyNames, keyboard.aliasNames))
                  text = root.keySuggestions[0]
                root.applyColor()
              }
            }

            Flow {
              visible: root.target === "key" && !keyboard.zoned && root.keySuggestions.length > 0
              width: parent.width
              spacing: Style.space(4)

              Repeater {
                model: root.keySuggestions
                Button {
                  required property var modelData
                  text: modelData
                  selected: keyField.text === modelData
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.caption
                  onClicked: root.selectKey(modelData)
                }
              }
            }

            Text {
              visible: root.target === "key" && !keyboard.zoned && keyField.text.trim() !== "" && root.keySuggestions.length === 0
              textFormat: Text.PlainText
              width: parent.width
              text: "No key called \"" + keyField.text.trim() + "\". Letters are A-Z, digits 0-9; others like Esc, Return, Space, KP_Enter, Prior (PgUp), Next (PgDn)."
              color: root.urgent
              font.family: root.fontFamily
              font.pixelSize: Style.font.caption
              wrapMode: Text.WordWrap
            }
          }

          // ---------- colour ----------
          Column {
            visible: root.ready
            width: parent.width
            spacing: Style.space(8)

            PanelSectionHeader {
              text: "COLOUR"
              foreground: root.foreground
              fontFamily: root.fontFamily
            }

            Flow {
              width: parent.width
              spacing: Style.space(6)

              Repeater {
                model: root.swatches
                Rectangle {
                  id: swatch
                  required property var modelData
                  readonly property bool current: Model.normalizeHex(hexField.text) === modelData.hex
                  width: Style.space(26)
                  height: Style.space(26)
                  radius: Style.cornerRadius > 0 ? Style.space(6) : 0
                  color: modelData.hex
                  border.width: current ? 2 : 1
                  border.color: current ? root.foreground : root.dim

                  MouseArea {
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: hexField.text = swatch.modelData.hex
                    onEntered: if (root.bar) root.bar.showTooltip(swatch, swatch.modelData.name)
                    onExited: if (root.bar) root.bar.hideTooltip(swatch)
                  }
                }
              }
            }

            Row {
              width: parent.width
              spacing: Style.space(8)

              TextField {
                id: hexField
                width: parent.width - applyButton.width - parent.spacing
                text: "#4a5cff"
                placeholderText: "#rrggbb"
                foreground: root.foreground
                onAccepted: root.applyColor()
              }

              Button {
                id: applyButton
                text: "Apply to " + root.targetLabel
                iconText: "󰸞"
                foreground: root.foreground
                fontFamily: root.fontFamily
                enabled: root.ready && !keyboard.busy && !root.confirmPending
                opacity: enabled ? 1.0 : 0.45
                onClicked: root.applyColor()
              }
            }
          }

          PanelSeparator {
            visible: root.ready && keyboard.presets.length > 0
            foreground: root.foreground
          }

          // ---------- presets ----------
          Column {
            visible: root.ready && keyboard.presets.length > 0
            width: parent.width
            spacing: Style.space(8)

            PanelSectionHeader {
              text: "PRESETS"
              foreground: root.foreground
              fontFamily: root.fontFamily
            }

            Flow {
              width: parent.width
              spacing: Style.space(6)

              Repeater {
                model: keyboard.presets
                Button {
                  required property var modelData
                  text: modelData.name
                  iconText: "󰏫"
                  tooltipText: modelData.description || ""
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                  fontSize: Style.font.bodySmall
                  enabled: root.ready && !keyboard.busy && !root.confirmPending
                  opacity: enabled ? 1.0 : 0.45
                  onClicked: root.loadPreset(modelData.id)
                }
              }
            }
          }

          Text {
            visible: root.ready && !keyboard.hasSnapshot && !root.confirmPending
            textFormat: Text.PlainText
            width: parent.width
            text: keyboard.snapshotMessage + " Pick a target and a colour, or load a preset, to start the plugin's own map."
              + (keyboard.stores ? " Colours show at once and are saved in the keyboard a few seconds after your last change." : "")
            color: root.dim
            font.family: root.fontFamily
            font.pixelSize: Style.font.caption
            wrapMode: Text.WordWrap
          }
        }
      }
    }
  }
}
