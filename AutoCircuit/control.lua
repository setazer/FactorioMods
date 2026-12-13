local function toggle_shortcut(player_index)
   local player = game.get_player(player_index)
   if player and player.valid and player.is_shortcut_available("ac-shortcut") then
      local toggled = player.is_shortcut_toggled("ac-shortcut")
      player.set_shortcut_toggled("ac-shortcut", not toggled)
   end
end

script.on_event(defines.events.on_lua_shortcut, function(event)
   if event.prototype_name == "ac-shortcut" then
      toggle_shortcut(event.player_index)
   end
end)

script.on_event("ac-toggle-shortcut", function(event)
   toggle_shortcut(event.player_index)
end)

local function get_player_setting(player_index, name)
   return settings.get_player_settings(player_index)[name].value
end

local function get_prototype(entity)
   return entity.type == "entity-ghost" and entity.ghost_prototype or entity.prototype
end

local function is_long_distance_pole(entity)
   local poleproto = get_prototype(entity)
   return poleproto.supply_area_distance <= 2
       or poleproto.max_wire_distance >= 30
end

local function is_viable_for_connection(entity, connect_long_only)
   return not connect_long_only or is_long_distance_pole(entity)
end

local function has_wire(entity, color, string_to_ghosts)
   -- wire relations described in https://www.factorio.com/blog/post/fff-379
   -- wires between poles are two-way via *entity.neighbours* and *entity.circuit_connected_entities*
   -- except ghosts - they only connect to real entities via *entity.circuit_connected_entities* and real entities not connected back

   local wires = entity.circuit_connected_entities[color]
   if wires ~= nil and #wires > 0 then
      return true
   end

   if string_to_ghosts and entity.type ~= "entity-ghost" then
      local neighbours = entity.neighbours["copper"]
      for _, n_pole in pairs(neighbours) do
         if n_pole.valid and n_pole.type == "entity-ghost" then
            local ghost_wires = n_pole.circuit_connected_entities[color]
            if ghost_wires then
               for _, this_pole in pairs(ghost_wires) do
                  if this_pole == entity then
                     return true
                  end
               end
            end
         end
      end
   end

   return false
end

local function get_connected_via_copper(entity, string_to_ghosts)
   if entity.type ~= "entity-ghost" then
      return entity.neighbours["copper"]
   elseif string_to_ghosts then
      local copper_connection_definitions = entity.copper_connection_definitions
      local result_entities = {}
      for _, copper_entity in pairs(copper_connection_definitions) do
         if copper_entity.target_entity and copper_entity.target_entity.valid then
            result_entities[#result_entities + 1] = copper_entity.target_entity
         end
      end
      return result_entities
   end
   return {}
end

local function on_built_electric_pole(event)
   local player = game.get_player(event.player_index)
   if not (player and player.valid) then
      return
   end
   if player.is_cursor_blueprint() then
      return
   end
   if not player.is_shortcut_toggled("ac-shortcut") then
      return
   end

   local entity = event.created_entity
   if not (entity and entity.valid) then
      return
   end

   local string_to_ghosts = get_player_setting(event.player_index, "ac-string-to-ghosts")
   if entity.type == "entity-ghost" and not string_to_ghosts then
      return
   end

   local connect_long_only = get_player_setting(event.player_index, "ac-connect-long-distance-poles-only")
   if not is_viable_for_connection(entity, connect_long_only) then
      return
   end

   local copperbuddies = get_connected_via_copper(entity, string_to_ghosts)
   if not copperbuddies then
      return
   end

   local connect_same_only = get_player_setting(event.player_index, "ac-connect-same-type-poles-only")
   local self_proto = get_prototype(entity)
   local newconnects = {}

   for _, otherpole in pairs(copperbuddies) do
      if otherpole and otherpole.valid and is_viable_for_connection(otherpole, connect_long_only) then
         local other_proto = get_prototype(otherpole)
         if not connect_same_only or self_proto == other_proto then
            if has_wire(otherpole, "red", string_to_ghosts) then
               newconnects[#newconnects + 1] = {
                  wire = defines.wire_type.red,
                  target_entity = otherpole
               }
            end
            if has_wire(otherpole, "green", string_to_ghosts) then
               newconnects[#newconnects + 1] = {
                  wire = defines.wire_type.green,
                  target_entity = otherpole
               }
            end
         end
      end
   end

   for _, newconnect in pairs(newconnects) do
      entity.connect_neighbour(newconnect)
   end
end

script.on_event(
   defines.events.on_built_entity,
   on_built_electric_pole,
   {
      { filter = "type", type = "electric-pole" },
      { filter = "ghost_type", type = "electric-pole", mode = "or" }
   }
)
