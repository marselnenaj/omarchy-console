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
  property int pulseDuration: 1100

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
  DeviceDrawing {
    id: device
    x: 0
    y: 8 * scene.u
    width: 72 * scene.u
    height: 92 * scene.u
    kind: scene.kind
    fg: scene.fg
    dark: scene.dark
    well: scene.screenFill
    accent: scene.accent
    good: scene.good
    urgent: scene.urgent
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
        running: scene.animate && scene.pulseDuration > 0
        loops: Animation.Infinite
        NumberAnimation { from: 1; to: 0.35; duration: scene.pulseDuration; easing.type: Easing.InOutSine }
        NumberAnimation { from: 0.35; to: 1; duration: scene.pulseDuration; easing.type: Easing.InOutSine }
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
          textFormat: Text.PlainText
          text: scene.modeTop
          font.family: scene.family; font.bold: true
          font.pixelSize: Math.max(11, Math.round(13 * scene.u))
          color: scene.fg
        }
        Text {
          anchors.horizontalCenter: parent.horizontalCenter
          textFormat: Text.PlainText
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
