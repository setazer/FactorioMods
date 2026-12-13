local conversions_mod = require("scripts.conversions")
local helpers = require("scripts.helpers")
local migrations = require("scripts.migrations")

local conversions = conversions_mod.get_conversions(script.active_mods)

local function ensure_global()
	global.fast_replaced_tick = global.fast_replaced_tick or -1
	global.fast_replaced_inserters = global.fast_replaced_inserters or {}
	global.pending_replace = global.pending_replace or {}
	global.pending_bp_restore = global.pending_bp_restore or {}
end

local function has_pending_work()
	return (global.pending_replace and #global.pending_replace > 0)
		or (global.pending_bp_restore and #global.pending_bp_restore > 0)
end

local function pos_key(entity)
	return entity.surface.index .. ";" .. entity.position.x .. ";" .. entity.position.y
end

local function process_pending()
	local replace_queue = global.pending_replace
	local restore_queue = global.pending_bp_restore
	global.pending_replace = {}
	global.pending_bp_restore = {}
	script.on_event(defines.events.on_tick, nil)

	if replace_queue and #replace_queue > 0 then
		for _, entity in ipairs(replace_queue) do
			if entity and entity.valid then
				if entity.type == "entity-ghost" then
					local target_name = conversions[entity.ghost_name]
					if target_name then
						helpers.replace_inserter_ghost(entity, target_name)
					end
				else
					local target_name = conversions[entity.name]
					if target_name then
						helpers.replace_inserter_entity(entity, target_name)
					end
				end
			end
		end
	end

	if restore_queue and #restore_queue > 0 then
		for _, entity in ipairs(restore_queue) do
			if helpers.should_blacklist(entity, conversions) then
				entity.inserter_filter_mode = "blacklist"
			end
		end
	end
end

local function schedule_tick()
	script.on_event(defines.events.on_tick, process_pending)
end

local function queue_replace(entity)
	ensure_global()
	global.pending_replace[#global.pending_replace + 1] = entity
	schedule_tick()
end

local function is_fast_replaced(entity, cur_tick)
	ensure_global()
	if global.fast_replaced_tick ~= cur_tick then
		global.fast_replaced_tick = cur_tick
		global.fast_replaced_inserters = {}
		return false
	end
	local key = pos_key(entity)
	if global.fast_replaced_inserters[key] then
		global.fast_replaced_inserters[key] = nil
		return true
	end
	return false
end

local function on_mined_inserter(event)
	local entity = event.entity
	if not (entity and entity.valid) then
		return
	end
	ensure_global()
	if global.fast_replaced_tick ~= event.tick then
		global.fast_replaced_tick = event.tick
		global.fast_replaced_inserters = {}
	end
	global.fast_replaced_inserters[pos_key(entity)] = true
end

local function on_built_inserter(event)
	local entity = event.created_entity or event.entity or event.destination
	if not (entity and entity.valid) then
		return
	end

	local auto_replace = settings.global["fib-auto-replace-filter-inserters"].value
	if entity.type == "entity-ghost" then
		if auto_replace and conversions[entity.ghost_name] then
			queue_replace(entity)
		elseif helpers.should_blacklist(entity, conversions) then
			entity.inserter_filter_mode = "blacklist"
		end
		return
	end

	if auto_replace and conversions[entity.name] then
		queue_replace(entity)
		return
	end

	if helpers.should_blacklist(entity, conversions) and not is_fast_replaced(entity, event.tick) then
		entity.inserter_filter_mode = "blacklist"
	end
end

local function on_pre_build(event)
	if event.flip_horizontal == nil then
		return
	end
	local player = game.get_player(event.player_index)
	if not (player and player.valid and player.surface and player.surface.valid and player.is_cursor_blueprint()) then
		return
	end
	local bp_entities = player.get_blueprint_entities()
	if not bp_entities or #bp_entities == 0 then
		return
	end

	local min_x, max_x = math.huge, -math.huge
	local min_y, max_y = math.huge, -math.huge
	local has_vulnerable_inserter = false
	local set_filters_mode = defines.control_behavior.inserter.circuit_mode_of_operation.set_filters

	for _, bp_ent in ipairs(bp_entities) do
		local bpos = bp_ent.position
		local bx = bpos.x or bpos[1]
		local by = bpos.y or bpos[2]
		if bx < min_x then min_x = bx end
		if bx > max_x then max_x = bx end
		if by < min_y then min_y = by end
		if by > max_y then max_y = by end

		if not has_vulnerable_inserter then
			local proto = game.entity_prototypes[bp_ent.name]
			if proto
				and proto.type == "inserter"
				and proto.filter_count > 0
				and not conversions_mod.is_filter_inserter_name(bp_ent.name, conversions)
				and not conversions_mod.is_excluded_inserter_name(bp_ent.name)
				and bp_ent.filter_mode ~= "blacklist"
				and not (bp_ent.filters and #bp_ent.filters > 0)
				and not (bp_ent.control_behavior and bp_ent.control_behavior.circuit_mode_of_operation == set_filters_mode) then
				has_vulnerable_inserter = true
			end
		end
	end

	if not has_vulnerable_inserter then
		return
	end

	local span = math.max(max_x - min_x, max_y - min_y) + 8
	local pos = event.position
	local px = pos.x or pos[1]
	local py = pos.y or pos[2]
	local existing = player.surface.find_entities_filtered({
		type = "inserter",
		force = player.force,
		area = { { px - span, py - span }, { px + span, py + span } },
	})
	if #existing == 0 then
		return
	end

	ensure_global()
	local queued = false
	for _, ent in ipairs(existing) do
		if ent.valid
			and ent.inserter_filter_mode == "blacklist"
			and helpers.is_managed_inserter(ent)
			and helpers.has_empty_filters(ent)
			and not helpers.is_filter_inserter(ent, conversions) then
			global.pending_bp_restore[#global.pending_bp_restore + 1] = ent
			queued = true
		end
	end
	if queued then
		schedule_tick()
	end
end

script.on_init(function()
	ensure_global()
	migrations.blacklist_inserters(true)
end)

script.on_configuration_changed(function()
	ensure_global()
	if has_pending_work() then
		schedule_tick()
	end
end)

script.on_load(function()
	if has_pending_work() then
		schedule_tick()
	end
end)

local MINED_FILTERS = {
	{ filter = "type", type = "inserter" },
}

local BUILT_FILTERS = {
	{ filter = "type", type = "inserter" },
	{ filter = "ghost_type", type = "inserter", mode = "or" },
}

script.on_event(defines.events.on_pre_build, on_pre_build)

script.on_event(defines.events.on_player_mined_entity, on_mined_inserter, MINED_FILTERS)
script.on_event(defines.events.on_robot_mined_entity, on_mined_inserter, MINED_FILTERS)

script.on_event(defines.events.on_built_entity, on_built_inserter, BUILT_FILTERS)
script.on_event(defines.events.on_robot_built_entity, on_built_inserter, BUILT_FILTERS)
script.on_event(defines.events.on_entity_cloned, on_built_inserter, BUILT_FILTERS)
script.on_event(defines.events.script_raised_built, on_built_inserter, BUILT_FILTERS)
script.on_event(defines.events.script_raised_revive, on_built_inserter, BUILT_FILTERS)
