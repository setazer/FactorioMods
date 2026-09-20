-- data stage
-- Registers custom inputs used to cycle recipe quality with the mouse wheel.
-- Both are rebindable in the vanilla controls settings.

require("styles")

local inputs = {
  {
    type = "custom-input",
    name = "rh-wheel-up",
    key_sequence = "ALT + mouse-wheel-up",
    alternative_key_sequence = "SHIFT + mouse-wheel-up",
    consuming = "none",
  },
  {
    type = "custom-input",
    name = "rh-wheel-down",
    key_sequence = "ALT + mouse-wheel-down",
    alternative_key_sequence = "SHIFT + mouse-wheel-down",
    consuming = "none",
  },
}

data:extend(inputs)

-- Test-only prototypes (never in a release: the guard matches only the
-- factorio-test runs). Own recipes with surface conditions so the
-- surface-condition tests (tests/actions.lua) need no space-age mod:
-- the picker must refuse the recipe where the pressure is below the
-- minimum and allow it on a surface with a suitable value.
--
-- The engine refuses surface_conditions unless the space-travel feature
-- flag ("space_travel_required": true in a mod's info.json) is set, and
-- then also expects the SA-provided "empty-space" tile. The test runs
-- enable the flag through the external enable-all-feature-flags mod,
-- which also provides that tile (as does space-age itself). The flag
-- state is read directly through the data-stage global feature_flags
-- table (see FeatureFlags in the prototype docs).
if mods["factorio-test"] and feature_flags["space_travel"] then

    -- RecipePrototype.category got merged into the `categories` table in
    -- 2.1; 2.0.77 still expects the plain `category` string.
    local category_value
    if helpers.compare_versions(mods["base"], "2.1") >= 0 then
        category_value = { "crafting" }
    else
        category_value = "crafting"
    end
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
            categories = category_value,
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
            categories = category_value,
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
            categories = category_value,
            enabled = true,
            surface_conditions = { { property = "gravity", min = 0, max = 0 } },
        },
        ---@diagnostic enable: missing-fields
    })
end
