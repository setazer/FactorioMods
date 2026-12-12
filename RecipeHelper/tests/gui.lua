-- Tests for scripts/gui.lua: side toggle button, detached/relative picker
-- layout, quality row visibility, tooltips, height stability, and in-place
-- quality updates.
local gui = require("scripts.gui")
local state = require("scripts.state")
local actions = require("scripts.actions")

local surface, player, orig_ctrl, orig_char

before_all(function()
    surface = game.surfaces[1]
    player = game.players[1]
    orig_ctrl = player.controller_type
    orig_char = player.character
end)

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
    player.mod_settings["rh-show-button"] = { value = true }
    if player.force.technologies["quality-module"] then
        player.force.technologies["quality-module"].researched = false
    end
    for _, entity in ipairs(created) do
        if entity.valid then entity.destroy() end
    end
    created = {}
    storage.players[player.index] = nil
end)

describe("gui.build_side_window_button", function()
    test("respects rh-show-button setting", function()
        local m = spawn("assembling-machine-1", { 8, 8 })
        local s = state.get_state(player)
        state.bind_entity(s, m)

        player.mod_settings["rh-show-button"] = { value = false }
        gui.build_side_window_button(player)
        assert.is_nil(player.gui.relative["rh-toggle-button"])

        player.mod_settings["rh-show-button"] = { value = true }
        gui.build_side_window_button(player)
        local btn = player.gui.relative["rh-toggle-button"]
        assert.is_not_nil(btn)
        assert.is_true(btn.enabled)
    end)

    test("hides toggle button when recipe_locked and disables it when circuit-controlled", function()
        local m = spawn("assembling-machine-1", { 10, 8 })
        local s = state.get_state(player)
        state.bind_entity(s, m)

        m.recipe_locked = true
        gui.build_side_window_button(player)
        assert.is_nil(player.gui.relative["rh-toggle-button"])

        m.recipe_locked = false
        connect_constant_combinator(m)
        m.get_control_behavior().circuit_set_recipe = true
        gui.build_side_window_button(player)
        local btn = player.gui.relative["rh-toggle-button"]
        assert.is_not_nil(btn)
        assert.is_false(btn.enabled)
    end)
end)

