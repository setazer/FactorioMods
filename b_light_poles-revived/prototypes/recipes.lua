for _, code in ipairs({ "w", "r", "g", "b", "o", "rgb" }) do
	local name = "light_pole-" .. code
	data:extend({
		{
			type = "recipe",
			name = name,
			energy_required = 1,
			enabled = false,
			ingredients = {
				{ type = "item", name = "iron-stick", amount = 2 },
				{ type = "item", name = "small-lamp", amount = 1 },
			},
			results = {
				{ type = "item", name = name, amount = 1 },
			},
		}
	})
end
