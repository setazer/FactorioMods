local is_1_1 = mods and mods["base"] and mods["base"]:match("^1%.") ~= nil

local pole_variants = {
	{ code = "w",   order = "a[light]-a[light_pole-1]" },
	{ code = "r",   order = "a[light]-a[light_pole-2]" },
	{ code = "g",   order = "a[light]-a[light_pole-3]" },
	{ code = "o",   order = "a[light]-a[light_pole-4]" },
	{ code = "b",   order = "a[light]-b[light_pole-5]" },
	{ code = "rgb", order = "a[light]-b[light_pole-6]" },
}

for _, variant in ipairs(pole_variants) do
	local pole_name = "light_pole-" .. variant.code
	local item = table.deepcopy(data.raw["item"]["medium-electric-pole"])
	item.name = pole_name
	item.icons = nil
	item.icon_mipmaps = nil
	item.icon_size = 64
	item.icon = "__b_light_poles-revived__/graphics/icons/ico_" .. variant.code .. ".png"
	item.subgroup = "circuit-network"
	item.order = variant.order
	item.place_result = pole_name
	data:extend({ item })
end

-- Hidden lamp items (used only as place_result targets for hidden lamp entities)
for _, code in ipairs({ "w", "r", "g", "b", "o" }) do
	local lamp_name = "lamp-" .. code
	local item = table.deepcopy(data.raw["item"]["small-lamp"])
	item.name = lamp_name
	item.icons = nil
	item.icon_mipmaps = nil
	item.icon_size = 64
	item.icon = "__b_light_poles-revived__/graphics/icons/ico_" .. code .. ".png"
	if is_1_1 then
		item.flags = { "hidden" }
	else
		item.flags = nil
		item.hidden = true
		item.hidden_in_factoriopedia = true
	end
	item.place_result = lamp_name
	data:extend({ item })
end
