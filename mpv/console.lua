-- Keys and live settings for the Console player.
-- The player writes a session file (paths, current settings, translated
-- messages); changes are saved through the helper so the bar panel sees them.
local utils = require "mp.utils"
local options = require "mp.options"

local opts = { session = "" }
options.read_options(opts, "console")

local session = {}
do
  local f = io.open(opts.session, "r")
  if f then
    session = utils.parse_json(f:read("*a")) or {}
    f:close()
  end
end
local strings = session.strings or {}
local function t(key) return strings[key] or key end

local function helper(...)
  if not session.helper then return end
  mp.command_native_async({ name = "subprocess", args = { session.helper, ... }, playback_only = false,
    capture_stdout = true, capture_stderr = true }, function() end)
end

local order = { "artcnn", "artcnn-strong", "fsr", "off" }
local upscaler = session.upscaler or "fsr"
local antialias = session.antialias ~= false

local function apply()
  local list = {}
  if antialias and session.fxaa then list[#list + 1] = session.fxaa end
  local shader = (session.shaders or {})[upscaler]
  if shader then list[#list + 1] = shader end
  mp.set_property_native("glsl-shaders", list)
end

mp.add_key_binding(nil, "cycle-upscaler", function()
  local idx = #order
  for i, name in ipairs(order) do if name == upscaler then idx = i end end
  upscaler = order[idx % #order + 1]
  apply()
  helper("set", "upscaler", upscaler)
  mp.osd_message(t("osd.upscaler") .. ": " .. t("upscale." .. upscaler))
end)

mp.add_key_binding(nil, "toggle-antialias", function()
  antialias = not antialias
  apply()
  helper("set", "antialias", antialias and "on" or "off")
  mp.osd_message(t(antialias and "osd.antialias.on" or "osd.antialias.off"))
end)

mp.add_key_binding(nil, "toggle-sound", function()
  if session.audioSource and session.audioSource ~= "" then
    mp.command_native_async({ name = "subprocess", playback_only = false,
      args = { "pactl", "set-source-mute", session.audioSource, "toggle" } }, function() end)
    mp.osd_message(t("osd.sound"))
  end
end)

mp.add_key_binding(nil, "toggle-framegen", function()
  mp.command_native({ name = "subprocess", playback_only = false, args = { session.helper, "set", "framegen", "toggle" } })
  mp.command("quit 12")
end)

-- The lag guard asks for a lighter upscaler when the GPU cannot keep up.
mp.register_script_message("lighten", function()
  if upscaler == "artcnn" or upscaler == "artcnn-strong" then
    upscaler = "fsr"
    apply()
    helper("set", "upscaler", upscaler)
    mp.osd_message(t("osd.lighten"))
  end
end)

-- The bar panel changed a setting: apply it without saving it again.
mp.register_script_message("set-upscaler", function(name)
  for _, known in ipairs(order) do
    if known == name then upscaler = name; apply() end
  end
end)
mp.register_script_message("set-antialias", function(value)
  antialias = value == "on"
  apply()
end)

-- Remember window or fullscreen for the next start.
local first = true
mp.observe_property("fullscreen", "bool", function(_, value)
  if first then first = false return end
  helper("set", "fullscreen", value and "on" or "off")
end)

-- The first start of a session shows the main keys for a few seconds.
if session.showKeys then
  mp.register_event("file-loaded", function()
    mp.osd_message(t("osd.keys"), 5)
  end)
end

-- Recording through the helper (gpu-screen-recorder): Ctrl+r starts or stops, s saves the last 30 s.
mp.add_key_binding(nil, "toggle-record", function()
  if not session.helper then return end
  mp.command_native_async({ name = "subprocess", playback_only = false, capture_stdout = true,
    args = { session.helper, "record", "toggle" } }, function(_, result)
      local out = result and result.stdout or ""
      if out:match("%S") then mp.osd_message(t("osd.recording"))
      else mp.commandv("script-message-to", "ui", "toast", "recording") end
    end)
end)
mp.add_key_binding(nil, "save-replay", function()
  if not session.helper then return end
  mp.command_native_async({ name = "subprocess", playback_only = false, capture_stdout = true,
    args = { session.helper, "record", "save" } }, function(_, result)
      local out = result and result.stdout or ""
      if out:match("%S") then mp.commandv("script-message-to", "ui", "toast", "clip")
      else mp.osd_message(t("osd.noReplay")) end
    end)
end)
