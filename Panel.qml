import QtQuick
import Quickshell.Widgets
import Quickshell.Wayland
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// The panel: the live picture first, then what changes it (sharpening and
// frame generation, each with its cost), then what is plugged in. One
// keyboard cursor runs through every target; hover moves the same cursor.
Panel {
  id: root
  moduleName: "io.github.marselnenaj.console-capture"
  ipcTarget: "io.github.marselnenaj.console-capture"
  manageIpc: true

  property var anchorItem: null
  property var hostWidget: null
  readonly property var barIdentity: hostWidget || root

  function open() { root.cursor = -1; root.devicesOpen = false; root.modesOpen = false; root.page = "home"; root.tile = ""; root.clearPin(); root.controller.show() }
  function close() { root.clearPin(); root.controller.hide() }
  onOpenedChanged: if (!opened) root.clearPin()
  function toggle() { if (root.opened) close(); else open() }
  function closeForPopoutSwitch() { close() }
  function switchPanel(direction) {
    if (root.bar && typeof root.bar.switchPanelFrom === "function")
      return root.bar.switchPanelFrom(root.barIdentity, direction)
    return false
  }
  readonly property bool popoutSwitchClosing: false
  // The player's window, for the live picture.
  readonly property var playerWindow: {
    if (!root.playing) return null
    var list = ToplevelManager.toplevels ? ToplevelManager.toplevels.values : []
    for (var i = 0; i < list.length; i++)
      if (list[i] && list[i].appId === "console-capture") return list[i]
    return null
  }

  // True while the panel shows the player window live, so the bar stops taking snapshots.
  readonly property bool liveVideo: liveBox.visible

  readonly property var s: hostWidget ? hostWidget.status : ({})
  readonly property var rec: s.record || ({})
  property real now: Date.now()
  Timer { interval: 1000; repeat: true; running: root.opened && root.rec.recording === true; onTriggered: root.now = Date.now() }
  function clock(since) {
    var sec = Math.max(0, Math.floor(root.now / 1000 - since))
    return Math.floor(sec / 60) + ":" + ("0" + (sec % 60)).slice(-2)
  }
  readonly property var conf: s.settings || ({})
  readonly property var live: s.live || null
  readonly property bool playing: s.running === true
  readonly property bool hasCard: s.card !== null && s.card !== undefined
  readonly property bool framegenReady: s.framegen ? (s.framegen.player === true && (s.framegen.mvtools === true || s.framegen.rife === true)) : false
  readonly property bool rifeReady: s.framegen ? s.framegen.rife === true : false
  readonly property bool dlssReady: s.dlss ? s.dlss.ready === true : false
  readonly property bool dlssMissing: s.dlss ? (s.dlss.nvidia === true && s.dlss.ready !== true) : false
  readonly property string method: rifeReady && conf.framegenMethod === "rife" ? "rife" : "mvtools"
  readonly property var upscalers: dlssReady ? ["dlss", "artcnn", "artcnn-strong", "fsr", "off"] : ["artcnn", "artcnn-strong", "fsr", "off"]
  readonly property var aaModes: ["off", "fxaa", "smaa"]
  // Remote Play: on its own page, and on home when no capture card is plugged in.
  readonly property var rp: s.remote || ({ ps: { installed: false, linked: [], nearby: [] }, xbox: { installed: false }, running: "" })
  readonly property bool showRemote: page === "remote" || (!hasCard && page === "home")
  // Remote Play only (setting "Capture card": off, or auto on a computer that never had one):
  // nothing about capture cards shows.
  readonly property bool remoteOnly: s.remoteOnly === true
  // No card in use and a linked PlayStation: it becomes the big picture on home, with Play
  // (Bogen "Current · Panel remote only (v2, fits 1000 px screens)").
  readonly property var heroPs: page === "home" && !hasCard && !playing && rp.running === ""
    && psInstalled && psLinked.length > 0 ? psLinked[0] : null
  readonly property bool psHero: heroPs !== null
  function psLine(c) {
    return (c.state === "on" ? t("remote.on") : c.state === "standby" ? t("remote.standby") : t("remote.away"))
      + (c.via ? "  ·  " + t("remote.viaTailscale").arg(c.via) : "")
  }
  readonly property string captureMode: conf.captureCard || "auto"
  readonly property var psLinked: rp.ps && rp.ps.linked ? rp.ps.linked : []
  readonly property var psNearby: rp.ps && rp.ps.nearby ? rp.ps.nearby : []
  // Settings from before 0.2 said true or false.
  readonly property string aaMode: conf.antialias === true ? "smaa" : (conf.antialias === false || !conf.antialias) ? "off" : conf.antialias
  // 120 fps only where a screen can show it (a 60 Hz screen would just get bursts of frames).
  readonly property bool fastScreen: s.screen ? (s.screen.refresh || 60) >= 100 : false
  readonly property var fgOptions: method === "rife" || !fastScreen ? ["fg:off", "fg:60"] : ["fg:off", "fg:60", "fg:120"]
  readonly property string busy: hostWidget ? hostWidget.busy : ""
  property bool devicesOpen: false
  // Panel v2 (Bogen "Panel v2 · A"): home shows the picture, Play and three tiles; the rest
  // lives on pages behind the links at the bottom.
  property string page: "home"     // home, settings, remote, keys
  property string tile: ""         // the open tile on home: sharpen, edges, frames
  // Linking a PlayStation in the panel (Bogen "Current · Remote Play link flow (v2)").
  property int linkStep: 1
  property string pin: ""
  property real linkStartedAt: 0
  property string linkHost: ""
  property string linkName: ""
  readonly property var linkResult: rp.ps && rp.ps.link ? rp.ps.link : ({})
  readonly property bool linkFresh: (linkResult.at || 0) > linkStartedAt
  readonly property bool linkBusy: linkFresh && linkResult.busy === true
  readonly property bool linkDone: linkFresh && linkResult.step === "code" && linkResult.ok === true
  readonly property string linkError: linkFresh && linkResult.ok === false && linkResult.busy !== true ? (linkResult.error || "other") : ""
  readonly property bool accountKnown: rp.ps && rp.ps.accountKnown === true
  onLinkDoneChanged: if (linkDone) linkStep = 4
  onAccountKnownChanged: if (accountKnown && linkStep === 2) linkStep = 3
  onLinkStepChanged: if (linkStep === 3) pinFocus.start()
  function clearPin() {
    root.pin = ""
    if (pinInput.text !== "") pinInput.text = ""
  }
  function startLink() {
    root.linkHost = psNearby.length > 0 ? psNearby[0].host : ""
    root.linkName = psNearby.length > 0 ? psNearby[0].name : t("remote.ps")
    root.linkStep = 1; root.clearPin(); root.linkStartedAt = Date.now() / 1000
    root.go("link")
  }
  function submitPin() {
    if (root.pin.length !== 8 || root.linkHost === "" || root.linkBusy) return
    var code = root.pin
    root.clearPin()
    root.linkStartedAt = Date.now() / 1000 - 0.5
    root.actSecret(["remote", "register", root.linkHost], code)
  }
  Timer { id: pinFocus; interval: 60; onTriggered: pinInput.forceActiveFocus() }

  function go(where) {
    if (where !== "link") root.clearPin()
    root.page = where; root.tile = ""; root.cursor = -1
    if (where === "remote") root.act(["remote", "scan"])  // look for consoles on the network while it is open
  }

  readonly property color fg: Commons.Color.popups.text
  readonly property color dim: Util.alpha(fg, 0.65)  // captions stay readable on both dark and light themes
  readonly property string family: root.bar ? root.bar.fontFamily : Style.font.family
  readonly property color bg: Commons.Color.popups.background
  readonly property color well: Qt.rgba(fg.r, fg.g, fg.b, 0.06)
  readonly property color track: Qt.rgba(0, 0, 0, 0.28)
  readonly property color hoverFill: Style.hoverFillFor(fg, Commons.Color.accent)
  readonly property color selectedFill: Style.selectedFillFor(fg, Commons.Color.accent)

  function t(key) { return hostWidget ? hostWidget.t(key) : "" }
  function tn(key, n) { return hostWidget ? hostWidget.tn(key, n) : "" }
  function act(args) { if (hostWidget) hostWidget.act(args) }
  function actSecret(args, secret) { if (hostWidget) hostWidget.actSecret(args, secret) }

  readonly property var consoleIds: ["playstation-5", "playstation-4", "xbox-series", "xbox-one", "switch-2", "switch",
    "steam-deck", "pc", "camera", "other"]
  readonly property var consoleNames: ({"playstation-5": "PlayStation 5", "playstation-4": "PlayStation 4",
    "xbox-series": "Xbox Series X|S", "xbox-one": "Xbox One", "switch-2": "Nintendo Switch 2",
    "switch": "Nintendo Switch", "steam-deck": "Steam Deck", "pc": "PC"})
  function consoleName(id) {
    if (id === "camera") return t("device.camera")
    if (id === "other") return t("device.other")
    return consoleNames[id] || ""
  }
  // "1080p60": the usual short form of a video mode.
  function modeShort(m) { return m ? m.height + "p" + Math.round(m.fps) : "" }
  function screenShort(sc) {
    if (!sc || !sc.height) return ""
    return sc.height >= 2100 ? "4K" : sc.height >= 1400 ? "1440p" : sc.height + "p"
  }
  property bool modesOpen: false

  function shortName(id) {
    var names = {"playstation-5": "PS5", "playstation-4": "PS4", "xbox-series": "Xbox", "xbox-one": "Xbox",
      "switch-2": "Switch 2", "switch": "Switch", "steam-deck": "Steam Deck", "pc": "PC"}
    return names[id] || (id === "camera" ? t("device.camera") : t("device.other"))
  }
  // A Remote Play session runs in the Console window: it takes the place of the card.
  readonly property string remoteSession: playing && s.session && s.session.remote ? s.session.remote : ""
  readonly property bool psInstalled: (s.remoteSetup && s.remoteSetup.bridge) || (rp.ps && rp.ps.installed)
  readonly property string title: {
    if (remoteSession !== "") return remoteSession
    if (heroPs) return heroPs.nickname
    var name = consoleName(s.console || "")
    if (name !== "" && s.console !== "other") return name
    return hasCard ? s.card.name : t("title")
  }

  function duration(since) {
    var minutes = Math.max(0, Math.floor((Date.now() / 1000 - since) / 60))
    if (minutes < 1) return t("state.justStarted")
    var h = Math.floor(minutes / 60)
    return h > 0 ? t("duration.hours").arg(h).arg(minutes % 60) : t("duration.minutes").arg(minutes)
  }
  function fps(value) { return Commons.I18n.formatNumber ? Commons.I18n.formatNumber(value) : String(value) }
  readonly property string modeLine: s.mode ? t("mode.line").arg(s.mode.width).arg(s.mode.height).arg(fps(s.mode.fps)) : ""
  readonly property string meta: {
    if (remoteSession !== "") return t("remote.sessionMeta").arg(live && live.since ? duration(live.since) : t("state.starting"))
    if (heroPs) return psLine(heroPs)
    if (!hasCard) return remoteOnly ? t("remote.title") : t("state.nocard")
    if (playing && live && live.since) return duration(live.since)
    if (playing) return t("state.starting")
    return title === s.card.name ? t("state.ready") : t("state.readyOn").arg(s.card.name)
  }
  // The screen the player is on, known while it runs.
  readonly property string outLabel: {
    var h = live && live.displayHeight ? live.displayHeight : (s.screen ? s.screen.height : 0)
    return h >= 2100 ? "4K" : h >= 1400 ? "1440p" : h > 0 ? h + "p" : ""
  }

  // Every cursor target of the current state, top to bottom.
  readonly property var targets: {
    var list = []
    if (page !== "home") list.push("back")
    if (page === "link") {
      if (linkStep === 1) list.push("link:next")
      else if (linkStep === 2) list.push("link:login", "link:paste")
      else if (linkStep === 3) list.push("link:submit")
      else list.push("link:play")
      return list
    }
    if (showRemote) {
      if (!psInstalled) list.push("rp:ps-setup")
      else if (psLinked.length === 0) list.push("rp:ps-link")
      else if (!psHero || page !== "home") for (var r = 0; r < psLinked.length; r++) {
        list.push("rp:ps-play:" + psLinked[r].nickname)
        if (psLinked[r].state === "standby") list.push("rp:ps-wake:" + psLinked[r].nickname)
      }
      list.push(rp.xbox.installed ? "rp:xbox-play" : "rp:xbox-install")
      if (rp.xbox.installed) list.push("rp:cloud")
    }
    if (page === "home" && rp.running !== "") list.push("rp:fullscreen", "rp:stop")
    if (psHero) {
      // The hero's Play comes first, before the other platforms.
      list.unshift("primary")
    }
    if (page === "home" && (hasCard || remoteSession !== "")) {
      list.push("primary")
      if (playing) {
        if (rec.available) list.push("record", "save")
        list.push("quit")
      }
      list.push("tile:sharpen", "tile:edges", "tile:frames")
      if (tile === "sharpen") for (var u = 0; u < upscalers.length; u++) list.push("up:" + upscalers[u])
      if (tile === "edges") for (var a = 0; a < aaModes.length; a++) list.push("aa:" + aaModes[a])
      if (tile === "frames") {
        if (framegenReady) {
          list = list.concat(fgOptions)
          list.push("method:mvtools", "method:rife")
        } else list.push("fg:setup")
      }
    }
    if (page === "home") list.push("nav:settings", "nav:remote", "nav:keys")
    if (page === "settings") list.push("capture")
    if (page === "settings" && hasCard) {
      list.push("device")
      if (devicesOpen) for (var i = 0; i < consoleIds.length; i++) list.push("console:" + consoleIds[i])
      list.push("mode")
      if (modesOpen) {
        list.push("mode:auto")
        var ms = s.modes || []
        for (var j = 0; j < ms.length; j++) list.push("mode:" + ms[j].id)
      }
      list.push("hdr")
      if (rec.available) list.push("replay")
      if (s.remoteSetup && s.remoteSetup.passcodeSaved) list.push("rp:forget-pin")
      list.push("autoOpen", "launcher")
      if (playing) list.push("reconnect")
    }
    return list
  }
  property int cursor: -1
  readonly property string current: cursor >= 0 && cursor < targets.length ? targets[cursor] : ""
  onTargetsChanged: if (cursor >= targets.length) cursor = targets.length - 1
  function point(id) { root.cursor = root.targets.indexOf(id) }
  function move(step) {
    if (root.cursor < 0) { root.cursor = 0; return }
    root.cursor = Math.max(0, Math.min(root.targets.length - 1, root.cursor + step))
  }

  // Starting a game or bringing its window up: the window takes over, the panel gets out of the way.
  readonly property var closesPanel: ["primary", "link:play", "rp:xbox-play", "rp:cloud", "rp:fullscreen"]
  function activate(id) {
    if (closesPanel.indexOf(id) >= 0 || id.indexOf("rp:ps-play:") === 0) Qt.callLater(root.close)
    if (id === "primary" && root.psHero) root.act(["remote", "play", "ps", root.heroPs.nickname])
    else if (id === "primary") root.act(["open"])
    else if (id === "capture") root.act(["set", "captureCard", root.captureMode === "auto" ? "on" : root.captureMode === "on" ? "off" : "auto"])
    else if (id === "back") root.go(root.page === "link" ? "remote" : "home")
    else if (id.indexOf("nav:") === 0) root.go(id.slice(4))
    else if (id.indexOf("tile:") === 0) root.tile = root.tile === id.slice(5) ? "" : id.slice(5)
    else if (id === "rp:ps-setup") root.act(["remote", "setup"])
    else if (id === "rp:forget-pin") root.act(["remote", "forget-pin"])
    else if (id === "rp:ps-link") root.startLink()
    else if (id === "link:next") root.linkStep = root.accountKnown ? 3 : 2
    else if (id === "link:login") root.act(["remote", "login"])
    else if (id === "link:paste") { root.linkStartedAt = Date.now() / 1000 - 0.5; root.act(["remote", "paste"]) }
    else if (id === "link:submit") root.submitPin()
    else if (id === "link:play") { root.act(["remote", "play", "ps", root.psLinked.length > 0 ? root.psLinked[0].nickname : root.linkName]); root.go("home") }
    else if (id.indexOf("rp:ps-play:") === 0) root.act(["remote", "play", "ps", id.slice(11)])
    else if (id.indexOf("rp:ps-wake:") === 0) root.act(["remote", "wake", "ps", id.slice(11)])
    else if (id === "rp:xbox-install" && !rp.xbox.installing) root.act(["remote", "install", "xbox"])
    else if (id === "rp:xbox-play") root.act(["remote", "play", "xbox"])
    else if (id === "rp:cloud") root.act(["remote", "cloud"])
    else if (id === "rp:fullscreen") root.act(["remote", "fullscreen"])
    else if (id === "rp:stop") root.act(["remote", "stop"])
    else if (id === "reconnect") root.act(["reconnect"])
    else if (id === "quit") root.act(["quit"])
    else if (id.indexOf("up:") === 0) root.act(["set", "upscaler", id.slice(3)])
    else if (id === "fg:off") root.act(["set", "framegen", "off"])
    else if (id === "fg:60" || id === "fg:120") root.act(["set", "framegen", id.slice(3)])
    else if (id === "fg:setup") root.act(["setup-framegen"])
    else if (id === "method:rife" && !rifeReady) root.act(["setup-framegen"])
    else if (id.indexOf("method:") === 0) root.act(["set", "framegenMethod", id.slice(7)])
    else if (id === "hdr") root.act(["set", "hdr", conf.hdr ? "off" : "on"])
    else if (id.indexOf("aa:") === 0) root.act(["set", "antialias", id.slice(3)])
    else if (id === "autoOpen") root.act(["set", "autoOpen", conf.autoOpen ? "off" : "on"])
    else if (id === "launcher") root.act(["launcher", s.launcher ? "off" : "on"])
    else if (id === "record") { root.now = Date.now(); root.act(["record", "toggle"]) }
    else if (id === "save") { if (rec.replay) root.act(["record", "save"]) }
    else if (id === "replay") root.act(["set", "replay", conf.replay ? "off" : "on"])
    else if (id === "device") root.devicesOpen = !root.devicesOpen
    else if (id === "mode") root.modesOpen = !root.modesOpen
    else if (id.indexOf("mode:") === 0) { root.act(["set", "mode", id.slice(5)]); root.modesOpen = false }
    else if (id.indexOf("console:") === 0) { root.act(["console", id.slice(8)]); root.devicesOpen = false }
  }
  readonly property string fgValue: !conf.framegen ? "fg:off" : ("fg:" + (conf.framegenTarget || 60))

  component Label: Text {
    textFormat: Text.PlainText
    font.family: root.family
    color: root.fg
    font.pixelSize: Style.font.body
    elide: Text.ElideRight
  }

  component Caption: Label {
    color: root.dim
    font.pixelSize: Style.font.caption
    elide: Text.ElideNone
    wrapMode: Text.WordWrap
    lineHeight: 1.2
  }

  // A group of rows on a soft card.
  component Card: Rectangle {
    default property alias content: cardColumn.data
    width: parent ? parent.width : 0
    height: cardColumn.implicitHeight + Style.space(12)
    radius: Style.cornerRadius
    color: root.well
    Column {
      id: cardColumn
      x: Style.space(4)
      y: Style.space(6)
      width: parent.width - Style.space(8)
      spacing: Style.space(2)
    }
  }

  // One choice in a segmented track; a second line carries its cost.
  component Segment: Item {
    id: seg
    property string target: ""
    property string label: ""
    property string detail: ""
    property bool selected: false
    implicitHeight: segColumn.implicitHeight + Style.space(detail !== "" ? 10 : 14)

    Rectangle {
      anchors.fill: parent
      radius: Style.cornerRadius
      color: seg.selected ? Qt.rgba(Commons.Color.accent.r, Commons.Color.accent.g, Commons.Color.accent.b, 0.18) : "transparent"
    }
    CursorSurface {
      anchors.fill: parent
      hasCursor: root.current === seg.target
      current: false
      foreground: root.fg
      fill: root.hoverFill
      currentFill: root.selectedFill
    }
    Column {
      id: segColumn
      anchors.centerIn: parent
      width: parent.width - Style.space(4)
      Label {
        width: parent.width
        horizontalAlignment: Text.AlignHCenter
        text: seg.label
        color: seg.selected ? Commons.Color.accent : root.fg
        font.bold: seg.selected
        font.pixelSize: Style.font.bodySmall
      }
      Label {
        visible: seg.detail !== ""
        width: parent.width
        horizontalAlignment: Text.AlignHCenter
        text: seg.detail
        color: root.dim
        font.pixelSize: Style.font.caption
      }
    }
    MouseArea {
      anchors.fill: parent
      hoverEnabled: true
      cursorShape: Qt.PointingHandCursor
      onContainsMouseChanged: if (containsMouse) root.point(seg.target)
      onClicked: root.activate(seg.target)
    }
  }

  // A big button, like Play on home: filled for the main action, quiet for the second one.
  component BigButton: Rectangle {
    id: big
    property string target: ""
    property string label: ""
    property string detail: ""
    property bool primary: true
    property bool enabled: true
    height: Style.space(detail !== "" ? 48 : 44)
    radius: Style.cornerRadius + 2
    opacity: enabled ? 1 : 0.5
    color: primary ? Commons.Color.accent : (root.current === target ? root.hoverFill : root.track)
    border.width: root.current === target ? 2 : 0
    border.color: root.fg
    Column {
      anchors.centerIn: parent
      Label {
        anchors.horizontalCenter: parent.horizontalCenter
        text: big.label
        color: big.primary ? root.bg : root.fg
        font.bold: big.primary
        font.pixelSize: big.primary ? Style.font.body + 1 : Style.font.bodySmall
      }
      Label {
        visible: big.detail !== ""
        anchors.horizontalCenter: parent.horizontalCenter
        text: big.detail
        color: root.dim
        font.pixelSize: Style.font.caption
      }
    }
    MouseArea {
      anchors.fill: parent
      hoverEnabled: true
      cursorShape: big.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
      onContainsMouseChanged: if (containsMouse) root.point(big.target)
      onClicked: if (big.enabled) root.activate(big.target)
    }
  }

  // Remote Play: one card per platform, with its icon, name, state, steps and actions.
  component PlatformCard: Rectangle {
    id: card
    property string glyph: ""
    property string name: ""
    property string line: ""
    property color dot: root.dim
    property var steps: []
    property string note: ""
    property string primaryTarget: ""
    property string primaryLabel: ""
    property bool primaryEnabled: true
    property string secondaryTarget: ""
    property string secondaryLabel: ""
    property string secondaryDetail: ""
    width: parent ? parent.width : 0
    height: cardCol.implicitHeight + Style.space(32)
    radius: Style.cornerRadius + 4
    color: root.well
    Column {
      id: cardCol
      x: Style.space(16)
      y: Style.space(16)
      width: parent.width - Style.space(32)
      spacing: Style.space(14)
      Row {
        width: parent.width
        spacing: Style.space(12)
        Rectangle {
          width: Style.space(44); height: width
          radius: Style.cornerRadius + 2
          color: root.track
          Label { anchors.centerIn: parent; text: card.glyph; font.pixelSize: Style.font.display }
        }
        Column {
          anchors.verticalCenter: parent.verticalCenter
          width: parent.width - Style.space(56)
          spacing: Style.space(2)
          Label { width: parent.width; text: card.name; font.bold: true; font.pixelSize: Style.font.heading }
          Row {
            width: parent.width
            spacing: Style.space(6)
            Rectangle { anchors.verticalCenter: parent.verticalCenter; width: Style.space(8); height: width; radius: width / 2; color: card.dot }
            Label { width: parent.width - Style.space(14); text: card.line; color: root.dim; font.pixelSize: Style.font.bodySmall }
          }
        }
      }
      Column {
        visible: card.steps.length > 0
        width: parent.width
        spacing: Style.space(8)
        Repeater {
          model: card.steps
          Row {
            required property string modelData
            required property int index
            width: cardCol.width
            spacing: Style.space(10)
            Label { id: stepNo; width: Style.space(56); text: root.t("remote.stepLabel").arg(index + 1); color: Commons.Color.accent; font.bold: true; font.pixelSize: Style.font.bodySmall }
            Caption { width: parent.width - stepNo.width - Style.space(10); text: modelData; color: root.fg; font.pixelSize: Style.font.bodySmall }
          }
        }
      }
      Caption {
        visible: card.note !== ""
        width: parent.width
        font.pixelSize: Style.font.bodySmall
        text: card.note
      }
      Row {
        id: cardButtons
        width: parent.width
        spacing: Style.space(8)
        BigButton {
          width: card.secondaryTarget !== "" ? (cardButtons.width - cardButtons.spacing) / 2 : cardButtons.width
          target: card.primaryTarget
          label: card.primaryLabel
          enabled: card.primaryEnabled
        }
        BigButton {
          visible: card.secondaryTarget !== ""
          width: (cardButtons.width - cardButtons.spacing) / 2
          primary: false
          target: card.secondaryTarget
          label: card.secondaryLabel
          detail: card.secondaryDetail
        }
      }
    }
  }

  // A row with a label, optional second line and a switch or a value.
  component SettingRow: CursorSurface {
    id: row
    property string target: ""
    property string label: ""
    property string detail: ""
    property string value: ""
    property bool showSwitch: false
    property bool checked: false

    width: parent ? parent.width : 0
    implicitHeight: rowContent.implicitHeight + Style.spacing.rowPaddingX
    hasCursor: root.current === target
    current: false
    foreground: root.fg
    fill: root.hoverFill
    currentFill: root.selectedFill

    MouseArea {
      anchors.fill: parent
      hoverEnabled: true
      cursorShape: Qt.PointingHandCursor
      onContainsMouseChanged: if (containsMouse) root.point(row.target)
      onClicked: root.activate(row.target)
    }
    Item {
      id: rowContent
      anchors.left: parent.left
      anchors.right: parent.right
      anchors.verticalCenter: parent.verticalCenter
      anchors.leftMargin: Style.space(8)
      anchors.rightMargin: Style.space(8)
      implicitHeight: Math.max(rowText.implicitHeight, rowSwitch.visible ? rowSwitch.implicitHeight : 0)
      Column {
        id: rowText
        anchors.left: parent.left
        anchors.right: rowSwitch.visible ? rowSwitch.left : rowValue.left
        anchors.rightMargin: Style.space(8)
        anchors.verticalCenter: parent.verticalCenter
        spacing: Style.space(1)
        Label { width: parent.width; text: row.label }
        Caption { width: parent.width; visible: row.detail !== ""; text: row.detail }
      }
      Label {
        id: rowValue
        visible: !row.showSwitch
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        text: row.value
        color: Commons.Color.accent
      }
      ToggleSwitch {
        id: rowSwitch
        visible: row.showSwitch
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        checked: row.checked
        interactive: false
        foreground: root.fg
      }
    }
  }

  KeyboardPanel {
    id: panel
    anchorItem: root.anchorItem
    owner: root.barIdentity
    bar: root.bar
    open: root.opened
    centerOnBar: false
    focusTarget: keyCatcher
    contentWidth: panel.fittedContentWidth(Style.space(420))
    contentHeight: panel.fittedContentHeight(column.implicitHeight)

    PanelKeyCatcher {
      id: keyCatcher
      anchors.fill: parent
      onCloseRequested: root.page !== "home" ? root.go("home") : root.close()
      onTabRequested: function(direction) { root.switchPanel(direction) }
      onMoveRequested: function(dx, dy) { root.move(dy !== 0 ? dy : dx) }
      onActivateRequested: root.activate(root.current !== "" ? root.current : "primary")

      // Small screens (a 13" laptop): the card stops at the screen edge and the content scrolls.
      Flickable {
        id: scroller
        anchors.fill: parent
        contentWidth: width
        contentHeight: column.implicitHeight
        clip: true
        interactive: contentHeight > height + 1
        boundsBehavior: Flickable.StopAtBounds
      Column {
        id: column
        width: scroller.width
        spacing: Style.space(14)

        // ---------- Subpages: back to home ----------
        Item {
          visible: root.page !== "home"
          width: parent.width
          implicitHeight: backLabel.implicitHeight + Style.space(8)
          Rectangle {
            anchors.fill: parent
            radius: Style.cornerRadius
            color: root.current === "back" ? root.hoverFill : "transparent"
          }
          Label {
            id: backLabel
            x: Style.space(4)
            anchors.verticalCenter: parent.verticalCenter
            text: "‹  " + (root.page === "settings" ? root.t("nav.settings") : root.page === "remote" ? root.t("remote.title")
              : root.page === "link" ? root.t("link.title").arg(root.linkName) : root.t("keys.title"))
            font.pixelSize: Style.font.heading
            font.bold: true
          }
          Label {
            visible: root.page === "link" && root.linkStep < 4
            anchors.right: parent.right
            anchors.rightMargin: Style.space(4)
            anchors.verticalCenter: parent.verticalCenter
            text: root.t("link.stepOf").arg(Math.min(root.linkStep, 3))
            color: root.dim
            font.pixelSize: Style.font.caption
          }
          Label {
            visible: root.page === "remote"
            anchors.right: parent.right
            anchors.rightMargin: Style.space(4)
            anchors.verticalCenter: parent.verticalCenter
            text: root.t("remote.delay")
            color: root.dim
            font.pixelSize: Style.font.caption
          }
          MouseArea {
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onContainsMouseChanged: if (containsMouse) root.point("back")
            onClicked: root.activate("back")
          }
        }

        // ---------- Home: a Remote Play stream is running ----------
        PlatformCard {
          visible: root.page === "home" && root.rp.running !== ""
          glyph: root.rp.running === "ps" ? "󰐔" : "󰖹"
          name: root.rp.running === "ps" ? (root.psLinked.length > 0 ? root.psLinked[0].nickname : root.t("remote.ps")) : root.t("remote.xbox")
          line: root.t("remote.running")
          dot: root.hostWidget ? root.hostWidget.green : Commons.Color.accent
          primaryTarget: "rp:fullscreen"
          primaryLabel: root.t("remote.fullscreen")
          secondaryTarget: "rp:stop"
          secondaryLabel: root.t("remote.stop")
        }

        // ---------- Home: the picture (live while playing, drawn while not), name and state ----------
        Rectangle {
          id: hero
          visible: root.page === "home" && (root.hasCard || root.playing || root.psHero || !root.remoteOnly)
          width: parent.width
          height: heroPic.height + heroCap.implicitHeight + Style.space(28)
          radius: Style.cornerRadius + 4
          color: root.track
        ClippingRectangle {
          id: heroPic
          width: parent.width
          height: root.psHero ? Math.round(width * 0.34) : Math.round(width * 9 / 16)
          radius: Style.cornerRadius + 4
          color: root.track

          // The live picture: the player's own window, copied by the compositor on
          // the GPU while the panel is open. Snapshots below are the fallback.
          // The window may be any shape (tiled, narrow, full screen); mpv centres the
          // 16:9 picture inside it. Scale and shift the copy so only the picture shows.
          Item {
            id: liveBox
            anchors.fill: parent
            clip: true
            visible: root.playing && liveView.hasContent
            readonly property real sw: liveView.sourceSize.width > 0 ? liveView.sourceSize.width : 16
            readonly property real sh: liveView.sourceSize.height > 0 ? liveView.sourceSize.height : 9
            readonly property real vw: Math.min(sw, sh * 16 / 9)
            readonly property real vh: vw * 9 / 16
            readonly property real k: width / vw
            ScreencopyView {
              id: liveView
              x: -(liveBox.sw - liveBox.vw) / 2 * liveBox.k
              y: -(liveBox.sh - liveBox.vh) / 2 * liveBox.k
              width: liveBox.sw * liveBox.k
              height: liveBox.sh * liveBox.k
              captureSource: root.playerWindow
              live: root.opened && root.playing && root.playerWindow !== null
              constraintSize: Qt.size(Math.max(64, width), Math.max(64, height))
            }
          }

          // Snapshots, double-buffered: a new snapshot loads into the
          // hidden image and takes over only once it is ready, so it never flickers.
          Item {
            id: shot
            anchors.fill: parent
            property int front: 0
            property bool any: false
            readonly property string url: root.playing && root.hostWidget && root.hostWidget.snapshot !== ""
              ? "file://" + root.hostWidget.snapshot + "?" + root.hostWidget.snapshotStamp : ""
            visible: root.playing && any && !liveBox.visible
            onUrlChanged: {
              if (url === "") { any = false; return }
              var back = front === 0 ? shotB : shotA
              back.source = url
            }
            function ready(index) { front = index; any = true }

            Image {
              id: shotA
              anchors.fill: parent
              cache: false
              asynchronous: true
              fillMode: Image.PreserveAspectCrop
              sourceSize.width: 860
              opacity: shot.front === 0 ? 1 : 0
              onStatusChanged: if (status === Image.Ready && source !== "") shot.ready(0)
            }
            Image {
              id: shotB
              anchors.fill: parent
              cache: false
              asynchronous: true
              fillMode: Image.PreserveAspectCrop
              sourceSize.width: 860
              opacity: shot.front === 1 ? 1 : 0
              onStatusChanged: if (status === Image.Ready && source !== "") shot.ready(1)
            }
          }

          // Not playing: the connection, drawn with what is known about it.
          Column {
            visible: !shot.visible && !liveBox.visible && root.hasCard
            anchors.centerIn: parent
            width: parent.width - Style.space(32)
            spacing: Style.space(10)
            ConnectionScene {
              width: parent.width
              fg: root.fg
              dim: root.dim
              accent: Commons.Color.accent
              good: root.hostWidget ? root.hostWidget.green : Commons.Color.accent
              urgent: Commons.Color.urgent
              screenFill: root.well
              dark: Qt.darker(root.bg, 1.35)
              family: root.family
              kind: root.s.console || ""
              deviceLabel: root.shortName(root.s.console || "")
              cardLabel: root.hasCard ? root.s.card.name.replace(/^Elgato /, "") : ""
              usbSpeed: root.hasCard ? root.s.card.usbSpeed : 0
              inputLabel: root.modeShort(root.s.mode)
              modeTop: root.screenShort(root.s.screen)
              modeBottom: root.s.screen && root.s.screen.refresh ? root.t("scene.hz").arg(root.s.screen.refresh) : ""
              screenLabel: root.t("scene.screen")
              sound: (root.s.audio || "") !== ""
              soundLabel: root.t((root.s.audio || "") !== "" ? "scene.sound" : "scene.noSound")
              animate: root.opened && !root.playing
              pulseDuration: Style.duration(1100)
            }
            Caption {
              visible: root.playing
              width: parent.width
              horizontalAlignment: Text.AlignHCenter
              text: root.t("state.starting")
            }
          }

          // Remote Play: the linked PlayStation, drawn.
          DeviceDrawing {
            visible: root.psHero
            anchors.centerIn: parent
            height: parent.height - Style.space(24)
            width: height * 72 / 92
            kind: "playstation-5"
            fg: root.fg
            dark: Qt.darker(root.bg, 1.35)
            well: root.well
            accent: Commons.Color.accent
            good: root.hostWidget ? root.hostWidget.green : Commons.Color.accent
            urgent: Commons.Color.urgent
          }

          // No card: what to plug in where.
          Column {
            visible: !root.hasCard && !root.psHero && !root.playing
            anchors.centerIn: parent
            width: parent.width - Style.space(48)
            spacing: Style.space(8)
            Label {
              anchors.horizontalCenter: parent.horizontalCenter
              text: "󰡁"  // md-video_input_hdmi
              color: root.dim
              font.pixelSize: Style.font.display * 2
            }
            Label {
              width: parent.width
              horizontalAlignment: Text.AlignHCenter
              text: root.t("state.nocard")
              font.pixelSize: Style.font.title
              font.bold: true
            }
            Caption { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: root.t("nocard.body") }
          }

          // Playing: delay, frames and scale over the picture.
          Rectangle {
            visible: root.playing
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: overlay.implicitHeight + Style.space(36)
            gradient: Gradient {
              GradientStop { position: 0.0; color: "transparent" }
              GradientStop { position: 0.65; color: Qt.rgba(0, 0, 0, 0.78) }
            }
            Item {
              id: overlay
              anchors.left: parent.left
              anchors.right: parent.right
              anchors.bottom: parent.bottom
              anchors.margins: Style.space(12)
              implicitHeight: Math.max(age.implicitHeight, frames.implicitHeight)
              Column {
                id: age
                anchors.left: parent.left
                anchors.bottom: parent.bottom
                Label {
                  text: root.live && root.live.ageMs !== null && root.live.ageMs !== undefined
                    ? root.t("latency.value").arg(root.live.ageMs) : root.t("state.starting")
                  color: "white"
                  font.pixelSize: Style.font.displayLarge + 8
                  font.bold: true
                }
                Label { text: root.t("latency.caption"); color: Qt.rgba(1, 1, 1, 0.8); font.pixelSize: Style.font.bodySmall }
              }
              Column {
                id: frames
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                Label {
                  anchors.right: parent.right
                  text: !root.live ? "" : root.live.dropped > 0
                    ? root.t("live.fpsDropped").arg(root.fps(root.live.fps)).arg(root.live.dropped)
                    : root.t("live.fps").arg(root.fps(root.live.fps))
                  color: root.live && root.live.dropped > 0 ? Commons.Color.urgent : "white"
                  font.pixelSize: Style.font.bodySmall
                }
                Label {
                  anchors.right: parent.right
                  text: root.s.mode && root.outLabel !== "" ? root.t("live.scale").arg(root.s.mode.height + "p").arg(root.outLabel) : ""
                  color: Qt.rgba(1, 1, 1, 0.8)
                  font.pixelSize: Style.font.bodySmall
                }
              }
            }
          }
        }

          Column {
            id: heroCap
            anchors.top: heroPic.bottom
            anchors.topMargin: Style.space(12)
            x: Style.space(16)
            width: parent.width - Style.space(32)
            spacing: Style.space(4)
            Label { width: parent.width; text: root.title; font.pixelSize: Style.font.heading + 4; font.bold: true }
            Row {
              spacing: Style.space(6)
              Rectangle {
                visible: root.hasCard || (root.psHero && root.heroPs.state !== "away")
                anchors.verticalCenter: parent.verticalCenter
                width: Style.space(8); height: width; radius: width / 2
                color: root.hostWidget ? root.hostWidget.green : Commons.Color.accent
              }
              Label { text: root.meta; color: root.dim; font.pixelSize: Style.font.bodySmall }
            }
          }
        }

        // ---------- Home: the one big action, and what to do while playing ----------
        Rectangle {
          visible: root.page === "home" && (root.hasCard || root.remoteSession !== "" || root.psHero)
          width: parent.width
          height: Style.space(52)
          radius: Style.cornerRadius + 2
          color: Commons.Color.accent
          border.width: root.current === "primary" ? 2 : 0
          border.color: root.fg
          Row {
            anchors.centerIn: parent
            spacing: Style.space(12)
            Label {
              anchors.verticalCenter: parent.verticalCenter
              text: root.playing ? root.t("action.show") : root.t("action.play")
              color: root.bg
              font.bold: true
              font.pixelSize: Style.font.heading
            }
            Label {
              visible: !root.playing
              anchors.verticalCenter: parent.verticalCenter
              text: root.t("play.hint")
              color: Qt.rgba(root.bg.r, root.bg.g, root.bg.b, 0.75)
              font.pixelSize: Style.font.caption
            }
          }
          MouseArea {
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onContainsMouseChanged: if (containsMouse) root.point("primary")
            onClicked: root.activate("primary")
          }
        }
        Row {
          id: playRow
          visible: root.page === "home" && root.playing
          width: parent.width
          spacing: Style.space(8)
          Repeater {
            model: (root.rec.available ? ["record", "save"] : []).concat(["quit"])
            Rectangle {
              id: playBtn
              required property string modelData
              readonly property bool recording: modelData === "record" && root.rec.recording === true
              readonly property bool usable: modelData !== "save" || root.rec.replay === true
              width: (playRow.width - playRow.spacing * ((root.rec.available ? 3 : 1) - 1)) / (root.rec.available ? 3 : 1)
              height: playBtnLabel.implicitHeight + Style.space(18)
              radius: Style.cornerRadius
              opacity: usable ? 1 : 0.45
              color: recording ? Qt.rgba(Commons.Color.urgent.r, Commons.Color.urgent.g, Commons.Color.urgent.b, 0.16)
                : root.current === modelData ? root.hoverFill : root.well
              Row {
                anchors.centerIn: parent
                spacing: Style.space(6)
                Rectangle {
                  id: recDot
                  visible: playBtn.modelData === "record"
                  anchors.verticalCenter: parent.verticalCenter
                  width: Style.space(8); height: width; radius: width / 2
                  color: Commons.Color.urgent
                  SequentialAnimation on opacity {
                    running: playBtn.recording && root.opened && Style.duration(700) > 0
                    loops: Animation.Infinite
                    NumberAnimation { from: 1; to: 0.3; duration: Style.duration(700) }
                    NumberAnimation { from: 0.3; to: 1; duration: Style.duration(700) }
                    onRunningChanged: if (!running) recDot.opacity = 1
                  }
                }
                Label {
                  id: playBtnLabel
                  text: playBtn.modelData === "save" ? root.t("record.save")
                    : playBtn.modelData === "quit" ? (root.remoteSession !== "" ? root.t("remote.stop") : root.t("action.quit"))
                    : playBtn.recording ? root.t("record.stop").arg(root.clock(root.rec.since)) : root.t("record.start")
                  color: playBtn.recording ? Commons.Color.urgent : root.fg
                  font.pixelSize: Style.font.bodySmall
                }
              }
              MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: playBtn.usable ? Qt.PointingHandCursor : Qt.ArrowCursor
                onContainsMouseChanged: if (containsMouse) root.point(playBtn.modelData)
                onClicked: root.activate(playBtn.modelData)
              }
            }
          }
        }
        Caption {
          visible: root.page === "home" && root.playing && (root.rec.lastSaved || "") !== ""
          width: parent.width
          elide: Text.ElideMiddle
          wrapMode: Text.NoWrap
          text: root.t("record.saved").arg(root.rec.lastSaved || "")
        }

        // ---------- Home: three tiles; a tap opens its choices underneath ----------
        Row {
          id: tileRow
          visible: root.page === "home" && root.hasCard
          width: parent.width
          spacing: Style.space(8)
          Repeater {
            model: [
              ["sharpen", root.t("tile.sharpen"), root.t("upscale." + (root.conf.upscaler || "fsr")), root.outLabel !== "" ? root.t("tile.sharpenSub").arg(root.outLabel) : ""],
              ["edges", root.t("tile.edges"), root.aaMode === "off" ? root.t("upscale.off") : root.aaMode.toUpperCase(), root.t("tile.edgesSub")],
              ["frames", root.t("tile.frames"), !root.conf.framegen ? root.t("framegen.off") : root.t("framegen.fps").arg(root.conf.framegenTarget || 60), !root.conf.framegen ? root.t("tile.framesSub") : root.t("framegen.method." + root.method)]
            ]
            Rectangle {
              id: tileBox
              required property var modelData
              readonly property bool open: root.tile === modelData[0]
              width: (tileRow.width - tileRow.spacing * 2) / 3
              height: tileCol.implicitHeight + Style.space(24)
              radius: Style.cornerRadius + 2
              color: open ? Qt.rgba(Commons.Color.accent.r, Commons.Color.accent.g, Commons.Color.accent.b, 0.16)
                : root.current === "tile:" + modelData[0] ? root.hoverFill : root.well
              border.width: open || root.current === "tile:" + modelData[0] ? 1 : 0
              border.color: Commons.Color.accent
              Column {
                id: tileCol
                x: Style.space(12)
                y: Style.space(12)
                width: parent.width - Style.space(24)
                spacing: Style.space(3)
                Label { width: parent.width; text: tileBox.modelData[1]; color: tileBox.open ? Commons.Color.accent : root.dim; font.pixelSize: Style.font.caption }
                Label { width: parent.width; text: tileBox.modelData[2]; font.bold: true }
                Label { width: parent.width; text: tileBox.modelData[3]; color: root.dim; font.pixelSize: Style.font.caption }
              }
              MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onContainsMouseChanged: if (containsMouse) root.point("tile:" + tileBox.modelData[0])
                onClicked: root.activate("tile:" + tileBox.modelData[0])
              }
            }
          }
        }

        // ---------- Problems with the card itself ----------
        Repeater {
          model: root.s.warnings || []
          Caption {
            required property string modelData
            width: column.width
            text: "󰀪  " + root.t(modelData === "usb2" ? "warn.usb2" : "warn.nosound")
            color: modelData === "usb2" ? Commons.Color.urgent : root.fg
          }
        }

        // ---------- The open tile's choices ----------
        Rectangle {
          visible: root.page === "home" && root.hasCard && root.tile !== ""
          width: parent.width
          height: pictureCard.implicitHeight + Style.space(24)
          radius: Style.cornerRadius
          color: root.well
          Column {
            id: pictureCard
            x: Style.space(12)
            y: Style.space(12)
            width: parent.width - Style.space(24)
            spacing: Style.space(14)

        // ---------- Sharpening ----------
        Column {
          width: parent.width
          spacing: Style.space(6)
          Item {
            visible: root.tile === "sharpen"
            width: parent.width
            implicitHeight: upTitle.implicitHeight
            Label {
              id: upTitle
              text: root.outLabel !== "" ? root.t("upscale.title").arg(root.outLabel) : root.t("upscale.titlePlain")
              font.bold: true
              font.pixelSize: Style.font.bodySmall
            }
            Label {
              anchors.right: parent.right
              text: root.t("upscale.hint." + (root.conf.upscaler || "fsr"))
              color: root.dim
              font.pixelSize: Style.font.caption
            }
          }
          Rectangle {
            visible: root.tile === "sharpen"
            width: parent.width
            height: upRow.implicitHeight + Style.space(8)
            radius: Style.cornerRadius
            color: root.track
            Row {
              id: upRow
              anchors.fill: parent
              anchors.margins: Style.space(4)
              spacing: Style.space(4)
              Repeater {
                model: root.upscalers
                Segment {
                  required property string modelData
                  width: (upRow.width - (root.upscalers.length - 1) * upRow.spacing) / root.upscalers.length
                  target: "up:" + modelData
                  label: root.t("upscale." + modelData)
                  selected: (root.conf.upscaler || "fsr") === modelData
                }
              }
            }
          }
          Caption {
            visible: root.tile === "sharpen" && root.dlssMissing
            width: parent.width
            text: root.t("dlss.missing")
          }
          // Anti-aliasing on the 1080p picture, before sharpening: off, FXAA (soft) or SMAA (sharp edges).
          Item {
            visible: root.tile === "edges"
            width: parent.width
            implicitHeight: aaTitle.implicitHeight
            Label { id: aaTitle; text: root.t("antialias"); font.bold: true; font.pixelSize: Style.font.bodySmall }
            Label {
              anchors.right: parent.right
              text: root.t("antialias.detail")
              color: root.dim
              font.pixelSize: Style.font.caption
              elide: Text.ElideRight
              width: Math.min(implicitWidth, parent.width - aaTitle.implicitWidth - Style.space(12))
              horizontalAlignment: Text.AlignRight
            }
          }
          Rectangle {
            visible: root.tile === "edges"
            width: parent.width
            height: aaRow.implicitHeight + Style.space(8)
            radius: Style.cornerRadius
            color: root.track
            Row {
              id: aaRow
              anchors.fill: parent
              anchors.margins: Style.space(4)
              spacing: Style.space(4)
              Repeater {
                model: root.aaModes
                Segment {
                  required property string modelData
                  width: (aaRow.width - (root.aaModes.length - 1) * aaRow.spacing) / root.aaModes.length
                  target: "aa:" + modelData
                  label: modelData === "off" ? root.t("upscale.off") : modelData.toUpperCase()
                  selected: root.aaMode === modelData
                }
              }
            }
          }
        }

        // ---------- Frame generation ----------
        Column {
          visible: root.tile === "frames"
          width: parent.width
          spacing: Style.space(6)
          Item {
            width: parent.width
            implicitHeight: fgTitle.implicitHeight
            Label { id: fgTitle; text: root.t("framegen.title"); font.bold: true; font.pixelSize: Style.font.bodySmall }
            Label {
              anchors.right: parent.right
              text: root.playing && root.framegenReady ? root.t("framegen.restart") : root.t("framegen.for30")
              color: root.dim
              font.pixelSize: Style.font.caption
            }
          }
          Rectangle {
            visible: root.framegenReady
            width: parent.width
            height: fgRow.implicitHeight + Style.space(8)
            radius: Style.cornerRadius
            color: root.track
            Row {
              id: fgRow
              anchors.fill: parent
              anchors.margins: Style.space(4)
              spacing: Style.space(4)
              Repeater {
                model: [["fg:off", root.t("framegen.off"), ""],
                        ["fg:60", root.t("framegen.fps").arg(60), root.method === "mvtools" ? root.t("framegen.cost").arg(36) : ""],
                        ["fg:120", root.t("framegen.fps").arg(120), ""]].filter(function(o) { return root.fgOptions.indexOf(o[0]) >= 0 })
                Segment {
                  required property var modelData
                  width: (fgRow.width - (root.fgOptions.length - 1) * fgRow.spacing) / root.fgOptions.length
                  target: modelData[0]
                  label: modelData[1]
                  detail: modelData[2]
                  selected: root.fgValue === modelData[0]
                }
              }
            }
          }
          Rectangle {
            visible: root.framegenReady
            width: parent.width
            height: methodRow.implicitHeight + Style.space(8)
            radius: Style.cornerRadius
            color: root.track
            Row {
              id: methodRow
              anchors.fill: parent
              anchors.margins: Style.space(4)
              spacing: Style.space(4)
              Repeater {
                model: ["mvtools", "rife"]
                Segment {
                  required property string modelData
                  width: (methodRow.width - methodRow.spacing) / 2
                  target: "method:" + modelData
                  label: root.t("framegen.method." + modelData)
                  detail: modelData === "rife" && !root.rifeReady ? root.t("framegen.setUp") : root.t("framegen.where." + modelData)
                  selected: root.method === modelData
                }
              }
            }
          }
          Caption {
            visible: root.framegenReady
            width: parent.width
            text: root.t("framegen.hint." + root.method)
          }
          SettingRow {
            visible: !root.framegenReady
            target: "fg:setup"
            label: root.t("framegen.setup")
            detail: root.t("framegen.setupDetail")
            value: "󰒓"
          }
        }
          }
        }


        // ---------- Settings page: what is plugged in ----------
        Card {
          visible: root.page === "settings" && root.hasCard
          SettingRow {
            target: "device"
            label: root.t("device.title")
            detail: root.hasCard ? root.s.card.name : ""
            value: root.consoleName(root.s.console || "") || root.t("device.change")
          }
          Flow {
            visible: root.devicesOpen
            width: parent.width - Style.space(16)
            x: Style.space(8)
            spacing: Style.space(6)
            Repeater {
              model: root.consoleIds
              Rectangle {
                id: chip
                required property string modelData
                readonly property string target: "console:" + modelData
                width: chipLabel.implicitWidth + Style.space(20)
                height: chipLabel.implicitHeight + Style.space(10)
                radius: height / 2
                color: root.s.console === modelData ? Commons.Color.accent
                  : root.current === target ? root.hoverFill : root.track
                Label {
                  id: chipLabel
                  anchors.centerIn: parent
                  text: root.consoleName(chip.modelData)
                  color: root.s.console === chip.modelData ? root.bg : root.fg
                  font.pixelSize: Style.font.bodySmall
                }
                MouseArea {
                  anchors.fill: parent
                  hoverEnabled: true
                  cursorShape: Qt.PointingHandCursor
                  onContainsMouseChanged: if (containsMouse) root.point(chip.target)
                  onClicked: root.activate(chip.target)
                }
              }
            }
          }
          SettingRow {
            target: "mode"
            label: root.t("mode.title")
            detail: root.s.modeAuto ? root.t("mode.autoDetail") : ""
            value: root.modeShort(root.s.mode) + (root.s.modeAuto ? "  " + root.t("mode.auto") : "")
          }
          Flow {
            visible: root.modesOpen
            x: Style.space(8)
            width: parent.width - Style.space(16)
            spacing: Style.space(6)
            Repeater {
              model: [{"id": "auto", "label": root.t("mode.auto")}].concat((root.s.modes || []).map(function(m) {
                return {"id": m.id, "label": root.modeShort(m) + (m.format === "MJPG" ? " MJPG" : "")} }))
              Rectangle {
                id: modeChip
                required property var modelData
                readonly property string target: "mode:" + modelData.id
                readonly property bool chosen: modelData.id === "auto" ? root.s.modeAuto === true
                  : (root.s.modeAuto !== true && root.s.modeId === modelData.id)
                width: modeLabel.implicitWidth + Style.space(20)
                height: modeLabel.implicitHeight + Style.space(10)
                radius: height / 2
                color: chosen ? Commons.Color.accent : root.current === target ? root.hoverFill : root.track
                Label {
                  id: modeLabel
                  anchors.centerIn: parent
                  text: modeChip.modelData.label
                  color: modeChip.chosen ? root.bg : root.fg
                  font.pixelSize: Style.font.bodySmall
                }
                MouseArea {
                  anchors.fill: parent
                  hoverEnabled: true
                  cursorShape: Qt.PointingHandCursor
                  onContainsMouseChanged: if (containsMouse) root.point(modeChip.target)
                  onClicked: root.activate(modeChip.target)
                }
              }
            }
          }
          Caption {
            visible: !root.playing
            width: parent.width
            leftPadding: Style.space(8)
            rightPadding: Style.space(8)
            bottomPadding: Style.space(4)
            text: root.t((root.s.console === "playstation-5" || root.s.console === "playstation-4")
              ? "tip.hdcp." + root.s.console : "tip.hdcp.other")
          }
        }

        // ---------- Link page: three steps, then linked ----------
        Row {
          id: linkBar
          visible: root.page === "link" && root.linkStep < 4
          width: parent.width
          spacing: Style.space(6)
          Repeater {
            model: 3
            Rectangle {
              required property int index
              width: (linkBar.width - linkBar.spacing * 2) / 3
              height: 4
              radius: 2
              color: index < root.linkStep ? Commons.Color.accent : root.track
            }
          }
        }
        Rectangle {
          visible: root.page === "link" && root.linkStep === 1
          width: parent.width
          height: foundRow.implicitHeight + Style.space(24)
          radius: Style.cornerRadius + 2
          color: root.well
          Row {
            id: foundRow
            x: Style.space(12); y: Style.space(12)
            spacing: Style.space(12)
            Rectangle {
              width: Style.space(40); height: width; radius: Style.cornerRadius
              color: root.track
              Label { anchors.centerIn: parent; text: "󰐔"; font.pixelSize: Style.font.heading + 4 }
            }
            Column {
              anchors.verticalCenter: parent.verticalCenter
              spacing: Style.space(2)
              Label { text: root.linkName; font.bold: true }
              Label { text: root.linkHost !== "" ? root.t("link.found") : root.t("remote.away"); color: root.dim; font.pixelSize: Style.font.bodySmall }
            }
          }
        }
        Column {
          visible: root.page === "link" && root.linkStep < 4
          width: parent.width
          spacing: Style.space(8)
          Label {
            width: parent.width
            wrapMode: Text.WordWrap
            text: root.t(root.linkStep === 1 ? "link.s1title" : root.linkStep === 2 ? "link.s2title" : "link.s3title")
            font.bold: true
            font.pixelSize: Style.font.heading + 2
          }
          Caption {
            width: parent.width
            color: root.fg
            font.pixelSize: Style.font.bodySmall
            text: root.t(root.linkStep === 1 ? "link.s1body" : root.linkStep === 2 ? "link.s2body" : "link.s3body")
          }
        }
        // Step 2: sign in once (skipped when the account number is already known)
        Rectangle {
          visible: root.page === "link" && root.linkStep === 2
          width: parent.width
          height: signSteps.implicitHeight + Style.space(28)
          radius: Style.cornerRadius + 2
          color: root.well
          Column {
            id: signSteps
            x: Style.space(14); y: Style.space(14)
            width: parent.width - Style.space(28)
            spacing: Style.space(8)
            Repeater {
              model: ["link.s2a", "link.s2b", "link.s2c"]
              Row {
                required property string modelData
                required property int index
                width: signSteps.width
                spacing: Style.space(10)
                Label { id: sNo; width: Style.space(56); text: root.t("remote.stepLabel").arg(index + 1); color: Commons.Color.accent; font.bold: true; font.pixelSize: Style.font.bodySmall }
                Caption { width: parent.width - sNo.width - Style.space(10); text: root.t(modelData); color: root.fg; font.pixelSize: Style.font.bodySmall }
              }
            }
          }
        }
        Row {
          id: signButtons
          visible: root.page === "link" && root.linkStep === 2
          width: parent.width
          spacing: Style.space(8)
          BigButton { width: (signButtons.width - signButtons.spacing) / 2; target: "link:login"; label: root.t("link.signIn") }
          BigButton { width: (signButtons.width - signButtons.spacing) / 2; target: "link:paste"; label: root.t("link.paste"); primary: false }
        }
        // Step 3: the eight digits, typed straight in
        Item {
          visible: root.page === "link" && root.linkStep === 3
          width: parent.width
          height: Style.space(60)
          TextInput {
            id: pinInput
            width: 1; height: 1; opacity: 0
            maximumLength: 8
            inputMethodHints: Qt.ImhDigitsOnly
            validator: RegularExpressionValidator { regularExpression: /[0-9]{0,8}/ }
            onTextChanged: root.pin = text
            Keys.onReturnPressed: root.submitPin()
            Keys.onEnterPressed: root.submitPin()
            Keys.onEscapePressed: root.go("remote")
          }
          Row {
            anchors.centerIn: parent
            spacing: Style.space(6)
            Repeater {
              model: 8
              Rectangle {
                required property int index
                width: Style.space(38); height: Style.space(52)
                radius: Style.cornerRadius + 2
                color: root.well
                border.width: index === root.pin.length && pinInput.activeFocus ? 2 : 0
                border.color: Commons.Color.accent
                anchors.verticalCenter: parent.verticalCenter
                Label { anchors.centerIn: parent; text: root.pin.length > index ? root.pin.charAt(index) : ""; font.bold: true; font.pixelSize: Style.font.heading + 6 }
              }
            }
          }
          MouseArea { anchors.fill: parent; onClicked: pinInput.forceActiveFocus() }
        }
        BigButton {
          visible: root.page === "link" && root.linkStep === 3
          width: parent.width
          target: "link:submit"
          label: root.linkBusy ? root.t("link.busy") : root.t("link.submit")
          enabled: root.pin.length === 8 && !root.linkBusy
        }
        BigButton {
          visible: root.page === "link" && root.linkStep === 1
          width: parent.width
          target: "link:next"
          label: root.t("link.s1button")
          enabled: root.linkHost !== ""
        }
        Caption {
          visible: root.page === "link" && root.linkStep >= 2 && root.linkStep <= 3
          width: parent.width
          color: root.linkError !== "" ? Commons.Color.urgent : root.dim
          text: root.linkError !== "" ? root.t("link.err." + (["wrong_pin", "not_in_link_mode", "timeout", "wrong_account", "network", "no_address"].indexOf(root.linkError) >= 0 ? root.linkError : "other"))
            : root.linkStep === 3 ? root.t("link.s3note") : root.t("link.s2note")
        }
        // Linked
        Column {
          visible: root.page === "link" && root.linkStep === 4
          width: parent.width
          spacing: Style.space(14)
          topPadding: Style.space(12)
          Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            width: Style.space(72); height: width; radius: width / 2
            color: Qt.rgba(0.62, 0.81, 0.42, 0.16)
            Label { anchors.centerIn: parent; text: "󰄬"; color: root.hostWidget ? root.hostWidget.green : Commons.Color.accent; font.pixelSize: Style.font.display + 12 }
          }
          Label { anchors.horizontalCenter: parent.horizontalCenter; text: root.t("link.doneTitle").arg(root.linkResult.nickname || root.linkName); font.bold: true; font.pixelSize: Style.font.heading + 4 }
          Caption { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: root.t("link.doneBody") }
          BigButton { width: parent.width; target: "link:play"; label: root.t("remote.play") }
        }

        // ---------- Remote Play (Bogen "Current · Panel Remote Play page (v2)") ----------
        // On its own page, and on home when no capture card is plugged in.
        Item {
          visible: root.showRemote && root.page === "home" && !root.psHero
          width: parent.width
          implicitHeight: rpHomeTitle.implicitHeight
          Label { id: rpHomeTitle; text: root.t("remote.title"); font.bold: true; font.pixelSize: Style.font.heading }
          Label { anchors.right: parent.right; anchors.bottom: parent.bottom; text: root.t("remote.delay"); color: root.dim; font.pixelSize: Style.font.caption }
        }
        // PlayStation: install, then link (the three steps), then one card per linked console.
        PlatformCard {
          visible: root.showRemote && (!root.psInstalled || root.psLinked.length === 0)
          glyph: "󰐔"  // md-sony_playstation
          name: root.psNearby.length > 0 ? root.psNearby[0].name : root.t("remote.ps")
          line: !root.psInstalled ? root.t("remote.psInstallLine")
            : root.psNearby.length > 0 ? root.t("remote.foundNotLinked") : root.t("remote.notLinked")
          dot: root.psInstalled ? Commons.Color.warning : root.dim
          note: root.psInstalled ? "" : root.t("remote.psInstallNote")
          primaryTarget: root.psInstalled ? "rp:ps-link" : "rp:ps-setup"
          primaryLabel: root.psInstalled ? root.t("remote.link") : root.t("remote.install")
        }
        Repeater {
          model: root.showRemote && root.psInstalled && !(root.psHero && root.page === "home") ? root.psLinked : []
          PlatformCard {
            required property var modelData
            glyph: "󰐔"
            name: modelData.nickname
            line: (modelData.state === "on" ? root.t("remote.on") : modelData.state === "standby" ? root.t("remote.standby") : root.t("remote.away"))
              + (modelData.via ? "  ·  " + root.t("remote.viaTailscale").arg(modelData.via) : "")
            dot: modelData.state === "away" ? root.dim : (root.hostWidget ? root.hostWidget.green : Commons.Color.accent)
            primaryTarget: "rp:ps-play:" + modelData.nickname
            primaryLabel: root.t("remote.play")
            primaryEnabled: modelData.state !== "away"
            // Resting: wake it without starting a stream.
            secondaryTarget: modelData.state === "standby" ? "rp:ps-wake:" + modelData.nickname : ""
            secondaryLabel: root.t("remote.turnOn")
            secondaryDetail: root.t("remote.turnOnDetail")
            note: modelData.state === "away" ? root.t("remote.offHint") : ""
          }
        }
        // Xbox: install, then Play (Greenlight shows the consoles) and Cloud Gaming.
        PlatformCard {
          visible: root.showRemote
          glyph: "󰖹"  // md-microsoft_xbox
          name: root.t("remote.xbox")
          line: !root.rp.xbox.installed ? (root.rp.xbox.installing ? root.t("remote.installing").arg("Greenlight") : root.t("remote.uses").arg("Greenlight"))
            : root.t("remote.xboxReady")
          dot: root.rp.xbox.installed ? (root.hostWidget ? root.hostWidget.green : Commons.Color.accent) : root.dim
          primaryTarget: root.rp.xbox.installed ? "rp:xbox-play" : "rp:xbox-install"
          primaryLabel: root.rp.xbox.installed ? root.t("remote.play") : root.rp.xbox.installing ? root.t("remote.installingShort") : root.t("remote.install")
          primaryEnabled: root.rp.xbox.installed || !root.rp.xbox.installing
          secondaryTarget: root.rp.xbox.installed ? "rp:cloud" : ""
          secondaryLabel: root.t("remote.cloud")
          secondaryDetail: root.t("remote.cloudShort")
        }
        Caption {
          // Away from home: Tailscale runs, but no device shares the home network yet.
          visible: Boolean(root.showRemote && !root.psHero && root.rp.tailscale && root.rp.tailscale.running && (root.rp.tailscale.routes || []).length === 0)
          width: parent.width
          leftPadding: Style.space(4)
          color: root.fg
          text: root.t("remote.tsHint")
        }
        Caption {
          visible: root.page === "remote"
          width: parent.width
          leftPadding: Style.space(4)
          text: root.t("remote.footer")
        }
        // Home with the PlayStation as the picture, capture cards not hidden: one quiet line.
        Caption {
          visible: root.psHero && !root.remoteOnly
          width: parent.width
          leftPadding: Style.space(4)
          text: root.t("nocard.short")
        }

        // ---------- Settings page: capture card or Remote Play only ----------
        Card {
          visible: root.page === "settings"
          SettingRow {
            target: "capture"
            label: root.t("capture.title")
            detail: root.t("capture.detail." + root.captureMode)
            value: root.t("capture." + root.captureMode)
          }
        }

        // ---------- Settings page: switches ----------
        Card {
          visible: root.page === "settings" && root.hasCard
          SettingRow {
            target: "hdr"
            label: root.t("hdr")
            // What HDR means with this card: real HDR10 from it, or the SDR picture expanded.
            detail: root.t(root.s.hdrInput ? "hdr.detail.real" : "hdr.detail.auto")
            showSwitch: true
            checked: root.conf.hdr === true
          }
          SettingRow {
            visible: root.rec.available === true
            target: "replay"
            label: root.t("replay.title")
            detail: root.t("replay.detail")
            showSwitch: true
            checked: root.conf.replay === true
          }
          SettingRow {
            visible: Boolean(root.s.remoteSetup && root.s.remoteSetup.passcodeSaved === true)
            target: "rp:forget-pin"
            label: root.t("remote.pinSaved")
            detail: root.t("remote.pinSavedDetail")
            value: root.t("remote.forget")
          }
          SettingRow {
            target: "autoOpen"
            label: root.t("settings.autoOpen")
            showSwitch: true
            checked: root.conf.autoOpen === true
          }
          SettingRow {
            target: "launcher"
            label: root.t("settings.launcher")
            showSwitch: true
            checked: root.s.launcher === true
          }
          Caption {
            visible: (root.s.pausedUnits || 0) > 0
            width: parent.width
            leftPadding: Style.space(8)
            bottomPadding: Style.space(4)
            text: root.tn("pause.detail", root.s.pausedUnits || 0).arg(root.s.pausedUnits || 0)
          }
        }

        // ---------- Keys page: every key in the window ----------
        Card {
          visible: root.page === "keys"
          Grid {
            id: keyGrid
            x: Style.space(8)
            width: parent.width - Style.space(16)
            columns: 2
            columnSpacing: Style.space(12)
            rowSpacing: Style.space(6)
            topPadding: Style.space(6)
            bottomPadding: Style.space(6)
            Repeater {
              model: [["f", "key.fullscreen"], ["Esc", "key.window"], ["r", "key.reconnect"], ["u", "key.sharpen"],
                      ["a", "key.antialias"], ["g", "key.frames"], ["m", "key.sound"], ["i", "key.stats"], ["Ctrl r", "key.record"], ["s", "key.saveReplay"], ["q", "key.quit"]]
              Row {
                required property var modelData
                width: (keyGrid.width - keyGrid.columnSpacing) / 2
                spacing: Style.space(8)
                Rectangle {
                  width: Math.max(capText.implicitWidth + Style.space(10), height)
                  height: capText.implicitHeight + Style.space(4)
                  radius: Style.space(4)
                  color: root.track
                  border.width: 1
                  border.color: Qt.rgba(root.fg.r, root.fg.g, root.fg.b, 0.22)
                  Label { id: capText; anchors.centerIn: parent; text: modelData[0]; font.pixelSize: Style.font.caption; font.bold: true }
                }
                Label {
                  anchors.verticalCenter: parent.verticalCenter
                  width: parent.width - Style.space(48)
                  text: root.t(modelData[1])
                  color: root.dim
                  font.pixelSize: Style.font.caption
                }
              }
            }
          }
        }

        // ---------- Settings page, while playing: reconnect ----------
        Card {
          visible: root.page === "settings" && root.playing
          SettingRow {
            target: "reconnect"
            label: root.t("action.reconnect")
            detail: root.t("reconnect.detail")
            value: "󰑓"
          }
        }

        // ---------- Home: the pages behind it ----------
        Row {
          id: navRow
          visible: root.page === "home"
          width: parent.width
          Repeater {
            model: [["settings", "󰒓  " + root.t("nav.settings")], ["remote", "󰖩  " + root.t("remote.title")], ["keys", "󰌌  " + root.t("nav.keys")]]
            Rectangle {
              id: navItem
              required property var modelData
              width: navRow.width / 3
              height: navLabel.implicitHeight + Style.space(14)
              radius: Style.cornerRadius
              color: root.current === "nav:" + modelData[0] ? root.hoverFill : "transparent"
              Label {
                id: navLabel
                anchors.centerIn: parent
                text: navItem.modelData[1]
                font.pixelSize: Style.font.bodySmall
              }
              MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onContainsMouseChanged: if (containsMouse) root.point("nav:" + navItem.modelData[0])
                onClicked: root.activate("nav:" + navItem.modelData[0])
              }
            }
          }
        }
      }
      }
    }
  }
}
