local animations = require("prototypes.holo-animations")

-- Compact scaled-down jetpack smoke for Holo's T4 Space Age Mech Armor (does not modify vanilla mech-armor-smoke)
if mods["space-age"] and data.raw["trivial-smoke"] and data.raw["trivial-smoke"]["mech-armor-smoke"] then
  local holo_smoke = table.deepcopy(data.raw["trivial-smoke"]["mech-armor-smoke"])
  holo_smoke.name = "holo-jetpack-smoke"
  holo_smoke.start_scale = 0.055
  holo_smoke.end_scale = 0.16
  holo_smoke.duration = 38
  holo_smoke.spread_duration = 38
  holo_smoke.fade_in_duration = 6
  holo_smoke.fade_away_duration = 30
  holo_smoke.color = { r = 0.60, g = 0.58, b = 0.56, a = 0.42 }
  data:extend({ holo_smoke })
end

if skins_factored then
  if skins_factored.schema_version == 2 then
    skins_factored.create_skin("holo", {
      icon = "__holo_engineer__/graphics/character.png",
      armor_animations = animations.armor_animations,
      corpse_animation = animations.corpse_pictures,
      water_reflection = animations.water_reflection,
    })
  else
    error("Skins Factored schema version is wrong. Expected 2, got " .. tostring(skins_factored.schema_version))
  end
else
  -- Standalone / legacy multi-character switcher fallback (minime, RitnCharacters, CharacterModHelper)
  local skin_name = "holo-character-skin"
  local corpse_name = skin_name .. "-corpse"

  local char = table.deepcopy(data.raw["character"]["character"])
  char.name = skin_name
  char.icon = "__holo_engineer__/graphics/character.png"
  char.icon_size = 64
  char.animations = animations.armor_animations
  char.water_reflection = animations.water_reflection
  char.localised_name = { "entity-name.character-holo" }
  char.localised_description = { "entity-description.character-holo" }

  local corpse = table.deepcopy(data.raw["character-corpse"]["character-corpse"])
  corpse.name = corpse_name
  corpse.icon = "__holo_engineer__/graphics/character.png"
  corpse.icon_size = 64
  corpse.pictures = animations.corpse_pictures
  corpse.armor_picture_mapping = { ["light-armor"] = 1 }
  for tier, anim in ipairs(animations.armor_animations) do
    if anim.armors then
      for _, armor in ipairs(anim.armors) do
        corpse.armor_picture_mapping[armor] = tier
      end
    end
  end
  corpse.localised_name = { "entity-name.character-holo-corpse" }
  corpse.localised_description = { "entity-description.character-holo-corpse" }

  data:extend({ char, corpse })
end
