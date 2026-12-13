if skins_factored then
  if skins_factored.schema_version == 2 then
    skins_factored.register_skin_id("holo")
  else
    error("Skins Factored schema version is wrong. Expected 2, got " .. tostring(skins_factored.schema_version))
  end
end

if mods["space-age"] then
  data:extend({
    {
      type = "bool-setting",
      name = "holo-normal-mech-footsteps",
      setting_type = "startup",
      default_value = true,
      order = "a",
    },
  })
end
