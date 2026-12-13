local function is_setting_enabled(name)
	local setting = settings.startup[name]
	return setting ~= nil and setting.value == true
end

local function set_recipe_ingredients(recipe_name, new_ingredients)
	local recipe = data.raw.recipe and data.raw.recipe[recipe_name]
	if not recipe then
		return
	end
	if recipe.normal then
		recipe.normal.ingredients = new_ingredients
	else
		recipe.ingredients = new_ingredients
	end
end

if mods["big-mining-drill"] and is_setting_enabled("f2-adjust-aai-big-drill") then
	local drill = data.raw["mining-drill"] and data.raw["mining-drill"]["big-mining-drill"]
	if drill then
		drill.max_health = 600
		drill.mining_speed = 2.5
		drill.base_productivity = 1.00
		drill.energy_usage = "500kW"
		drill.resource_searching_radius = 6.49
		if drill.module_specification then
			drill.module_specification.module_slots = 4
		end
		if is_setting_enabled("f2-adjust-drill-pipe-connections") and drill.input_fluid_box then
			drill.input_fluid_box.pipe_connections = {
				-- top
				{ position = { -1, -3 } },
				{ position = { 1, -3 } },
				-- right
				{ position = { 3, -1 } },
				{ position = { 3, 1 } },
				-- bottom
				{ position = { -1, 3 } },
				{ position = { 1, 3 } },
				-- left
				{ position = { -3, -1 } },
				{ position = { -3, 1 } },
			}
		end
	end
end

if mods.AdvancedBelts and is_setting_enabled("f2-hide-tiers-above-4") then
	local recipes = {
		"ultimate-belt",
		"high-speed-belt",
		"ultimate-splitter",
		"high-speed-splitter",
		"ultimate-underground",
		"high-speed-underground",
	}

	for _, recipe_name in ipairs(recipes) do
		local recipe = data.raw.recipe and data.raw.recipe[recipe_name]
		if recipe then
			recipe.hidden = true
			recipe.hide_from_stats = true
			recipe.hide_from_player_crafting = true
			if recipe.normal then
				recipe.normal.hidden = true
			end
			if recipe.expensive then
				recipe.expensive.hidden = true
			end
		end
	end

	if data.raw.technology then
		if data.raw.technology["ultimate-logistics"] then
			data.raw.technology["ultimate-logistics"].hidden = true
		end
		if data.raw.technology["high-speed-logistics"] then
			data.raw.technology["high-speed-logistics"].hidden = true
		end
	end

	if data.raw["transport-belt"] and data.raw["transport-belt"]["extreme-belt"] then
		data.raw["transport-belt"]["extreme-belt"].next_upgrade = nil
	end
	if data.raw["splitter"] and data.raw["splitter"]["extreme-splitter"] then
		data.raw["splitter"]["extreme-splitter"].next_upgrade = nil
	end
	if data.raw["underground-belt"] and data.raw["underground-belt"]["extreme-underground"] then
		data.raw["underground-belt"]["extreme-underground"].next_upgrade = nil
	end
end

if mods["rapid-beltsv1"] and is_setting_enabled("f2-uraniumless-belts") then
	set_recipe_ingredients("rapid-transport-belt", {
		{ "steel-plate", 20 },
		{ "iron-gear-wheel", 20 },
		{ "express-transport-belt", 1 },
		{ type = "fluid", name = "lubricant", amount = 40 },
	})
	set_recipe_ingredients("rapid-underground-belt", {
		{ "steel-plate", 160 },
		{ "iron-gear-wheel", 160 },
		{ "express-underground-belt", 2 },
		{ type = "fluid", name = "lubricant", amount = 80 },
	})
	set_recipe_ingredients("rapid-splitter", {
		{ "steel-plate", 20 },
		{ "iron-gear-wheel", 20 },
		{ "processing-unit", 1 },
		{ "express-splitter", 1 },
		{ type = "fluid", name = "lubricant", amount = 160 },
	})
end