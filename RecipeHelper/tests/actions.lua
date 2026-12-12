-- Tests for scripts/actions.lua: the on_gui_click action bodies, called
-- directly (headless runs cannot simulate real mouse clicks). Actions that
-- would rebuild GUI render code no-op without an open panel, which lets
-- these tests verify the state/logic side of each action.
local actions = require("scripts.actions")
local state = require("scripts.state")
local machine = require("scripts.machine")
local gui = require("scripts.gui")

local surface, player
local INV_OUTPUT = defines.inventory.crafter_output or defines.inventory.assembling_machine_output

before_all(function()
    surface = game.surfaces[1]
    player = game.players[1]
end)

-- Entities and permission groups created by tests, destroyed after each test.
local created = {}
local created_groups = {}

local function spawn(name, position)
    local entity = surface.create_entity {
        name = name,
        position = position,
        force = player.force,
    }
    assert(entity, "failed to spawn " .. name)
    created[#created + 1] = entity
    return entity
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
    player.opened = nil
    gui.destroy_guis(player)
    player.permission_group = nil
    for _, g in ipairs(created_groups) do
        if g.valid then g.destroy() end
    end
    created_groups = {}
    for _, entity in ipairs(created) do
        if entity.valid then entity.destroy() end
    end
    created = {}
    player.clear_items_inside()
    storage.players[player.index] = nil
end)

describe("actions.set_quality", function()
    if not prototypes.quality["normal"].hidden then
        test("accepts an available quality", function()
            local s = state.get_state(player)
            s.quality = "uncommon"
            actions.set_quality(player, "normal")
            assert.are_equal("normal", s.quality)
        end)
    end

    test("ignores a locked quality (stale tags / scripted clicks)", function()
        local s = state.get_state(player)
        s.quality = "normal"
        actions.set_quality(player, "legendary")
        assert.are_equal("normal", s.quality)
    end)

    if prototypes.technology["quality-module"] then
        test("accepts a quality after its tech was researched", function()
            local tech = player.force.technologies["quality-module"]
            tech.researched = true
            local s = state.get_state(player)
            actions.set_quality(player, "uncommon")
            assert.are_equal("uncommon", s.quality)
            tech.researched = false
        end)
    end
end)

