-- The Console game window UI, drawn as an ASS overlay (design: Bogen "Current design",
-- lane "Game window"). Nothing is drawn while you play; moving the mouse shows the status
-- line and the control bar for two seconds. Tab opens the quick menu, ? the key list.
-- Settings go through the helper, so the bar panel and this window stay in step.
local utils = require "mp.utils"
local options = require "mp.options"

local opts = { session = "" }
options.read_options(opts, "console")

local session = {}
do
  local f = io.open(opts.session, "r")
  if f then session = utils.parse_json(f:read("*a")) or {}; f:close() end
end
local ui = session.ui or {}
local function t(key) return ui[key] or key end
local function fill(text, value) return (text:gsub("%%1", function() return tostring(value) end)) end

local FONT = "JetBrainsMono Nerd Font"
local col = session.colours or {}
local function bgr(hex)
  hex = hex or "#ffffff"
  return "&H" .. hex:sub(6, 7) .. hex:sub(4, 5) .. hex:sub(2, 3) .. "&"
end
local INK, BG, ACCENT = bgr(col.foreground), bgr(col.background), bgr(col.accent)
local URGENT, GOOD, WARN, WHITE, BLACK = bgr(col.urgent), bgr(col.good), bgr(col.warn), "&HFFFFFF&", "&H000000&"
local function alpha(opacity) return string.format("&H%02X&", math.floor((1 - opacity) * 255 + 0.5)) end

local overlay = mp.create_osd_overlay("ass-events")
local W, H, S = 1280, 720, 1

local st = {
  controls = false, hideAt = 0, menu = false, keys = false,
  toast = nil, toastUntil = 0, mouse = { x = -1, y = -1 },
  focus = 1, first = false, lastPts = nil, lastMove = mp.get_time(), stalled = false, dismissed = false,
  status = nil, polling = false, recSince = 0, kbd = false,
}
local hits = {}
local items = {} -- keyboard order in the menu

