local IS_2_0 = (defines.events.on_object_destroyed ~= nil)

local function get_store()
	return storage or global
end

local register_destroyed = IS_2_0 and script.register_on_object_destroyed or script.register_on_entity_destroyed
local DESTROYED_EVENT = IS_2_0 and defines.events.on_object_destroyed or defines.events.on_entity_destroyed

local LAMPS = { "lamp-o", "lamp-b", "lamp-r", "lamp-g" }

local LIGHT_POLE_TO_LAMP = {
	["light_pole-w"] = "lamp-w",
	["light_pole-r"] = "lamp-r",
	["light_pole-g"] = "lamp-g",
	["light_pole-b"] = "lamp-b",
	["light_pole-o"] = "lamp-o",
}

local ALL_LAMP_NAMES = { "lamp-w", "lamp-r", "lamp-g", "lamp-b", "lamp-o" }

local POLE_EVENT_FILTERS = {
	{ filter = "name", name = "light_pole-w" },
	{ filter = "name", name = "light_pole-r" },
	{ filter = "name", name = "light_pole-g" },
	{ filter = "name", name = "light_pole-b" },
	{ filter = "name", name = "light_pole-o" },
	{ filter = "name", name = "light_pole-rgb" },
}

local function destroy_lamps_at(surface, position)
	local existing = surface.find_entities_filtered({
		position = position,
		radius = 0.05,
		name = ALL_LAMP_NAMES,
	})
	for _, existing_lamp in pairs(existing) do
		if existing_lamp.valid then
			existing_lamp.destroy()
		end
	end
end

local function protect_lamp(lamp)
	if not (lamp and lamp.valid) then return end
	lamp.destructible = false
	if IS_2_0 then
		lamp.minable_flag = false
	else
		lamp.minable = false
	end
end

local function create_lamp(pole, lamp_name)
	local lamp = pole.surface.create_entity({
		name = lamp_name,
		position = pole.position,
		direction = pole.direction,
		force = pole.force,
		create_build_effect_smoke = false,
		raise_built = false,
	})
	protect_lamp(lamp)
	return lamp
end

local function ensure_storage()
	local store = get_store()
	store.lamps = store.lamps or {}
	store.pole_to_reg = store.pole_to_reg or {}
	store.rgb_poles = store.rgb_poles or {}
	store.lamp_tick = store.lamp_tick or settings.global["lamp-tick"].value
	return store
end

