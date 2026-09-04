-- RecipeHelper: control stage (event wiring).
-- Adds a toggle button next to any opened crafting machine GUI. The button
-- expands into a recipe picker where a single click applies the recipe,
-- optionally at a quality selected with the mouse wheel.
--
-- Modules:
--   scripts/constants.lua -- version gates, GUI type map, element names
--   scripts/machine.lua   -- machine/recipe queries
--   scripts/quality.lua   -- quality helpers
--   scripts/state.lua     -- per-player state and entity binding
--   scripts/gui.lua       -- picker GUI construction

local constants = require("scripts.constants")
local machine = require("scripts.machine")
local quality = require("scripts.quality")
local state = require("scripts.state")
local gui = require("scripts.gui")

-- Frequently used module functions, kept as locals: handler code below can
-- use its own "state" local without shadowing these.
local get_state = state.get_state
local bind_entity = state.bind_entity
local resolve_entity = state.resolve_entity

local PANEL_NAME = constants.PANEL_NAME
local SEARCH_NAME = constants.SEARCH_NAME

script.on_init(function()
    storage.players = {}
end)

-- First-tick check flag. on_load must not modify storage (CRC check), so we
-- use a plain local: control.lua is re-executed on load, on_load sets it.
local check_opened_on_first_tick = false

-- on_load can't touch the GUI; flag a first-tick rebuild instead.
script.on_load(function()
    check_opened_on_first_tick = true
end)

script.on_event(defines.events.on_gui_opened, function(event)
    local player = game.get_player(event.player_index)
    if not player then return end

    local entity = event.entity
    if entity and entity.valid and machine.machine_gui_type(entity)
        and next(machine.machine_prototype(entity).crafting_categories or {}) then
        local state = get_state(player)
        if state.entity ~= entity then
            -- Different machine: restore the group last selected for this
            -- machine type (vanilla picker remembers it per machine type).
            state.groups = state.groups or {}
            state.group = state.groups[machine.machine_key(entity)] or nil
        end
        bind_entity(state, entity)
        state.had_recipe = entity.get_recipe() ~= nil
        if state.open then
            -- A previous picker may still live as a detached window.
            local screen_panel = player.gui.screen[PANEL_NAME]
            if screen_panel then
                screen_panel.destroy()
            end
            local replace = player.mod_settings["rh-replace-pickers"].value
            if not entity.get_recipe() and replace then
                gui.build_panel(player, true)
                if player.opened == entity then
                    player.opened = nil
                end
            else
                -- Recipe picked (or replacement disabled): reopen with just
                -- the toggle button, not an already-expanded panel.
                state.open = false
                gui.destroy_guis(player)
                gui.build_button(player)
            end
        else
            gui.build_button(player)
            -- Open our picker right away when the machine has no recipe set
            -- (replaces the need to click the vanilla empty slot).
            if not entity.get_recipe()
                and player.mod_settings["rh-replace-pickers"].value then
                -- Detached screen window; then dismiss the machine window
                -- together with the vanilla chooser, leaving our picker as
                -- a separate window.
                state.open = true
                gui.build_panel(player, true)
                if player.opened == entity then
                    player.opened = nil
                end
            end
        end
    else
        gui.destroy_guis(player)
    end
end)

script.on_event(defines.events.on_gui_closed, function(event)
    local player = game.get_player(event.player_index)
    if not player then return end
    local state = get_state(player)
    -- Keep a detached picker alive when the machine window (or the vanilla
    -- chooser on top of it) is dismissed; it is an independent window.
    if player.gui.screen[PANEL_NAME] then
        if event.element ~= nil and event.element.valid
            and event.element.name == PANEL_NAME then
            -- The player closed our own window.
            state.open = false
            gui.destroy_guis(player)
        end
        return
    end
    state.open = false
    gui.destroy_guis(player)
end)

