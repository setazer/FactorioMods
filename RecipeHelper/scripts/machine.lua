-- Machine and recipe queries: supported entity types, crafting categories,
-- craftable recipe selection, search helpers, and safe recipe switching.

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
-- supported machine types. Only assembling machines (and modded rocket silos
-- without a fixed_recipe) let the player pick a recipe: furnaces auto-choose
-- their recipe from the inserted items.
local GUI_TYPES = {
    ["assembling-machine"] = defines.relative_gui_type.assembling_machine_gui,
    ["rocket-silo"] = defines.relative_gui_type.rocket_silo_gui,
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

-- True when entity.recipe_locked is set on a real assembling machine.
--- @param entity LuaEntity
--- @return boolean
local function is_recipe_locked(entity)
    if entity.object_name ~= "LuaEntity" or entity.type == "entity-ghost" then
        return false
    end
    local ok, locked = pcall(function() return entity.recipe_locked end)
    return ok and locked == true
end

-- True when the machine's recipe cannot be changed by the player (circuit-set
-- or script-locked).
--- @param entity LuaEntity
--- @return boolean
local function is_recipe_change_blocked(entity)
    return is_recipe_circuit_controlled(entity) or is_recipe_locked(entity)
end

-- Whether `player` is allowed to view/edit recipes on `entity`.
--- @param player LuaPlayer|nil
--- @param entity LuaEntity|nil
--- @return boolean
local function can_player_edit_recipe(player, entity)
    if not player or not player.valid or not entity or not entity.valid then
        return false
    end
    local ctrl = player.controller_type
    if ctrl == defines.controllers.spectator
        or ctrl == defines.controllers.cutscene
        or ctrl == defines.controllers.ghost then
        return false
    end
    if ctrl ~= defines.controllers.editor and entity.force ~= player.force then
        return false
    end
    local perm = player.permission_group
    if perm and not perm.allows_action(defines.input_action.setup_assembling_machine) then
        return false
    end
    return true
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

-- A supported machine (real or ghost) without a fixed_recipe that actually
-- has at least one crafting category; machines with an empty category set or
-- a fixed recipe (e.g. vanilla rocket-silo, captive-biter-spawner) have no
-- recipe picker.
local function is_supported(entity)
    if machine_gui_type(entity) == nil then
        return false
    end
    local proto = machine_prototype(entity)
    local fixed = proto.fixed_recipe
    if fixed ~= nil and fixed ~= "" then
        return false
    end
    return next(proto.crafting_categories or {}) ~= nil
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

-- 2.1 has LuaRecipe.categories (array); 2.0 has LuaRecipe.category (string)
-- plus LuaRecipe.additional_categories (optional array). LuaObjects raise on
-- unknown keys, so probe each field once and cache.

--- @type boolean|nil
local has_recipe_categories  -- nil = not probed yet
--- @type boolean|nil
local has_additional_categories  -- nil = not probed yet

--- @param recipe LuaRecipe
--- @param categories table<string, boolean>
--- @return boolean
local function recipe_matches_categories(recipe, categories)
    if has_recipe_categories == nil then
        has_recipe_categories = pcall(function() return recipe.categories end)
    end
    if has_recipe_categories then
        for _, c in ipairs(recipe.categories) do
            if categories[c] then
                return true
            end
        end
        return false
    end

    if categories[recipe.category] then
        return true
    end
    if has_additional_categories == nil then
        has_additional_categories = pcall(function() return recipe.additional_categories end)
    end
    if has_additional_categories then
        for _, c in ipairs(recipe.additional_categories or {}) do
            if categories[c] then
                return true
            end
        end
    end
    return false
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

-- Blueprint parameter recipes (parameter-0..9) belong to the "parameters"
-- category, which crafting machines do not list. When the player enables the
-- rh-show-parameters setting, parameter recipes are included regardless of
-- category/research/fluidbox limits, matching vanilla's parameter support.
--- @type boolean|nil
local has_proto_parameter
--- @type boolean|nil
local has_proto_is_parameter