local function on_do_strobe()
	local store = get_store()
	local rgb_poles = store.rgb_poles
	if not rgb_poles or not next(rgb_poles) then
		return
	end

	for reg_num, record in pairs(rgb_poles) do
		local pole = record.pole
		if not (pole and pole.valid) then
			if record.lamp and record.lamp.valid then
				record.lamp.destroy()
			end
			rgb_poles[reg_num] = nil
			store.lamps[reg_num] = nil
		else
			local prev_idx = record.color_idx or 1
			local next_idx = math.random(1, #LAMPS - 1)
			if next_idx >= prev_idx then
				next_idx = next_idx + 1
			end

			if record.lamp and record.lamp.valid then
				record.lamp.destroy()
			end
			local new_lamp = create_lamp(pole, LAMPS[next_idx])
			record.lamp = new_lamp
			record.color_idx = next_idx
			store.lamps[reg_num] = new_lamp
		end
	end
end

local function register_nth_tick()
	local store = get_store()
	if store.lamp_tick then
		script.on_nth_tick(store.lamp_tick, on_do_strobe)
	end
end

local function attach_lamp(entity)
	if not (entity and entity.valid) then return end
	if entity.type == "entity-ghost" then return end

	local is_rgb = (entity.name == "light_pole-rgb")
	local color_idx
	local lamp_name = LIGHT_POLE_TO_LAMP[entity.name]
	if is_rgb then
		color_idx = math.random(1, #LAMPS)
		lamp_name = LAMPS[color_idx]
	end
	if not lamp_name then return end

	local store = ensure_storage()

	local existing_reg = entity.unit_number and store.pole_to_reg[entity.unit_number]
	if existing_reg and store.lamps[existing_reg] and store.lamps[existing_reg].valid then
		return
	end

	destroy_lamps_at(entity.surface, entity.position)
	local lamp = create_lamp(entity, lamp_name)
	if not (lamp and lamp.valid) then return end

	local reg_num = register_destroyed(entity)
	store.lamps[reg_num] = lamp
	if entity.unit_number then
		store.pole_to_reg[entity.unit_number] = reg_num
	end
	if is_rgb then
		store.rgb_poles[reg_num] = {
			pole = entity,
			lamp = lamp,
			color_idx = color_idx,
		}
	end
end

local function on_built(event)
	attach_lamp(event.entity or event.created_entity)
end

local function on_cloned(event)
	attach_lamp(event.destination)
end

local function on_destroyed(event)
	local store = get_store()
	if not store.lamps then return end
	local reg_num = event.registration_number

	local lamp = store.lamps[reg_num]
	if lamp and lamp.valid then
		lamp.destroy()
	end
	store.lamps[reg_num] = nil
	store.rgb_poles[reg_num] = nil

	local unit_number = IS_2_0 and event.useful_id or event.unit_number
	if unit_number and store.pole_to_reg and store.pole_to_reg[unit_number] == reg_num then
		store.pole_to_reg[unit_number] = nil
	end
end

local function on_dolly_moved(event)
	local moved_entity = event.moved_entity
	if not (moved_entity and moved_entity.valid and moved_entity.unit_number) then return end
	local store = get_store()
	if not store.pole_to_reg then return end

	local reg_num = store.pole_to_reg[moved_entity.unit_number]
	if not reg_num then return end

	local lamp = store.lamps[reg_num]
	if lamp and lamp.valid then
		lamp.teleport(moved_entity.position)
	end
end

local function register_picker_dollies()
	if remote.interfaces["PickerDollies"] and remote.interfaces["PickerDollies"]["dolly_moved_entity_id"] then
		script.on_event(remote.call("PickerDollies", "dolly_moved_entity_id"), on_dolly_moved)
	end
end

local function migrate_legacy_storage()
	local store = get_store()
	if store.strobe then
		for unit_number, record in pairs(store.strobe) do
			local pole = record.strobe
			if pole and pole.valid then
				local reg_num = register_destroyed(pole)
				local lamp = record.lamp
				if not (lamp and lamp.valid) then
					local lamp_name = LIGHT_POLE_TO_LAMP[pole.name] or LAMPS[1]
					lamp = create_lamp(pole, lamp_name)
				else
					protect_lamp(lamp)
				end
				store.lamps[reg_num] = lamp
				store.pole_to_reg[unit_number] = reg_num
				if pole.name == "light_pole-rgb" then
					local color_idx = 1
					if lamp and lamp.valid then
						for idx, name in ipairs(LAMPS) do
							if lamp.name == name then
								color_idx = idx
								break
							end
						end
					end
					store.rgb_poles[reg_num] = {
						pole = pole,
						lamp = lamp,
						color_idx = color_idx,
					}
				end
			elseif record.lamp and record.lamp.valid then
				record.lamp.destroy()
			end
		end
		store.strobe = nil
	end
	store.strobe_queue = nil
end

local function on_startup()
	local store = ensure_storage()
	migrate_legacy_storage()
	store.lamp_tick = settings.global["lamp-tick"].value
	script.on_nth_tick(nil)
	register_nth_tick()
	register_picker_dollies()
end

script.on_init(on_startup)
script.on_configuration_changed(on_startup)
script.on_load(function()
	register_nth_tick()
	register_picker_dollies()
end)

script.on_event(defines.events.on_runtime_mod_setting_changed, function(event)
	if event.setting ~= "lamp-tick" then return end
	local store = get_store()
	if store.lamp_tick then
		script.on_nth_tick(store.lamp_tick, nil)
	end
	store.lamp_tick = settings.global["lamp-tick"].value
	register_nth_tick()
end)

script.on_event(defines.events.on_built_entity, on_built, POLE_EVENT_FILTERS)
script.on_event(defines.events.on_robot_built_entity, on_built, POLE_EVENT_FILTERS)
if defines.events.on_space_platform_built_entity then
	script.on_event(defines.events.on_space_platform_built_entity, on_built, POLE_EVENT_FILTERS)
end
script.on_event(defines.events.script_raised_built, on_built, POLE_EVENT_FILTERS)
script.on_event(defines.events.script_raised_revive, on_built, POLE_EVENT_FILTERS)
script.on_event(defines.events.on_entity_cloned, on_cloned, POLE_EVENT_FILTERS)
script.on_event(DESTROYED_EVENT, on_destroyed)

if IS_2_0 and script.active_mods["factorio-test"] then
	require("__factorio-test__/init")({
		"tests/control",
	}, {
		load_luassert = true,
	})
end
