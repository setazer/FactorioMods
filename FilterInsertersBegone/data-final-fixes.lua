local conversions_mod = require("scripts.conversions")
local conversions = conversions_mod.get_conversions(mods)

local active_conversions = {}
local item_conversions = {}
for filter_name, target_entity_name in pairs(conversions) do
	local target_ent = data.raw.inserter[target_entity_name]
	if target_ent then
		active_conversions[filter_name] = target_entity_name
		local target_item = (target_ent.minable and target_ent.minable.result) or target_entity_name
		if data.raw.item[target_item] then
			item_conversions[filter_name] = target_item
		end
	end
end

local function has_flag(proto, flag_name)
	if not proto.flags then
		return false
	end
	for _, flag in pairs(proto.flags) do
		if flag == flag_name then
			return true
		end
	end
	return false
end

local function remove_recipe_from_effects(effects, recipe)
	if not effects then
		return
	end
	for i = #effects, 1, -1 do
		local effect = effects[i]
		if effect.type == "unlock-recipe" and effect.recipe == recipe then
			table.remove(effects, i)
		end
	end
end

local function hide_recipe(recipe_name)
	local recipe = data.raw.recipe[recipe_name]
	if not recipe then
		return
	end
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

local function get_ingredient_info(ing)
	if ing.name then
		return ing.name, ing.type or "item", ing.amount or 1
	end
	return ing[1], "item", ing[2] or 1
end

local function set_ingredient_name(ing, new_name)
	if ing.name then
		ing.name = new_name
	else
		ing[1] = new_name
	end
end

local function set_ingredient_amount(ing, new_amount)
	if ing.name then
		ing.amount = new_amount
	else
		ing[2] = new_amount
	end
end

local function replace_ingredients(ingredients)
	if not ingredients then
		return
	end
	local has_match = false
	for _, ing in ipairs(ingredients) do
		local name, ing_type = get_ingredient_info(ing)
		if ing_type == "item" and item_conversions[name] then
			has_match = true
			break
		end
	end
	if not has_match then
		return
	end

	local seen = {}
	local merged = {}
	for _, ing in ipairs(ingredients) do
		local name, ing_type, amount = get_ingredient_info(ing)
		if ing_type == "item" then
			local target = item_conversions[name] or name
			local existing = seen[target]
			if existing then
				local _, _, existing_amount = get_ingredient_info(existing)
				set_ingredient_amount(existing, existing_amount + amount)
			else
				if item_conversions[name] then
					set_ingredient_name(ing, target)
				end
				seen[target] = ing
				merged[#merged + 1] = ing
			end
		else
			merged[#merged + 1] = ing
		end
	end

	for i = 1, #ingredients do
		ingredients[i] = merged[i]
	end
end

-- Hide filter inserter recipes, redirect minable results, and update upgrades
for filter_name, _ in pairs(active_conversions) do
	hide_recipe(filter_name)
	local ent = data.raw.inserter[filter_name]
	local target_item = item_conversions[filter_name]
	if ent and ent.minable and ent.minable.result == filter_name and target_item then
		ent.minable.result = target_item
	end
	if ent and ent.next_upgrade and active_conversions[ent.next_upgrade] then
		local target_upgrade = active_conversions[ent.next_upgrade]
		local target_upgrade_ent = data.raw.inserter[target_upgrade]
		if target_upgrade ~= filter_name
			and target_upgrade_ent
			and (ent.fast_replaceable_group or "") == (target_upgrade_ent.fast_replaceable_group or "") then
			ent.next_upgrade = target_upgrade
		end
	end
end

-- Replace hidden filter inserters inside non-hidden recipes so modpacks never softlock
for recipe_name, recipe in pairs(data.raw.recipe) do
	if not active_conversions[recipe_name] then
		replace_ingredients(recipe.ingredients)
		if recipe.normal then
			replace_ingredients(recipe.normal.ingredients)
		end
		if recipe.expensive then
			replace_ingredients(recipe.expensive.ingredients)
		end
	end
end

local placeable_entities = {}
for _, item_type in ipairs({ "item", "item-with-entity-data" }) do
	if data.raw[item_type] then
		for _, item in pairs(data.raw[item_type]) do
			if item.place_result then
				placeable_entities[item.place_result] = true
			end
		end
	end
end

local function should_add_filters(name, proto)
	if (proto.filter_count or 0) >= 5 then
		return false
	end
	if conversions_mod.is_excluded_inserter_name(name) then
		return false
	end
	if proto.fast_replaceable_group == "miniloader-inserter" then
		return false
	end
	if proto.selectable_in_game == false then
		return false
	end
	if has_flag(proto, "hidden") or has_flag(proto, "not-selectable-in-game") then
		return false
	end
	if not has_flag(proto, "player-creation") then
		return false
	end
	if not proto.placeable_by and not placeable_entities[name] then
		return false
	end
	return true
end

-- Give all player-facing inserters at least 5 filter slots without downgrading modded inserters
-- or modifying hidden/internal loader inserters (e.g. railloader, miniloader)
for name, inserter_type in pairs(data.raw.inserter) do
	if should_add_filters(name, inserter_type) then
		inserter_type.filter_count = 5
	end
end

-- Clean up vanilla fast-inserter technology icon only when still using the vanilla icon,
-- and remove hidden filter inserter recipe unlocks across all technologies
local fast_tech = data.raw.technology["fast-inserter"]
if fast_tech and not fast_tech.icons and fast_tech.icon == "__base__/graphics/technology/fast-inserter.png" then
	fast_tech.icon = "__FilterInsertersBegone__/graphics/tech/fast_inserter.png"
	fast_tech.icon_size = 256
	fast_tech.icon_mipmaps = 4
end

for _, tech in pairs(data.raw.technology) do
	if tech.effects then
		for filter_name, _ in pairs(active_conversions) do
			remove_recipe_from_effects(tech.effects, filter_name)
		end
	end
end