-- ---------- drawing ----------
local ev = {}
local function esc(s) return (tostring(s):gsub("\\", "\\\\"):gsub("{", "\\{"):gsub("}", "\\}")) end
local function rect(x, y, w, h, r, c, a)
  x, y, w, h = x * S, y * S, w * S, h * S
  r = math.min(r * S, w / 2, h / 2)
  local k = r * 0.4477 -- bezier handle for a quarter circle
  local p = string.format(
    "m %.1f %.1f l %.1f %.1f b %.1f %.1f %.1f %.1f %.1f %.1f l %.1f %.1f b %.1f %.1f %.1f %.1f %.1f %.1f l %.1f %.1f b %.1f %.1f %.1f %.1f %.1f %.1f l %.1f %.1f b %.1f %.1f %.1f %.1f %.1f %.1f",
    x + r, y, x + w - r, y, x + w - k, y, x + w, y + k, x + w, y + r,
    x + w, y + h - r, x + w, y + h - k, x + w - k, y + h, x + w - r, y + h,
    x + r, y + h, x + k, y + h, x, y + h - k, x, y + h - r,
    x, y + r, x, y + k, x + k, y, x + r, y)
  ev[#ev + 1] = string.format("{\\an7\\pos(0,0)\\bord0\\shad0\\1c%s\\1a%s\\p1}%s{\\p0}", c, a or "&H00&", p)
end
-- JetBrains Mono is monospaced: every character is 0.6 em wide, so widths are exact.
local function width(s, size)
  local n = 0
  for _ in tostring(s):gmatch("[%z\1-\127\194-\244][\128-\191]*") do n = n + 1 end
  return n * size * 0.6
end
local function text(x, y, s, size, c, an, bold, a)
  ev[#ev + 1] = string.format("{\\an%d\\pos(%d,%d)\\fn%s\\fs%d\\b%d\\bord0\\shad0\\1c%s\\1a%s}%s",
    an or 7, x * S, y * S, FONT, size * S, bold and 1 or 0, c or INK, a or "&H00&", esc(s))
end
local function hit(x, y, w, h, action, id)
  hits[#hits + 1] = { x = x * S, y = y * S, w = w * S, h = h * S, action = action, id = id }
end
local function hovered(id)
  for _, hh in ipairs(hits) do
    if hh.id == id and st.mouse.x >= hh.x and st.mouse.x <= hh.x + hh.w and st.mouse.y >= hh.y and st.mouse.y <= hh.y + hh.h then
      return true
    end
  end
  return false
end

-- Break text into lines that fit maxw at this size (monospaced, so this is exact).
local function wrap(s, size, maxw)
  local lines, line = {}, ""
  for word in tostring(s):gmatch("%S+") do
    local try = line == "" and word or (line .. " " .. word)
    if width(try, size) > maxw and line ~= "" then lines[#lines + 1] = line; line = word else line = try end
  end
  if line ~= "" then lines[#lines + 1] = line end
  return lines
end

-- ---------- data ----------
-- secret: a passcode for the helper's stdin, never an argument (other accounts can read those).
local function helper(args, done, secret)
  if not session.helper then return end
  local full = { session.helper }
  for _, a in ipairs(args) do full[#full + 1] = a end
  local cmd = { name = "subprocess", args = full, playback_only = false, capture_stdout = true }
  if secret then cmd.stdin_data = secret .. "\n" end
  mp.command_native_async(cmd, function(_, result) if done then done(result and result.stdout or "") end end)
end
local render
local setMenuKeys
local lastPoll = 0
local function poll()
  if mp.get_time() - lastPoll < 1.4 then return end
  lastPoll = mp.get_time()
  if st.polling then return end
  st.polling = true
  helper({ "status" }, function(out)
    st.polling = false
    local s = utils.parse_json(out or "")
    if s then st.status = s; render() end
  end)
end
local function conf() return (st.status and st.status.settings) or {} end
local function rec() return (st.status and st.status.record) or {} end
local function vol() return (st.status and st.status.volume) or { level = 100, muted = false } end
local function clock(since)
  local sec = math.max(0, os.time() - (since or os.time()))
  return string.format("%d:%02d", math.floor(sec / 60), sec % 60)
end
local NAMES = { ["playstation-5"] = "PlayStation 5", ["playstation-4"] = "PlayStation 4", ["xbox-series"] = "Xbox Series X|S",
  ["xbox-one"] = "Xbox One", ["switch-2"] = "Nintendo Switch 2", ["switch"] = "Nintendo Switch", ["steam-deck"] = "Steam Deck", pc = "PC" }
local function device()
  local id = (st.status and st.status.console) or session.device or ""
  return NAMES[id] or session.card or "Console"
end
local function upscalerName(u) return t("upscale." .. (u or "fsr")) end

-- Change what the window shows at once, then let the helper save it in the background.
local function optimistic(args)
  st.status = st.status or {}
  st.status.settings = st.status.settings or {}
  local c = st.status.settings
  if args[1] == "set" then
    local key, value = args[2], args[3]
    if value == "on" then c[key] = true elseif value == "off" then c[key] = false
    elseif key == "framegen" then c.framegen = true; c.framegenTarget = tonumber(value)
    else c[key] = tonumber(value) or value end
    if key == "upscaler" then mp.commandv("script-message-to", "console", "set-upscaler", value) end
    if key == "antialias" then mp.commandv("script-message-to", "console", "set-antialias", value) end
  elseif args[1] == "volume" then
    local v = st.status.volume or { level = 100, muted = false }
    if args[2] == "mute" then v.muted = not v.muted
    elseif args[2] == "up" then v.level = math.min(150, (v.level or 100) + 5)
    elseif args[2] == "down" then v.level = math.max(0, (v.level or 100) - 5)
    else v.level = tonumber(args[2]) or v.level end
    st.status.volume = v
  elseif args[1] == "record" and args[2] == "toggle" then
    local r = st.status.record or {}
    r.recording = not r.recording
    r.since = os.time()
    st.status.record = r
  end
end

local function act(args, after)
  optimistic(args)
  render()
  lastPoll = 0
  helper(args, function() poll(); if after then after() end end)
end

-- ---------- pieces ----------
local function statusLine()
  for i, a in ipairs({ 0.42, 0.28, 0.16, 0.06 }) do
    rect(0, (i - 1) * 18, W / S, 18, 0, BLACK, alpha(a))
  end
  local x = 28
  text(x, 35, device(), 18, WHITE, 4, true)
  x = x + width(device(), 18) + 16
  local live = st.status and st.status.live or {}
  local chips = {}
  if live.ageMs then chips[#chips + 1] = fill(t("latency.value"), live.ageMs) end
  local fps = mp.get_property_number("estimated-vf-fps")
  if fps then chips[#chips + 1] = string.format("%.2f fps", fps) end
  chips[#chips + 1] = upscalerName(conf().upscaler)
  for _, c in ipairs(chips) do
    local w = width(c, 13) + 20
    rect(x, 22, w, 26, 13, WHITE, alpha(0.16))
    text(x + w / 2, 35, c, 13, WHITE, 5)
    x = x + w + 8
  end
  if rec().recording then
    local label = "REC " .. clock(rec().since)
    local w = width(label, 13) + 40
    local rx = W / S - 28 - w
    rect(rx, 21, w, 28, 14, URGENT, alpha(0.92))
    rect(rx + 13, 31, 8, 8, 4, BG)
    text(rx + 28, 35, label, 13, BG, 4, true)
  end
end

local function controlBar()
  local fs = mp.get_property_bool("fullscreen")
  local c = conf()
  local recording = rec().recording
  local buttons = {
    { "fs", fs and "󰊔" or "󰊓", fs and t("ui.window") or t("ui.fullscreen"), function() mp.commandv("cycle", "fullscreen") end },
    { "up", "󰁨", fill(t("ui.sharpen"), upscalerName(c.upscaler)), function() mp.commandv("script-binding", "console/cycle-upscaler"); poll() end, c.upscaler ~= "off" },
    { "fg", "󰕨", fill(t("ui.frames"), c.framegen and (c.framegenTarget or 60) or t("ui.framesOff")), function() mp.commandv("script-binding", "console/toggle-framegen") end, c.framegen },
    false,
    { "rec", "󰑋", recording and fill(t("ui.stop"), clock(rec().since)) or t("ui.record"), function() act({ "record", "toggle" }) end, false, recording },
    { "save", "󰄀", t("ui.save"), function() if rec().replay then mp.commandv("script-binding", "console/save-replay") end end, false, false, not rec().replay },
    { "snd", vol().muted and "󰖁" or "󰕾", vol().muted and t("ui.muted") or t("ui.sound"), function() act({ "volume", "mute" }) end },
    { "menu", "󰒓", t("ui.menu"), function() st.menu = true; st.focus = 1; render() end, st.menu },
    false,
    { "quit", "󰅖", t("ui.quit"), function() mp.command("quit 10") end },
  }
  local bw, gap, sep = 104, 4, 9
  local total = 16
  for _, b in ipairs(buttons) do total = total + (b and (bw + gap) or sep) end
  local compact = total > W / S - 24
  if compact then
    -- A narrow window: icons only, the label of the hovered button shows above the bar.
    bw = 54
    total = 16
    for _, b in ipairs(buttons) do total = total + (b and (bw + gap) or sep) end
  end
  local x0 = (W / S - total) / 2
  local y0 = H / S - 28 - 82
  rect(x0, y0, total, 82, 18, BG, alpha(0.86))
  local x = x0 + 8
  for _, b in ipairs(buttons) do
    if not b then
      rect(x + 3, y0 + 21, 1, 40, 0, WHITE, alpha(0.14))
      x = x + sep
    else
      local id, icon, label, fn, on, danger, disabled = b[1], b[2], b[3], b[4], b[5], b[6], b[7]
      hit(x, y0 + 8, bw, 66, fn, id)
      local hot = hovered(id)
      if danger then rect(x, y0 + 8, bw, 66, 12, URGENT, alpha(0.18))
      elseif on then rect(x, y0 + 8, bw, 66, 12, ACCENT, alpha(0.22))
      elseif hot then rect(x, y0 + 8, bw, 66, 12, WHITE, alpha(0.08)) end
      local color = danger and URGENT or (on and ACCENT or INK)
      local a = disabled and alpha(0.4) or "&H00&"
      if compact then
        text(x + bw / 2, y0 + 41, icon, 22, color, 5, false, a)
        if hot then
          local lw = width(label, 12) + 20
          local lx = math.max(8, math.min(W / S - lw - 8, x + bw / 2 - lw / 2))
          rect(lx, y0 - 34, lw, 26, 8, BG, alpha(0.92))
          text(lx + lw / 2, y0 - 21, label, 12, INK, 5)
        end
      else
        text(x + bw / 2, y0 + 32, icon, 22, color, 5, false, a)
        text(x + bw / 2, y0 + 58, label, 12, danger and URGENT or INK, 5, false, a)
      end
      x = x + bw + gap
    end
  end
end

local function segmented(x, y, w, options, current, onPick, ids)
  rect(x, y, w, 32, 10, BLACK, alpha(0.3))
  local cw = (w - 8 - (#options - 1) * 4) / #options
  for i, o in ipairs(options) do
    local cx = x + 4 + (i - 1) * (cw + 4)
    local id = ids .. ":" .. o[1]
    hit(cx, y + 4, cw, 24, function() onPick(o[1]) end, id)
    items[#items + 1] = { id = id, fn = function() onPick(o[1]) end }
    local sel = tostring(current) == tostring(o[1])
    local focus = st.kbd and st.menu and items[st.focus] and items[st.focus].id == id
    if sel then rect(cx, y + 4, cw, 24, 8, ACCENT, alpha(0.22))
    elseif hovered(id) then rect(cx, y + 4, cw, 24, 8, WHITE, alpha(0.08)) end
    if focus then rect(cx + 8, y + 25, cw - 16, 2, 1, ACCENT) end
    text(cx + cw / 2, y + 16, o[2], 12, sel and ACCENT or INK, 5, sel)
  end
end

local function toggle(x, y, label, on, fn, id)
  hit(x, y - 4, 358, 28, fn, id)
  items[#items + 1] = { id = id, fn = fn }
  local focus = st.kbd and st.menu and items[st.focus] and items[st.focus].id == id
  if focus or hovered(id) then rect(x - 6, y - 4, 370, 28, 8, WHITE, alpha(0.06)) end
  text(x, y + 10, label, 13, INK, 4)
  rect(x + 324, y + 1, 34, 20, 10, on and ACCENT or WHITE, on and "&H00&" or alpha(0.2))
  rect(on and (x + 340) or (x + 327), y + 4, 14, 14, 7, on and BG or INK)
end

local function menu()
  items = {}
  local w = math.min(400, W / S - 32)
  local x0, y0 = W / S - w - 16, 16
  local h = H / S - 32
  rect(0, 0, W / S, H / S, 0, BLACK, alpha(0.35))
  rect(x0, y0, w, h, 18, BG, alpha(0.93))
  local x = x0 + 20
  local y = y0 + 22
  text(x, y + 10, device(), 18, WHITE, 4, true)
  text(x0 + w - 20, y + 10, t("ui.menuClose"), 12, INK, 6, false, alpha(0.7))
  y = y + 40
  local c = conf()
  -- Sharpen
  rect(x0 + 12, y, w - 24, 112, 12, WHITE, alpha(0.05))
  text(x, y + 18, t("upscale.titlePlain"), 13, WHITE, 4, true)
  segmented(x, y + 32, w - 40, { { "artcnn", t("upscale.artcnn") }, { "artcnn-strong", t("upscale.artcnn-strong") },
    { "fsr", t("upscale.fsr") }, { "off", t("upscale.off") } }, c.upscaler or "fsr",
    function(v) act({ "set", "upscaler", v }) end, "up")
  local aa = c.antialias
  if aa == true then aa = "smaa" elseif aa == false or aa == nil then aa = "off" end
  text(x, y + 92, t("antialias"), 13, WHITE, 4, false)
  segmented(x + (w - 40) / 2, y + 80, (w - 40) / 2, { { "off", t("upscale.off") }, { "fxaa", "FXAA" }, { "smaa", "SMAA" } },
    aa, function(v) act({ "set", "antialias", v }) end, "aa")
  y = y + 124
  -- Frame generation
  rect(x0 + 12, y, w - 24, 112, 12, WHITE, alpha(0.05))
  text(x, y + 18, t("framegen.title"), 13, WHITE, 4, true)
  text(x0 + w - 20, y + 18, t("framegen.for30"), 12, INK, 6, false, alpha(0.7))
  local fg = c.framegen and tostring(c.framegenTarget or 60) or "off"
  local fgOpts = { { "off", t("framegen.off") }, { "60", fill(t("framegen.fps"), 60) } }
  local refresh = (st.status and st.status.screen and st.status.screen.refresh) or 60
  if refresh >= 100 and c.framegenMethod ~= "rife" then fgOpts[#fgOpts + 1] = { "120", fill(t("framegen.fps"), 120) } end
  segmented(x, y + 32, w - 40, fgOpts, fg, function(v) act({ "set", "framegen", v }) end, "fg")
  segmented(x, y + 70, w - 40, { { "mvtools", t("framegen.method.mvtools") }, { "rife", t("framegen.method.rife") } },
    c.framegenMethod or "mvtools", function(v) act({ "set", "framegenMethod", v }) end, "method")
  y = y + 124
  -- Sound
  local v = vol()
  rect(x0 + 12, y, w - 24, 66, 12, WHITE, alpha(0.05))
  text(x, y + 18, t("ui.sound"), 13, WHITE, 4, true)
  text(x0 + w - 20, y + 18, fill(t("ui.soundFrom"), session.card or "card"), 12, INK, 6, false, alpha(0.7))
  local sx, sw, sy = x + 30, w - 110, y + 46
  text(x, sy, v.muted and "󰖁" or "󰕾", 18, INK, 4)
  hit(x - 4, sy - 12, 24, 24, function() act({ "volume", "mute" }) end, "mute")
  rect(sx, sy - 3, sw, 6, 3, WHITE, alpha(0.15))
  local level = math.min(100, v.level or 100) / 100
  rect(sx, sy - 3, sw * level, 6, 3, v.muted and INK or ACCENT)
  rect(sx + sw * level - 7, sy - 7, 14, 14, 7, WHITE)
  hit(sx, sy - 12, sw, 24, function()
    local pct = math.floor(math.max(0, math.min(1, (st.mouse.x / S - sx) / sw)) * 100 + 0.5)
    act({ "volume", tostring(pct) })
  end, "vol")
  items[#items + 1] = { id = "vol", fn = function() act({ "volume", "mute" }) end, left = function() act({ "volume", "down" }) end,
    right = function() act({ "volume", "up" }) end }
  if st.kbd and st.menu and items[st.focus] and items[st.focus].id == "vol" then rect(sx, sy + 8, sw, 2, 1, ACCENT) end
  text(x0 + w - 20, sy, (v.muted and t("ui.muted")) or (tostring(v.level or 100) .. "%"), 12, INK, 6)
  y = y + 78
  -- Record
  local r = rec()
  rect(x0 + 12, y, w - 24, 104, 12, WHITE, alpha(0.05))
  text(x, y + 18, t("record.title"), 13, WHITE, 4, true)
  local bw = (w - 48) / 2
  local recId, saveId = "m-rec", "m-save"
  hit(x, y + 32, bw, 36, function() act({ "record", "toggle" }) end, recId)
  items[#items + 1] = { id = recId, fn = function() act({ "record", "toggle" }) end }
  hit(x + bw + 8, y + 32, bw, 36, function() if r.replay then mp.commandv("script-binding", "console/save-replay") end end, saveId)
  items[#items + 1] = { id = saveId, fn = function() if r.replay then mp.commandv("script-binding", "console/save-replay") end end }
  for i, b in ipairs({ { recId, r.recording and fill(t("ui.stop"), clock(r.since)) or t("record.start"), r.recording },
    { saveId, t("record.save"), false, not r.replay } }) do
    local bx = x + (i - 1) * (bw + 8)
    local focus = st.kbd and items[st.focus] and items[st.focus].id == b[1]
    rect(bx, y + 32, bw, 36, 10, b[3] and URGENT or BLACK, b[3] and alpha(0.18) or alpha(0.3))
    if focus or hovered(b[1]) then rect(bx, y + 32, bw, 36, 10, WHITE, alpha(0.08)) end
    if i == 1 then rect(bx + bw / 2 - 48, y + 46, 9, 9, 4.5, URGENT) end
    text(bx + bw / 2 + (i == 1 and 6 or 0), y + 50, b[2], 13, b[3] and URGENT or INK, 5, i == 1, b[4] and alpha(0.4) or nil)
  end
  toggle(x, y + 76, t("replay.title"), c.replay, function() act({ "set", "replay", c.replay and "off" or "on" }) end, "replay")
  -- footer
  text(x, y0 + h - 22, t("ui.menuNav"), 12, INK, 4, false, alpha(0.7))
  text(x0 + w - 20, y0 + h - 22, t("ui.allKeys"), 12, INK, 6, false, alpha(0.7))
  if st.focus > #items then st.focus = #items end
end

local KEYS = { { "f", "key.fullscreen" }, { "Tab", "key.menu" }, { "u", "key.sharpen" }, { "a", "key.antialias" },
  { "g", "key.frames" }, { "m", "key.sound" }, { "9 0", "key.volume" }, { "Ctrl r", "key.record" }, { "s", "key.saveReplay" },
  { "r", "key.reconnect" }, { "i", "key.stats" }, { "q", "key.quit" } }
local function keysOverlay()
  rect(0, 0, W / S, H / S, 0, BLACK, alpha(0.45))
  local w = math.min(620, W / S - 32)
  local cols = w >= 560 and 2 or 1
  local h = 90 + math.ceil(#KEYS / cols) * 36
  local x0, y0 = (W / S - w) / 2, math.max(16, (H / S - h) / 2 - 20)
  rect(x0, y0, w, h, 18, BG, alpha(0.95))
  text(x0 + 24, y0 + 34, t("ui.keysTitle"), 20, WHITE, 4, true)
  text(x0 + w - 24, y0 + 34, t("ui.keysClose"), 12, INK, 6, false, alpha(0.7))
  for i, k in ipairs(KEYS) do
    local col_ = (i - 1) % cols
    local row = math.floor((i - 1) / cols)
    local kx, ky = x0 + 24 + col_ * (w / 2), y0 + 70 + row * 36
    local kw = math.max(34, #k[1] * 9 + 14)
    rect(kx, ky - 12, kw, 24, 6, BLACK, alpha(0.35))
    text(kx + kw / 2, ky, k[1], 14, WHITE, 5)
    text(kx + kw + 10, ky, t(k[2]), 14, INK, 4)
  end
end

local function toast()
  local w, h = 320, 72
  local x0, y0 = W / S - 24 - w, H / S - 24 - h - (st.controls and 110 or 0)
  rect(x0, y0, w, h, 14, BG, alpha(0.94))
  text(x0 + 30, y0 + h / 2, "󰄀", 26, ACCENT, 5)
  text(x0 + 58, y0 + 22, st.toast, 13, WHITE, 4, true)
  text(x0 + 58, y0 + 40, "Videos/Console", 12, INK, 4, false, alpha(0.7))
  hit(x0 + 58, y0 + 48, 150, 20, function() helper({ "open-videos" }) end, "open")
  text(x0 + 58, y0 + 58, t("ui.openFolder"), 12, ACCENT, 4)
end

local function centreCard(kicker, title, lines, buttons)
  rect(0, 0, W / S, H / S, 0, BLACK, alpha(0.55))
  local w = math.min(640, W / S - 32)
  local inner = w - 56
  local tl = wrap(title, 22, inner)
  local body = {}
  for _, l in ipairs(lines) do for _, part in ipairs(wrap(l, 14, inner)) do body[#body + 1] = part end; body[#body + 1] = false end
  local h = 40 + (kicker and #wrap(kicker, 13, inner) * 20 + 10 or 0) + #tl * 30 + 12 + #body * 11 + (buttons and 60 or 0)
  for _, l in ipairs(body) do if l then h = h + 11 end end
  local x0, y0 = (W / S - w) / 2, math.max(16, (H / S - h) / 2)
  rect(x0, y0, w, h, 18, BG, alpha(0.95))
  local y = y0 + 32
  if kicker then
    for _, l in ipairs(wrap(kicker, 13, inner)) do text(x0 + 28, y, l, 13, WARN, 4); y = y + 20 end
    y = y + 10
  end
  for _, l in ipairs(tl) do text(x0 + 28, y, l, 22, WHITE, 4, true); y = y + 30 end
  y = y + 12
  for _, l in ipairs(body) do
    if l then text(x0 + 28, y, l, 14, INK, 4); y = y + 22 else y = y + 11 end
  end
  local bx = x0 + 28
  y = y + 8
  for _, b in ipairs(buttons or {}) do
    local bw = width(b[1], 14) + 36
    hit(bx, y, bw, 36, b[2], "cc:" .. b[1])
    rect(bx, y, bw, 36, 10, b[3] and ACCENT or WHITE, b[3] and "&H00&" or alpha(0.1))
    text(bx + bw / 2, y + 18, b[1], 14, b[3] and BG or INK, 5, b[3])
    bx = bx + bw + 10
  end
end

-- ---------- render ----------
local function remoteSession() return (st.status and st.status.remoteSession) or {} end

render = function()
  ev, hits = {}, {}
  local now = mp.get_time()
  local rs = remoteSession()
  if session.remote and rs.login_pin_wanted then
    -- The PlayStation asks for the login passcode of its user: typed here, sent only to the console.
    local dots = {}
    for i = 1, 4 do dots[i] = i <= #st.pin and "●" or "○" end
    centreCard(nil, t("remote.pinTitle"), { t("remote.pinBody"), table.concat(dots, "  "),
      fill(t("remote.pinRemember"), st.remember and t("remote.on.short") or t("remote.off.short")) }, nil)
  elseif session.remote and (not st.first or rs.phase == "reconnecting") then
    centreCard(nil, fill(t("remote.connecting"), session.card or "PlayStation"),
      { rs.phase == "waking" and t("remote.waking") or rs.phase == "waiting" and t("remote.waitingBody") or rs.phase == "reconnecting" and t("remote.reconnectingBody") or t("remote.connectingBody") }, nil)
  elseif not st.first then
    local fg = session.framegen
    centreCard(nil, fg and t("ui.startingFramegen") or t("ui.starting"),
      fg and { session.framegenMethod == "rife" and t("ui.startingRife") or t("ui.startingMvtools") } or {}, nil)
  elseif session.remote and st.stalled and not st.dismissed then
    -- Remote Play: no HDMI here. A held picture is the network; the console sends a fresh one.
    centreCard(nil, t("remote.stalledTitle"), { fill(t("remote.stalledBody"), session.card or "PS5") },
      { { t("ui.reconnect") .. "  r", function() mp.command("quit 11") end, true }, { t("ui.quit") .. "  q", function() mp.command("quit 10") end } })
  elseif not session.remote and (st.stalled or st.nosignal) and not st.dismissed then
    local tip = session.device == "playstation-5" and t("tip.hdcp.playstation-5")
      or session.device == "playstation-4" and t("tip.hdcp.playstation-4") or t("tip.hdcp.other")
    centreCard(fill(t("ui.nopicKicker"), device()), fill(t("ui.nopicTitle"), session.card or "card"),
      { t("ui.nopicOn"), tip, t("ui.nopicCable") },
      { { t("ui.reconnect") .. "  r", function() mp.command("quit 11") end, true }, { t("ui.quit") .. "  q", function() mp.command("quit 10") end } })
  else
    if st.controls or st.menu then statusLine() end
    if st.controls and not st.menu then controlBar() end
    if st.menu then menu() end
    if st.keys then keysOverlay() end
  end
  if st.toast and now < st.toastUntil then toast() end
  if setMenuKeys then setMenuKeys(st.menu) end
  overlay.res_x, overlay.res_y = W, H
  overlay.data = table.concat(ev, "\n")
  overlay:update()
end

-- ---------- no signal: a dark picture that does not change ----------
-- Cards keep sending frames without a signal (the Cam Link shows its own NO SIGNAL picture),
-- so the time check below does not catch it. Every 4 s a tiny sample of the picture is taken in
-- the background (async screenshot, shrunk to 32x18 grey by ffmpeg); three samples in a row
-- that are dark and identical mean nothing comes in.
local probeFile = session.probeFile  -- in Console's private runtime directory
local lastSample, sameDark, probing, nextProbe = nil, 0, false, 0
local function probe()
  local now = mp.get_time()
  -- With the live filter (framegen/mpv-live.patch) mpv measures the picture itself: no
  -- screenshots needed, and nothing touches the frames on their way to the screen.
  local md = mp.get_property_native("vf-metadata/live")
  if md and md.mean then
    local was = st.nosignal
    st.nosignal = (tonumber(md.mean) or 255) < 32 and (tonumber(md.still) or 0) > 8
    if was and not st.nosignal then st.dismissed = false end
    if was ~= st.nosignal then render() end
    return
  end
  if not probeFile or probing or now < nextProbe or not st.first or st.menu then return end
  probing = true
  mp.command_native_async({ name = "screenshot-to-file", filename = probeFile, flags = "video" }, function(ok)
    if not ok then probing = false; nextProbe = mp.get_time() + 15; return end
    mp.command_native_async({ name = "subprocess", playback_only = false, capture_stdout = true,
      args = { "ffmpeg", "-v", "error", "-i", probeFile, "-vf", "scale=32:18,format=gray", "-f", "rawvideo", "-" } },
      function(_, r)
        probing = false
        local data = r and r.stdout or ""
        if #data < 576 then nextProbe = mp.get_time() + 15; return end
        local sum, diff = 0, 0
        for i = 1, 576 do
          local v = data:byte(i)
          sum = sum + v
          if lastSample then diff = diff + math.abs(v - lastSample:byte(i)) end
        end
        -- TV-range black is 16; under 32 the picture is close to black.
        local dark = sum / 576 < 32
        local still = lastSample ~= nil and diff / 576 < 1.0
        lastSample = data
        local was = st.nosignal
        if dark and still then sameDark = sameDark + 1 else sameDark = 0 end
        st.nosignal = sameDark >= 2
        if was and not st.nosignal then st.dismissed = false end
        if was ~= st.nosignal then render() end
        -- A normal game picture is checked rarely; a dark one more often, to notice it soon.
        nextProbe = mp.get_time() + (dark and 4 or 15)
      end)
  end)
end
mp.add_periodic_timer(1, probe)

-- ---------- events ----------
mp.observe_property("osd-dimensions", "native", function(_, d)
  -- Design size at 720p; bigger screens scale up, smaller windows keep the readable design size
  -- and the layouts below make room instead.
  if d and d.w and d.w > 0 then W, H = d.w, d.h; S = math.max(1, math.min(W / 1280, H / 720)); render() end
end)

local function showControls()
  st.controls = true
  st.hideAt = mp.get_time() + 2.2
  if not st.status then poll() end
  render()
end

mp.observe_property("mouse-pos", "native", function(_, p)
  if not p then return end
  if st.kbd and (p.x ~= st.mouse.x or p.y ~= st.mouse.y) then st.kbd = false end
  st.mouse = { x = p.x or -1, y = p.y or -1 }
  if p.hover then showControls() else render() end
end)

mp.add_periodic_timer(0.5, function()
  local now = mp.get_time()
  local changed = false
  if st.controls and not st.menu and now > st.hideAt then st.controls = false; changed = true end
  if (st.controls or st.menu) then poll() end
  if st.toast and now > st.toastUntil then st.toast = nil; changed = true end
  -- a card that stops sending: the picture time stands still
  local pts = mp.get_property_number("time-pos")
  if pts then
    -- after a switch, wait for the picture to move again (and show the card at least briefly)
    if not st.first and now >= (st.switchUntil or 0) and (not st.switchPts or pts ~= st.switchPts) then
      st.first = true; st.switchPts = nil; changed = true
    end
    if st.lastPts ~= pts then st.lastPts = pts; st.lastMove = now; if st.stalled then st.stalled = false; changed = true end
    elseif now - st.lastMove > 3 and not st.stalled then st.stalled = true; st.dismissed = false; changed = true end
  end
  if changed or st.controls or st.menu or (rec().recording) then render() end
end)

mp.add_forced_key_binding("MBTN_LEFT", "console-ui-click", function(e)
  if e.event ~= "down" then return end
  for i = #hits, 1, -1 do
    local hh = hits[i]
    if st.mouse.x >= hh.x and st.mouse.x <= hh.x + hh.w and st.mouse.y >= hh.y and st.mouse.y <= hh.y + hh.h then
      st.lastClick = mp.get_time()
      hh.action()
      render()
      return
    end
  end
  if st.menu then st.menu = false; render() end
end, { complex = true })

mp.add_key_binding(nil, "double", function()
  if st.lastClick and mp.get_time() - st.lastClick < 0.6 then return end
  mp.commandv("cycle", "fullscreen")
end)

mp.add_key_binding(nil, "menu", function()
  st.menu = not st.menu
  st.keys = false
  st.focus = 1
  if st.menu then poll() end
  render()
end)
mp.add_key_binding(nil, "keys", function() st.keys = not st.keys; render() end)
mp.add_key_binding(nil, "escape", function()
  if st.keys then st.keys = false
  elseif st.menu then st.menu = false
  elseif (st.stalled or st.nosignal) and not st.dismissed then st.dismissed = true
  else mp.set_property_bool("fullscreen", false) end
  render()
end)
mp.add_key_binding(nil, "volume-up", function() act({ "volume", "up" }); showControls() end)
mp.add_key_binding(nil, "volume-down", function() act({ "volume", "down" }); showControls() end)

-- Keyboard in the quick menu: these keys belong to the menu only while it is open.
local menuKeys = {
  UP = function() st.focus = math.max(1, st.focus - 1) end,
  DOWN = function() st.focus = math.min(#items, st.focus + 1) end,
  LEFT = function() local it = items[st.focus]; if it and it.left then it.left() else st.focus = math.max(1, st.focus - 1) end end,
  RIGHT = function() local it = items[st.focus]; if it and it.right then it.right() else st.focus = math.min(#items, st.focus + 1) end end,
  ENTER = function() local it = items[st.focus]; if it then it.fn() end end,
}
local menuKeysOn = false
setMenuKeys = function(on)
  if on == menuKeysOn then return end
  menuKeysOn = on
  for name, fn in pairs(menuKeys) do
    if on then mp.add_forced_key_binding(name, "console-ui-" .. name, function()
      if not st.kbd then st.kbd = true; st.focus = 1; render(); return end
      fn(); render()
    end, { repeatable = true })
    else mp.remove_key_binding("console-ui-" .. name) end
  end
end

-- Remote Play: the passcode the PlayStation asks for, typed with the number keys.
st.pin = ""
st.remember = false
local pinKeys = false
local function sendPin()
  if #st.pin < 4 then return end
  helper(st.remember and { "remote", "pin", "--remember" } or { "remote", "pin" }, nil, st.pin)
  st.pin = ""
end
local function setPinKeys(on)
  if on == pinKeys then return end
  pinKeys = on
  for d = 0, 9 do
    local key = tostring(d)
    if on then
      mp.add_forced_key_binding(key, "console-pin-" .. key, function()
        if #st.pin < 8 then st.pin = st.pin .. key end
        if #st.pin == 4 then sendPin() end
        render()
      end)
    else mp.remove_key_binding("console-pin-" .. key) end
  end
  if on then
    mp.add_forced_key_binding("BS", "console-pin-bs", function() st.pin = st.pin:sub(1, -2); render() end)
    mp.add_forced_key_binding("ENTER", "console-pin-enter", function() sendPin(); render() end)
    mp.add_forced_key_binding("r", "console-pin-remember", function() st.remember = not st.remember; render() end)
  else
    mp.remove_key_binding("console-pin-bs"); mp.remove_key_binding("console-pin-enter")
    mp.remove_key_binding("console-pin-remember")
  end
end
if session.remote then
  mp.add_periodic_timer(1.4, function()
    if not st.first or remoteSession().login_pin_wanted then poll() end
    setPinKeys(remoteSession().login_pin_wanted == true)
  end)
end

-- The helper swaps the filter chain in this window (frame generation on, off or another
-- method): show the starting card until the picture moves again, instead of closing.
mp.register_script_message("switching", function(framegen, method)
  session.framegen = framegen == "yes"
  session.framegenMethod = method
  st.first = false
  st.switchPts = mp.get_property_number("time-pos")
  st.switchUntil = mp.get_time() + 0.8
  st.stalled = false
  render()
end)

-- Messages from console.lua: a clip or a recording was saved.
mp.register_script_message("toast", function(kind)
  st.toast = kind == "recording" and t("ui.toastRecording") or t("ui.toastClip")
  st.toastUntil = mp.get_time() + 4.5
  poll()
  render()
end)

render()
