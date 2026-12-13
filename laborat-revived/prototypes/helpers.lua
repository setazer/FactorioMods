local M = {}

function M.set_icon(proto, icon_path, icon_size)
	if not proto then return end
	proto.icons = nil
	proto.icon_mipmaps = nil
	proto.icon = icon_path
	proto.icon_size = icon_size or 64
end

function M.make_on_animation(scale_mult, scale_offset, extra_layer)
	scale_mult = scale_mult or 1
	scale_offset = scale_offset or 0

	local anim_scale = (0.64 + scale_offset) * scale_mult
	local shadow_scale = (0.75 + scale_offset) * scale_mult
	local ao_scale = (0.50 + scale_offset) * scale_mult

	local layers = {
		{
			filename = "__laborat-revived__/graphics/entity/lab_albedo_anim.png",
			width = 150,
			height = 150,
			frame_count = 29,
			line_length = 10,
			animation_speed = 1 / 3,
			shift = {0, -0.05},
			scale = anim_scale
		},
		{
			filename = "__laborat-revived__/graphics/entity/lab_light_anim.png",
			width = 150,
			height = 150,
			frame_count = 29,
			line_length = 10,
			animation_speed = 1 / 3,
			shift = {0, -0.05},
			scale = anim_scale,
			blend_mode = "additive-soft",
			draw_as_glow = true
		},
		{
			filename = "__laborat-revived__/graphics/entity/lab_light_anim.png",
			width = 150,
			height = 150,
			frame_count = 29,
			line_length = 10,
			animation_speed = 1 / 3,
			shift = {0, -0.05},
			scale = anim_scale,
			blend_mode = "additive-soft",
			draw_as_glow = true
		},
		{
			filename = "__laborat-revived__/graphics/entity/lab_shadow.png",
			width = 240,
			height = 240,
			frame_count = 1,
			line_length = 1,
			repeat_count = 29,
			animation_speed = 1,
			shift = {0, -0.20},
			scale = shadow_scale,
			draw_as_shadow = true
		},
		{
			filename = "__laborat-revived__/graphics/entity/lab_albedo_ao.png",
			width = 220,
			height = 220,
			frame_count = 1,
			repeat_count = 29,
			animation_speed = 1 / 3,
			shift = {0, -0.05},
			scale = ao_scale
		}
	}

	if extra_layer then
		layers[#layers + 1] = extra_layer
	end

	return { layers = layers }
end

function M.make_off_animation(scale_mult, scale_offset, extra_layer)
	scale_mult = scale_mult or 1
	scale_offset = scale_offset or 0

	local anim_scale = (0.64 + scale_offset) * scale_mult
	local shadow_scale = (0.75 + scale_offset) * scale_mult
	local ao_scale = (0.50 + scale_offset) * scale_mult

	local layers = {
		{
			filename = "__laborat-revived__/graphics/entity/lab_albedo.png",
			width = 150,
			height = 150,
			frame_count = 1,
			shift = {0, -0.05},
			scale = anim_scale
		},
		{
			filename = "__laborat-revived__/graphics/entity/lab_shadow.png",
			width = 240,
			height = 240,
			frame_count = 1,
			repeat_count = 1,
			shift = {0, -0.20},
			scale = shadow_scale,
			draw_as_shadow = true
		},
		{
			filename = "__laborat-revived__/graphics/entity/lab_albedo_ao.png",
			width = 220,
			height = 220,
			frame_count = 1,
			repeat_count = 1,
			animation_speed = 1 / 3,
			shift = {0, -0.05},
			scale = ao_scale
		}
	}

	if extra_layer then
		layers[#layers + 1] = extra_layer
	end

	return { layers = layers }
end

return M
