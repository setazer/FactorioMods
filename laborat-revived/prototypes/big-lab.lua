local helpers = require("prototypes.helpers")

helpers.set_icon(data.raw["item"]["big-lab"], "__laborat-revived__/graphics/icons/lab_albedo_icon_64.png", 64)

local big_lab = data.raw["lab"]["big-lab"]
if big_lab then
	helpers.set_icon(big_lab, "__laborat-revived__/graphics/icons/lab_albedo_icon_64.png", 64)
	big_lab.on_animation = helpers.make_on_animation(5.8, 0)
	big_lab.off_animation = helpers.make_off_animation(5.8, 0)
end
