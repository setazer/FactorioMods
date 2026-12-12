-- Tests for scripts/machine.lua, run against the real game: real surface,
-- real prototypes, real entities.
local machine = require("scripts.machine")

local surface, player, force
local INV_INPUT = defines.inventory.crafter_input or defines.inventory.assembling_machine_input
local INV_OUTPUT = defines.inventory.crafter_output or defines.inventory.assembling_machine_output

before_all(function()
    surface = game.surfaces[1]
    player = game.players[1]
    force = player.force
end)

-- Entities, permission groups, and space platforms created by tests, cleaned up after each test.
local created = {}
local created_groups = {}
local created_platforms = {}
local restore_space_platforms_lock = false

--- Spawn a real entity at a free spot (the world is empty).
local function spawn(name, position, custom_force, target_surface)
    local s = target_surface or surface
    local entity = s.create_entity {
        name = name,
        position = position,
        force = custom_force or force,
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

local function ground_entities_near(pos, item_name, target_surface)
    local s = target_surface or surface
    local result = {}
    local area = {
        { pos.x - 20, pos.y - 20 },
        { pos.x + 20, pos.y + 20 },
    }
    for _, entity in ipairs(s.find_entities_filtered {
        type = "item-entity", area = area,
    }) do
        if entity.stack.valid_for_read and (not item_name or entity.stack.name == item_name) then
            result[#result + 1] = entity
        end
    end
    return result
end

local function ground_count_near(pos, item_name, target_surface)
    local total = 0
    for _, entity in ipairs(ground_entities_near(pos, item_name, target_surface)) do
        total = total + entity.stack.count
    end
    return total
end

after_each(function()
    if player.controller_type == defines.controllers.remote then
        player.exit_remote_view()
    end
    player.permission_group = nil
    for _, g in ipairs(created_groups) do
        if g.valid then g.destroy() end
    end
    created_groups = {}
    player.mod_settings["rh-show-parameters"] = { value = false }
    if player.character then
        player.teleport({ 0, 0 })
    end

    for _, entity in ipairs(created) do
        if entity.valid then entity.destroy() end
    end
    created = {}
    for _, plat in ipairs(created_platforms) do
        if plat.valid then plat.destroy(0) end
    end
    created_platforms = {}
    if restore_space_platforms_lock then
        force.lock_space_platforms()
        restore_space_platforms_lock = false
    end

    -- Keep inventory and ground clean between tests.
    player.clear_items_inside()
    for _, entity in ipairs(surface.find_entities_filtered {
        type = "item-entity",
        area = { { -120, -120 }, { 120, 120 } },
    }) do
        entity.destroy()
    end
end)

describe("machine.lower", function()
    test("folds ASCII and Cyrillic text to lowercase", function()
        assert.are_equal("iron-plate", machine.lower("Iron-Plate"))
        assert.are_equal("железная плита", machine.lower("Железная Плита"))
    end)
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

    test("parameter recipe keeps the requested quality", function()
        if prototypes.recipe["parameter-0"] then
            assert.are_equal("legendary",
                machine.recipe_quality(prototypes.recipe["parameter-0"], "legendary"))
        end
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

    test("recipes with can_set_quality == false are forced to normal in 2.1", function()
        local proto = prototypes.recipe["rh-test-no-quality"]
        local ok, can_set = pcall(function() return proto.can_set_quality end)
        if ok and can_set == false then
            assert.are_equal("normal", machine.recipe_quality(proto, "legendary"))
        end
    end)
end)

describe("machine.is_supported and gui/prototype helpers", function()
    test("assembling machine is supported and resolves prototype/gui_type", function()
        local m = spawn("assembling-machine-1", { 8, 8 })
        assert.is_true(machine.is_supported(m))
        assert.are_equal(defines.relative_gui_type.assembling_machine_gui, machine.machine_gui_type(m))
        assert.are_equal("assembling-machine-1", machine.machine_prototype(m).name)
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

    test("vanilla rocket-silo with fixed_recipe is not supported", function()
        local silo = spawn("rocket-silo", { 20, 8 })
        assert.is_false(machine.is_supported(silo))
    end)

    test("modded rocket-silo without fixed_recipe is supported", function()
        local silo = spawn("rh-test-custom-silo", { 34, 8 })
        assert.is_true(machine.is_supported(silo))
        assert.are_equal(defines.relative_gui_type.rocket_silo_gui, machine.machine_gui_type(silo))
    end)

    if prototypes.entity["captive-biter-spawner"] then
        test("captive-biter-spawner with fixed_recipe is not supported", function()
            local spawner = spawn("captive-biter-spawner", { 48, 8 })
            assert.is_false(machine.is_supported(spawner))
        end)
    end

    test("ghost of an assembling machine is supported", function()
        local ghost = spawn_ghost("assembling-machine-1", { 8, 12 })
        assert.is_true(machine.is_supported(ghost))
        assert.are_equal("assembling-machine-1", machine.machine_prototype(ghost).name)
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

describe("machine.is_recipe_circuit_controlled and recipe_locked", function()
    test("plain machine is not circuit controlled or locked", function()
        local m = spawn("assembling-machine-1", { 8, 20 })
        assert.is_false(machine.is_recipe_circuit_controlled(m))
        assert.is_false(machine.is_recipe_locked(m))
        assert.is_false(machine.is_recipe_change_blocked(m))
    end)

    test("machine with circuit set-recipe mode is blocked", function()
        local m = spawn("assembling-machine-1", { 10, 20 })
        connect_constant_combinator(m)
        local cb = m.get_control_behavior()
        assert.is_not_nil(cb, "control behavior exists with a circuit connection")
        cb.circuit_set_recipe = true
        assert.is_true(machine.is_recipe_circuit_controlled(m))
        assert.is_true(machine.is_recipe_change_blocked(m))
        cb.circuit_set_recipe = false
        assert.is_false(machine.is_recipe_circuit_controlled(m))
        assert.is_false(machine.is_recipe_change_blocked(m))
    end)

    test("machine with recipe_locked is blocked", function()
        local m = spawn("assembling-machine-1", { 12, 20 })
        m.recipe_locked = true
        assert.is_true(machine.is_recipe_locked(m))
        assert.is_true(machine.is_recipe_change_blocked(m))
        m.recipe_locked = false
        assert.is_false(machine.is_recipe_locked(m))
        assert.is_false(machine.is_recipe_change_blocked(m))
    end)

    test("non-entity values are not blocked (no crash)", function()
        -- Intentional non-entity input: the guard must return false.
        ---@diagnostic disable-next-line: param-type-mismatch
        assert.is_false(machine.is_recipe_circuit_controlled("not an entity"))
        ---@diagnostic disable-next-line: param-type-mismatch
        assert.is_false(machine.is_recipe_locked("not an entity"))
    end)
end)

describe("machine.can_player_edit_recipe", function()
    test("allows normal player on same-force machine", function()
        local m = spawn("assembling-machine-1", { 8, 22 })
        assert.is_true(machine.can_player_edit_recipe(player, m))
    end)

    test("blocks machine belonging to another force outside editor", function()
        local enemy_machine = spawn("assembling-machine-1", { 12, 22 }, game.forces["enemy"])
        assert.is_false(machine.can_player_edit_recipe(player, enemy_machine))
    end)

    test("blocks player in spectator controller", function()
        local m = spawn("assembling-machine-1", { 16, 22 })
        local orig_ctrl = player.controller_type
        local orig_char = player.character
        player.set_controller { type = defines.controllers.spectator }
        local allowed = machine.can_player_edit_recipe(player, m)
        if orig_ctrl == defines.controllers.character and orig_char and orig_char.valid then
            player.set_controller { type = defines.controllers.character, character = orig_char }
        else
            player.set_controller { type = orig_ctrl }
        end
        assert.is_false(allowed)
    end)

    test("blocks player whose permission group disallows setup_assembling_machine", function()
        local m = spawn("assembling-machine-1", { 20, 22 })
        local group = game.permissions.create_group("rh-test-no-setup")
        assert(group)
        created_groups[#created_groups + 1] = group
        group.set_allows_action(defines.input_action.setup_assembling_machine, false)
        player.permission_group = group
        assert.is_false(machine.can_player_edit_recipe(player, m))
    end)
end)

describe("machine.all_machine_recipes", function()
    local function names_of(entity, p)
        local names = {}
        for _, recipe in ipairs(machine.all_machine_recipes(entity, p)) do
            names[recipe.name] = true
        end
        return names
    end

    test("includes start-enabled crafting recipes for the assembling machine", function()
        local m = spawn("assembling-machine-1", { 8, 24 })
        local names = names_of(m, player)
        assert.is_true(names["iron-gear-wheel"])
        assert.is_true(names["wooden-chest"])
    end)

    test("matches multi-category recipes (2.1 categories and 2.0 additional_categories)", function()
        local m = spawn("assembling-machine-1", { 8, 25 })
        local names = names_of(m, player)
        assert.is_true(names["rh-test-multi-cat"])
    end)

    test("excludes locked recipes until their tech is researched", function()
        local m = spawn("assembling-machine-1", { 8, 26 })
        local chemical_plant = spawn("chemical-plant", { 12, 26 })

        local assembling_names, chemistry_names = names_of(m, player), names_of(chemical_plant, player)
        -- solid-fuel-from-petroleum-gas: chemistry category, locked behind
        -- oil-processing until researched.
        assert.is_not_true(assembling_names["solid-fuel-from-petroleum-gas"])
        assert.is_not_true(chemistry_names["solid-fuel-from-petroleum-gas"])

        local tech = force.technologies["oil-processing"]
        tech.researched = true
        chemistry_names = names_of(chemical_plant, player)
        assert.is_true(chemistry_names["solid-fuel-from-petroleum-gas"])
        assert.is_not_true(names_of(m, player)["solid-fuel-from-petroleum-gas"])
        tech.researched = false
    end)

    test("respects ingredient_count limit", function()
        local m = spawn("rh-test-max-1-ing", { 16, 24 })
        local names = names_of(m, player)
        assert.is_true(names["iron-gear-wheel"])
        assert.is_not_true(names["repair-pack"])
        assert.is_not_true(names["electronic-circuit"])
    end)

    test("respects max_item_product_count limit", function()
        local m = spawn("rh-test-max-1-prod", { 20, 24 })
        local names = names_of(m, player)
        assert.is_true(names["iron-gear-wheel"])
        assert.is_not_true(names["rh-test-two-products"])
    end)

    test("respects crafting fluidboxes and excludes fluid energy source fluidboxes", function()
        local m = spawn("rh-test-fluid-energy-machine", { 24, 24 })
        local names = names_of(m, player)
        assert.is_true(names["rh-test-one-fluid-in"])
        assert.is_not_true(names["rh-test-two-fluid-in"])
        assert.is_not_true(names["rh-test-one-fluid-out"])
    end)

    test("respects rh-show-parameters setting", function()
        if not prototypes.recipe["parameter-0"] then return end
        local m = spawn("assembling-machine-1", { 14, 24 })
        player.mod_settings["rh-show-parameters"] = { value = false }
        assert.is_not_true(names_of(m, player)["parameter-0"])
        player.mod_settings["rh-show-parameters"] = { value = true }
        assert.is_true(names_of(m, player)["parameter-0"])
    end)

    test("nil player behaves like a normal (non-editor) player", function()
        local m = spawn("assembling-machine-1", { 8, 28 })
        local names = names_of(m, nil)
        assert.is_true(names["iron-gear-wheel"])
        assert.is_not_true(names["parameter-0"])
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

    test("matches localised dictionary including Cyrillic and reuses cache", function()
        local dict = { ["copper-cable"] = "Медный кабель" }
        assert.is_true(machine.search_matches(recipe, player, "медный", dict))
        assert.is_true(machine.search_matches(recipe, player, "кабель", dict))
        assert.is_false(machine.search_matches(recipe, player, "железо", dict))
    end)
end)

describe("machine.dispose_removed_items", function()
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
        machine.dispose_removed_items(player,
            { { name = "steel-plate", count = 300, quality = "normal" } })
        assert.are_equal(0, player.get_main_inventory().get_item_count("steel-plate"))
        assert.are_equal(300, ground_count_near(player.position, "steel-plate"))
    end)

    test("remote view with nil entity spills at physical_position instead of camera", function()
        if not player.character then return end
        player.teleport({ 0, 0 })
        local phys_pos = { x = player.physical_position.x, y = player.physical_position.y }
        local remote_pos = { x = 80, y = 80 }
        player.set_controller { type = defines.controllers.remote, position = remote_pos }
        machine.dispose_removed_items(player,
            { { name = "iron-plate", count = 7, quality = "normal" } }, nil)
        player.exit_remote_view()

        assert.are_equal(0, player.get_main_inventory().get_item_count("iron-plate"))
        assert.are_equal(0, ground_count_near(remote_pos, "iron-plate"))
        assert.are_equal(7, ground_count_near(phys_pos, "iron-plate"))
    end)
end)

describe("machine.apply_recipe", function()
    test("same recipe and quality is a no-op and keeps machine contents", function()
        local m = spawn("assembling-machine-1", { 4, 4 })
        m.set_recipe("iron-gear-wheel", "normal")
        local input_inv = m.get_inventory(INV_INPUT)
        input_inv.insert { name = "iron-plate", count = 10 }
        local changed = machine.apply_recipe(player, m, "iron-gear-wheel", "normal")
        assert.is_false(changed)
        assert.are_equal(10, input_inv.get_item_count("iron-plate"))
    end)

    test("sets recipe on entity-ghost and skips identical re-application", function()
        local ghost = spawn_ghost("assembling-machine-1", { 4, 6 })
        assert.is_true(machine.apply_recipe(player, ghost, "iron-gear-wheel", "normal"))
        assert.are_equal("iron-gear-wheel", ghost.get_recipe().name)
        assert.is_false(machine.apply_recipe(player, ghost, "iron-gear-wheel", "normal"))
    end)

    test("keeps compatible input items when switching recipes", function()
        local m = spawn("assembling-machine-1", { 4, 8 })
        m.set_recipe("iron-gear-wheel", "normal")
        local input_inv = m.get_inventory(INV_INPUT)
        input_inv.insert { name = "iron-plate", count = 16 }
        local changed = machine.apply_recipe(player, m, "iron-chest", "normal")
        assert.is_true(changed)
        assert.are_equal("iron-chest", m.get_recipe().name)
        assert.are_equal(16, input_inv.get_item_count("iron-plate"))
        assert.are_equal(0, player.get_main_inventory().get_item_count("iron-plate"))
    end)

    test("ejects incompatible modules locally and spills them near machine in remote view", function()
        local m = spawn("assembling-machine-2", { 4, 4 })
        m.set_recipe("iron-gear-wheel", "normal")
        local mod_inv = m.get_module_inventory()
        assert.is_not_nil(mod_inv)
        assert.are_equal(1, mod_inv.insert { name = "productivity-module", count = 1 })

        assert.is_true(machine.apply_recipe(player, m, "wooden-chest", "normal"))
        assert.are_equal(0, mod_inv.get_item_count("productivity-module"))
        assert.are_equal(1, player.get_main_inventory().get_item_count("productivity-module"))

        -- Now test ejection in Remote View.
        player.clear_items_inside()
        m.set_recipe("iron-gear-wheel", "normal")
        assert.are_equal(1, mod_inv.insert { name = "productivity-module", count = 1 })
        local remote_pos = { x = 80, y = 80 }
        player.set_controller { type = defines.controllers.remote, position = remote_pos }
        assert.is_true(machine.apply_recipe(player, m, "wooden-chest", "normal"))
        player.exit_remote_view()

        assert.are_equal(0, player.get_main_inventory().get_item_count("productivity-module"))
        assert.are_equal(0, ground_count_near(remote_pos, "productivity-module"))
        assert.are_equal(1, ground_count_near(m.position, "productivity-module"))
        local spilled = ground_entities_near(m.position, "productivity-module")
        assert.is_true(spilled[1].to_be_deconstructed())
    end)

    test("preserves total count on partial stack overflow", function()
        local m = spawn("assembling-machine-1", { 4, 4 })
        m.set_recipe("iron-gear-wheel", "normal")
        m.get_inventory(INV_INPUT).insert { name = "iron-plate", count = 100 }

        local inv = player.get_main_inventory()
        while inv.insert { name = "wood", count = 1000 } > 0 do end
        inv.remove { name = "wood", count = 100 }
        assert.are_equal(60, inv.insert { name = "iron-plate", count = 60 })

        assert.is_true(machine.apply_recipe(player, m, "copper-cable", "normal"))
        assert.are_equal(100, inv.get_item_count("iron-plate"))
        assert.are_equal(60, ground_count_near(player.position, "iron-plate"))
    end)

    test("restores extracted items when set_recipe fails", function()
        local m = spawn("assembling-machine-1", { 4, 4 })
        m.set_recipe("repair-pack", "normal")
        local input_inv = m.get_inventory(INV_INPUT)
        local out_inv = m.get_inventory(INV_OUTPUT)
        input_inv.insert { name = "iron-gear-wheel", count = 5 }
        out_inv.insert { name = "repair-pack", count = 1 }
        out_inv.find_item_stack("repair-pack").durability = 42

        assert.is_false(machine.apply_recipe(player, m, "does-not-exist-recipe", "normal"))
        assert.are_equal("repair-pack", m.get_recipe().name)
        assert.are_equal(5, input_inv.get_item_count("iron-gear-wheel"))
        assert.are_equal(42, out_inv.find_item_stack("repair-pack").durability)
    end)

    test("preserves durability and equipment grid when transferring output items", function()
        local m = spawn("assembling-machine-2", { 4, 4 })
        m.set_recipe("repair-pack", "normal")
        local out_inv = m.get_inventory(INV_OUTPUT)
        assert.are_equal(1, out_inv.insert { name = "repair-pack", count = 1 })
        local repair_stack = out_inv.find_item_stack("repair-pack")
        assert.is_not_nil(repair_stack)
        repair_stack.durability = 75

        -- Switch to power-armor to also test equipment grid preservation.
        assert.is_true(machine.apply_recipe(player, m, "power-armor", "normal"))
        local player_repair = player.get_main_inventory().find_item_stack("repair-pack")
        assert.is_not_nil(player_repair)
        assert.are_equal(75, player_repair.durability)

        assert.are_equal(1, out_inv.insert { name = "power-armor", count = 1 })
        local armor_stack = out_inv.find_item_stack("power-armor")
        assert.is_not_nil(armor_stack)
        local grid = armor_stack.grid or armor_stack.create_grid()
        assert.is_not_nil(grid)
        grid.put { name = "solar-panel-equipment" }

        -- Fill armor slot and main inventory so the armor spills onto the ground.
        player.insert { name = "light-armor", count = 1 }
        while player.insert { name = "wood", count = 1000 } > 0 do end
        assert.is_true(machine.apply_recipe(player, m, "iron-gear-wheel", "normal"))
        local spilled = ground_entities_near(player.position, "power-armor")
        assert.are_equal(1, #spilled)
        assert.is_not_nil(spilled[1].stack.grid)
        assert.are_equal(1, #spilled[1].stack.grid.equipment)
        assert.are_equal("solar-panel-equipment", spilled[1].stack.grid.equipment[1].name)
    end)

    if prototypes.item["yumako"] then
        test("preserves spoil_percent on spoilable ingredients when switching recipes", function()
            local m = spawn("assembling-machine-2", { 4, 4 })
            m.set_recipe("yumako-processing", "normal")
            local input_inv = m.get_inventory(INV_INPUT)
            assert.are_equal(1, input_inv.insert { name = "yumako", count = 1 })
            local stack = input_inv.find_item_stack("yumako")
            assert.is_not_nil(stack)
            stack.spoil_percent = 0.45

            assert.is_true(machine.apply_recipe(player, m, "iron-gear-wheel", "normal"))
            local player_yumako = player.get_main_inventory().find_item_stack("yumako")
            assert.is_not_nil(player_yumako)
            assert.is_true(player_yumako.spoil_percent >= 0.40 and player_yumako.spoil_percent <= 0.50,
                "expected spoil_percent ~0.45, got " .. tostring(player_yumako.spoil_percent))
        end)
    end

    if script.feature_flags["space_travel"] and prototypes.item["space-platform-starter-pack"] then
        test("routes removed items to space platform hub and spills overflow near machine", function()
            if not force.is_space_platforms_unlocked() then
                force.unlock_space_platforms()
                restore_space_platforms_lock = true
            end
            local platform = force.create_space_platform {
                name = "rh-test-platform",
                planet = "nauvis",
                starter_pack = "space-platform-starter-pack",
            }
            assert.is_not_nil(platform)
            created_platforms[#created_platforms + 1] = platform
            local hub = platform.apply_starter_pack(true)
            assert.is_not_nil(hub)

            local ps = platform.surface
            local tiles = {}
            for x = 6, 12 do
                for y = 6, 12 do
                    tiles[#tiles + 1] = { name = "space-platform-foundation", position = { x, y } }
                end
            end
            ps.set_tiles(tiles)

            local m = spawn("assembling-machine-1", { 9, 9 }, force, ps)
            m.set_recipe("repair-pack", "normal")
            local out_inv = m.get_inventory(INV_OUTPUT)
            assert.are_equal(1, out_inv.insert { name = "repair-pack", count = 1 })
            out_inv.find_item_stack("repair-pack").durability = 60

            player.set_controller { type = defines.controllers.remote, surface = ps, position = { 9, 9 } }
            assert.is_true(machine.apply_recipe(player, m, "iron-gear-wheel", "normal"))

            local hub_inv = hub.get_inventory(defines.inventory.hub_main)
            local hub_repair = hub_inv.find_item_stack("repair-pack")
            assert.is_not_nil(hub_repair)
            assert.are_equal(60, hub_repair.durability)

            -- Fill hub so overflow spills on platform surface near the machine.
            while hub_inv.insert { name = "wood", count = 1000 } > 0 do end
            m.get_inventory(INV_INPUT).insert { name = "iron-plate", count = 15 }
            assert.is_true(machine.apply_recipe(player, m, "copper-cable", "normal"))
            player.exit_remote_view()

            assert.are_equal(0, hub_inv.get_item_count("iron-plate"))
            assert.are_equal(15, ground_count_near(m.position, "iron-plate", ps))
        end)
    end

    test("remote view spills removed items around the machine instead of camera position", function()
        local m = spawn("assembling-machine-1", { 6, 4 })
        m.set_recipe("iron-gear-wheel", "normal")
        m.get_inventory(INV_INPUT).insert { name = "iron-plate", count = 12 }

        local remote_pos = { x = 80, y = 80 }
        player.set_controller { type = defines.controllers.remote, position = remote_pos }
        assert.is_true(machine.apply_recipe(player, m, "copper-cable", "normal"))
        player.exit_remote_view()

        assert.are_equal(0, player.get_main_inventory().get_item_count("iron-plate"))
        assert.are_equal(0, ground_count_near(remote_pos, "iron-plate"))
        assert.are_equal(12, ground_count_near(m.position, "iron-plate"))
        local spilled = ground_entities_near(m.position, "iron-plate")
        assert.is_true(#spilled >= 1)
        assert.is_true(spilled[1].to_be_deconstructed())
    end)

    test("out-of-reach machine in character mode spills items around the machine", function()
        if not player.character then return end
        player.teleport({ 0, 0 })
        local m = spawn("assembling-machine-1", { 80, 80 })
        m.set_recipe("iron-gear-wheel", "normal")
        m.get_inventory(INV_INPUT).insert { name = "iron-plate", count = 10 }

        assert.is_true(machine.apply_recipe(player, m, "copper-cable", "normal"))
        assert.are_equal(0, player.get_main_inventory().get_item_count("iron-plate"))
        assert.are_equal(0, ground_count_near(player.position, "iron-plate"))
        assert.are_equal(10, ground_count_near(m.position, "iron-plate"))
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
-- rh-test-gear pressure <= 600, rh-test-plate gravity 0..0.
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
            local fallback = machine.surface_condition_fail_text(condition, nil)
            assert.is_not_nil(fallback)
        end)
    end)
end