script.on_event(defines.events.on_gui_click, function(event)
    local player = game.get_player(event.player_index)
    if not player then return end
    local state = get_state(player)
    local tags = event.element.tags or {}
    local action = tags.action

    if action == "close" then
        state.open = false
        gui.destroy_guis(player)
        gui.build_button(player)
    elseif action == "toggle" then
        if resolve_entity(player) then
            gui.toggle_panel(player)
        end
    elseif action == "search-toggle" then
        -- Vanilla-style header search: toggling off also clears the query.
        -- No panel rebuild: the (always created, hidden) field just becomes
        -- visible / hidden in place, like the vanilla popup.
        gui.set_search_open(player, not (state.search_open or false))
    elseif action == "group" then
        state.group = tags.group
        -- Remember the selection per machine type (vanilla behavior).
        state.groups = state.groups or {}
        if state.entity and state.entity.valid then
            state.groups[machine.machine_key(state.entity)] = tags.group
        end
        local panel = gui.get_panel(player)
        if panel then
            local scroll = gui.get_scroll(player)
            if scroll then
                -- Re-render tab highlight.
                local tabs = gui.get_tabs(player)
                if tabs then
                    for _, tab in ipairs(tabs.children) do
                        if tab.tags and tab.tags.action == "group" then
                            tab.style = (tab.tags.group == state.group)
                                and "rh_tab_button_selected" or "rh_tab_button"
                        end
                    end
                end
                gui.build_grid(player, scroll)
            end
        end
    elseif action == "set-quality" then
        state.quality = tags.quality
        gui.apply_quality_change(player)
    elseif action == "recipe" then
        local entity = state.entity
        if entity and entity.valid and prototypes.recipe[tags.recipe] then
            local selected = quality.quality_unlocked(player.force) and state.quality or "normal"
            -- Fluid-only recipes always get "normal": fluid products have no
            -- quality, so a higher recipe quality would only make the machine
            -- consume higher-quality item ingredients for nothing.
            local q = machine.recipe_quality(prototypes.recipe[tags.recipe], selected)
            -- Primitive params: positional call (set_recipe(recipe, quality)).
            -- Returns items removed from the machine (e.g. old ingredients).
            local removed = entity.set_recipe(tags.recipe, q)
            -- If the picker was detached (empty-machine flow), switch back to
            -- the normal mode: destroy the screen window and open the machine
            -- window; on_gui_opened rebuilds the panel next to it.
            if player.gui.screen[PANEL_NAME] then
                player.gui.screen[PANEL_NAME].destroy()
                player.opened = entity
                return
            end
            -- Vanilla behavior: return removed items to the player inventory,
            -- spill whatever does not fit.
            for _, item in ipairs(removed or {}) do
                local inserted = player.insert(item)
                local left = item.count - inserted
                if left > 0 then
                    local rest = {
                        name = item.name,
                        count = left,
                        quality = item.quality or "normal",
                    }
                    player.surface.spill_item_stack {
                        position = player.position,
                        stack = rest,
                        enable_looted = true,
                        force = player.character and player.force or nil,
                        allow_belts = false,
                    }
                end
            end
            state.open = false
            gui.build_button(player)
        end
    end
end)

script.on_event(defines.events.on_gui_text_changed, function(event)
    if event.element.name ~= SEARCH_NAME then return end
    local player = game.get_player(event.player_index)
    if not player then return end
    local state = get_state(player)
    state.search = event.text
    local panel = gui.get_panel(player)
    if panel and gui.get_scroll(player) then
        -- Dim/disable tabs of groups with no search matches; auto-switch if the
        -- selected group has none (vanilla behavior).
        local entity = state.entity
        if entity and entity.valid then
            local searching = (state.search or "") ~= ""
            local counts = machine.group_match_counts(entity, state.search)
            local tabs = gui.get_tabs(player)
            if tabs then
                local current_has_matches = not searching or counts[state.group] ~= nil
                if searching and not current_has_matches then
                    for _, tab in ipairs(tabs.children) do
                        if tab.tags and tab.tags.action == "group" and counts[tab.tags.group] then
                            state.group = tab.tags.group
                            current_has_matches = true
                            break
                        end
                    end
                end
                for _, tab in ipairs(tabs.children) do
                    if tab.tags and tab.tags.action == "group" then
                        local has_matches = not searching or counts[tab.tags.group] ~= nil
                        local style
                        if searching and not has_matches then
                            style = "rh_tab_button_dimmed"
                        elseif tab.tags.group == state.group then
                            style = "rh_tab_button_selected"
                        else
                            style = "rh_tab_button"
                        end
                        tab.style = style
                        tab.enabled = has_matches
                    end
                end
            end
        end
        gui.build_grid(player, gui.get_scroll(player))
    end
end)

script.on_event("rh-wheel-up", function(event)
    local player = game.get_player(event.player_index)
    if player and get_state(player).open then
        gui.cycle_quality(player, 1) -- scroll up = higher quality
    end
end)

