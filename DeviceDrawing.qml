import QtQuick

// One device as its own silhouette (no logos), on a 72 x 92 grid scaled to the item.
// Same drawings as the Bogen sheet "Device drawings": light shells in the foreground
// colour, dark bodies, screens in the well colour.
Canvas {
  id: drawing
  property string kind: ""
  property color fg: "white"
  property color dark: "#13141c"
  property color well: "#24283b"
  property color accent: "steelblue"
  property color good: "green"
  property color urgent: "red"
  readonly property real u: Math.min(width / 72, height / 92)
  onKindChanged: requestPaint()
  onFgChanged: requestPaint()
  onDarkChanged: requestPaint()
  onWellChanged: requestPaint()
  onUChanged: requestPaint()
  onPaint: {
    var ctx = getContext("2d")
    ctx.reset()
    ctx.scale(drawing.u, drawing.u)
    ctx.lineWidth = 2
    ctx.lineJoin = "round"
    ctx.lineCap = "round"
    ctx.strokeStyle = drawing.fg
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
    var light = drawing.fg, dark = drawing.dark, well = drawing.well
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
    var k = drawing.kind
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
      line([23, 11, 23, 36], drawing.accent, 1.2)
    } else if (k === "playstation-4") {
      ctx.beginPath(); ctx.moveTo(4, 58); ctx.lineTo(68, 58); ctx.lineTo(63, 69); ctx.lineTo(9, 69); ctx.closePath(); shape(dark)
      ctx.beginPath(); ctx.moveTo(9, 73); ctx.lineTo(63, 73); ctx.lineTo(68, 84); ctx.lineTo(4, 84); ctx.closePath(); shape(dark)
      line([14, 71, 58, 71], drawing.accent, 1.5)
    } else if (k === "xbox-series") {
      ctx.beginPath(); ctx.moveTo(20, 12); ctx.lineTo(26, 6); ctx.lineTo(58, 6); ctx.lineTo(52, 12); ctx.closePath(); shape(dark)
      oval(39, 9, 9, 2, drawing.good, null)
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
      joycon(l - o, l, true, drawing.accent)
      joycon(r, r + o, false, drawing.urgent)
      if (two) { line([l - 2, top + 4, l - 2, 50], drawing.accent, 1.5); line([r + 2, top + 4, r + 2, 50], drawing.urgent, 1.5) }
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
      ctx.beginPath(); ctx.arc(36, 76, 3, 0, 2 * Math.PI); shape(null, drawing.accent)
    } else if (k === "camera") {
      rr(14, 34, 14, 7, 2); shape(dark)
      rr(6, 40, 60, 38, 6); shape(dark)
      ctx.beginPath(); ctx.arc(36, 59, 13, 0, 2 * Math.PI); shape(well)
      ctx.beginPath(); ctx.arc(36, 59, 6, 0, 2 * Math.PI); shape(null, drawing.accent)
    } else {
      // Any other HDMI device: a small box with its port.
      rr(8, 60, 56, 24, 4); shape(dark)
      ctx.beginPath(); ctx.moveTo(29, 68); ctx.lineTo(43, 68); ctx.lineTo(41, 74); ctx.lineTo(31, 74); ctx.closePath(); shape(well)
      oval(56, 66, 1.6, 1.6, drawing.accent, null)
    }
  }
}
