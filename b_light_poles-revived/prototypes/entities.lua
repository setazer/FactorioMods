local util = require("util")

local is_1_1 = mods and mods["base"] and mods["base"]:match("^1%.") ~= nil
local show_wires = settings.startup["show-pole-lamp-wires"].value
local straight_poles = settings.startup["use-straight-poles"].value

local function get_pole_filename(color_variant)
	return "__b_light_poles-revived__/graphics/entities/hr_medium-electric-pole_"
		.. (straight_poles and "straight_" or "")
		.. color_variant .. ".png"
end

local function make_wire_point(shadow_red, shadow_green)
	return {
		shadow = {
			copper = util.by_pixel_hr(1, 1),
			red = util.by_pixel_hr(shadow_red[1], shadow_red[2]),
			green = util.by_pixel_hr(shadow_green[1], shadow_green[2]),
		},
		wire = {
			copper = util.by_pixel_hr(0, 0),
			red = util.by_pixel_hr(0, 2),
			green = util.by_pixel_hr(0, 4),
		},
	}
end

local function get_connection_points()
	if straight_poles then
		return {
			make_wire_point({208, 12}, {217, -30}),
		}
	end
	return {
		make_wire_point({246, -2}, {201, -2}),
		make_wire_point({230, 10}, {196, -23}),
		make_wire_point({208, 12}, {217, -30}),
		make_wire_point({195, 1}, {238, -23}),
	}
end

local pole_variants = {
	{ code = "w",   sprite = "w" },
	{ code = "r",   sprite = "r" },
	{ code = "g",   sprite = "g" },
	{ code = "o",   sprite = "o" },
	{ code = "b",   sprite = "b" },
	{ code = "rgb", sprite = "w" },
}

for _, variant in ipairs(pole_variants) do
	local pole_name = "light_pole-" .. variant.code
	local pole = table.deepcopy(data.raw["electric-pole"]["medium-electric-pole"])
	pole.name = pole_name
	pole.minable.result = pole_name
	pole.next_upgrade = nil
	pole.icons = nil
	pole.icon_mipmaps = nil
	pole.icon_size = 64
	pole.icon = "__b_light_poles-revived__/graphics/icons/ico_" .. variant.code .. ".png"
	pole.maximum_wire_distance = 16
	pole.supply_area_distance = 0.2
	pole.collision_box = { { -0.4, -0.4 }, { 0.4, 0.4 } }
	pole.selection_box = { { -0.4, -0.4 }, { 0.4, 0.4 } }
	pole.pictures = {
		layers = {
			{
				filename = get_pole_filename(variant.sprite),
				priority = "extra-high",
				width = 84,
				height = 252,
				direction_count = straight_poles and 1 or 4,
				shift = util.by_pixel(0, -80),
				scale = 0.65,
			},
			{
				filename = "__b_light_poles-revived__/graphics/entities/hr-medium-electric-pole-shadow.png",
				priority = "extra-high",
				width = 280,
				height = 64,
				direction_count = straight_poles and 1 or 4,
				shift = util.by_pixel(64, 1),
				scale = 0.6,
				draw_as_shadow = true,
			},
		},
	}
	pole.radius_visualisation_picture = util.empty_sprite()
	pole.connection_points = get_connection_points()
	pole.draw_copper_wires = show_wires
	data:extend({ pole })
end

local lamp_variants = {
	{ code = "w", light = { intensity = 0.9, size = 28, color = { r = 1, g = 1, b = 1 } } },
	{ code = "r", light = { intensity = 0.9, size = 28, color = { r = 1, g = 0, b = 0 } } },
	{ code = "o", light = { intensity = 0.9, size = 28, color = { r = 1, g = 130 / 255, b = 0 } } },
	{ code = "g", light = { intensity = 0.9, size = 28, color = { r = 50 / 255, g = 1, b = 50 / 255 } } },
	{ code = "b", light = { intensity = 1.3, size = 28, color = { r = 0, g = 105 / 255, b = 1 } } },
}

for _, variant in ipairs(lamp_variants) do
	local lamp_name = "lamp-" .. variant.code
	local lamp = table.deepcopy(data.raw["lamp"]["small-lamp"])
	lamp.name = lamp_name
	lamp.icons = nil
	lamp.icon_mipmaps = nil
	lamp.icon_size = 64
	lamp.icon = "__b_light_poles-revived__/graphics/icons/ico_" .. variant.code .. ".png"

	local lamp_flags = {
		"placeable-off-grid",
		"not-on-map",
		"not-blueprintable",
		"not-deconstructable",
		"not-flammable",
		"not-in-kill-statistics",
		"not-selectable-in-game",
		"hide-alt-info",
	}
	if is_1_1 then
		lamp_flags[#lamp_flags + 1] = "hidden"
	end
	lamp.flags = lamp_flags

	if is_1_1 then
		lamp.collision_mask = {}
		lamp.circuit_connector_sprites = nil
		lamp.circuit_wire_connection_point = nil
	else
		lamp.hidden = true
		lamp.hidden_in_factoriopedia = true
		lamp.collision_mask = { layers = {} }
		lamp.heating_energy = nil
		lamp.circuit_connector = nil
	end

	lamp.selectable_in_game = false
	lamp.collision_box = { { 0, 0 }, { 0, 0 } }
	lamp.selection_box = nil
	lamp.minable = nil
	lamp.corpse = nil
	lamp.dying_explosion = nil
	lamp.fast_replaceable_group = nil
	lamp.next_upgrade = nil
	lamp.circuit_wire_max_distance = 0
	lamp.damaged_trigger_effect = nil
	lamp.energy_usage_per_tick = "3kW"
	lamp.picture_off = util.empty_sprite()
	lamp.picture_on = util.empty_sprite()
	lamp.light = variant.light
	lamp.light_when_colored = { intensity = 0, size = 1, color = { r = 1, g = 1, b = 1 } }
	data:extend({ lamp })
end
