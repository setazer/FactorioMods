-- Tests for scripts/machine.lua, run against the real game: real surface,
-- real prototypes, real entities. The bundled FactorioTest save is an empty
-- lab-tile world with one player, so entities can be spawned freely.
local machine = require("scripts.machine")

local surface, player, force

before_all(function()
    surface = game.surfaces[1]
    player = game.players[1]
    force = player.force
end)

-- Entities created by tests, destroyed after each test.
local created = {}

--- Spawn a real entity at a free spot (the world is empty).
local function spawn(name, position)
    local entity = surface.create_entity {
        name = name,
        position = position,
        force = force,
    }
    assert(entity, "failed to spawn " .. name)
    created[#created + 1] = entity
    return entity
end

--- Spawn an entity ghost of `inner_name`.
local function spawn_ghost(inner_name, position)
    local ghost = surface.create_entity {
        name = "entity-ghost",
        inner_name = inner_name,
        position = position,
        force = force,
    }
    assert(ghost, "failed to spawn ghost of " .. inner_name)
    created[#created + 1] = ghost
    return ghost
end

--- Wire a constant combinator to the machine so it gets a circuit network:
--- get_control_behavior() returns nil until a circuit connection exists.
local function connect_constant_combinator(entity)
    local cc = spawn("constant-combinator",
        { entity.position.x + 2, entity.position.y })
    local machine_conn =
        entity.get_wire_connector(defines.wire_connector_id.circuit_red, true)
    local cc_conn =
        cc.get_wire_connector(defines.wire_connector_id.circuit_red, true)
    machine_conn.connect_to(cc_conn)
    return cc
end

after_each(function()
    for _, entity in ipairs(created) do
        if entity.valid then entity.destroy() end
    end
    created = {}
    -- Keep inventory and ground clean between tests.
    player.clear_items_inside()
    for _, entity in ipairs(surface.find_entities_filtered {
        type = "item-entity",
        area = {
            { player.position.x - 20, player.position.y - 20 },
            { player.position.x + 20, player.position.y + 20 },
        },
    }) do
        entity.destroy()
    end
end)

describe("machine.recipe_quality", function()
    test("item recipe keeps the requested quality", function()
        assert.are_equal("uncommon",
            machine.recipe_quality(prototypes.recipe["iron-plate"], "uncommon"))
        assert.are_equal("legendary",
            machine.recipe_quality(prototypes.recipe["iron-gear-wheel"], "legendary"))
    end)

    test("requested normal stays normal", function()
        assert.are_equal("normal",
            machine.recipe_quality(prototypes.recipe["iron-plate"], "normal"))
    end)

    test("fluid product only: quality is forced to normal", function()
        -- Fluids have no quality, so a fluid-only product gains nothing.
        assert.are_equal("normal",
            machine.recipe_quality(prototypes.recipe["lubricant"], "legendary"))
    end)

    test("fluid ingredients only: quality is capped at normal", function()
        -- Item product, but every ingredient is a fluid: a higher recipe
        -- quality would only make the machine consume better item
        -- ingredients (none exist here) for nothing.
        assert.are_equal("normal",
            machine.recipe_quality(
                prototypes.recipe["solid-fuel-from-petroleum-gas"], "legendary"))
        assert.are_equal("normal",
            machine.recipe_quality(
                prototypes.recipe["solid-fuel-from-petroleum-gas"], "uncommon"))
    end)
end)

describe("machine.is_supported", function()
    test("assembling machine is supported", function()
        local m = spawn("assembling-machine-1", { 8, 8 })
        assert.is_true(machine.is_supported(m))
    end)

    test("furnace is not supported", function()
        -- Furnaces auto-choose their recipe; the picker never applies.
        local furnace = spawn("stone-furnace", { 10, 8 })
        assert.is_false(machine.is_supported(furnace))
    end)

    test("belt is not supported", function()
        local belt = spawn("transport-belt", { 12, 8 })
        assert.is_false(machine.is_supported(belt))
    end)

    test("ghost of an assembling machine is supported", function()
        local ghost = spawn_ghost("assembling-machine-1", { 8, 12 })
        assert.is_true(machine.is_supported(ghost))
    end)

    test("ghost of a belt is not supported", function()
        local ghost = spawn_ghost("transport-belt", { 10, 12 })
        assert.is_false(machine.is_supported(ghost))
    end)

    test("non-entity values are not supported (no crash)", function()
        assert.is_false(machine.is_supported("not an entity"))
        assert.is_false(machine.is_supported(surface))
    end)
end)

describe("machine.machine_key", function()
    test("real entity keys by prototype name", function()
        local m = spawn("assembling-machine-2", { 8, 16 })
        assert.are_equal("assembling-machine-2", machine.machine_key(m))
    end)

    test("ghost shares the key with the built entity", function()
        local ghost = spawn_ghost("assembling-machine-2", { 10, 16 })
        assert.are_equal("assembling-machine-2", machine.machine_key(ghost))
    end)
end)

describe("machine.is_recipe_circuit_controlled", function()
    test("plain machine is not circuit controlled", function()
        local m = spawn("assembling-machine-1", { 8, 20 })
        assert.is_false(machine.is_recipe_circuit_controlled(m))
    end)

    test("machine with circuit set-recipe mode is circuit controlled", function()
        local m = spawn("assembling-machine-1", { 10, 20 })
        connect_constant_combinator(m)
        local cb = m.get_control_behavior()
        assert.is_not_nil(cb, "control behavior exists with a circuit connection")
        cb.circuit_set_recipe = true
        assert.is_true(machine.is_recipe_circuit_controlled(m))
        cb.circuit_set_recipe = false
        assert.is_false(machine.is_recipe_circuit_controlled(m))
    end)

    test("non-entity values are not circuit controlled (no crash)", function()
        -- Intentional non-entity input: the guard must return false.
        ---@diagnostic disable-next-line: param-type-mismatch
        assert.is_false(machine.is_recipe_circuit_controlled("not an entity"))
    end)
end)

describe("machine.all_machine_recipes", function()
    test("includes start-enabled crafting recipes for the assembling machine", function()
        local m = spawn("assembling-machine-1", { 8, 24 })
        local names = {}
        for _, recipe in ipairs(machine.all_machine_recipes(m, player)) do
            names[recipe.name] = true
        end
        -- Both crafting-category recipes, enabled from the start.
        assert.is_true(names["iron-gear-wheel"])
        assert.is_true(names["wooden-chest"])
    end)

    test("excludes locked recipes until their tech is researched", function()
        local m = spawn("assembling-machine-1", { 8, 26 })
        local chemical_plant = spawn("chemical-plant", { 12, 26 })

        local function names_of(entity)
            local names = {}
            for _, recipe in ipairs(machine.all_machine_recipes(entity, player)) do
                names[recipe.name] = true
            end
            return names
        end

        local assembling_names, chemistry_names = names_of(m), names_of(chemical_plant)
        -- solid-fuel-from-petroleum-gas: chemistry category, locked behind
        -- oil-processing until researched.
        assert.is_not_true(assembling_names["solid-fuel-from-petroleum-gas"])
        assert.is_not_true(chemistry_names["solid-fuel-from-petroleum-gas"])

        local tech = force.technologies["oil-processing"]
        tech.researched = true
        chemistry_names = names_of(chemical_plant)
        assert.is_true(chemistry_names["solid-fuel-from-petroleum-gas"])
        assert.is_not_true(names_of(m)["solid-fuel-from-petroleum-gas"])
        tech.researched = false
    end)

    test("nil player behaves like a normal (non-editor) player", function()
        local m = spawn("assembling-machine-1", { 8, 28 })
        local names = {}
        for _, recipe in ipairs(machine.all_machine_recipes(m, nil)) do
            names[recipe.name] = true
        end
        assert.is_true(names["iron-gear-wheel"])
    end)
end)

describe("machine.search_matches", function()
    -- search_matches expects an already-lowercased query (the picker
    -- case-folds via machine.lower before calling it).
    local recipe = prototypes.recipe["copper-cable"]

    test("substring of the internal name matches", function()
        assert.is_true(machine.search_matches(recipe, player, "copper"))
        assert.is_true(machine.search_matches(recipe, player, "cable"))
    end)

    test("hyphens in the name match spaces in the query", function()
        assert.is_true(machine.search_matches(recipe, player, "copper cable"))
    end)

    test("non-matching query returns false", function()
        assert.is_false(machine.search_matches(recipe, player, "zzz"))
    end)

    test("empty query matches everything", function()
        assert.is_true(machine.search_matches(recipe, player, ""))
    end)
end)

describe("machine.dispose_removed_items", function()
    local function ground_count(item_name)
        local total = 0
        local area = {
            { player.position.x - 20, player.position.y - 20 },
            { player.position.x + 20, player.position.y + 20 },
        }
        -- Spilled items are entities of type "item-entity" (the name filter
        -- rejects "item-entity", the type filter is the way to find them).
        for _, entity in ipairs(surface.find_entities_filtered {
            type = "item-entity", area = area,
        }) do
            if entity.stack.valid and entity.stack.name == item_name then
                total = total + entity.stack.count
            end
        end
        return total
    end

    test("items go to the player inventory (vanilla behavior)", function()
        machine.dispose_removed_items(player,
            { { name = "iron-plate", count = 5, quality = "normal" } })
        assert.are_equal(5, player.get_main_inventory().get_item_count("iron-plate"))
    end)

    test("nil removed list is a no-op", function()
        machine.dispose_removed_items(player, nil)
    end)

    test("overflow spills on the ground next to the player", function()
        -- Fill the main inventory first so nothing else fits.
        while player.insert { name = "wood", count = 1000 } > 0 do end
        -- Every disposed item must land on the ground, like the vanilla
        -- picker does.
        machine.dispose_removed_items(player,
            { { name = "steel-plate", count = 300, quality = "normal" } })
        assert.are_equal(0, player.get_main_inventory().get_item_count("steel-plate"))
        assert.are_equal(300, ground_count("steel-plate"))
    end)
end)

describe("machine.group_match_counts", function()
    test("counts matching recipes per item group", function()
        local m = spawn("assembling-machine-1", { 8, 30 })
        local counts = machine.group_match_counts(m, player, "iron-gear")
        local group = prototypes.recipe["iron-gear-wheel"].group.name
        assert.is_true((counts[group] or 0) >= 1,
            "iron-gear-wheel's group must have at least one match")
    end)

    test("no matches returns an empty table", function()
        local m = spawn("assembling-machine-1", { 10, 30 })
        local counts = machine.group_match_counts(m, player, "zzz-no-match")
        assert.are_same({}, counts)
    end)

    test("empty search returns an empty table", function()
        local m = spawn("assembling-machine-1", { 12, 30 })
        local counts = machine.group_match_counts(m, player, "")
        assert.are_same({}, counts)
    end)
end)

-- Surface-condition tests use the mod's own test recipes (data.lua, added
-- only under factorio-test): rh-test-pipe requires pressure >= 4000,
-- rh-test-gear pressure <= 600, rh-test-plate gravity 0..0. The default
-- test surface is nauvis-like (gravity = 10, pressure = 1000), so the
-- min/max conditions are unmet there; no space-age content is needed.
-- The recipes only exist when the space-travel feature flag is actually
-- on (data.lua checks feature_flags), so gate the describe on the flag itself,
-- not on any specific mod.
if script.feature_flags["space_travel"] then
    describe("machine.unmet_surface_condition (surface conditions)", function()
        -- Test-surface values: gravity = 10, pressure = 1000,
        -- magnetic-field = 0.
        test("recipe without conditions is always met", function()
            assert.is_nil(machine.unmet_surface_condition(
                surface, prototypes.recipe["iron-plate"]))
        end)

        test("too-low property reports the condition and value", function()
            -- rh-test-pipe requires pressure 4000, the surface has 1000.
            local condition, value = machine.unmet_surface_condition(
                surface, prototypes.recipe["rh-test-pipe"])
            assert.is_not_nil(condition)
            assert.are_equal("pressure", condition.property)
            assert.are_equal(1000, value)
        end)

        test("too-high property reports the condition and value", function()
            -- rh-test-gear requires pressure <= 600, the surface has 1000.
            local condition, value = machine.unmet_surface_condition(
                surface, prototypes.recipe["rh-test-gear"])
            assert.is_not_nil(condition)
            assert.are_equal("pressure", condition.property)
            assert.are_equal(1000, value)
        end)

        test("exact-but-unmet range reports the condition", function()
            -- rh-test-plate requires gravity 0, the surface has 10.
            local condition, value = machine.unmet_surface_condition(
                surface, prototypes.recipe["rh-test-plate"])
            assert.is_not_nil(condition)
            assert.are_equal("gravity", condition.property)
            assert.are_equal(10, value)
        end)

        test("conditions are met on a surface with suitable values", function()
            local sc = game.create_surface("rh-test-machine-pressure")
            sc.set_property("pressure", 5000)
            assert.is_nil(machine.unmet_surface_condition(
                sc, prototypes.recipe["rh-test-pipe"]))
            assert.is_not_nil(machine.unmet_surface_condition(
                sc, prototypes.recipe["rh-test-gear"]))
            game.delete_surface(sc)
        end)

        test("unknown property reports the condition with no value", function()
            -- Direct probe of the error branch: surface.get_property raises
            -- when the property prototype is unknown (a recipe demanding a
            -- property the surface does not define), and the condition
            -- can never be met there. A plain table passes the duck-typed
            -- surface access and forces the failure branch.
            local fake_surface = {
                ignore_surface_conditions = false,
                get_property = function()
                    error("Unknown surface-property name")
                end,
            }
            local condition, value = machine.unmet_surface_condition(
                fake_surface, prototypes.recipe["rh-test-pipe"])
            assert.is_not_nil(condition)
            assert.are_equal("pressure", condition.property)
            assert.is_nil(value)
        end)

        test("ignore_surface_conditions disables the check", function()
            surface.ignore_surface_conditions = true
            assert.is_nil(machine.unmet_surface_condition(
                surface, prototypes.recipe["rh-test-pipe"]))
            surface.ignore_surface_conditions = false
            assert.is_not_nil(machine.unmet_surface_condition(
                surface, prototypes.recipe["rh-test-pipe"]))
        end)

        test("surface_condition_fail_text names the property", function()
            local condition, value = machine.unmet_surface_condition(
                surface, prototypes.recipe["rh-test-pipe"])
            assert.is_not_nil(condition)
            local text = machine.surface_condition_fail_text(condition, value)
            assert.is_not_nil(text)
            -- The generic fallback is only used for unknown values.
            local fallback = machine.surface_condition_fail_text(condition, nil)
            assert.is_not_nil(fallback)
        end)
    end)
end
