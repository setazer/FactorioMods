-- Tests for control.lua: custom input prototypes, GUI open/close/click/search
-- event handlers, live setting/research/controller updates, event-filtered
-- ghost rebinding, and on_tick dead-picker cleanup.
local state = require("scripts.state")
local gui = require("scripts.gui")
local machine = require("scripts.machine")

local surface, player, orig_ctrl, orig_char

before_all(function()
    surface = game.surfaces[1]
    player = game.players[1]
    orig_ctrl = player.controller_type
    orig_char = player.character
end)

local created = {}
local created_groups = {}

local function spawn(name, position, custom_force)
    local entity = surface.create_entity {
        name = name,
        position = position,
        force = custom_force or player.force,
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

local function connect_constant_combinator(entity)
    local cc = spawn("constant-combinator",
        { entity.position.x + 2, entity.position.y })
    entity.get_wire_connector(defines.wire_connector_id.circuit_red, true).connect_to(
        cc.get_wire_connector(defines.wire_connector_id.circuit_red, true))
    return cc
end

after_each(function()
    player.opened = nil
    gui.destroy_guis(player)
    if player.controller_type ~= orig_ctrl then
        if orig_ctrl == defines.controllers.character then
            if not (orig_char and orig_char.valid) then
                orig_char = surface.create_entity {
                    name = "character",
                    position = { 0, 0 },
                    force = player.force,
                }
            end
            player.set_controller { type = defines.controllers.character, character = orig_char }
        else
            player.set_controller { type = orig_ctrl }
        end
    end
    player.permission_group = nil
    for _, g in ipairs(created_groups) do
        if g.valid then g.destroy() end
    end
    created_groups = {}

    player.mod_settings["rh-show-button"] = { value = true }
    player.mod_settings["rh-replace-pickers"] = { value = true }
    player.mod_settings["rh-show-parameters"] = { value = false }
    if player.force.technologies["quality-module"] then
        player.force.technologies["quality-module"].researched = false
    end

    for _, entity in ipairs(created) do
        if entity.valid then entity.destroy() end
    end
    created = {}
    player.clear_items_inside()
    storage.players[player.index] = nil
end)

describe("custom-input prototypes", function()
    test("quality cycling and focus-search inputs use linked_game_control", function()
        local up = prototypes.custom_input["rh-wheel-up"]
        local down = prototypes.custom_input["rh-wheel-down"]
        local search = prototypes.custom_input["rh-focus-search"]
        assert.is_not_nil(up)
        assert.is_not_nil(down)
        assert.is_not_nil(search)
        assert.are_equal("", up.key_sequence)
        assert.are_equal("", down.key_sequence)
        assert.are_equal("", search.key_sequence)
        assert.are_equal("cycle-quality-up", up.linked_game_control)
        assert.are_equal("cycle-quality-down", down.linked_game_control)
        assert.are_equal("focus-search", search.linked_game_control)
        assert.are_equal("none", up.consuming)
        assert.are_equal("none", down.consuming)
        assert.are_equal("none", search.consuming)
    end)
end)

describe("control on_gui_opened and on_gui_closed", function()
    local on_opened = script.get_event_handler(defines.events.on_gui_opened)
    local on_closed = script.get_event_handler(defines.events.on_gui_closed)

    test("auto-opens detached picker on empty machine when rh-replace-pickers is enabled", function()
        local m = spawn("assembling-machine-1", { 8, 8 })
        on_opened({ player_index = player.index, entity = m })
        local s = state.get_state(player)
        assert.is_true(s.window_open)
        assert.is_not_nil(player.gui.screen["rh-window"])
    end)

    test("builds only toggle button when rh-replace-pickers is false or machine has recipe", function()
        local m = spawn("assembling-machine-1", { 10, 8 })
        player.mod_settings["rh-replace-pickers"] = { value = false }
        on_opened({ player_index = player.index, entity = m })
        local s = state.get_state(player)
        assert.is_false(s.window_open)
        assert.is_nil(player.gui.screen["rh-window"])
        assert.is_not_nil(player.gui.relative["rh-toggle-button"])

        player.mod_settings["rh-replace-pickers"] = { value = true }
        m.set_recipe("iron-gear-wheel")
        on_opened({ player_index = player.index, entity = m })
        assert.is_false(s.window_open)
        assert.is_nil(player.gui.screen["rh-window"])
        assert.is_not_nil(player.gui.relative["rh-toggle-button"])
    end)

    test("does not auto-open picker on recipe_locked or circuit-controlled machine", function()
        local m = spawn("assembling-machine-1", { 12, 8 })
        m.recipe_locked = true
        on_opened({ player_index = player.index, entity = m })
        local s = state.get_state(player)
        assert.is_false(s.window_open)
        assert.is_nil(player.gui.screen["rh-window"])
        assert.is_nil(player.gui.relative["rh-toggle-button"])

        m.recipe_locked = false
        connect_constant_combinator(m)
        m.get_control_behavior().circuit_set_recipe = true
        on_opened({ player_index = player.index, entity = m })
        assert.is_false(s.window_open)
        local btn = player.gui.relative["rh-toggle-button"]
        assert.is_not_nil(btn)
        assert.is_false(btn.enabled)
    end)

    test("clears state and destroys GUIs for unsupported entities", function()
        local m = spawn("assembling-machine-1", { 14, 8 })
        on_opened({ player_index = player.index, entity = m })
        assert.is_not_nil(player.gui.screen["rh-window"])

        local belt = spawn("transport-belt", { 16, 8 })
        on_opened({ player_index = player.index, entity = belt })
        local s = state.get_state(player)
        assert.is_false(s.window_open)
        assert.is_nil(s.entity)
        assert.is_nil(gui.get_panel(player))

        local silo = spawn("rocket-silo", { 26, 8 })
        on_opened({ player_index = player.index, entity = silo })
        assert.is_false(s.window_open)
        assert.is_nil(s.entity)
        assert.is_nil(gui.get_panel(player))
    end)

    test("ignores opening own rh-window element", function()
        local m = spawn("assembling-machine-1", { 18, 8 })
        on_opened({ player_index = player.index, entity = m })
        local panel = player.gui.screen["rh-window"]
        on_opened({ player_index = player.index, element = panel })
        assert.is_not_nil(player.gui.screen["rh-window"])
        assert.are_equal(m, state.get_state(player).entity)
    end)

    test("closing detached picker leaves no orphaned relative toggle button", function()
        local m = spawn("assembling-machine-1", { 8, 12 })
        on_opened({ player_index = player.index, entity = m })
        local panel = player.gui.screen["rh-window"]
        assert.is_not_nil(panel)

        on_closed({ player_index = player.index, element = panel })
        local s = state.get_state(player)
        assert.is_false(s.window_open)
        assert.is_nil(s.entity)
        assert.is_nil(player.gui.screen["rh-window"])
        assert.is_nil(player.gui.relative["rh-toggle-button"])
    end)

    test("state.rebuilding suppresses on_gui_closed cleanup", function()
        local m = spawn("assembling-machine-1", { 10, 12 })
        on_opened({ player_index = player.index, entity = m })
        local panel = player.gui.screen["rh-window"]
        local s = state.get_state(player)
        s.rebuilding = true
        on_closed({ player_index = player.index, element = panel })
        assert.is_nil(s.rebuilding)
        assert.is_true(s.window_open)
        assert.is_not_nil(player.gui.screen["rh-window"])
    end)
end)

describe("control on_gui_click and search shortcuts", function()
    local on_opened = script.get_event_handler(defines.events.on_gui_opened)
    local on_click = script.get_event_handler(defines.events.on_gui_click)
    local on_text = script.get_event_handler(defines.events.on_gui_text_changed)
    local on_confirmed = script.get_event_handler(defines.events.on_gui_confirmed)
    local on_focus = script.get_event_handler("rh-focus-search")
    local on_wheel_up = script.get_event_handler("rh-wheel-up")
    local on_wheel_down = script.get_event_handler("rh-wheel-down")

    test("ignores right-click, middle-click, and Alt+left-click; accepts plain left-click", function()
        local m = spawn("assembling-machine-1", { 8, 16 })
        on_opened({ player_index = player.index, entity = m })
        local cell = gui.get_scroll(player)["rh-recipe-grid"]["rh-recipe-table"].children[1]
        local recipe_name = cell.tags.recipe

        on_click({ player_index = player.index, element = cell, button = defines.mouse_button_type.right, alt = false })
        assert.is_nil(m.get_recipe())

        on_click({ player_index = player.index, element = cell, button = defines.mouse_button_type.middle, alt = false })
        assert.is_nil(m.get_recipe())

        on_click({ player_index = player.index, element = cell, button = defines.mouse_button_type.left, alt = true })
        assert.is_nil(m.get_recipe())

        on_click({ player_index = player.index, element = cell, button = defines.mouse_button_type.left, alt = false })
        assert.is_not_nil(m.get_recipe())
        assert.are_equal(recipe_name, m.get_recipe().name)
    end)

    test("rh-focus-search and on_gui_confirmed pick unique match only", function()
        local m = spawn("assembling-machine-1", { 12, 16 })
        on_opened({ player_index = player.index, entity = m })
        local s = state.get_state(player)
        local search_box = gui.get_panel(player)["rh-title"]["rh-search"]

        on_focus({ player_index = player.index })
        assert.is_true(s.search_open)
        assert.is_true(search_box.visible)

        -- Multiple matches ("iron"): Enter must not pick.
        search_box.text = "iron"
        on_text({ player_index = player.index, element = search_box, text = "iron" })
        on_confirmed({ player_index = player.index, element = search_box })
        assert.is_nil(m.get_recipe())

        -- Unique match ("iron-gear-wheel"): Enter picks it.
        search_box.text = "iron-gear-wheel"
        on_text({ player_index = player.index, element = search_box, text = "iron-gear-wheel" })
        on_confirmed({ player_index = player.index, element = search_box })
        assert.is_not_nil(m.get_recipe())
        assert.are_equal("iron-gear-wheel", m.get_recipe().name)
    end)

    if prototypes.technology["quality-module"] then
        test("rh-wheel-up and rh-wheel-down cycle quality when picker is open", function()
            player.force.technologies["quality-module"].researched = true
            local m = spawn("assembling-machine-2", { 16, 16 })
            on_opened({ player_index = player.index, entity = m })
            local s = state.get_state(player)
            assert.are_equal("normal", s.quality)

            on_wheel_up({ player_index = player.index })
            assert.are_equal("uncommon", s.quality)
            on_wheel_down({ player_index = player.index })
            assert.are_equal("normal", s.quality)
        end)
    end
end)

describe("control live engine events and tick cleanup", function()
    local on_opened = script.get_event_handler(defines.events.on_gui_opened)
    local on_removed = script.get_event_handler(defines.events.on_player_removed)
    local on_controller_changed = script.get_event_handler(defines.events.on_player_controller_changed)

    test("on_runtime_mod_setting_changed updates parameter recipes and closes disabled detached picker", function()
        local m = spawn("assembling-machine-1", { 8, 20 })
        on_opened({ player_index = player.index, entity = m })
        local s = state.get_state(player)
        assert.is_true(s.window_open)

        if prototypes.recipe["parameter-0"] then
            local param_group = prototypes.recipe["parameter-0"].group.name
            assert.is_nil(gui.get_tabs(player)["rh-group-" .. param_group])
            player.mod_settings["rh-show-parameters"] = { value = true }
            assert.is_not_nil(gui.get_tabs(player)["rh-group-" .. param_group])
        end

        player.mod_settings["rh-replace-pickers"] = { value = false }
        assert.is_false(s.window_open)
        assert.is_nil(gui.get_panel(player))
    end)

    if prototypes.technology["quality-module"] then
        test("on_research_finished and on_research_reversed refresh open picker live", function()
            local m = spawn("assembling-machine-2", { 12, 20 })
            on_opened({ player_index = player.index, entity = m })
            local s = state.get_state(player)
            s.search = "gear"
            s.search_open = true
            assert.is_nil(gui.get_panel(player)["rh-body"]["rh-quality-row"])

            local tech = player.force.technologies["quality-module"]
            tech.researched = true
            assert.is_not_nil(gui.get_panel(player)["rh-body"]["rh-quality-row"])
            assert.are_equal("gear", s.search)

            s.quality = "uncommon"
            tech.researched = false
            assert.is_nil(gui.get_panel(player)["rh-body"]["rh-quality-row"])
            assert.are_equal("normal", s.quality)
        end)
    end

    test("on_player_controller_changed closes open picker on switch to spectator", function()
        local m = spawn("assembling-machine-1", { 16, 20 })
        on_opened({ player_index = player.index, entity = m })
        assert.is_not_nil(gui.get_panel(player))

        player.set_controller { type = defines.controllers.spectator }
        on_controller_changed({ player_index = player.index, old_type = orig_ctrl })
        assert.is_nil(gui.get_panel(player))
        assert.is_false(state.get_state(player).window_open)
    end)

    test("script_raised_built filter ignores belts and rebinds built machine preserving search", function()
        local ghost = spawn_ghost("assembling-machine-1", { 20, 20 })
        on_opened({ player_index = player.index, entity = ghost })
        local s = state.get_state(player)
        s.search = "gear"
        s.search_open = true
        gui.get_panel(player).location = { 150, 250 }

        -- Non-machine entity should be filtered out and not affect bound ghost.
        local belt = spawn("transport-belt", { 24, 20 })
        script.raise_event(defines.events.script_raised_built, { entity = belt })
        assert.are_equal(ghost, s.entity)

        -- Replace ghost with built machine: rebinds and keeps search & location.
        ghost.destroy()
        local built = spawn("assembling-machine-1", { 20, 20 })
        script.raise_event(defines.events.script_raised_built, { entity = built })
        assert.are_equal(built, s.entity)
        assert.are_equal("gear", s.search)
        assert.is_true(s.search_open)
        assert.are_equal(150, gui.get_panel(player).location.x)
        assert.are_equal(250, gui.get_panel(player).location.y)
    end)

    test("on_tick closes detached picker automatically when bound machine dies", function()
        async(60)
        local m = spawn("assembling-machine-1", { 8, 24 })
        on_opened({ player_index = player.index, entity = m })
        assert.is_not_nil(player.gui.screen["rh-window"])

        m.destroy()
        after_ticks(2, function()
            local s = state.get_state(player)
            assert.is_false(s.window_open)
            assert.is_nil(s.entity)
            assert.is_nil(player.gui.screen["rh-window"])
            done()
        end)
    end)

    test("on_tick closes detached picker when entity becomes recipe_locked", function()
        async(60)
        local m = spawn("assembling-machine-1", { 8, 28 })
        on_opened({ player_index = player.index, entity = m })
        assert.is_not_nil(player.gui.screen["rh-window"])

        m.recipe_locked = true
        after_ticks(2, function()
            local s = state.get_state(player)
            assert.is_false(s.window_open)
            assert.is_nil(player.gui.screen["rh-window"])
            done()
        end)
    end)

    test("on_tick hides and restores toggle button when recipe_locked changes", function()
        async(60)
        local pos = player.position
        local m = spawn("rh-test-custom-silo", { pos.x + 6, pos.y })
        m.set_recipe("iron-gear-wheel")
        player.opened = m
        assert.are_equal(m, player.opened)
        assert.are_equal(defines.gui_type.entity, player.opened_gui_type)
        assert.is_not_nil(player.gui.relative["rh-toggle-button"])

        m.recipe_locked = true
        after_ticks(2, function()
            assert.is_nil(player.gui.relative["rh-toggle-button"])
            m.recipe_locked = false
            after_ticks(2, function()
                local btn = player.gui.relative["rh-toggle-button"]
                assert.is_not_nil(btn)
                assert.is_true(btn.enabled)
                done()
            end)
        end)
    end)

    test("on_player_removed clears player state entry", function()
        state.get_state(player)
        assert.is_not_nil(storage.players[player.index])
        on_removed({ player_index = player.index })
        assert.is_nil(storage.players[player.index])
    end)
end)
