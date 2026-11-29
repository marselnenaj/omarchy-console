-- Lag guard: notices when frames back up and clears the backlog.
--
-- time-pos is the capture time of the frame on the monotonic clock, so
-- "now - time-pos" is the frame's age up to a constant; the smallest age seen
-- is the baseline. A short stall drains by itself within about two seconds
-- (mpv catches up). A backlog only stays when the GPU needs longer than a
-- frame for every frame, for example a heavy upscaler next to a GPU job.
-- Then: 1. ask for a lighter upscaler, 2. if that does not help, reconnect
-- (at most once a minute). It acts only when the age is more than 50 ms above
-- the baseline and has not dropped by 50 ms within the last second.
local utils = require "mp.utils"
local options = require "mp.options"

local opts = { session = "" }
options.read_options(opts, "console")

local guard = nil  -- from the session file: Console's private runtime directory
local reconnect_text = "Reconnecting"
do
  local f = io.open(opts.session, "r")
  if f then
    local s = utils.parse_json(f:read("*a")) or {}
    f:close()
    guard = s.guardFile or guard
    reconnect_text = (s.strings or {})["osd.reconnect"] or reconnect_text
  end
end

local LIMIT, WINDOW, WARMUP, COOLDOWN = 0.05, 1.0, 3.0, 60
local started = mp.get_time()
local base, win_start, win_excess = nil, nil, nil
local lightened = false

local function recently_reconnected()
  local f = guard and io.open(guard, "r")
  if not f then return false end
  local last = tonumber(f:read("*l") or "")
  f:close()
  return last ~= nil and os.time() - last < COOLDOWN
end

local function heavy_upscaler()
  for _, shader in ipairs(mp.get_property_native("glsl-shaders") or {}) do
    if shader:find("ArtCNN", 1, true) then return true end
  end
  return false
end

local function act(excess)
  if not lightened and heavy_upscaler() then
    lightened = true
    mp.msg.warn(string.format("frames %.0f ms behind, lighter upscaler", excess * 1000))
    mp.commandv("script-message-to", "console", "lighten")
    return
  end
  if recently_reconnected() then return end
  local f = guard and io.open(guard, "w")
  if f then f:write(tostring(os.time())); f:close() end
  mp.msg.warn(string.format("frames %.0f ms behind, reconnecting", excess * 1000))
  mp.osd_message(reconnect_text)
  mp.command("quit 11")
end

mp.observe_property("time-pos", "number", function(_, pts)
  if not pts then return end
  local now = mp.get_time()
  local age = now - pts
  if not base or age < base then
    base, win_start = age, nil
    return
  end
  if now - started < WARMUP then return end
  local excess = age - base
  if excess <= LIMIT then
    win_start = nil
    return
  end
  if not win_start then
    win_start, win_excess = now, excess
    return
  end
  if now - win_start < WINDOW then return end
  if excess > win_excess - LIMIT then act(excess) end
  win_start, win_excess = now, excess
end)

-- With the live filter, a backlog is dropped instead of growing, so overload shows up as
-- dropped frames rather than age. Many drops in a short time while a heavy upscaler runs:
-- lighten it.
local lastDropped, dropWindow = nil, {}
mp.add_periodic_timer(1, function()
  local md = mp.get_property_native("vf-metadata/live")
  local d = md and tonumber(md.dropped)
  if not d then return end
  if lastDropped then
    table.insert(dropWindow, d - lastDropped)
    if #dropWindow > 3 then table.remove(dropWindow, 1) end
    local sum = 0
    for _, v in ipairs(dropWindow) do sum = sum + v end
    if sum >= 6 and not lightened and heavy_upscaler() then
      lightened = true
      mp.msg.warn(string.format("%d frames dropped in 3 s, lighter upscaler", sum))
      mp.commandv("script-message-to", "console", "lighten")
    end
  end
  lastDropped = d
end)
