-- Tests for scripts/state.lua: per-player state defaults, entity binding
-- and the rebind-after-replacement logic (ghost replaced by a built entity
-- while its window stays open).
local state = require("scripts.state")
local machine = require("scripts.machine")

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

local function spawn_ghost(inner_name, position)
    local ghost = surface.create_entity {
        name = "entity-ghost",
        inner_name = inner_name,
        position = position,
        force = player.force,
    }
    assert(ghost, "failed to spawn ghost of " .. inner_name)
    created[#created + 1] = ghost
    return ghost
end

after_each(function()
    player.opened = nil
    for _, entity in ipairs(created) do
        if entity.valid then entity.destroy() end
    end
    created = {}
    -- Drop the state so later tests start from clean defaults.
    storage.players[player.index] = nil
end)

describe("state.get_state", function()
    test("creates a state with vanilla-like defaults", function()
        local s = state.get_state(player)
        assert.are_equal("normal", s.quality)
        assert.are_equal("", s.search)
        assert.is_false(s.search_open)
        assert.is_false(s.window_open)
        assert.is_false(s.had_recipe)
        assert.is_false(s.circuit_recipe)
        assert.is_nil(s.entity)
        assert.are_same({}, s.groups)
    end)

    test("returns the same table on repeated calls", function()
        local s1 = state.get_state(player)
        local s2 = state.get_state(player)
        assert.are_equal(s1, s2)
    end)
end)

describe("state.bind_entity", function()
    test("records surface, name and position for a real entity", function()
        local m = spawn("assembling-machine-1", { 8, 8 })
        local s = state.get_state(player)
        state.bind_entity(s, m)
        assert.are_equal(m, s.entity)
        assert.are_equal(surface, s.entity_signature.surface)
        assert.are_equal("assembling-machine-1", s.entity_signature.name)
        -- create_entity centers the entity on the tile: +0.5 offsets.
        assert.are_same({ x = 8.5, y = 8.5 }, s.entity_signature.position)
    end)

    test("records the ghost's inner name for ghosts", function()
        local ghost = spawn_ghost("assembling-machine-2", { 10, 8 })
        local s = state.get_state(player)
        state.bind_entity(s, ghost)
        assert.are_equal(ghost, s.entity)
        assert.are_equal("assembling-machine-2", s.entity_signature.name)
    end)
end)

describe("state.resolve_entity", function()
    test("returns the valid bound entity", function()
        local m = spawn("assembling-machine-1", { 8, 12 })
        local s = state.get_state(player)
        state.bind_entity(s, m)
        assert.are_equal(m, state.resolve_entity(player))
    end)

    test("returns nil when the bound entity died and nothing is open", function()
        local m = spawn("assembling-machine-1", { 10, 12 })
        local s = state.get_state(player)
        state.bind_entity(s, m)
        m.destroy()
        player.opened = nil
        assert.is_nil(state.resolve_entity(player))
    end)

    test.skip("rebinds to the opened entity after the bound one was replaced", function()
        -- Cannot run headless: player.opened = entity is silently ignored
        -- in headless mode (no GUIs), so the rebind-through-opened fallback
        -- never triggers. Verified 2026-09-20: the assignment reads back nil.
        -- Keep in the in-game (graphics) test run instead.
        -- Bots construct over a ghost: the ghost dies, the game swaps the
        -- open window to the real entity without on_gui_opened.
        local ghost = spawn_ghost("assembling-machine-1", { 12, 12 })
        local s = state.get_state(player)
        state.bind_entity(s, ghost)
        ghost.destroy()

        local built = spawn("assembling-machine-1", { 12, 12 })
        player.opened = built
        assert.are_equal(built, state.resolve_entity(player))
        assert.are_equal(built, s.entity)
        -- had_recipe must be refreshed on rebind. NOTE: the built machine is
        -- not necessarily recipe-less: bots copy the ghost's recipe into the
        -- built machine, so it may already have one at rebind time.
        assert.are_equal(built.get_recipe() ~= nil, s.had_recipe)
    end)

    test("rebind only accepts supported machines", function()
        local belt = spawn("transport-belt", { 14, 12 })
        local s = state.get_state(player)
        local m = spawn("assembling-machine-1", { 8, 12 })
        state.bind_entity(s, m)
        m.destroy()
        player.opened = belt
        assert.is_nil(state.resolve_entity(player))
        assert.is_not_equal(belt, s.entity)
    end)
end)

-- The signature is what on_entity_built matches bots-built machines against.
describe("entity signature rebinding", function()
    test("signature matches the entity built at the same tile", function()
        local ghost = spawn_ghost("assembling-machine-1", { 16, 12 })
        local s = state.get_state(player)
        state.bind_entity(s, ghost)
        local sig = s.entity_signature
        assert.are_equal("assembling-machine-1",
            machine.machine_gui_type(ghost) and sig.name)

        local built = spawn("assembling-machine-1", { 16, 12 })
        -- Same match logic as on_entity_built in control.lua.
        local matches = sig.surface == built.surface
            and sig.name == built.name
            and math.abs(sig.position.x - built.position.x) < 0.01
            and math.abs(sig.position.y - built.position.y) < 0.01
        assert.is_true(matches)
    end)
end)

-- Bot construction replaces the bound ghost with the real machine without
-- on_gui_opened; control.lua's on_entity_built rebinds via the signature.
-- script_raised_built is raiseable from tests, so the real handler runs.
describe("bot build over a bound ghost", function()
    test("rebinds and refreshes had_recipe when the machine inherited a recipe", function()
        -- A ghost can carry a recipe; bots copy it into the built machine.
        local ghost = spawn_ghost("assembling-machine-1", { 16, 12 })
        ghost.set_recipe("iron-gear-wheel")
        local s = state.get_state(player)
        state.bind_entity(s, ghost)

        -- Construction completes: the ghost dies, the real machine appears
        -- with the ghost's recipe already set.
        ghost.destroy()
        local built = spawn("assembling-machine-1", { 16, 12 })
        built.set_recipe("iron-gear-wheel")
        script.raise_event(defines.events.script_raised_built, { entity = built })

        assert.are_equal(built, s.entity)
        assert.are_equal("iron-gear-wheel", built.get_recipe().name)
        -- had_recipe must be true, not assumed false for a "fresh" machine.
        assert.is_true(s.had_recipe)
    end)

    test("rebinds with had_recipe false when the ghost had no recipe", function()
        local ghost = spawn_ghost("assembling-machine-1", { 18, 12 })
        local s = state.get_state(player)
        state.bind_entity(s, ghost)

        ghost.destroy()
        local built = spawn("assembling-machine-1", { 18, 12 })
        script.raise_event(defines.events.script_raised_built, { entity = built })

        assert.are_equal(built, s.entity)
        assert.is_nil(built.get_recipe())
        assert.is_false(s.had_recipe)
    end)
end)
