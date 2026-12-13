local conversions_mod = require("scripts.conversions")

local M = {}

---@param entity LuaEntity
---@return boolean
function M.has_empty_filters(entity)
	local slots = entity.filter_slot_count
	if slots <= 0 then
		return false
	end
	for i = 1, slots do
		if entity.get_filter(i) then
			return false
		end
	end
	return true
end

---@param entity LuaEntity
---@return boolean
function M.has_circuit_set_filters(entity)
	local cb = entity.get_control_behavior()
	return cb ~= nil
		and cb.valid
		and cb.circuit_mode_of_operation == defines.control_behavior.inserter.circuit_mode_of_operation.set_filters
end

---@param entity LuaEntity
---@param conversions table<string, string>
---@return boolean
function M.is_filter_inserter(entity, conversions)
	local name = entity.type == "entity-ghost" and entity.ghost_name or entity.name
	return conversions_mod.is_filter_inserter_name(name, conversions)
end

---@param entity LuaEntity
---@return boolean
function M.is_managed_inserter(entity)
	if not (entity and entity.valid) then
		return false
	end
	local proto = entity.type == "entity-ghost" and entity.ghost_prototype or entity.prototype
	if not proto or proto.type ~= "inserter" then
		return false
	end
	if conversions_mod.is_excluded_inserter_name(proto.name) then
		return false
	end
	if proto.fast_replaceable_group == "miniloader-inserter" then
		return false
	end
	if not proto.selectable_in_game then
		return false
	end
	if proto.has_flag("hidden") or proto.has_flag("not-selectable-in-game") then
		return false
	end
	if not proto.has_flag("player-creation") then
		return false
	end
	if not proto.items_to_place_this or #proto.items_to_place_this == 0 then
		return false
	end
	return true
end

---@param entity LuaEntity
---@param conversions table<string, string>
---@return boolean
function M.should_blacklist(entity, conversions)
	return entity ~= nil
		and entity.valid
		and entity.inserter_filter_mode == "whitelist"
		and M.is_managed_inserter(entity)
		and M.has_empty_filters(entity)
		and not M.is_filter_inserter(entity, conversions)
		and not M.has_circuit_set_filters(entity)
end

---@param inserter LuaEntity
---@param target_name string
---@return LuaEntity?
function M.replace_inserter_entity(inserter, target_name)
	if not (inserter and inserter.valid) then
		return nil
	end
	if not game.entity_prototypes[target_name] then
		return nil
	end

	local surface = inserter.surface
	local inserter_mode = inserter.inserter_filter_mode
	local health = inserter.health
	local last_user = inserter.last_user
	local pickup_pos = inserter.pickup_position
	local drop_pos = inserter.drop_position
	local wires = inserter.circuit_connection_definitions or {}

	local replacement = surface.create_entity({
		name = target_name,
		position = inserter.position,
		direction = inserter.direction,
		force = inserter.force,
		raise_built = false,
		create_build_effect_smoke = false,
	})
	if not (replacement and replacement.valid) then
		return nil
	end

	replacement.copy_settings(inserter)
	replacement.inserter_filter_mode = inserter_mode

	for _, wire in pairs(wires) do
		if wire.target_entity and wire.target_entity.valid then
			replacement.connect_neighbour(wire)
		end
	end

	if inserter.held_stack and inserter.held_stack.valid_for_read then
		replacement.held_stack.transfer_stack(inserter.held_stack)
	end

	replacement.health = health
	if last_user and last_user.valid then
		replacement.last_user = last_user
	end
	if replacement.prototype.allow_custom_vectors then
		replacement.pickup_position = pickup_pos
		replacement.drop_position = drop_pos
	end

	inserter.destroy()
	return replacement
end

---@param ghost LuaEntity
---@param target_name string
---@return LuaEntity?
function M.replace_inserter_ghost(ghost, target_name)
	if not (ghost and ghost.valid) then
		return nil
	end
	if not game.entity_prototypes[target_name] then
		return nil
	end

	local surface = ghost.surface
	local inserter_mode = ghost.inserter_filter_mode
	local last_user = ghost.last_user
	local tags = ghost.tags
	local wires = ghost.circuit_connection_definitions or {}

	local replacement = surface.create_entity({
		name = "entity-ghost",
		inner_name = target_name,
		position = ghost.position,
		direction = ghost.direction,
		force = ghost.force,
		raise_built = false,
		create_build_effect_smoke = false,
	})
	if not (replacement and replacement.valid) then
		return nil
	end

	replacement.copy_settings(ghost)
	replacement.inserter_filter_mode = inserter_mode
	if last_user and last_user.valid then
		replacement.last_user = last_user
	end
	if tags then
		replacement.tags = tags
	end

	for _, wire in pairs(wires) do
		if wire.target_entity and wire.target_entity.valid then
			replacement.connect_neighbour(wire)
		end
	end

	ghost.destroy()
	return replacement
end

return M
