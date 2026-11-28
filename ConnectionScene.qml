import QtQuick

// The connection, drawn: console, HDMI, capture card, USB, this screen.
// Every part carries a real state: which device, the USB speed, the mode
// the card offers and whether its sound input was found.
Item {
  id: scene

  property color fg: "white"
  property color dim: "gray"
  property color accent: "steelblue"
  property color good: "green"
  property color urgent: "red"
  property color screenFill: "#24283b"
  property color dark: "#13141c"
  property string family: ""
  property string deviceLabel: ""
  property string cardLabel: ""
  property int usbSpeed: 0
  property string inputLabel: ""
  property string modeTop: ""
  property string modeBottom: ""
  property string screenLabel: ""
  property bool sound: false
  property string soundLabel: ""
  property bool animate: false

  readonly property real u: width / 374  // drawn on a 374 wide grid, scaled to fit
  readonly property bool usb2: usbSpeed > 0 && usbSpeed < 5000
  implicitHeight: Math.round(140 * u)

  component Caption: Text {
    font.family: scene.family
    font.pixelSize: Math.max(10, Math.round(11 * scene.u))
    color: scene.dim
    horizontalAlignment: Text.AlignHCenter
    textFormat: Text.PlainText
  }

  // The device itself, drawn as its own silhouette (no logos): what the
  // person said is plugged in, or a plain HDMI box when they have not said.
  property string kind: ""
  Canvas {
    id: device
    x: 0
    y: 8 * scene.u
    width: 72 * scene.u
    height: 92 * scene.u
    onPaint: {
      var ctx = getContext("2d")
      ctx.reset()
      ctx.scale(scene.u, scene.u)
      ctx.lineWidth = 2
      ctx.lineJoin = "round"
      ctx.lineCap = "round"
      ctx.strokeStyle = scene.fg
      function rr(x, y, w, h, r) {
        ctx.beginPath()
        ctx.moveTo(x + r, y)
        ctx.arcTo(x + w, y, x + w, y + h, r)
        ctx.arcTo(x + w, y + h, x, y + h, r)
        ctx.arcTo(x, y + h, x, y, r)
        ctx.arcTo(x, y, x + w, y, r)
        ctx.closePath()
      }
      // Same drawings as the Bogen sheet "Device drawings": light shells in the
      // foreground colour, dark bodies, screens in the well colour.
      var light = scene.fg, dark = scene.dark, well = scene.screenFill
      function shape(fill, stroke) {
        if (fill) { ctx.fillStyle = fill; ctx.fill() }
        ctx.strokeStyle = stroke || light; ctx.stroke()
      }
      function line(points, color, width) {
        ctx.beginPath(); ctx.moveTo(points[0], points[1])
        for (var i = 2; i < points.length; i += 2) ctx.lineTo(points[i], points[i + 1])
        ctx.lineWidth = width || 2; ctx.strokeStyle = color || light; ctx.stroke(); ctx.lineWidth = 2
      }
      function oval(cx, cy, rx, ry, fill, stroke) {
        ctx.beginPath(); ctx.ellipse(cx - rx, cy - ry, 2 * rx, 2 * ry)
        if (fill) { ctx.fillStyle = fill; ctx.fill() }
        if (stroke) { ctx.strokeStyle = stroke; ctx.stroke() }
      }
      var k = scene.kind
      if (k === "playstation-5") {
        // Angled like Sony's product photos: black front, thin left panel,
        // the large curved right panel, the round stand.
        oval(38, 88, 15, 2.5, dark, light)
        ctx.beginPath(); ctx.moveTo(22, 8); ctx.lineTo(34, 9); ctx.lineTo(34, 82); ctx.lineTo(22, 84); ctx.closePath(); shape(dark)
        ctx.beginPath(); ctx.moveTo(17, 3); ctx.bezierCurveTo(20, 4, 22, 6, 22, 8); ctx.bezierCurveTo(21, 30, 21, 60, 22, 84)
        ctx.lineTo(18, 86); ctx.bezierCurveTo(17, 60, 17, 30, 17, 3); ctx.closePath(); shape(light)
        ctx.beginPath(); ctx.moveTo(30, 2); ctx.bezierCurveTo(42, 3, 52, 5, 56, 8); ctx.bezierCurveTo(54, 32, 54, 60, 57, 84)
        ctx.bezierCurveTo(50, 86, 42, 87, 34, 87); ctx.bezierCurveTo(36, 60, 36, 30, 34, 9); ctx.bezierCurveTo(33, 6, 32, 4, 30, 2)
        ctx.closePath(); shape(light)
        line([23, 11, 23, 36], scene.accent, 1.2)
      } else if (k === "playstation-4") {
        ctx.beginPath(); ctx.moveTo(4, 58); ctx.lineTo(68, 58); ctx.lineTo(63, 69); ctx.lineTo(9, 69); ctx.closePath(); shape(dark)
        ctx.beginPath(); ctx.moveTo(9, 73); ctx.lineTo(63, 73); ctx.lineTo(68, 84); ctx.lineTo(4, 84); ctx.closePath(); shape(dark)
        line([14, 71, 58, 71], scene.accent, 1.5)
      } else if (k === "xbox-series") {
        ctx.beginPath(); ctx.moveTo(20, 12); ctx.lineTo(26, 6); ctx.lineTo(58, 6); ctx.lineTo(52, 12); ctx.closePath(); shape(dark)
        oval(39, 9, 9, 2, scene.good, null)
        ctx.beginPath(); ctx.moveTo(52, 12); ctx.lineTo(58, 6); ctx.lineTo(58, 82); ctx.lineTo(52, 88); ctx.closePath(); shape(dark)
        rr(20, 12, 32, 76, 2); shape(dark)
        ctx.beginPath(); ctx.arc(26, 19, 2.2, 0, 2 * Math.PI); shape(null)
      } else if (k === "xbox-one") {
        rr(4, 58, 64, 26, 3); shape(light)
        oval(20, 71, 8, 8, dark, null)
        oval(60, 64, 1.8, 1.8, dark, null)
      } else if (k === "switch" || k === "switch-2") {
        var two = k === "switch-2"
        var top = two ? 26 : 30, h = two ? 26 : 22, l = two ? 10 : 11, r = two ? 62 : 61, o = two ? 9 : 8
        rr(l, top, r - l, h, 2); shape(dark)
        rr(l + 3, top + 3, r - l - 6, h - 6, 1); ctx.fillStyle = well; ctx.fill()
        function joycon(x0, x1, left, color) {
          ctx.beginPath()
          if (left) { ctx.moveTo(x1, top); ctx.lineTo(x0 + 4, top); ctx.arcTo(x0, top, x0, top + 4, 4); ctx.lineTo(x0, 52); ctx.lineTo(x1, 52) }
          else { ctx.moveTo(x0, top); ctx.lineTo(x1 - 4, top); ctx.arcTo(x1, top, x1, top + 4, 4); ctx.lineTo(x1, 52); ctx.lineTo(x0, 52) }
          ctx.closePath()
          if (two) shape(dark); else shape(color, color)
        }
        joycon(l - o, l, true, scene.accent)
        joycon(r, r + o, false, scene.urgent)
        if (two) { line([l - 2, top + 4, l - 2, 50], scene.accent, 1.5); line([r + 2, top + 4, r + 2, 50], scene.urgent, 1.5) }
        rr(two ? 13 : 14, 48, two ? 46 : 44, 40, 4); shape(dark)
      } else if (k === "steam-deck") {
        rr(1, 46, 70, 32, 13); shape(dark)
        rr(20, 50, 32, 20, 2); ctx.fillStyle = well; ctx.fill()
        ctx.beginPath(); ctx.arc(10, 56, 3.5, 0, 2 * Math.PI); shape(null)
        ctx.beginPath(); ctx.arc(62, 56, 3.5, 0, 2 * Math.PI); shape(null)
        ctx.lineWidth = 1.5; rr(6, 64, 8, 7, 1.5); shape(null); rr(58, 64, 8, 7, 1.5); shape(null); ctx.lineWidth = 2
      } else if (k === "pc") {
        rr(20, 8, 32, 80, 3); shape(dark)
        line([26, 18, 46, 18], light, 1.5); line([26, 24, 46, 24], light, 1.5)
        ctx.beginPath(); ctx.arc(36, 76, 3, 0, 2 * Math.PI); shape(null, scene.accent)
      } else if (k === "camera") {
        rr(14, 34, 14, 7, 2); shape(dark)
        rr(6, 40, 60, 38, 6); shape(dark)
        ctx.beginPath(); ctx.arc(36, 59, 13, 0, 2 * Math.PI); shape(well)
        ctx.beginPath(); ctx.arc(36, 59, 6, 0, 2 * Math.PI); shape(null, scene.accent)
      } else {
        // Any other HDMI device: a small box with its port.
        rr(8, 60, 56, 24, 4); shape(dark)
        ctx.beginPath(); ctx.moveTo(29, 68); ctx.lineTo(43, 68); ctx.lineTo(41, 74); ctx.lineTo(31, 74); ctx.closePath(); shape(well)
        oval(56, 66, 1.6, 1.6, scene.accent, null)
      }
    }
    Connections {
      target: scene
      function onKindChanged() { device.requestPaint() }
      function onFgChanged() { device.requestPaint() }
      function onScreenFillChanged() { device.requestPaint() }
      function onDarkChanged() { device.requestPaint() }
      function onUChanged() { device.requestPaint() }
    }
  }
  Caption {
    anchors.horizontalCenter: device.horizontalCenter
    y: 104 * scene.u
    width: 110 * scene.u
    elide: Text.ElideRight
    text: scene.deviceLabel
    color: scene.fg
  }

  // HDMI: dotted, the card cannot tell whether a picture arrives.
  Row {
    x: 68 * scene.u; y: 58 * scene.u
    spacing: 5 * scene.u
    Repeater {
      model: 9
      Rectangle { width: 3 * scene.u; height: width; radius: width / 2; color: scene.dim }
    }
  }
  Caption { x: 72 * scene.u; y: 40 * scene.u; width: 62 * scene.u; text: "HDMI" }
  // What the card receives, under the cable: "1080p60".
  Caption {
    x: 68 * scene.u; y: 64 * scene.u; width: 70 * scene.u
    text: scene.inputLabel
    color: scene.fg
    font.bold: true
  }

  // The capture card: a stick with its own status light.
  Rectangle {
    id: card
    x: 138 * scene.u; y: 46 * scene.u
    width: 74 * scene.u; height: 26 * scene.u
    radius: 6 * scene.u
    color: "transparent"
    border.color: scene.accent; border.width: Math.max(1.5, 2 * scene.u)
    Rectangle {
      x: 7 * scene.u; anchors.verticalCenter: parent.verticalCenter
      width: 16 * scene.u; height: 12 * scene.u; radius: 2 * scene.u
      color: "transparent"; border.color: scene.dim; border.width: 1
    }
    Rectangle {
      id: light
      anchors.right: parent.right; anchors.rightMargin: 9 * scene.u
      anchors.verticalCenter: parent.verticalCenter
      width: 6 * scene.u; height: width; radius: width / 2
      color: scene.good
      SequentialAnimation on opacity {
        running: scene.animate
        loops: Animation.Infinite
        NumberAnimation { from: 1; to: 0.35; duration: 1100; easing.type: Easing.InOutSine }
        NumberAnimation { from: 0.35; to: 1; duration: 1100; easing.type: Easing.InOutSine }
        onRunningChanged: if (!running) light.opacity = 1
      }
    }
  }
  Caption {
    anchors.horizontalCenter: card.horizontalCenter
    y: 80 * scene.u
    width: 150 * scene.u
    elide: Text.ElideRight
    text: scene.cardLabel
    color: scene.fg
  }

  // USB: solid, red on USB 2 where 1080p60 does not fit.
  Rectangle {
    x: 212 * scene.u; y: 58 * scene.u
    width: 58 * scene.u; height: Math.max(2, 3 * scene.u); radius: height / 2
    color: scene.usb2 ? scene.urgent : scene.accent
  }
  Caption {
    x: 212 * scene.u; y: 38 * scene.u; width: 58 * scene.u
    text: scene.usbSpeed >= 5000 ? "USB 3" : scene.usb2 ? "USB 2" : "USB"
    color: scene.usb2 ? scene.urgent : scene.accent
  }

  // This screen, showing the mode the card offers.
  Rectangle {
    id: monitor
    x: 270 * scene.u; y: 14 * scene.u
    width: 98 * scene.u; height: 66 * scene.u
    radius: 6 * scene.u
    color: "transparent"
    border.color: scene.fg; border.width: Math.max(1.5, 2 * scene.u)
    Rectangle {
      anchors.fill: parent; anchors.margins: 7 * scene.u
      radius: 2 * scene.u
      color: scene.screenFill
      Column {
        anchors.centerIn: parent
        Text {
          anchors.horizontalCenter: parent.horizontalCenter
          text: scene.modeTop
          font.family: scene.family; font.bold: true
          font.pixelSize: Math.max(11, Math.round(13 * scene.u))
          color: scene.fg
        }
        Text {
          anchors.horizontalCenter: parent.horizontalCenter
          text: scene.modeBottom
          font.family: scene.family
          font.pixelSize: Math.max(10, Math.round(10.5 * scene.u))
          color: scene.dim
        }
      }
    }
  }
  Rectangle { x: 318 * scene.u; y: 80 * scene.u; width: Math.max(1.5, 2 * scene.u); height: 14 * scene.u; color: scene.fg }
  Rectangle { x: 304 * scene.u; y: 94 * scene.u; width: 30 * scene.u; height: Math.max(1.5, 2 * scene.u); radius: height / 2; color: scene.fg }
  Caption {
    anchors.horizontalCenter: monitor.horizontalCenter
    y: 104 * scene.u
    width: 110 * scene.u
    elide: Text.ElideRight
    text: scene.screenLabel
    color: scene.fg
  }

  // Sound, under the card.
  Caption {
    anchors.horizontalCenter: card.horizontalCenter
    y: 122 * scene.u
    width: 220 * scene.u
    text: (scene.sound ? "󰕾  " : "󰖁  ") + scene.soundLabel
    color: scene.sound ? scene.good : scene.dim
  }
}