describe("actions.pick_recipe", function()
    test("sets the recipe on the bound machine", function()
        local m = spawn("assembling-machine-1", { 8, 8 })
        local s = state.get_state(player)
        state.bind_entity(s, m)
        actions.pick_recipe(player, "iron-gear-wheel")
        assert.is_not_nil(m.get_recipe())
        assert.are_equal("iron-gear-wheel", m.get_recipe().name)
    end)

    test("locked selected quality falls back to normal", function()
        local m = spawn("assembling-machine-1", { 10, 8 })
        local s = state.get_state(player)
        s.quality = "legendary" -- never unlocked on a fresh force
        state.bind_entity(s, m)
        actions.pick_recipe(player, "iron-gear-wheel")
        assert.is_not_nil(m.get_recipe())
    end)

    test("unknown recipe name is ignored", function()
        local m = spawn("assembling-machine-1", { 12, 8 })
        local s = state.get_state(player)
        state.bind_entity(s, m)
        actions.pick_recipe(player, "does-not-exist")
        assert.is_nil(m.get_recipe())
    end)

    test("stale (invalid) bound entity is ignored", function()
        local m = spawn("assembling-machine-1", { 14, 8 })
        local s = state.get_state(player)
        state.bind_entity(s, m)
        m.destroy()
        actions.pick_recipe(player, "iron-gear-wheel")
        -- The stale binding is kept but skipped by the validity guard.
        assert.is_not_nil(s.entity)
        assert.is_false(s.entity.valid)
    end)

    test("ignored when entity.recipe_locked is true", function()
        local m = spawn("assembling-machine-1", { 16, 8 })
        m.recipe_locked = true
        local s = state.get_state(player)
        state.bind_entity(s, m)
        actions.pick_recipe(player, "iron-gear-wheel")
        assert.is_nil(m.get_recipe())
    end)

    test("ignored when permission group disallows setup_assembling_machine", function()
        local m = spawn("assembling-machine-1", { 18, 8 })
        local group = game.permissions.create_group("rh-test-actions-no-setup")
        assert(group)
        created_groups[#created_groups + 1] = group
        group.set_allows_action(defines.input_action.setup_assembling_machine, false)
        player.permission_group = group
        local s = state.get_state(player)
        state.bind_entity(s, m)
        actions.pick_recipe(player, "iron-gear-wheel")
        assert.is_nil(m.get_recipe())
    end)

    test("preserves durability of output items via machine.apply_recipe", function()
        local m = spawn("assembling-machine-1", { 4, 4 })
        m.set_recipe("repair-pack", "normal")
        local out_inv = m.get_inventory(INV_OUTPUT)
        assert.are_equal(1, out_inv.insert { name = "repair-pack", count = 1 })
        out_inv.find_item_stack("repair-pack").durability = 50
        local s = state.get_state(player)
        state.bind_entity(s, m)
        actions.pick_recipe(player, "iron-gear-wheel")
        local received = player.get_main_inventory().find_item_stack("repair-pack")
        assert.is_not_nil(received)
        assert.are_equal(50, received.durability)
    end)

    if prototypes.technology["quality-module"] then
        test("item recipe accepts an unlocked quality", function()
            local tech = player.force.technologies["quality-module"]
            tech.researched = true
            local m = spawn("assembling-machine-1", { 22, 8 })
            local s = state.get_state(player)
            s.quality = "uncommon"
            state.bind_entity(s, m)
            actions.pick_recipe(player, "iron-gear-wheel")
            local r, q = m.get_recipe()
            assert.is_not_nil(r)
            assert.are_equal("uncommon", q and q.name)
            tech.researched = false
        end)
    end
end)

describe("actions.select_group", function()
    test("records the group and remembers it per machine type", function()
        local m = spawn("assembling-machine-1", { 8, 12 })
        local s = state.get_state(player)
        state.bind_entity(s, m)
        actions.select_group(player, "intermediate-products")
        assert.are_equal("intermediate-products", s.group)
        assert.are_equal("intermediate-products", s.groups["assembling-machine-1"])
    end)

    test("switching machine type falls back to its own memory", function()
        local m1 = spawn("assembling-machine-1", { 8, 14 })
        local s = state.get_state(player)
        state.bind_entity(s, m1)
        actions.select_group(player, "intermediate-products")
        assert.are_equal("intermediate-products", s.groups["assembling-machine-1"])

        -- Vanilla picker behavior: a machine type remembers its own last
        -- group independently (mirrors the on_gui_opened groups lookup).
        local m2 = spawn("assembling-machine-2", { 10, 14 })
        state.bind_entity(s, m2)
        actions.select_group(player, "production")
        assert.are_equal("production", s.group)
        assert.are_equal("production", s.groups[machine.machine_key(m2)])
        -- The first machine type's memory is untouched.
        assert.are_equal("intermediate-products", s.groups["assembling-machine-1"])
    end)
end)

describe("actions.search_toggle", function()
    test("toggling on clears the query, toggling off clears it again", function()
        local s = state.get_state(player)
        s.search = "copper"
        s.search_open = true
        -- Toggling off (was open): gui.set_search_open(false) clears the query.
        actions.search_toggle(player)
        assert.is_false(s.search_open)
        assert.are_equal("", s.search)
        -- Toggling on: opens the field (query was just cleared).
        actions.search_toggle(player)
        assert.is_true(s.search_open)
        assert.are_equal("", s.search)
    end)
end)

describe("actions.toggle", function()
    test("does not open the picker on a circuit-controlled machine", function()
        local m = spawn("assembling-machine-1", { 8, 16 })
        connect_constant_combinator(m)
        m.get_control_behavior().circuit_set_recipe = true
        local s = state.get_state(player)
        state.bind_entity(s, m)
        actions.toggle(player)
        -- The picker must stay closed (panel nil == not open).
        assert.is_nil(gui.get_panel(player))
        assert.is_false(s.window_open)
    end)

    test("does not open the picker when entity.recipe_locked is true", function()
        local m = spawn("assembling-machine-1", { 12, 16 })
        m.recipe_locked = true
        local s = state.get_state(player)
        state.bind_entity(s, m)
        actions.toggle(player)
        assert.is_nil(gui.get_panel(player))
        assert.is_false(s.window_open)
    end)

    test("does not open the picker when setup_assembling_machine permission is denied", function()
        local m = spawn("assembling-machine-1", { 14, 16 })
        local group = game.permissions.create_group("rh-test-toggle-no-setup")
        assert(group)
        created_groups[#created_groups + 1] = group
        group.set_allows_action(defines.input_action.setup_assembling_machine, false)
        player.permission_group = group
        local s = state.get_state(player)
        state.bind_entity(s, m)
        actions.toggle(player)
        assert.is_nil(gui.get_panel(player))
        assert.is_false(s.window_open)
    end)

    test("picker opens and closes on a normal machine", function()
        local m = spawn("assembling-machine-1", { 10, 16 })
        local s = state.get_state(player)
        state.bind_entity(s, m)
        player.opened = m
        actions.toggle(player)
        -- toggle_panel built the picker (state flipped; whatever element
        -- shape it took, the second toggle must close it again).
        assert.is_true(s.window_open)
        actions.toggle(player)
        assert.is_false(s.window_open)
    end)
end)

describe("actions.handle_action", function()
    test("dispatches by tag", function()
        local s = state.get_state(player)
        actions.handle_action(player, { action = "set-quality", quality = "normal" })
        assert.are_equal("normal", s.quality)
    end)

    test("unknown/missing action does nothing and does not crash", function()
        actions.handle_action(player, { action = "does-not-exist" })
        actions.handle_action(player, {})
    end)
end)

-- Surface conditions are a BASE-game feature, not the space-age mod: any
-- mod can add a recipe with conditions in vanilla 2.0. rh-test-pipe
-- (added in data.lua only under factorio-test) requires pressure >= 4000;
-- the default surface has 1000. The test recipes only exist when the
-- space-travel feature flag is actually on (data.lua checks
-- feature_flags), so gate the describe on the flag itself, not on any
-- specific mod.
if script.feature_flags["space_travel"] then
describe("actions.pick_recipe modded surface conditions (vanilla)", function()
    local created_surfaces = {}

    after_each(function()
        for _, s in ipairs(created_surfaces) do
            game.delete_surface(s)
        end
        created_surfaces = {}
    end)

    test("blocked on the default surface (pressure too low)", function()
        local m = spawn("assembling-machine-1", { 8, 22 })
        local s = state.get_state(player)
        state.bind_entity(s, m)
        actions.pick_recipe(player, "rh-test-pipe")
        assert.is_nil(m.get_recipe(),
            "the engine accepts set_recipe but never crafts such a "
            .. "recipe, so pick_recipe itself must refuse it")
    end)

    test("allowed on a surface with a suitable pressure", function()
        local sc = game.create_surface("rh-test-high-pressure")
        created_surfaces[#created_surfaces + 1] = sc
        -- Fresh surfaces start nauvis-like (pressure = 1000); raise it to
        -- meet the recipe's requirement.
        sc.set_property("pressure", 5000)
        local m = sc.create_entity {
            name = "assembling-machine-1",
            position = { 0, 0 },
            force = player.force,
        }
        assert(m, "failed to spawn the machine on the test surface")
        created[#created + 1] = m
        local s = state.get_state(player)
        state.bind_entity(s, m)
        actions.pick_recipe(player, "rh-test-pipe")
        assert.is_not_nil(m.get_recipe())
        assert.are_equal("rh-test-pipe", m.get_recipe().name)
    end)

    test("surface.ignore_surface_conditions lets the recipe through", function()
        local m = spawn("assembling-machine-1", { 10, 22 })
        local s = state.get_state(player)
        state.bind_entity(s, m)
        -- Like the map editor "Ignore surface conditions" setting: the
        -- vanilla picker allows setting such recipes when it is on.
        surface.ignore_surface_conditions = true
        actions.pick_recipe(player, "rh-test-pipe")
        surface.ignore_surface_conditions = false
        assert.is_not_nil(m.get_recipe())
        assert.are_equal("rh-test-pipe", m.get_recipe().name)
    end)
end)
end
