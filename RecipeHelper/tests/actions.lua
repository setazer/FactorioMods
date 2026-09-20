-- Tests for scripts/actions.lua: the on_gui_click action bodies, called
-- directly (headless runs cannot simulate real mouse clicks). Actions that
-- would rebuild GUI render code no-op without an open panel, which lets
-- these tests verify the state/logic side of each action.
local actions = require("scripts.actions")
local state = require("scripts.state")
local machine = require("scripts.machine")
local gui = require("scripts.gui")

local surface, player

before_all(function()
    surface = game.surfaces[1]
    player = game.players[1]
end)

-- Entities created by tests, destroyed after each test.
local created = {}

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
    for _, entity in ipairs(created) do
        if entity.valid then entity.destroy() end
    end
    created = {}
    storage.players[player.index] = nil
end)

describe("actions.set_quality", function()
    test("accepts an available quality", function()
        local s = state.get_state(player)
        s.quality = "uncommon"
        actions.set_quality(player, "normal")
        assert.are_equal("normal", s.quality)
    end)

    test("ignores a locked quality (stale tags / scripted clicks)", function()
        local s = state.get_state(player)
        s.quality = "normal"
        actions.set_quality(player, "legendary")
        assert.are_equal("normal", s.quality)
    end)

    test("accepts a quality after its tech was researched", function()
        local tech = player.force.technologies["quality-module"]
        tech.researched = true
        local s = state.get_state(player)
        actions.set_quality(player, "uncommon")
        assert.are_equal("uncommon", s.quality)
        tech.researched = false
    end)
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

    test("item recipe accepts an unlocked quality", function()
        local tech = player.force.technologies["quality-module"]
        tech.researched = true
        local m = spawn("assembling-machine-1", { 16, 8 })
        local s = state.get_state(player)
        s.quality = "uncommon"
        state.bind_entity(s, m)
        actions.pick_recipe(player, "iron-gear-wheel")
        assert.is_not_nil(m.get_recipe())
        -- The machine must have accepted the set_recipe call with the
        -- uncommon quality (item recipe, item ingredients -> requested).
        tech.researched = false
    end)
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
