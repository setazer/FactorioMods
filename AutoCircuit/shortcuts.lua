local technology_to_unlock
if data.raw["technology"]["circuit-network"] then
    technology_to_unlock = "circuit-network"
end

data:extend(
{
   {
      type = "shortcut",
      name = "ac-shortcut",
      order = "zzz",
      action = "lua",
      associated_control_input = "ac-toggle-shortcut",
      technology_to_unlock = technology_to_unlock,
      toggleable = true,
      icon =
         {
            filename = "__AutoCircuit__/icons/autocircuit-button.png",
            priority = "extra-high-no-scale",
            size = 32,
            scale = 1,
            flags = { "icon" }
         }
   },
   {
      type = "custom-input",
      name = "ac-toggle-shortcut",
      key_sequence = "",
      action = "lua"
   }
})
