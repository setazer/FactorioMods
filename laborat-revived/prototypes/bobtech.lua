local helpers = require("prototypes.helpers")

local badge_on = {
	filename = "__laborat-revived__/graphics/entity/lab_icon_bob_2.png",
	width = 54,
	height = 54,
	frame_count = 1,
	repeat_count = 29,
	animation_speed = 1 / 3,
	shift = {0, 0.4},
	scale = 0.40
}

local badge_off = {
	filename = "__laborat-revived__/graphics/entity/lab_icon_bob_2.png",
	width = 54,
	height = 54,
	frame_count = 1,
	repeat_count = 1,
	animation_speed = 1 / 3,
	shift = {0, 0.4},
	scale = 0.40
}

helpers.set_icon(data.raw["item"]["lab-2"], "__laborat-revived__/graphics/icons/lab_icon_bob_2_64.png", 64)

local lab2 = data.raw["lab"]["lab-2"]
if lab2 then
	helpers.set_icon(lab2, "__laborat-revived__/graphics/icons/lab_icon_bob_2_64.png", 64)
	lab2.on_animation = helpers.make_on_animation(1, 0, badge_on)
	lab2.off_animation = helpers.make_off_animation(1, 0, badge_off)
end