describe("gui.build_window", function()
    test("scales width from inventory_width and uses gui_title_key", function()
        local cols = prototypes.utility_constants.inventory_width or 10
        local expected_grid_w = cols * 40
        local m = spawn("assembling-machine-1", { 8, 12 })
        local s = state.get_state(player)
        state.bind_entity(s, m)

        gui.open_detached_picker(player)
        local panel = gui.get_panel(player)
        assert.is_not_nil(panel)
        assert.are_equal(expected_grid_w + 48, panel.style.minimal_width)
        assert.are_equal(expected_grid_w, gui.get_scroll(player).style.minimal_width)
        assert.are_same({ "rh.panel-title" }, panel["rh-title"].children[1].caption)

        -- Custom rocket silo with gui_title_key = "rh.open-picker" (2.1+ runtime
        -- exposes LuaEntityPrototype.gui_title_key; 2.0 falls back to default).
        local silo = spawn("rh-test-custom-silo", { 20, 12 })
        state.bind_entity(s, silo)
        gui.open_detached_picker(player)
        local silo_panel = gui.get_panel(player)
        local has_gui_title_key = pcall(function() return silo.prototype.gui_title_key end)
        assert.are_same(
            has_gui_title_key and { "rh.open-picker" } or { "rh.panel-title" },
            silo_panel["rh-title"].children[1].caption)
    end)

    test("uses prototype localised_name for group tab tooltips", function()
        local m = spawn("assembling-machine-1", { 8, 16 })
        local s = state.get_state(player)
        state.bind_entity(s, m)
        gui.open_detached_picker(player)

        local tabs = gui.get_tabs(player)
        local first_tab = tabs.children[1]
        assert.is_not_nil(first_tab)
        local group_name = first_tab.tags.group
        assert.are_same(prototypes.item_group[group_name].localised_name, first_tab.tooltip)
    end)

    test("hides quality row in editor when no extra qualities exist (base-only)", function()
        local m = spawn("assembling-machine-1", { 8, 20 })
        local s = state.get_state(player)
        state.bind_entity(s, m)
        player.set_controller { type = defines.controllers.editor }

        gui.open_detached_picker(player)
        local panel = gui.get_panel(player)
        local normal_hidden = prototypes.quality["normal"] and prototypes.quality["normal"].hidden
        if normal_hidden then
            assert.is_nil(panel["rh-body"]["rh-quality-row"])
            local tbl = gui.get_scroll(player)["rh-recipe-grid"]["rh-recipe-table"]
            local first_cell = tbl.children[1]
            assert.are_equal("recipe", first_cell.elem_type)
            assert.are_equal(first_cell.tags.recipe, first_cell.elem_value)
        else
            assert.is_not_nil(panel["rh-body"]["rh-quality-row"])
            local tbl = gui.get_scroll(player)["rh-recipe-grid"]["rh-recipe-table"]
            local first_cell = tbl.children[1]
            assert.are_equal("recipe-with-quality", first_cell.elem_type)
        end
    end)

    test("preserves location and session across detached rebuild", function()
        local m = spawn("assembling-machine-1", { 8, 24 })
        local s = state.get_state(player)
        state.bind_entity(s, m)

        gui.open_detached_picker(player)
        local panel = gui.get_panel(player)
        panel.location = { 123, 234 }
        gui.focus_search(player)
        s.search = "gear"

        -- Locked quality should reset to normal when quality isn't unlocked.
        s.quality = "legendary"
        gui.build_window(player, true, true)
        local rebuilt = gui.get_panel(player)
        assert.are_equal(123, rebuilt.location.x)
        assert.are_equal(234, rebuilt.location.y)
        assert.are_equal("gear", s.search)
        assert.is_true(s.search_open)
        assert.are_equal("normal", s.quality)
    end)

    test("keeps minimal_height stable when search yields Nothing found", function()
        local m = spawn("assembling-machine-1", { 8, 28 })
        local s = state.get_state(player)
        state.bind_entity(s, m)

        gui.open_detached_picker(player)
        local grid = gui.get_scroll(player)["rh-recipe-grid"]
        local normal_min_h = grid.style.minimal_height
        assert.is_true(normal_min_h >= 400)

        s.search = "zzz-definitely-no-match"
        gui.build_grid(player, gui.get_scroll(player))
        assert.is_not_nil(grid["rh-not-found"])
        assert.are_equal(normal_min_h, grid.style.minimal_height)
    end)

    if prototypes.technology["quality-module"] then
        test("highlights recipe only when both name and quality match, and updates cells in place", function()
            local tech = player.force.technologies["quality-module"]
            tech.researched = true
            local m = spawn("assembling-machine-2", { 12, 8 })
            m.set_recipe("iron-gear-wheel", "uncommon")
            local s = state.get_state(player)
            state.bind_entity(s, m)

            gui.open_detached_picker(player)
            local panel = gui.get_panel(player)
            local selector = panel["rh-body"]["rh-quality-row"]["rh-quality-inner"]["rh-quality-selector"]
            assert.are_equal("rh_quality_button_selected", selector["rh-set-quality-normal"].style.name)
            assert.are_same(prototypes.quality["normal"].localised_name,
                selector["rh-set-quality-normal"].tooltip)

            actions.select_group(player, prototypes.recipe["iron-gear-wheel"].group.name)
            local table_before = gui.get_scroll(player)["rh-recipe-grid"]["rh-recipe-table"]
            local gear_cell = table_before["rh-recipe-iron-gear-wheel"]
            assert.are_equal("slot_button", gear_cell.style.name)

            -- Cycle up to uncommon: updates in place without destroying table,
            -- switches quality button style, and highlights matching recipe+quality yellow.
            gui.cycle_quality(player, 1)
            local table_after = gui.get_scroll(player)["rh-recipe-grid"]["rh-recipe-table"]
            assert.are_equal(table_before, table_after)
            assert.are_equal("uncommon", s.quality)
            assert.are_equal("rh_quality_button_selected", selector["rh-set-quality-uncommon"].style.name)
            assert.are_equal("tool_button", selector["rh-set-quality-normal"].style.name)
            assert.are_equal("uncommon", gear_cell.elem_value.quality)
            assert.are_equal("yellow_slot_button", gear_cell.style.name)

            -- Clamps at top unlocked quality ("rare") and bottom ("normal") without wrapping.
            gui.cycle_quality(player, 1)
            assert.are_equal("rare", s.quality)
            assert.are_equal("slot_button", gear_cell.style.name)
            gui.cycle_quality(player, 1)
            assert.are_equal("rare", s.quality)
            gui.cycle_quality(player, -1)
            gui.cycle_quality(player, -1)
            assert.are_equal("normal", s.quality)
            gui.cycle_quality(player, -1)
            assert.are_equal("normal", s.quality)
        end)
    end

    if script.feature_flags["space_travel"] then
        test("marks unmet surface condition recipes with red_slot_button", function()
            local m = spawn("assembling-machine-1", { 12, 16 })
            local s = state.get_state(player)
            state.bind_entity(s, m)

            gui.open_detached_picker(player)
            actions.select_group(player, prototypes.recipe["rh-test-pipe"].group.name)
            local tbl = gui.get_scroll(player)["rh-recipe-grid"]["rh-recipe-table"]
            local cell = tbl["rh-recipe-rh-test-pipe"]
            assert.is_not_nil(cell)
            assert.are_equal("red_slot_button", cell.style.name)
            assert.is_true(cell.tags.surface_bad)
        end)
    end
end)

describe("gui.focus_search", function()
    test("opens search when closed and keeps existing text when already open", function()
        local m = spawn("assembling-machine-1", { 8, 32 })
        local s = state.get_state(player)
        state.bind_entity(s, m)

        gui.open_detached_picker(player)
        assert.is_false(s.search_open)
        gui.focus_search(player)
        assert.is_true(s.search_open)

        local search_box = gui.get_panel(player)["rh-title"]["rh-search"]
        assert.is_true(search_box.visible)
        search_box.text = "iron"
        s.search = "iron"

        gui.focus_search(player)
        assert.are_equal("iron", search_box.text)
        assert.are_equal("iron", s.search)
    end)
end)