--- @param recipe_or_proto LuaRecipe|LuaRecipePrototype
--- @return LuaRecipePrototype|nil
local function resolve_recipe_proto(recipe_or_proto)
    if not recipe_or_proto then return nil end
    if recipe_or_proto.object_name == "LuaRecipe" then
        return recipe_or_proto.prototype
    end
    return recipe_or_proto --[[@as LuaRecipePrototype]]
end

--- @param recipe_or_proto LuaRecipe|LuaRecipePrototype
--- @return boolean
local function is_parameter_recipe(recipe_or_proto)
    local proto = resolve_recipe_proto(recipe_or_proto)
    if not proto then return false end
    if has_proto_parameter == nil then
        has_proto_parameter = pcall(function() return proto.parameter end)
    end
    if has_proto_parameter then
        return proto.parameter == true
    end
    if has_proto_is_parameter == nil then
        has_proto_is_parameter = pcall(function() return proto.is_parameter end)
    end
    if has_proto_is_parameter then
        return proto.is_parameter == true
    end
    return false
end

--- @type boolean|nil
local has_ingredient_count
--- @type boolean|nil
local has_max_item_product_count
--- @type boolean|nil
local has_energy_output_fluid_box

--- Gather ingredient, product, and crafting fluidbox counts for `entity`.
--- Fluidboxes belonging to a fluid energy source are excluded.
--- @param entity LuaEntity
--- @return integer|nil max_ing
--- @return integer|nil max_prod
--- @return integer in_boxes
--- @return integer out_boxes
--- @return integer inout_boxes
local function machine_recipe_limits(entity)
    local proto = machine_prototype(entity)
    local max_ing
    if has_ingredient_count == nil then
        local ok, val = pcall(function() return proto.ingredient_count end)
        has_ingredient_count = ok
        if ok then max_ing = val end
    elseif has_ingredient_count then
        max_ing = proto.ingredient_count
    end

    local max_prod
    if has_max_item_product_count == nil then
        local ok, val = pcall(function() return proto.max_item_product_count end)
        has_max_item_product_count = ok
        if ok then max_prod = val end
    elseif has_max_item_product_count then
        max_prod = proto.max_item_product_count
    end

    local in_boxes, out_boxes, inout_boxes = 0, 0, 0
    for _, fb in ipairs(proto.fluidbox_prototypes or {}) do
        local pt = fb.production_type
        if pt == "input" then
            in_boxes = in_boxes + 1
        elseif pt == "output" then
            out_boxes = out_boxes + 1
        elseif pt == "input-output" then
            inout_boxes = inout_boxes + 1
        end
    end

    -- energy_source fluidboxes share 1-based indices with crafting fluidboxes,
    -- so subtract their production_type occurrences instead of indexing by fb.index.
    local energy_src = proto.fluid_energy_source_prototype
    if energy_src then
        local function subtract_energy_box(fb)
            if not fb then return end
            local pt = fb.production_type
            if pt == "input" and in_boxes > 0 then
                in_boxes = in_boxes - 1
            elseif pt == "output" and out_boxes > 0 then
                out_boxes = out_boxes - 1
            elseif pt == "input-output" and inout_boxes > 0 then
                inout_boxes = inout_boxes - 1
            end
        end
        subtract_energy_box(energy_src.fluid_box)
        if has_energy_output_fluid_box == nil then
            local ok, out_fb = pcall(function() return energy_src.output_fluid_box end)
            has_energy_output_fluid_box = ok
            if ok then subtract_energy_box(out_fb) end
        elseif has_energy_output_fluid_box then
            subtract_energy_box(energy_src.output_fluid_box)
        end
    end

    return max_ing, max_prod, in_boxes, out_boxes, inout_boxes
end

