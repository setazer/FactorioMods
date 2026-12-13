local function is_factorio_2_1()
  local base_ver = mods and mods["base"]
  if not base_ver then
    return true
  end
  local major, minor = base_ver:match("^(%d+)%.(%d+)")
  major = tonumber(major) or 0
  minor = tonumber(minor) or 0
  return major > 2 or (major == 2 and minor >= 1)
end

local is_21 = is_factorio_2_1()

data:extend({
  {
    type = "color-setting",
    name = "gt-ghost-shader-tint",
    setting_type = "startup",
    order = "a-a",
    default_value = is_21 and {147, 168, 255, 77} or {118, 135, 209, 77},
  },
  {
    type = "color-setting",
    name = "gt-ghost-shader-delivery-tint",
    setting_type = "startup",
    order = "a-b",
    default_value = is_21 and {210, 250, 245, 77} or {168, 214, 196, 77},
  },
  {
    type = "color-setting",
    name = "gt-ghost-shader-tile-tint",
    setting_type = "startup",
    order = "a-c",
    default_value = is_21 and {46, 153, 242, 255} or {37, 123, 194, 255},
  },
  {
    type = "color-setting",
    name = "gt-ghost-shader-tile-delivery-tint",
    setting_type = "startup",
    order = "a-d",
    default_value = is_21 and {217, 255, 255, 255} or {174, 221, 242, 255},
  },
  {
    type = "color-setting",
    name = "gt-ghost-shader-wire-tint",
    setting_type = "startup",
    order = "a-e",
    default_value = {118, 135, 209, 77},
  },
  {
    type = "color-setting",
    name = "gt-ghost-shaderless-tint",
    setting_type = "startup",
    order = "b-a",
    default_value = {15, 133, 255, 112},
  },
  {
    type = "color-setting",
    name = "gt-ghost-shaderless-delivery-tint",
    setting_type = "startup",
    order = "b-b",
    default_value = {68, 198, 242, 77},
  },
  {
    type = "color-setting",
    name = "gt-ghost-shaderless-tile-tint",
    setting_type = "startup",
    order = "b-c",
    default_value = {4, 115, 255, 112},
  },
  {
    type = "color-setting",
    name = "gt-ghost-shaderless-tile-delivery-tint",
    setting_type = "startup",
    order = "b-d",
    default_value = {54, 224, 255, 112},
  },
  {
    type = "color-setting",
    name = "gt-ghost-shaderless-wire-tint",
    setting_type = "startup",
    order = "b-e",
    default_value = {118, 135, 209, 77},
  },
  {
    type = "color-setting",
    name = "gt-ghost-shimmer-tint",
    setting_type = "startup",
    order = "c-a",
    default_value = {r = 0.225995, g = 0.412745, b = 0.465686, a = 0.629},
  },
})
