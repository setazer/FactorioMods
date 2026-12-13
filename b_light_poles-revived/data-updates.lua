local recipes = {
	"light_pole-w",
	"light_pole-r",
	"light_pole-g",
	"light_pole-b",
	"light_pole-o",
	"light_pole-rgb",
}

local function add_recipe_unlocks(tech)
	if not tech then return end
	tech.effects = tech.effects or {}
	local existing = {}
	for _, effect in pairs(tech.effects) do
		if effect.type == "unlock-recipe" and effect.recipe then
			existing[effect.recipe] = true
		end
	end
	for _, recipe_name in ipairs(recipes) do
		if not existing[recipe_name] then
			table.insert(tech.effects, { type = "unlock-recipe", recipe = recipe_name })
			existing[recipe_name] = true
		end
	end
end

-- Vanilla 2.0/2.1 uses "lamp"; keep "optics" and "basic-optics" for modded compatibility
for _, tech_name in ipairs({ "lamp", "optics", "basic-optics" }) do
	add_recipe_unlocks(data.raw.technology[tech_name])
end