script.on_event("rh-wheel-down", function(event)
    local player = game.get_player(event.player_index)
    if player and get_state(player).open then
        gui.cycle_quality(player, -1) -- scroll down = lower quality
    end
end)

script.on_event(defines.events.on_tick, function()
    if check_opened_on_first_tick then
        check_opened_on_first_tick = false
        for _, player in ipairs(game.connected_players) do
            local entity = player.opened
            if entity and entity.valid and machine.machine_gui_type(entity)
                and next(machine.machine_prototype(entity).crafting_categories or {}) then
                local state = get_state(player)
                bind_entity(state, entity)
                state.open = false
                state.had_recipe = entity.get_recipe() ~= nil
                gui.build_button(player)
            end
        end
        return
    end
    -- The vanilla recipe chooser is invisible to player.opened/opened_gui_type
    -- and fires no events (anchored select_recipe GUIs track the machine window
    -- itself, not the chooser). But clicking the vanilla change-recipe button
    -- clears the machine's recipe while its window stays open -- watch for that
    -- transition and open our picker in the chooser's place.
    for _, player in ipairs(game.connected_players) do
        local state = storage.players and storage.players[player.index]
        if state and resolve_entity(player)
            and player.opened == state.entity
            and player.mod_settings["rh-replace-pickers"].value then
            local has_recipe = state.entity.get_recipe() ~= nil
            if not has_recipe and state.had_recipe then
                -- The vanilla change-recipe button just cleared the recipe and
                -- opened the vanilla chooser: replace both with our detached
                -- picker (same flow as the empty-machine case).
                state.open = true
                state.search = ""
                state.search_open = false
                if not quality.quality_unlocked(player.force)
                    or not player.mod_settings["rh-remember-quality"].value then
                    state.quality = "normal"
                end
                gui.build_panel(player, true)
                if player.opened == state.entity then
                    player.opened = nil
                end
            end
            state.had_recipe = has_recipe
        end
    end
end)

-- When a machine gets built where our bound ghost used to be, the ghost
-- dies and the game may swap the open window to the real entity without
-- firing on_gui_opened. Rebind to the built entity (same name, same tile)
-- and rebuild our GUIs so the picker keeps working.
local function on_entity_built(event)
    local built = event.entity
    if not built or not built.valid or not machine.machine_gui_type(built) then
        return
    end
    for _, player in pairs(game.players) do
        local state = storage.players and storage.players[player.index]
        if state and state.entity and not state.entity.valid
            and state.entity_signature then
            local sig = state.entity_signature
            if sig.surface == built.surface
                and sig.name == built.name
                and math.abs(sig.position.x - built.position.x) < 0.01
                and math.abs(sig.position.y - built.position.y) < 0.01 then
                bind_entity(state, built)
                state.had_recipe = built.get_recipe() ~= nil
                if state.open then
                    -- Re-render the open picker against the real entity.
                    gui.build_panel(player, gui.is_detached(player))
                elseif player.opened == built then
                    gui.build_button(player)
                end
            end
        end
    end
end

-- Player, bot and script construction all fire these in 2.0 and 2.1
-- (there is no unified on_entity_builded event).
script.on_event(defines.events.on_built_entity, on_entity_built)
script.on_event(defines.events.on_robot_built_entity, on_entity_built)
script.on_event(defines.events.on_space_platform_built_entity, on_entity_built)
script.on_event(defines.events.script_raised_built, on_entity_built)

script.on_configuration_changed(function()
    for _, player in pairs(game.players) do
        gui.destroy_guis(player)
        local state = get_state(player)
        state.open = false
    end
end)

-- Turning a setting off while a picker is open must not leave an orphan GUI.
script.on_event(defines.events.on_runtime_mod_setting_changed, function(event)
    if event.setting ~= "rh-show-button"
        and event.setting ~= "rh-replace-pickers" then
        return
    end
    for _, player in ipairs(game.connected_players) do
        local state = storage.players and storage.players[player.index]
        if state and state.open then
            local detached = player.gui.screen[PANEL_NAME] ~= nil
            -- Detached windows belong to the replacement logic, the button
            -- panel to the button setting.
            local allowed
            if detached then
                allowed = player.mod_settings["rh-replace-pickers"].value
            else
                allowed = player.mod_settings["rh-show-button"].value
            end
            if not allowed then
                state.open = false
                gui.destroy_guis(player)
                if player.opened == state.entity then
                    gui.build_button(player)
                end
            end
        end
    end
end)
