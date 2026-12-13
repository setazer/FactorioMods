local ext_mult = settings.startup["bi-extension-speed-multiplier"].value
local burner_mult = settings.startup["bi-burner-extension-speed-multiplier"].value
local rot_mult = settings.startup["bi-rotation-speed-multiplier"].value

for _, inserter_type in pairs(data.raw.inserter or {}) do
	local ext_speed = inserter_type.extension_speed
	if type(ext_speed) == "number" and ext_speed > 0 then
		local speedup = (inserter_type.name == "burner-inserter") and burner_mult or ext_mult
		inserter_type.extension_speed = ext_speed * speedup
	end

	if rot_mult ~= 1.0 then
		local rot_speed = inserter_type.rotation_speed
		if type(rot_speed) == "number" and rot_speed > 0 then
			inserter_type.rotation_speed = rot_speed * rot_mult
		end
	end
end
