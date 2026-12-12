-- data stage
-- Registers custom inputs linked to vanilla game controls (quality cycling
-- and search focus) so they inherit the player's keybindings automatically.

require("styles")

local inputs = {
  {
    type = "custom-input",
    name = "rh-wheel-up",
    key_sequence = "",
    linked_game_control = "cycle-quality-up",
    consuming = "none",
  },
  {
    type = "custom-input",
    name = "rh-wheel-down",
    key_sequence = "",
    linked_game_control = "cycle-quality-down",
    consuming = "none",
  },
  {
    type = "custom-input",
    name = "rh-focus-search",
    key_sequence = "",
    linked_game_control = "focus-search",
    consuming = "none",
  },
}

data:extend(inputs)

-- Test-only prototypes (never in a release: the guard matches only the
-- factorio-test runs). Covers machine limits (ingredient_count,
-- max_item_product_count, fluidbox + fluid energy source exclusion),
-- modded rocket-silo with gui_title_key and no fixed_recipe, 2.1
-- can_set_quality = false recipes, and (when space_travel is active)
-- surface-condition recipes.
if mods["factorio-test"] then
    local is_2_1 = helpers.compare_versions(mods["base"], "2.1") >= 0
    local cat_field = is_2_1 and "categories" or "category"
    local cat_value = is_2_1 and { "crafting" } or "crafting"
    local fluid_cat_value = is_2_1 and { "crafting-with-fluid" } or "crafting-with-fluid"

    local max_1_ing = table.deepcopy(data.raw["assembling-machine"]["assembling-machine-1"])
    max_1_ing.name = "rh-test-max-1-ing"
    max_1_ing.ingredient_count = 1
    max_1_ing.next_upgrade = nil

    local max_1_prod = table.deepcopy(data.raw["assembling-machine"]["assembling-machine-1"])
    max_1_prod.name = "rh-test-max-1-prod"
    max_1_prod.max_item_product_count = 1
    max_1_prod.next_upgrade = nil

    local fluid_energy = table.deepcopy(data.raw["assembling-machine"]["assembling-machine-2"])
    fluid_energy.name = "rh-test-fluid-energy-machine"
    fluid_energy.next_upgrade = nil
    fluid_energy.crafting_categories = { "crafting", "crafting-with-fluid", "chemistry" }
    fluid_energy.energy_source = {
        type = "fluid",
        burns_fluid = true,
        effectivity = 1,
        scale_fluid_usage = true,
        fluid_usage_per_tick = 1,
        fluid_box = {
            volume = 100,
            pipe_connections = {},
            production_type = "input-output",
        },
    }
    fluid_energy.fluid_boxes = {
        {
            volume = 100,
            pipe_connections = {},
            production_type = "input",
        },
    }

    local custom_silo = table.deepcopy(data.raw["rocket-silo"]["rocket-silo"])
    custom_silo.name = "rh-test-custom-silo"
    custom_silo.fixed_recipe = nil
    custom_silo.gui_title_key = "rh.open-picker"
    custom_silo.crafting_categories = { "crafting" }

    ---@diagnostic disable: missing-fields
    data:extend({
        max_1_ing,
        max_1_prod,
        fluid_energy,
        custom_silo,
        {
            type = "recipe",
            name = "rh-test-two-products",
            localised_name = { "entity-name.iron-gear-wheel" },
            icon = "__base__/graphics/icons/iron-gear-wheel.png",
            subgroup = "intermediate-product",
            [cat_field] = cat_value,
            enabled = true,
            ingredients = { { type = "item", name = "iron-plate", amount = 1 } },
            results = {
                { type = "item", name = "iron-gear-wheel", amount = 1 },
                { type = "item", name = "iron-stick", amount = 1 },
            },
        },
        {
            type = "recipe",
            name = "rh-test-one-fluid-in",
            localised_name = { "entity-name.iron-plate" },
            icon = "__base__/graphics/icons/iron-plate.png",
            subgroup = "intermediate-product",
            [cat_field] = fluid_cat_value,
            enabled = true,
            ingredients = { { type = "fluid", name = "water", amount = 10 } },
            results = { { type = "item", name = "iron-plate", amount = 1 } },
        },
        {
            type = "recipe",
            name = "rh-test-two-fluid-in",
            localised_name = { "entity-name.iron-plate" },
            icon = "__base__/graphics/icons/iron-plate.png",
            subgroup = "intermediate-product",
            [cat_field] = fluid_cat_value,
            enabled = true,
            ingredients = {
                { type = "fluid", name = "water", amount = 10 },
                { type = "fluid", name = "crude-oil", amount = 10 },
            },
            results = { { type = "item", name = "iron-plate", amount = 1 } },
        },
        {
            type = "recipe",
            name = "rh-test-one-fluid-out",
            localised_name = { "fluid-name.water" },
            icon = "__base__/graphics/icons/fluid/water.png",
            subgroup = "intermediate-product",
            [cat_field] = fluid_cat_value,
            enabled = true,
            ingredients = { { type = "item", name = "iron-plate", amount = 1 } },
            results = { { type = "fluid", name = "water", amount = 10 } },
        },
        {
            type = "recipe",
            name = "rh-test-no-quality",
            localised_name = { "entity-name.iron-gear-wheel" },
            icon = "__base__/graphics/icons/iron-gear-wheel.png",
            subgroup = "intermediate-product",
            [cat_field] = cat_value,
            enabled = true,
            can_set_quality = is_2_1 and false or nil,
            ingredients = { { type = "item", name = "iron-plate", amount = 1 } },
            results = { { type = "item", name = "iron-gear-wheel", amount = 1 } },
        },
        {
            type = "recipe",
            name = "rh-test-multi-cat",
            localised_name = { "entity-name.wooden-chest" },
            icon = "__base__/graphics/icons/wooden-chest.png",
            subgroup = "intermediate-product",
            [cat_field] = is_2_1 and { "chemistry", "crafting" } or "chemistry",
            additional_categories = (not is_2_1) and { "crafting" } or nil,
            enabled = true,
            ingredients = { { type = "item", name = "wood", amount = 1 } },
            results = { { type = "item", name = "wooden-chest", amount = 1 } },
        },
    })
    ---@diagnostic enable: missing-fields

    if feature_flags["space_travel"] then
        data:extend({
            -- The engine treats min/max in SurfaceCondition as optional (either
            -- or both); the Lua defs mark both required, so silence the
            -- false positives for this test-only block.
            ---@diagnostic disable: missing-fields
            {
                -- Requires pressure >= 4000: unmet on any normal surface
                -- (pressure 1000), met on a surface raised to 5000.
                type = "recipe",
                name = "rh-test-pipe",
                localised_name = { "entity-name.pipe" },
                ingredients = { { type = "item", name = "iron-plate", amount = 1 } },
                results = { { type = "item", name = "pipe", amount = 1 } },
                [cat_field] = cat_value,
                enabled = true,
                surface_conditions = { { property = "pressure", min = 4000 } },
            },
            {
                -- Requires pressure <= 600: unmet on any normal surface.
                type = "recipe",
                name = "rh-test-gear",
                localised_name = { "entity-name.iron-gear-wheel" },
                ingredients = { { type = "item", name = "iron-plate", amount = 1 } },
                results = { { type = "item", name = "iron-gear-wheel", amount = 1 } },
                [cat_field] = cat_value,
                enabled = true,
                surface_conditions = { { property = "pressure", max = 600 } },
            },
            {
                -- Requires gravity exactly 0 (space-platform-like): unmet on
                -- any normal surface (gravity 10).
                type = "recipe",
                name = "rh-test-plate",
                localised_name = { "entity-name.iron-plate" },
                ingredients = { { type = "item", name = "iron-ore", amount = 1 } },
                results = { { type = "item", name = "iron-plate", amount = 1 } },
                [cat_field] = cat_value,
                enabled = true,
                surface_conditions = { { property = "gravity", min = 0, max = 0 } },
            },
            ---@diagnostic enable: missing-fields
        })
    end
end
