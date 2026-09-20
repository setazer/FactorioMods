-- Machine and recipe queries: supported entity types, crafting categories,
-- craftable recipe selection and search helpers.

local flib_dictionary = require("__flib__.dictionary")

--- @type boolean|nil
local multilingual_lower_available -- nil = not probed yet

--- Case-fold `text` locale-aware: string.lower only folds ASCII, which makes
--- e.g. Cyrillic queries case-sensitive. helpers.multilingual_to_lower
--- handles all languages and exists since 2.0.67.
--- @param text string
--- @return string
local function lower(text)
    if multilingual_lower_available == nil then
        multilingual_lower_available =
            helpers.compare_versions(helpers.game_version, "2.0.67") >= 0
    end
    if multilingual_lower_available then
        return helpers.multilingual_to_lower(text)
    end
    return string.lower(text)
end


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
--- @param entity any player.opened etc. may be any GUI object.
--- @return defines.relative_gui_type|nil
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

-- True when the machine's recipe is set from the circuit network (vanilla
-- then blocks the change-recipe button; a blocked recipe change with items
-- still inside leaves the machine without a recipe until it is emptied).
-- Only assembling machines support this (our GUI_TYPES), but the control
-- behavior of other machines would raise on the unknown field, hence the
-- object_name guard.
--- @param entity LuaEntity
--- @return boolean
local function is_recipe_circuit_controlled(entity)
    if entity.object_name ~= "LuaEntity" then return false end
    local cb = entity.get_control_behavior()
    return cb ~= nil
        and cb.object_name == "LuaAssemblingMachineControlBehavior"
        and cb.circuit_set_recipe == true
end

-- LuaEntityPrototype of a machine, real or ghost.
--- @param entity LuaEntity
--- @return LuaEntityPrototype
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

-- A supported machine (real or ghost) that actually has at least one crafting
-- category; machines with an empty category set have nothing to pick.
local function is_supported(entity)
    return machine_gui_type(entity) ~= nil
        and next(machine_prototype(entity).crafting_categories or {}) ~= nil
end

--- @param entity LuaEntity
--- @return table<string, boolean> Category name -> true.
local function machine_category_set(entity)
    local categories = {}
    for category in pairs(machine_prototype(entity).crafting_categories or {}) do
        -- Keys may be plain strings or LuaRecipeCategoryPrototype depending on API version.
        categories[type(category) == "string" and category or category.name] = true
    end
    return categories
end

-- 2.1 has LuaRecipe.categories (array); 2.0 only has the single string
-- .category. LuaObjects raise on unknown keys, so try the 2.1 access and
-- fall back to the 2.0 one on error. The API shape is decided by the first
-- probed recipe and cached: it cannot change within a session.

--- @type boolean|nil
local has_recipe_categories  -- nil = not probed yet

--- @param recipe LuaRecipe
--- @return string[] Crafting category names.
local function recipe_categories(recipe)
    if has_recipe_categories == nil then
        local ok, categories = pcall(function() return recipe.categories end)
        has_recipe_categories = ok
        if not ok then
            return { recipe.category }
        end
        return categories
    end
    if has_recipe_categories then
        return recipe.categories
    end
    return { recipe.category }
end

-- Recipe surface conditions (base-game feature, 2.0.55+ runtime API):
-- recipes may demand surface properties (gravity, pressure, ...) that the
-- machine's surface must satisfy; the engine silently refuses to CRAFT
-- such a recipe but still ACCEPTS set_recipe for it, so the picker has to
-- gate the selection itself. LuaRecipePrototype.surface_conditions does
-- not exist on base < 2.0.55, so probe once and cache. With no
-- conditions-carrying recipes (e.g. when
-- no mod enables the space-travel feature flag) every check passes for free.
--- @type boolean|nil
local has_recipe_surface_conditions  -- nil = not probed yet
--- @param recipe_prototype LuaRecipePrototype
--- @return SurfaceCondition[]|nil nil when the API is unavailable.
local function recipe_surface_conditions(recipe_prototype)
    if has_recipe_surface_conditions == nil then
        has_recipe_surface_conditions =
            pcall(function() return recipe_prototype.surface_conditions end)
        if not has_recipe_surface_conditions then
            return nil
        end
    end
    if not has_recipe_surface_conditions then
        return nil
    end
    return recipe_prototype.surface_conditions
end

-- NOTE: The vanilla engine interface setting "Show parameters in selection
-- lists" (show-parameters-in-selection-lists) is NOT exposed to mods —
-- LuaSettings only contains mod settings. So parameter recipes are always
-- shown here, like the vanilla picker with that setting enabled.

-- In the map editor research does not gate the picker: vanilla shows ALL
-- recipes, so enabled-only filtering must be skipped there.
--- @param player LuaPlayer|nil
--- @param recipe LuaRecipe
--- @return boolean
local function research_visible(player, recipe)
    if player and player.controller_type == defines.controllers.editor then
        return true
    end
    return recipe.enabled
end

