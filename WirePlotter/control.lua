local math2d = require "__core__.lualib.math2d"
local a_star = require "a_star"
local dist = math2d.position.distance

local futils = require "factorio_utils"

local IS_2_0 = (defines.wire_connector_id ~= nil)

local selectors = {
	["wp-green-select"] = {
		wire = "green",
		connector_id = IS_2_0 and defines.wire_connector_id.circuit_green or nil,
		color = { 0.188, 0.788, 0.235 },
	},
	["wp-red-select"] = {
		wire = "red",
		connector_id = IS_2_0 and defines.wire_connector_id.circuit_red or nil,
		color = { 0.902, 0.102, 0.11 },
	},
}

local function get_player_setting(player_index, name)
	return settings.get_player_settings(player_index)[name].value
end

local function clear_first_pole(player_index)
	futils.player_data.remove(player_index, "wp-first_pole")
	futils.player_data.remove(player_index, "wp-first_pole_item")
	local box_obj = futils.player_data.remove(player_index, "wp-first_pole_selection_box")
	if box_obj then
		if IS_2_0 then
			if box_obj.valid then
				box_obj.destroy()
			end
		elseif rendering.is_valid(box_obj) then
			rendering.destroy(box_obj)
		end
	end
end

local function get_connected_via_copper(entity, string_to_ghosts)
	local result_entities = {}
	local entity_force = entity.force

	if IS_2_0 then
		local copper = entity.get_wire_connector(defines.wire_connector_id.pole_copper, false)
		if not copper then
			return result_entities
		end
		local connections = string_to_ghosts and copper.connections or copper.real_connections
		for _, conn in pairs(connections) do
			local target = conn.target
			if target and target.valid and target.wire_connector_id == defines.wire_connector_id.pole_copper then
				local owner = target.owner
				if owner and owner.valid and futils.get_type(owner) == "electric-pole" and owner.force == entity_force then
					result_entities[#result_entities + 1] = owner
				end
			end
		end
		return result_entities
	end

	if entity.type ~= "entity-ghost" then
		local copper = entity.neighbours and entity.neighbours["copper"]
		if copper then
			for _, neighbour in pairs(copper) do
				if neighbour and neighbour.valid
					and futils.get_type(neighbour) == "electric-pole"
					and neighbour.force == entity_force
					and (string_to_ghosts or neighbour.type ~= "entity-ghost") then
					result_entities[#result_entities + 1] = neighbour
				end
			end
		end
	elseif string_to_ghosts then
		for _, conn in pairs(entity.copper_connection_definitions) do
			local target = conn.target_entity
			if target and target.valid
				and futils.get_type(target) == "electric-pole"
				and target.force == entity_force then
				result_entities[#result_entities + 1] = target
			end
		end
	end
	return result_entities
end

local function get_nearby_connectable_poles(entity, string_to_ghosts)
	if futils.get_type(entity) ~= "electric-pole" then return {} end
	local surface = entity.surface
	local neighbours = {}
	local proto = futils.get_prototype(entity)
	local max_wire_distance = IS_2_0 and proto.get_max_wire_distance(entity.quality) or proto.max_wire_distance
	local force = entity.force
	for _, real_pole in ipairs(surface.find_entities_filtered({
		position = entity.position,
		radius = max_wire_distance,
		type = "electric-pole",
		force = force,
	})) do
		if real_pole ~= entity and entity.can_wires_reach(real_pole) then
			neighbours[#neighbours + 1] = real_pole
		end
	end
	if not string_to_ghosts then return neighbours end
	for _, ghost_pole in ipairs(surface.find_entities_filtered({
		position = entity.position,
		radius = max_wire_distance,
		type = "entity-ghost",
		ghost_type = "electric-pole",
		force = force,
	})) do
		if ghost_pole ~= entity and entity.can_wires_reach(ghost_pole) then
			neighbours[#neighbours + 1] = ghost_pole
		end
	end
	return neighbours
end

local function get_neighbours(entity, use_copper, string_to_ghosts)
	if use_copper then
		return get_connected_via_copper(entity, string_to_ghosts)
	else
		return get_nearby_connectable_poles(entity, string_to_ghosts)
	end
end

local function connect_poles(pole1, pole2, select_props)
	if IS_2_0 then
		local c1 = pole1.get_wire_connector(select_props.connector_id, true)
		local c2 = pole2.get_wire_connector(select_props.connector_id, true)
		if c1 and c2 then
			c1.connect_to(c2, true, defines.wire_origin.player)
		end
	else
		pole1.connect_neighbour({
			wire = defines.wire_type[select_props.wire],
			target_entity = pole2,
		})
	end
end

local function draw_first_pole_box(pole, color, player_index)
	local box = futils.get_prototype(pole).selection_box
	if IS_2_0 then
		return rendering.draw_rectangle({
			color = color,
			width = 2,
			filled = false,
			left_top = { entity = pole, offset = box.left_top },
			right_bottom = { entity = pole, offset = box.right_bottom },
			surface = pole.surface,
			players = { player_index },
		})
	end
	return rendering.draw_rectangle({
		color = color,
		width = 2,
		filled = false,
		left_top = pole,
		left_top_offset = box.left_top,
		right_bottom = pole,
		right_bottom_offset = box.right_bottom,
		surface = pole.surface,
		players = { player_index },
	})
end

local function on_select(event)
	local select_props = selectors[event.item]
	if not select_props then return end

	local player_index = event.player_index
	local player = game.get_player(player_index)
	if not (player and player.valid) then return end

	if #event.entities ~= 1 then
		if #event.entities > 1 then
			player.print({ "wp-message.select-single-pole" })
		end
		return
	end
	local pole = event.entities[1]
	if not (pole and pole.valid) then return end

	local use_copper = get_player_setting(player_index, "wp-copper-wired-only")
	local string_to_ghosts = get_player_setting(player_index, "wp-string-to-ghosts")

	---@type LuaEntity?
	local prev_pole = futils.player_data.get(player_index, "wp-first_pole")
	local prev_item = futils.player_data.get(player_index, "wp-first_pole_item")
	if not prev_pole or not prev_pole.valid or prev_item ~= event.item or prev_pole == pole or prev_pole.surface ~= pole.surface then
		clear_first_pole(player_index)
		futils.player_data.set(player_index, "wp-first_pole", pole)
		futils.player_data.set(player_index, "wp-first_pole_item", event.item)
		local box_obj = draw_first_pole_box(pole, select_props.color, player_index)
		futils.player_data.set(player_index, "wp-first_pole_selection_box", box_obj)
		if not futils.player_data.get(player_index, "explained_usage") then
			player.print({ "wp-message.select-second-pole" })
		end
		return
	end

	-- This was the second selected pole
	clear_first_pole(player_index)

	local dst_pos = pole.position

	-- Find shortest path using A* with distance to end as heuristic
	local path = a_star(
		prev_pole,
		pole,
		function(ent) return ent.unit_number end,
		function(ent)
			return get_neighbours(ent, use_copper, string_to_ghosts)
		end,
		function(from, to)
			return dist(from.position, to.position)
		end,
		function(from)
			return dist(from.position, dst_pos)
		end
	)

	if not path then
		player.print({ "wp-message.not-connected" })
		return
	end

	for i = 1, #path - 1 do
		connect_poles(path[i], path[i + 1], select_props)
	end
	player.clear_cursor()
	futils.player_data.set(player_index, "explained_usage", true)
end

local function on_stack_changed(event)
	local player_index = event.player_index
	local player = game.get_player(player_index)
	if not (player and player.valid) then return end

	local stack = player.cursor_stack
	if stack and stack.valid_for_read and selectors[stack.name] then
		local first_item = futils.player_data.get(player_index, "wp-first_pole_item")
		if first_item and first_item ~= stack.name then
			clear_first_pole(player_index)
		end
		if not futils.player_data.get(player_index, "wp-first_pole")
			and not futils.player_data.get(player_index, "explained_usage") then
			player.print({ "wp-message.select-first-pole" })
		end
	else
		clear_first_pole(player_index)
	end
end

script.on_event(defines.events.on_player_selected_area, on_select)
script.on_event(defines.events.on_player_cursor_stack_changed, on_stack_changed)
script.on_event(defines.events.on_player_removed, function(event)
	clear_first_pole(event.player_index)
	futils.player_data.purge(event.player_index)
end)

if IS_2_0 and script.active_mods["factorio-test"] then
	require("__factorio-test__/init")({
		"tests/control",
	}, {
		load_luassert = true,
	})
end