--- @param recipe LuaRecipe
--- @param max_ing integer|nil
--- @param max_prod integer|nil
--- @param in_boxes integer
--- @param out_boxes integer
--- @param inout_boxes integer
--- @return boolean
local function recipe_fits_machine(recipe, max_ing, max_prod, in_boxes, out_boxes, inout_boxes)
    local item_in, fluid_in = 0, 0
    for _, ing in ipairs(recipe.ingredients) do
        if ing.type == "fluid" then
            fluid_in = fluid_in + 1
        else
            item_in = item_in + 1
        end
    end
    if max_ing and item_in > max_ing then
        return false
    end

    local item_out, fluid_out = 0, 0
    for _, prod in ipairs(recipe.products) do
        if prod.type == "fluid" then
            fluid_out = fluid_out + 1
        else
            item_out = item_out + 1
        end
    end
    if max_prod and item_out > max_prod then
        return false
    end

    if fluid_in > in_boxes + inout_boxes then
        return false
    end
    if fluid_out > out_boxes + inout_boxes then
        return false
    end
    if (fluid_in + fluid_out) > (in_boxes + out_boxes + inout_boxes) then
        return false
    end
    return true
end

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
-- picker: enabled (unless the player is in the editor), not hidden, matching
-- crafting categories and ingredient/product/fluidbox limits (plus parameter
-- recipes when enabled in per-user mod settings).
--- @param entity LuaEntity
--- @param player LuaPlayer|nil
--- @return LuaRecipe[]
local function all_machine_recipes(entity, player)
    local categories = machine_category_set(entity)
    local max_ing, max_prod, in_boxes, out_boxes, inout_boxes = machine_recipe_limits(entity)
    local show_params = player ~= nil
        and player.mod_settings["rh-show-parameters"] ~= nil
        and player.mod_settings["rh-show-parameters"].value == true
    local result = {}
    for _, recipe in pairs(entity.force.recipes) do
        if not recipe.hidden then
            if is_parameter_recipe(recipe) then
                if show_params then
                    result[#result + 1] = recipe
                end
            elseif research_visible(player, recipe)
                and recipe_matches_categories(recipe, categories)
                and recipe_fits_machine(
                    recipe, max_ing, max_prod, in_boxes, out_boxes, inout_boxes) then
                result[#result + 1] = recipe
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
-- one-part keys; the property name comes from prototypes.surface_property
-- (with a locale key fallback).
--- @param condition SurfaceCondition
--- @param value number|nil Actual property value from unmet_surface_condition.
--- @return LocalisedString
local function surface_condition_fail_text(condition, value)
    if value == nil then
        return { "surface-condition-fail" }
    end
    local prop = prototypes.surface_property and prototypes.surface_property[condition.property]
    local prop_name = prop and prop.localised_name
        or { "surface-property-name." .. condition.property }
    if condition.min and value < condition.min then
        return { "surface-condition-too-low", prop_name }
    end
    return { "surface-condition-too-high", prop_name }
end

--- @type boolean|nil
local has_can_set_quality

--- Quality that makes sense for this recipe. Parameter recipes always allow
--- selecting quality. In 2.1+, LuaRecipePrototype.can_set_quality covers
--- modded quality restrictions on ingredients/recipes. For 2.0 and as a
--- guard against fluid-only recipes:
--- - a recipe with no item products gains nothing from higher quality;
--- - a recipe whose ingredients are all fluids can never consume > "normal".
--- @param recipe LuaRecipe|LuaRecipePrototype
--- @param quality_name string Requested QualityID.
--- @return string QualityID to actually use for this recipe.
local function recipe_quality(recipe, quality_name)
    local proto = resolve_recipe_proto(recipe)
    if proto and is_parameter_recipe(proto) then
        return quality_name
    end
    if proto then
        if has_can_set_quality == nil then
            has_can_set_quality = pcall(function() return proto.can_set_quality end)
        end
        if has_can_set_quality and proto.can_set_quality == false then
            return "normal"
        end
    end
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

-- Weak-keyed cache of lower-cased translated recipe names per language dictionary
-- table so keystrokes during search don't call helpers.multilingual_to_lower
-- repeatedly for every recipe.
local lower_cache = setmetatable({}, { __mode = "k" })

--- Fetch the translated search dictionary for `player` once per render pass.
--- @param player LuaPlayer|nil
--- @return flib.TranslatedDictionary|nil
local function get_search_strings(player)
    if not player then return nil end
    return flib_dictionary.get(player.index, "search")
end

-- Substring search over the internal name and (when the flib dictionary for
-- the player's language is ready) the localised name; both sides case-folded
-- locale-aware (Cyrillic etc.). Until then the internal name still matches,
-- with hyphens treated as spaces ("copper plate" matches "copper-plate",
-- like RecipeBook).
--- @param recipe LuaRecipe
--- @param player LuaPlayer|nil
--- @param search string Case-folded (via lower) query.
--- @param search_strings flib.TranslatedDictionary|nil Optional pre-fetched dictionary.
--- @return boolean
local function search_matches(recipe, player, search, search_strings)
    if search == "" then return true end
    local name = string.lower(recipe.name)
    if string.find(name, search, 1, true)
        or string.find(string.gsub(name, "-", " "), search, 1, true) then
        return true
    end
    if search_strings == nil then
        search_strings = get_search_strings(player)
    end
    if not search_strings then return false end
    local cached = lower_cache[search_strings]
    if not cached then
        cached = {}
        lower_cache[search_strings] = cached
    end
    local low = cached[recipe.name]
    if low == nil then
        local translated = search_strings[recipe.name]
        low = translated ~= nil and lower(translated) or false
        cached[recipe.name] = low
    end
    return low ~= false and string.find(low, search, 1, true) ~= nil
end

-- Count of search-matching recipes per item group (for tab dimming).
--- @param entity LuaEntity
--- @param player LuaPlayer|nil
--- @param search string Query string.
--- @param recipes LuaRecipe[]|nil Optional pre-fetched machine recipe list.
--- @return table<string, integer> Item group name -> match count.
local function group_match_counts(entity, player, search, recipes)
    local counts = {}
    if search == "" then return counts end
    search = lower(search)
    local search_strings = get_search_strings(player)
    for _, recipe in ipairs(recipes or all_machine_recipes(entity, player)) do
        if search_matches(recipe, player, search, search_strings) then
            counts[recipe.group.name] = (counts[recipe.group.name] or 0) + 1
        end
    end
    return counts
end

--- @param entity LuaEntity
--- @return LuaInventory|nil
local function get_input_inventory(entity)
    local idx = defines.inventory.crafter_input
        or (entity.type == "rocket-silo" and defines.inventory.rocket_silo_input)
        or defines.inventory.assembling_machine_input
    return entity.get_inventory(idx)
end

--- @param entity LuaEntity
--- @return LuaInventory|nil
local function get_output_inventory(entity)
    local idx = defines.inventory.crafter_output
        or (entity.type == "rocket-silo" and defines.inventory.rocket_silo_output)
        or defines.inventory.assembling_machine_output
    return entity.get_inventory(idx)
end

--- Whether `player` should receive removed items in their own inventory
--- (local character within reach, god, or editor) vs remote view / unreachable.
--- @param player LuaPlayer
--- @param entity LuaEntity|nil
--- @return boolean
local function can_receive_items(player, entity)
    if player.controller_type == defines.controllers.remote then
        return false
    end
    if not player.get_main_inventory() then
        return false
    end
    if entity and entity.valid
        and player.controller_type == defines.controllers.character
        and not player.can_reach_entity(entity) then
        return false
    end
    return true
end

--- @type boolean|nil
local has_transfer_from_stack

--- Move as many items as possible from `stack` into `target` (LuaInventory or
--- LuaEntity/LuaPlayer), preserving all stack metadata and updating `stack`.
--- @param target LuaInventory|LuaControl
--- @param stack LuaItemStack
local function try_insert_stack(target, stack)
    if not stack.valid_for_read then return end
    if target.object_name == "LuaInventory" then
        if has_transfer_from_stack == nil then
            has_transfer_from_stack = pcall(function() return target.transfer_from_stack end)
        end
        if has_transfer_from_stack then
            target.transfer_from_stack(stack)
            return
        end
    end
    local inserted = target.insert(stack)
    if inserted >= stack.count then
        stack.clear()
    elseif inserted > 0 then
        stack.count = stack.count - inserted
    end
end

--- Return the space platform hub if `entity` sits on a valid space platform.
--- @param entity LuaEntity|nil
--- @return LuaEntity|nil
local function platform_hub_for(entity)
    if not entity or not entity.valid then return nil end
    local platform = entity.surface.platform
    if platform and platform.valid and platform.hub and platform.hub.valid then
        return platform.hub
    end
    return nil
end

--- Dispose a real `LuaItemStack` (preserving spoilage, durability, equipment grid,
--- and tags):
--- 1. Local reachable player -> player inventory, overflow spilled near player.
--- 2. Space platform -> platform hub inventory, overflow spilled near machine.
--- 3. Remote / out of reach on planet -> spilled around machine (deconstructable).
--- 4. Fallback without entity -> spilled at physical position.
--- @param player LuaPlayer
--- @param stack LuaItemStack
--- @param entity LuaEntity|nil
local function dispose_stack(player, stack, entity)
    if not stack.valid_for_read then return end
    if can_receive_items(player, entity) then
        try_insert_stack(player, stack)
        if stack.valid_for_read then
            player.surface.spill_item_stack {
                position = player.position,
                stack = stack,
                enable_looted = true,
                force = player.force,
                allow_belts = false,
            }
            if stack.valid_for_read then stack.clear() end
        end
        return
    end

    local hub = platform_hub_for(entity)
    if hub then
        try_insert_stack(hub, stack)
        if not stack.valid_for_read then return end
    end

    if entity and entity.valid then
        entity.surface.spill_item_stack {
            position = entity.position,
            stack = stack,
            enable_looted = true,
            force = entity.force,
            allow_belts = false,
        }
    else
        local surface = player.physical_surface or player.surface
        local position = player.physical_position or player.position
        surface.spill_item_stack {
            position = position,
            stack = stack,
            enable_looted = true,
            force = player.force,
            allow_belts = false,
        }
    end
    if stack.valid_for_read then stack.clear() end
end

--- Dispose a plain `{ name, count, quality }` item table (from set_recipe's
--- returned `removed` list) using the same routing rules as `dispose_stack`.
--- @param player LuaPlayer
--- @param item_def ItemWithQualityCount
--- @param entity LuaEntity|nil
local function dispose_item_def(player, item_def, entity)
    local quality_name = item_def.quality or "normal"
    local def = {
        name = item_def.name,
        count = item_def.count,
        quality = quality_name,
    }
    if can_receive_items(player, entity) then
        local inserted = player.insert(def)
        local left = def.count - inserted
        if left > 0 then
            def.count = left
            player.surface.spill_item_stack {
                position = player.position,
                stack = def,
                enable_looted = true,
                force = player.force,
                allow_belts = false,
            }
        end
        return
    end

    local hub = platform_hub_for(entity)
    if hub then
        local inserted = hub.insert(def)
        local left = def.count - inserted
        if left <= 0 then return end
        def.count = left
    end

    if entity and entity.valid then
        entity.surface.spill_item_stack {
            position = entity.position,
            stack = def,
            enable_looted = true,
            force = entity.force,
            allow_belts = false,
        }
    else
        local surface = player.physical_surface or player.surface
        local position = player.physical_position or player.position
        surface.spill_item_stack {
            position = position,
            stack = def,
            enable_looted = true,
            force = player.force,
            allow_belts = false,
        }
    end
end

-- Vanilla GUI / Remote View behavior for removed items. Trash slots on normal
-- crafting machines cannot be expanded/inserted into via Lua, so:
-- - locally reachable players receive items in inventory (overflow spilled near player);
-- - space platform machines route to the hub (overflow spilled near machine);
-- - remote view / unreachable machines spill around the machine marked for bots.
--- @param player LuaPlayer
--- @param removed ItemWithQualityCount[]|nil What set_recipe returned.
--- @param entity LuaEntity|nil Machine whose recipe changed.
local function dispose_removed_items(player, removed, entity)
    for _, item in ipairs(removed or {}) do
        dispose_item_def(player, item, entity)
    end
end

--- Move all valid stacks from `inv` into a freshly created temporary inventory.
--- @param inv LuaInventory|nil
--- @return LuaInventory|nil
local function extract_inventory(inv)
    if not inv or not inv.valid or inv.is_empty() then
        return nil
    end
    local non_empty = 0
    for i = 1, #inv do
        if inv[i].valid_for_read then
            non_empty = non_empty + 1
        end
    end
    if non_empty == 0 then
        return nil
    end
    local temp = game.create_inventory(non_empty)
    local dest = 1
    for i = 1, #inv do
        local src = inv[i]
        if src.valid_for_read then
            temp[dest].transfer_stack(src)
            dest = dest + 1
        end
    end
    return temp
end

--- Restore stacks from `temp` back into `inv` and destroy `temp`.
--- @param temp LuaInventory|nil
--- @param inv LuaInventory|nil
local function restore_inventory(temp, inv)
    if not temp then return end
    if inv and inv.valid then
        for i = 1, #temp do
            local stack = temp[i]
            if stack.valid_for_read then
                try_insert_stack(inv, stack)
            end
        end
    end
    temp.destroy()
end

--- Safely apply `(recipe_name, quality_name)` to `entity`, preserving special
--- item data (spoilage, durability, equipment grids, tags) by pre-extracting
--- `LuaItemStack`s before calling `set_recipe`.
--- @param player LuaPlayer
--- @param entity LuaEntity
--- @param recipe_name string
--- @param quality_name string
--- @return boolean changed False if the exact same recipe+quality was already set (or failed).
local function apply_recipe(player, entity, recipe_name, quality_name)
    local cur_recipe, cur_quality = entity.get_recipe()
    local cur_q_name = cur_quality and cur_quality.name or "normal"
    if cur_recipe and cur_recipe.name == recipe_name and cur_q_name == quality_name then
        return false
    end

    if entity.type == "entity-ghost" then
        entity.set_recipe(recipe_name, quality_name)
        return true
    end

    local saved_input = extract_inventory(get_input_inventory(entity))
    local saved_output = extract_inventory(get_output_inventory(entity))

    local ok, removed = pcall(function()
        return entity.set_recipe(recipe_name, quality_name)
    end)
    if not ok then
        restore_inventory(saved_input, get_input_inventory(entity))
        restore_inventory(saved_output, get_output_inventory(entity))
        return false
    end

    if saved_input then
        local new_input = get_input_inventory(entity)
        if new_input and new_input.valid then
            for i = 1, #saved_input do
                local stack = saved_input[i]
                if stack.valid_for_read then
                    try_insert_stack(new_input, stack)
                end
            end
        end
        for i = 1, #saved_input do
            local stack = saved_input[i]
            if stack.valid_for_read then
                dispose_stack(player, stack, entity)
            end
        end
        saved_input.destroy()
    end

    if saved_output then
        for i = 1, #saved_output do
            local stack = saved_output[i]
            if stack.valid_for_read then
                dispose_stack(player, stack, entity)
            end
        end
        saved_output.destroy()
    end

    dispose_removed_items(player, removed, entity)
    return true
end

return {
    machine_gui_type = machine_gui_type,
    machine_prototype = machine_prototype,
    lower = lower,
    machine_key = machine_key,
    is_supported = is_supported,
    is_recipe_circuit_controlled = is_recipe_circuit_controlled,
    is_recipe_locked = is_recipe_locked,
    is_recipe_change_blocked = is_recipe_change_blocked,
    can_player_edit_recipe = can_player_edit_recipe,
    all_machine_recipes = all_machine_recipes,
    get_search_strings = get_search_strings,
    search_matches = search_matches,
    dispose_removed_items = dispose_removed_items,
    apply_recipe = apply_recipe,
    recipe_quality = recipe_quality,
    unmet_surface_condition = unmet_surface_condition,
    surface_condition_fail_text = surface_condition_fail_text,
    group_match_counts = group_match_counts,
}