-- All recipes craftable by this entity, unsorted. Filtered like the vanilla
-- picker: enabled (unless the player is in the editor) and not hidden.
--- @param entity LuaEntity
--- @param player LuaPlayer|nil
--- @return LuaRecipe[]
local function all_machine_recipes(entity, player)
    local categories = machine_category_set(entity)
    local result = {}
    for _, recipe in pairs(entity.force.recipes) do
        if not recipe.hidden
            and research_visible(player, recipe) then
            for _, c in ipairs(recipe_categories(recipe)) do
                if categories[c] then
                    result[#result + 1] = recipe
                    break
                end
            end
        end
    end
    return result
end

-- First surface condition of `recipe_prototype` that `surface` does not
-- satisfy: nil = the recipe can be crafted on this surface. Honors
-- surface.ignore_surface_conditions (map editor flag) like the engine
-- does; that flag is runtime-writable, so it is read on every call
-- instead of being cached with the API probes.
--- @param surface LuaSurface
--- @param recipe_prototype LuaRecipePrototype
--- @return SurfaceCondition|nil unmet_condition The first unmet condition.
--- @return number|nil value The actual property value, nil when unknown.
local function unmet_surface_condition(surface, recipe_prototype)
    local conditions = recipe_surface_conditions(recipe_prototype)
    if not conditions or #conditions == 0 then
        return nil
    end
    local ok, ignored = pcall(function() return surface.ignore_surface_conditions end)
    if ok and ignored then
        return nil
    end
    for _, condition in ipairs(conditions) do
        -- Closure call: extracted LuaObject methods must not be called with
        -- an explicit self (pcall(surface.get_property, surface, ...) fails).
        local ok_value, value = pcall(function()
            return surface.get_property(condition.property)
        end)
        if not ok_value then
            -- The surface has no such property (a recipe demanding a
            -- property that this surface does not define): the condition
            -- can never be met.
            return condition, nil
        end
        if condition.min and value < condition.min then
            return condition, value
        end
        if condition.max and value > condition.max then
            return condition, value
        end
    end
    return nil
end

--- Vanilla-style failure reason for an unmet condition ("The pressure is
--- too low"), or the generic message when the property value is unknown.
-- The keys are core.cfg's default-section strings, addressable with
-- one-part keys; the property name is base.cfg's
-- [surface-property-name] section.
--- @param condition SurfaceCondition
--- @param value number|nil Actual property value from unmet_surface_condition.
--- @return LocalisedString
local function surface_condition_fail_text(condition, value)
    if value == nil then
        return { "surface-condition-fail" }
    end
    if condition.min and value < condition.min then
        return { "surface-condition-too-low",
            { "surface-property-name." .. condition.property } }
    end
    return { "surface-condition-too-high",
        { "surface-property-name." .. condition.property } }
end

--- Quality that makes sense for this recipe. Fluids have no quality in
-- Factorio: they are always consumed and produced at "normal". So:
-- - a recipe with no item products gains nothing from a higher crafting
--   quality (and would only make the machine burn higher-quality item
--   ingredients) — always "normal";
-- - a recipe whose ingredients are all fluids can never consume anything
--   above "normal" (fluids are locked to "normal") — capped at "normal" too.
--- @param recipe LuaRecipe
--- @param quality_name string Requested QualityID.
--- @return string QualityID to actually use for this recipe.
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

-- Substring search over the internal name and (when the flib dictionary for
-- the player's language is ready) the localised name; both sides case-folded
-- locale-aware (Cyrillic etc.). Until then the internal name still matches,
-- with hyphens treated as spaces ("copper plate" matches "copper-plate",
-- like RecipeBook).
--- @param recipe LuaRecipe
--- @param player LuaPlayer
--- @param search string Case-folded (via lower) query.
--- @return boolean
local function search_matches(recipe, player, search)
    if search == "" then return true end
    local name = string.lower(recipe.name)
    if string.find(name, search, 1, true)
        or string.find(string.gsub(name, "-", " "), search, 1, true) then
        return true
    end
    local search_strings = flib_dictionary.get(player.index, "search")
    if not search_strings then return false end
    local translated = search_strings[recipe.name]
    return translated ~= nil
        and string.find(lower(translated), search, 1, true) ~= nil
end

-- Count of search-matching recipes per item group (for tab dimming).
--- @param entity LuaEntity
--- @param player LuaPlayer|nil
--- @param search string Lowercase query.
--- @return table<string, integer> Item group name -> match count.
local function group_match_counts(entity, player, search)
    local counts = {}
    if search == "" then return counts end
    search = lower(search)
    for _, recipe in ipairs(all_machine_recipes(entity, player)) do
        if search_matches(recipe, player, search) then
            counts[recipe.group.name] = (counts[recipe.group.name] or 0) + 1
        end
    end
    return counts
end

-- Vanilla GUI behavior for a recipe change (the mod replaces the vanilla
-- picker, so it must match it): removed items go to the player inventory,
-- overflow is spilled on the ground next to the player. Trash slots are only
-- used by the engine when the recipe is set via circuit connection.
--- @param player LuaPlayer
--- @param removed ItemWithQualityCount[]|nil What set_recipe returned.
local function dispose_removed_items(player, removed)
    for _, item in ipairs(removed or {}) do
        local inserted = player.insert {
            name = item.name,
            count = item.count,
            quality = item.quality or "normal",
        }
        local left = item.count - inserted
        if left > 0 then
            player.surface.spill_item_stack {
                position = player.position,
                stack = {
                    name = item.name,
                    count = left,
                    quality = item.quality or "normal",
                },
                enable_looted = true,
                force = player.force,
                allow_belts = false,
            }
        end
    end
end

return {
    machine_gui_type = machine_gui_type,
    lower = lower,
    machine_key = machine_key,
    is_supported = is_supported,
    is_recipe_circuit_controlled = is_recipe_circuit_controlled,
    all_machine_recipes = all_machine_recipes,
    search_matches = search_matches,
    dispose_removed_items = dispose_removed_items,
    recipe_quality = recipe_quality,
    unmet_surface_condition = unmet_surface_condition,
    surface_condition_fail_text = surface_condition_fail_text,
    group_match_counts = group_match_counts,
}
