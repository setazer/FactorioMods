-- Replace Space Age mech-armor metallic stomp & servo movement sounds with normal running footsteps
-- (Holo wears a jetpack, not a heavy mech suit; takeoff/flight/landing jetpack sounds are preserved.)
if mods["space-age"] and settings.startup["holo-normal-mech-footsteps"] and settings.startup["holo-normal-mech-footsteps"].value then
  local mech = data.raw["armor"] and data.raw["armor"]["mech-armor"]
  if mech then
    mech.steps_sound = nil
    mech.moving_sound = nil
  end
end

-- Standalone fallback when skins-factored (!skins) is not installed/enabled.
-- Overwrites the default engineer unless another multi-character switcher mod is active.
if skins_factored then
  return
end

local keep_default = false
local switcher_mods = { "minime", "RitnCharacters", "CharacterModHelper", "CharSelect" }
for _, mod_name in ipairs(switcher_mods) do
  if mods[mod_name] then
    keep_default = true
    break
  end
end

local skin_name = "holo-character-skin"
local corpse_name = skin_name .. "-corpse"

local chars = data.raw["character"]
local corpses = data.raw["character-corpse"]

if not keep_default then
  if chars[skin_name] then
    local base_char = chars["character"]
    base_char.icon = chars[skin_name].icon
    base_char.animations = chars[skin_name].animations
    base_char.water_reflection = chars[skin_name].water_reflection
    chars[skin_name] = nil
  end
  if corpses[corpse_name] then
    local base_corpse = corpses["character-corpse"]
    base_corpse.icon = corpses[corpse_name].icon
    base_corpse.pictures = corpses[corpse_name].pictures
    base_corpse.armor_picture_mapping = corpses[corpse_name].armor_picture_mapping
    corpses[corpse_name] = nil
  end
else
  if chars[skin_name] and corpses[corpse_name] then
    chars[skin_name].character_corpse = corpse_name
  end
end
