local helpers = require("prototypes.helpers")

helpers.set_icon(data.raw["item"]["se-space-science-lab"], "__laborat-revived__/graphics/icons/lab_albedo_icon_64.png", 64)

local se_lab = data.raw["lab"]["se-space-science-lab"]
if se_lab then
	helpers.set_icon(se_lab, "__laborat-revived__/graphics/icons/lab_albedo_icon_64.png", 64)
	se_lab.on_animation = helpers.make_on_animation(2, 0.12)
	se_lab.off_animation = helpers.make_off_animation(2, 0.12)
end
