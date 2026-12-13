local helpers = require("prototypes.helpers")

local is_1_1 = mods and mods["base"] and mods["base"]:match("^1%.") ~= nil
local speed_badge = is_1_1 and {
	icon = "__core__/graphics/icons/technology/constants/constant-speed.png",
	icon_size = 128,
	icon_mipmaps = 3,
	scale = 0.5,
	shift = {50, 50}
} or {
	icon = "__core__/graphics/icons/technology/constants/constant-speed.png",
	icon_size = 128,
	scale = 0.5,
	shift = {50, 50},
	floating = true
}

for i = 1, 6 do
	local tech = data.raw["technology"]["research-speed-" .. i]
	if tech then
		tech.icon = nil
		tech.icon_size = nil
		tech.icon_mipmaps = nil
		tech.icons = {
			{
				icon = "__laborat-revived__/graphics/icons/lab_albedo_issled_128.png",
				icon_size = 128
			},
			speed_badge
		}
	end
end

helpers.set_icon(data.raw["item"]["lab"], "__laborat-revived__/graphics/icons/lab_albedo_icon_64.png", 64)

local lab = data.raw["lab"]["lab"]
if lab then
	helpers.set_icon(lab, "__laborat-revived__/graphics/icons/lab_albedo_icon_64.png", 64)
	lab.light = {intensity = 1.2, size = 10, color = {r = 1, g = 1, b = 1}}
	lab.on_animation = helpers.make_on_animation(1, 0)
	lab.off_animation = helpers.make_off_animation(1, 0)
end

if mods["bobtech"] then
	require("prototypes.bobtech")
end

if mods["space-exploration"] and settings.startup["space-science-lab"].value == true then
	require("prototypes.space-science-lab")
end
