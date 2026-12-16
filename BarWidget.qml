import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// Console in the bar. Click: the panel. Middle click: play, or bring the
// window to the front while playing.
BarWidget {
  id: root
  moduleName: "io.github.marselnenaj.console-capture"

  readonly property string helper: Qt.resolvedUrl("bin/console-capture").toString().replace(/^file:\/\//, "")
  readonly property var emptyStatus: ({version: 1, cards: [], card: null, mode: null, audio: "", console: "",
    running: false, live: null, settings: {}, pausedUnits: 0, framegen: {player: false, mvtools: false},
    launcher: false, warnings: []})
  property var status: emptyStatus
  property string busy: ""
  property string snapshot: ""
  property int snapshotStamp: 0
  property bool hadCard: false
  property real playingSince: 0

  // Green for "found" comes from the theme's palette when it has one.
  property color green: "#9ece6a"
  FileView {
    path: Commons.Color.currentThemePath + "/colors.toml"
    watchChanges: true
    printErrors: false
    onFileChanged: reload()
    onLoaded: {
      var match = /^\s*(?:green|color2)\s*=\s*"(#[0-9a-fA-F]{6})"/m.exec(text())
      if (match) root.green = match[1]
    }
  }

  readonly property bool playing: status.running === true
  readonly property bool hasCard: status.card !== null && status.card !== undefined
  readonly property bool remoteRunning: status.remote ? (status.remote.running || "") !== "" : false
  readonly property bool framegenOn: playing && status.live && status.live.framegen === true

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }
  function t(key) { return strings.t(key) }
  function tn(key, count) { return strings.tn(key, count) }

  function refresh() { if (!statusProcess.running) statusProcess.running = true }

  function act(args) { actSecret(args, "") }
  // A code or passcode goes to the helper over stdin, never as an argument: every account on
  // the computer can read a process's arguments.
  property string pendingSecret: ""
  function actSecret(args, secret) {
    if (actionProcess.running) return
    root.busy = args.join(" ")
    root.pendingSecret = secret
    actionProcess.stdinEnabled = secret !== ""
    actionProcess.command = [root.helper].concat(args)
    actionProcess.running = true
  }

  function readStatus(text) {
    var s
    try { s = JSON.parse(text) } catch (error) { return }
    if (!s || typeof s !== "object" || s.version !== 1) return
    var next = Object.assign({}, root.emptyStatus, s)
    if (next.running && !root.status.running) root.playingSince = Date.now()
    root.status = next
    // A card was plugged in: open the player when the person asked for that.
    var card = next.card !== null && next.card !== undefined
    if (card && !root.hadCard && next.settings && next.settings.autoOpen && !next.running && statusProcess.seen)
      root.act(["open"])
    root.hadCard = card
    statusProcess.seen = true
  }

  Process {
    id: statusProcess
    property bool seen: false
    command: [root.helper, "status"]
    stdout: StdioCollector { onStreamFinished: root.readStatus(text) }
  }

  Process {
    id: actionProcess
    onStarted: {
      if (root.pendingSecret === "") return
      write(root.pendingSecret + "\n")
      root.pendingSecret = ""
      stdinEnabled = false   // closes stdin: the helper reads one line
    }
    onExited: { root.busy = ""; root.pendingSecret = ""; followUp.restart() }
  }

  // The live picture for the panel, only while it is open and the player runs.
  Process {
    id: snapshotProcess
    command: [root.helper, "snapshot"]
    stdout: StdioCollector {
      onStreamFinished: {
        var path = text.trim()
        if (path !== "") { root.snapshot = path; root.snapshotStamp++ }
      }
    }
  }
  Timer {
    interval: 2000
    repeat: true
    triggeredOnStart: true
    running: root.opened && root.playing && !(panelLoader.item && panelLoader.item.liveVideo)
    onTriggered: if (!snapshotProcess.running) snapshotProcess.running = true
  }

  Timer { id: followUp; interval: 900; onTriggered: root.refresh() }
  Timer {
    interval: root.opened ? 1500 : root.playing ? 3000 : 6000
    running: !root.underFullscreen || root.opened || root.playing
    repeat: true
    triggeredOnStart: true
    onTriggered: root.refresh()
  }

  // Panel plumbing, as in Omarchy's own panel widgets.
  function injectPanel() {
    var target = panelLoader.item
    if (!target) return
    if ("bar" in target) target.bar = root.bar
    if ("anchorItem" in target) target.anchorItem = button
    if ("hostWidget" in target) target.hostWidget = root
  }
  readonly property bool opened: panelLoader.item ? panelLoader.item.opened === true : false
  function open() { if (panelLoader.item) panelLoader.item.open() }
  function close() { if (panelLoader.item) panelLoader.item.close() }
  function togglePanel() { if (panelLoader.item) panelLoader.item.toggle() }
  readonly property bool popoutSwitchClosing: panelLoader.item ? panelLoader.item.popoutSwitchClosing === true : false
  function closeForPopoutSwitch() { if (panelLoader.item) panelLoader.item.closeForPopoutSwitch() }

  onBarChanged: injectPanel()
  onOpenedChanged: if (opened) refresh()

  Loader {
    id: panelLoader
    active: true
    source: Qt.resolvedUrl("Panel.qml")
    visible: false
    onLoaded: { root.injectPanel(); Qt.callLater(root.injectPanel) }
  }

  implicitWidth: root.vertical ? root.barSize : button.implicitWidth
  implicitHeight: root.vertical ? button.implicitHeight : root.barSize

  // Playing: the glyph sits on an accent pill.
  Rectangle {
    anchors.centerIn: parent
    width: root.vertical ? Math.min(Style.space(24), Math.max(Style.space(16), root.width - Style.space(4))) : Math.max(Style.space(24), button.width - Style.space(4))
    height: root.vertical ? Math.max(Style.space(24), button.height - Style.space(4)) : Math.min(Style.space(24), Math.max(Style.space(16), root.height - Style.space(4)))
    radius: Math.min(width, height) / 2
    color: root.playing ? Commons.Color.accent : "transparent"
    Behavior on color { ColorAnimation { duration: Style.duration(160); easing.type: Easing.OutCubic } }
  }

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "󰊴"
    active: root.playing
    useActiveColor: false
    foreground: root.playing ? Commons.Color.background
      : root.hasCard ? (root.bar ? root.bar.barForeground : Commons.Color.foreground)
      : Util.alpha(root.bar ? root.bar.barForeground : Commons.Color.muted, 0.55)
    slotSize: Style.bar.iconSlot
    opticalSize: Style.bar.iconCanvas
    fontSize: Style.bar.iconFont
    tooltipText: root.opened ? "" : root.t(root.playing ? "tooltip.playing" : root.hasCard ? "tooltip.idle" : "tooltip.nocard")
    onPressed: function(mouseButton) {
      // Click: the panel, like Omarchy's own widgets. Middle click: play, or
      // bring the window to the front while playing.
      if (mouseButton === Qt.MiddleButton && root.remoteRunning) root.act(["remote", "fullscreen"])
      else if (mouseButton === Qt.MiddleButton && root.hasCard) root.act(["open"])
      else root.togglePanel()
    }
  }

  // Frame generation on: a small dot.
  Rectangle {
    visible: root.framegenOn
    width: Style.space(6)
    height: Style.space(6)
    radius: width / 2
    x: LayoutMirroring.enabled ? root.width / 2 - Style.space(5) - width : root.width / 2 + Style.space(5)
    y: root.height / 2 - Style.space(10)
    color: root.playing ? Commons.Color.background : Commons.Color.accent
  }
}
