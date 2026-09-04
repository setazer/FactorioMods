-- Machine and recipe queries: supported entity types, crafting categories,
-- craftable recipe selection and search helpers.

local constants = require("scripts.constants")

local HAS_RECIPE_CATEGORIES = constants.HAS_RECIPE_CATEGORIES

-- entity.type -> defines.relative_gui_type, doubling as the whitelist of
-- supported machine types. Only assembling machines let the player pick a
-- recipe: furnaces auto-choose their recipe from the inserted items
-- (FurnacePrototype docs) and vanilla rocket silos have a fixed recipe.
local GUI_TYPES = {
    ["assembling-machine"] = defines.relative_gui_type.assembling_machine_gui,
}

-- entity-ghost wraps the real entity: its type is always "entity-ghost"
-- while the contained machine type lives in .ghost_type, and its prototype
-- lives in .ghost_prototype. get_recipe()/set_recipe() work on ghosts too
-- ("most functions on LuaEntity also work on ghosts" -- LuaEntity docs).
-- player.opened can be any open GUI (equipment grid, gui element, ...), so
-- anything that is not a LuaEntity is not a supported machine.
local function machine_gui_type(entity)
    if entity.object_name ~= "LuaEntity" then
        return nil
    end
    local gui_type = GUI_TYPES[entity.type]
    if gui_type then
        return gui_type
    end
    if entity.type == "entity-ghost" then
        return GUI_TYPES[entity.ghost_type]
    end
    return nil
end

-- LuaEntityPrototype of a machine, real or ghost.
local function machine_prototype(entity)
    if entity.type == "entity-ghost" then
        return entity.ghost_prototype
    end
    return entity.prototype
end

-- Per-machine-type key used for remembering the selected recipe group:
-- the prototype name; ghosts share it with the built entity.
local function machine_key(entity)
    if entity.type == "entity-ghost" then
        return entity.ghost_name
    end
    return entity.name
end

local function machine_category_set(entity)
    local categories = {}
    for category in pairs(machine_prototype(entity).crafting_categories or {}) do
        -- Keys may be plain strings or LuaRecipeCategoryPrototype depending on API version.
        categories[type(category) == "string" and category or category.name] = true
    end
    return categories
end

-- All recipes craftable by this entity (enabled + not hidden), unsorted.
local function all_machine_recipes(entity)
    local categories = machine_category_set(entity)
    local result = {}
    for _, recipe in pairs(entity.force.recipes) do
        if recipe.enabled and not recipe.hidden then
            -- 2.1 has LuaRecipe.categories (array); 2.0 only has the single
            -- string .category (see HAS_RECIPE_CATEGORIES in constants.lua).
            local recipe_categories = HAS_RECIPE_CATEGORIES
                and recipe.categories
                or { recipe.category }
            for _, c in ipairs(recipe_categories) do
                if categories[c] then
                    result[#result + 1] = recipe
                    break
                end
            end
        end
    end
    return result
end

-- Quality that makes sense for this recipe. Fluids have no quality in
-- Factorio: they are always consumed and produced at "normal". So:
-- - a recipe with no item products gains nothing from a higher crafting
--   quality (and would only make the machine burn higher-quality item
--   ingredients) — always "normal";
-- - a recipe whose ingredients are all fluids can never consume anything
--   above "normal" (fluids are locked to "normal") — capped at "normal" too.
local function recipe_quality(recipe, quality_name)
    local has_item_product = false
    for _, product in ipairs(recipe.products) do
        if product.type == "item" then
            has_item_product = true
            break
        end
    end
    if not has_item_product then
        return "normal"
    end
    for _, ingredient in ipairs(recipe.ingredients) do
        if ingredient.type == "item" then
            return quality_name
        end
    end
    return "normal"
end

-- Count of search-matching recipes per item group (for tab dimming).
local function group_match_counts(entity, search)
    local counts = {}
    if search == "" then return counts end
    search = string.lower(search)
    for _, recipe in ipairs(all_machine_recipes(entity)) do
        if string.find(string.lower(recipe.name), search, 1, true) then
            counts[recipe.group.name] = (counts[recipe.group.name] or 0) + 1
        end
    end
    return counts
end

return {
    machine_gui_type = machine_gui_type,
    machine_prototype = machine_prototype,
    machine_key = machine_key,
    machine_category_set = machine_category_set,
    all_machine_recipes = all_machine_recipes,
    recipe_quality = recipe_quality,
    group_match_counts = group_match_counts,
}
