-- RecipeHelper: control stage (event wiring).
--
-- Modules:
--   scripts/machine.lua   -- machine/recipe queries, recipe-change disposal
--   scripts/quality.lua   -- quality helpers
--   scripts/state.lua     -- per-player state and entity binding
--   scripts/gui.lua       -- picker GUI construction

local machine = require("scripts.machine")
local quality = require("scripts.quality")
local state = require("scripts.state")
local gui = require("scripts.gui")
local dictionary = require("scripts.dictionary")
local flib_dictionary = require("__flib__.dictionary")

-- Frequently used module functions, kept as locals: handler code below can
-- use its own "state" local without shadowing these.
local get_state = state.get_state
local bind_entity = state.bind_entity
local resolve_entity = state.resolve_entity

script.on_init(function()
    storage.players = {}
    -- flib first (resets its translation storage), then the dictionary:
    -- flib starts translating on the next tick.
    flib_dictionary.on_init()
    dictionary.build()
end)

-- Flag for checking if any machine GUI is opened after loading the game
local check_opened_on_first_tick = false

-- on_load can't touch the GUI; flag a first-tick rebuild instead.
script.on_load(function()
    check_opened_on_first_tick = true
end)

script.on_event(defines.events.on_gui_opened, function(event)
    local player = game.get_player(event.player_index)
    if not player then return end

    -- player.opened = our detached window (Esc/E close binding) fires this
    -- event with element set; that is not a machine GUI open.
    local element = event.element
    if element and element.valid and element.name == "rh-window" then
        return
    end

    local entity = event.entity
    if entity and entity.valid and machine.is_supported(entity) then
        local state = get_state(player)
        if state.entity ~= entity then
            state.groups = state.groups or {}
            state.group = state.groups[machine.machine_key(entity)] or nil
        end
        bind_entity(state, entity)
        local has_recipe = entity.get_recipe() ~= nil
        state.had_recipe = has_recipe
        state.circuit_recipe = machine.is_recipe_circuit_controlled(entity)
        if state.window_open then
            -- A previous picker may still live as a detached window.
            local screen_panel = player.gui.screen["rh-window"]
            if screen_panel then
                screen_panel.destroy()
            end
            local replace = player.mod_settings["rh-replace-pickers"].value
            if not has_recipe and replace
                and not state.circuit_recipe then
                -- build_window also binds the window to player.opened, which
                -- dismisses the machine window in the same step.
                gui.build_window(player, true)
            else
                -- Recipe picked (or replacement disabled): reopen with just
                -- the toggle button, not an already-expanded panel.
                state.window_open = false
                gui.destroy_guis(player)
                gui.build_side_window_button(player)
            end
        else
            gui.build_side_window_button(player)
            -- Open our picker right away when the machine has no recipe set
            -- (replaces the need to click the vanilla empty slot); machines
            -- with the recipe controlled via circuitry behave like vanilla:
            -- the plain machine interface, no picker.
            if not has_recipe
                and player.mod_settings["rh-replace-pickers"].value
                and not machine.is_recipe_circuit_controlled(entity) then
                -- Detached screen window; binding it to player.opened (for
                -- Esc/E close) also dismisses the machine window together
                -- with the vanilla chooser.
                state.window_open = true
                gui.build_window(player, true)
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
    if player.gui.screen["rh-window"] then
        if event.element ~= nil and event.element.valid
            and event.element.name == "rh-window" then
            -- The player closed our own window (Esc/E or the close button):
            -- destroy it and leave the toggle button, like the X path.
            state.window_open = false
            gui.destroy_guis(player)
            gui.build_side_window_button(player)
        end
        return
    end
    state.window_open = false
    gui.destroy_guis(player)
end)

script.on_event(defines.events.on_gui_click, function(event)
    local player = game.get_player(event.player_index)
    if not player then return end
    local state = get_state(player)
    local tags = event.element.tags or {}
    local action = tags.action

    if action == "close" then
        local panel = gui.get_panel(player)
        if panel and player.opened == panel then
            -- Detached window: hand the close to the engine so on_gui_closed
            -- performs the cleanup (X behaves like vanilla Esc/E).
            player.opened = nil
        else
            state.window_open = false
            gui.destroy_guis(player)
            gui.build_side_window_button(player)
        end
    elseif action == "toggle" then
        -- Circuit-controlled machines have the picker fully blocked, like the
        -- vanilla change-recipe button (also covers a stale enabled button:
        -- the lock was set while the button was already on screen).
        local entity = resolve_entity(player)
        if entity and not machine.is_recipe_circuit_controlled(entity) then
            gui.toggle_panel(player)
        end
    elseif action == "search-toggle" then
        -- Vanilla-style header search: toggling off also clears the query.
        -- No panel rebuild: the (always created, hidden) field just becomes
        -- visible / hidden in place, like the vanilla popup.
        gui.set_search_open(player, not state.search_open)
    elseif action == "group" then
        state.group = tags.group
        -- Remember the selection per machine type (vanilla behavior).
        state.groups = state.groups or {}
        local entity = state.entity
        if entity and entity.valid then
            state.groups[machine.machine_key(entity)] = tags.group
        end
        local panel = gui.get_panel(player)
        local tabs = panel and gui.get_tabs(player)
        if tabs then
            local scroll = gui.get_scroll(player)
            if scroll then
                -- Re-render tab highlight + grid.
                gui.update_tab_states(tabs, state,
                    machine.group_match_counts(entity, player, state.search or ""),
                    (state.search or "") ~= "")
                gui.build_grid(player, scroll)
                -- Fresh category = grid starts from the top (vanilla picker
                -- behavior); without this the pane keeps the old offset.
                scroll.scroll_to_top()
            end
        end
    elseif action == "set-quality" then
        -- Buttons only exist for available qualities; the guard is defensive
        -- (stale tags, scripted clicks).
        local available = quality.available_qualities(
            player.force,
            player.controller_type == defines.controllers.editor)
        if quality.quality_index(available, tags.quality) then
            state.quality = tags.quality
            gui.apply_quality_change(player)
        end
    elseif action == "recipe" then
        local entity = state.entity
        if entity and entity.valid and prototypes.recipe[tags.recipe] then
            local available = quality.available_qualities(
                player.force,
                player.controller_type == defines.controllers.editor)
            -- A quality picked before it got locked (or from an older save)
            -- falls back to "normal".
            local selected = quality.quality_index(available, state.quality)
                and state.quality or "normal"
            -- Fluid-only recipes always get "normal": fluid products have no
            -- quality, so a higher recipe quality would only make the machine
            -- consume higher-quality item ingredients for nothing.
            local q = machine.recipe_quality(prototypes.recipe[tags.recipe], selected)
            -- Primitive params: positional call (set_recipe(recipe, quality)).
            -- Returns items removed from the machine (e.g. old ingredients).
            local removed = entity.set_recipe(tags.recipe, q)
            -- Vanilla GUI behavior: removed items go to the player (spill on
            -- overflow); do the disposal before any early return below.
            machine.dispose_removed_items(player, removed)
            -- If the picker was detached (empty-machine flow), switch back to
            -- the normal mode: destroy the screen window and open the machine
            -- window; on_gui_opened rebuilds the panel next to it.
            if player.gui.screen["rh-window"] then
                -- Switching from the detached picker back to the machine
                -- window: the write asks our window to close (cleanup runs in
                -- on_gui_closed); on_gui_opened rebuilds the panel next to it.
                player.opened = entity
                return
            end
            state.window_open = false
            gui.build_side_window_button(player)
        end
    end
end)

-- Re-render the open picker's grid and tab dimming for the current search
-- query (shared by text input and dictionary-ready arrivals).
--- @param player LuaPlayer
local function refresh_search_results(player)
    local state = get_state(player)
    local scroll = gui.get_panel(player) and gui.get_scroll(player)
    if not scroll then return end
    local entity = state.entity
    if entity and entity.valid then
        -- Dim/disable tabs of groups with no search matches; auto-switch if the
        -- selected group has none (vanilla behavior).
        local searching = (state.search or "") ~= ""
        local counts = machine.group_match_counts(entity, player, state.search)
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
            gui.update_tab_states(tabs, state, counts, searching)
        end
    end
    gui.build_grid(player, scroll)
end

script.on_event(defines.events.on_gui_text_changed, function(event)
    if event.element.name ~= "rh-search" then return end
    local player = game.get_player(event.player_index)
    if not player then return end
    get_state(player).search = event.text
    refresh_search_results(player)
end)

-- flib raises this per player once their language's dictionary is translated:
-- refresh an open picker with an active search so localised matches appear.
script.on_event(flib_dictionary.on_player_dictionaries_ready, function(event)
    local player = game.get_player(event.player_index)
    if not player then return end
    if (get_state(player).search or "") ~= "" then
        refresh_search_results(player)
    end
end)

script.on_event(defines.events.on_player_joined_game, flib_dictionary.on_player_joined_game)
script.on_event(defines.events.on_player_locale_changed, flib_dictionary.on_player_locale_changed)
script.on_event(defines.events.on_string_translated, flib_dictionary.on_string_translated)

script.on_event("rh-wheel-up", function(event)
    local player = game.get_player(event.player_index)
    -- state.open never existed as an assigned field; the actual "picker is
    -- visible" signal is the presence of the panel element.
    if player and gui.get_panel(player) then
        gui.cycle_quality(player, 1) -- scroll up = higher quality
    end
end)

script.on_event("rh-wheel-down", function(event)
    local player = game.get_player(event.player_index)
    if player and gui.get_panel(player) then
        gui.cycle_quality(player, -1) -- scroll down = lower quality
    end
end)

script.on_event(defines.events.on_tick, function()
    -- Drives flib's per-language translation batches.
    flib_dictionary.on_tick()

    if check_opened_on_first_tick then
        check_opened_on_first_tick = false
        for _, player in ipairs(game.connected_players) do
            local entity = player.opened
            if entity and entity.valid and machine.is_supported(entity) then
                local state = get_state(player)
                bind_entity(state, entity)
                state.window_open = false
                state.had_recipe = entity.get_recipe() ~= nil
                state.circuit_recipe = machine.is_recipe_circuit_controlled(entity)
                gui.build_side_window_button(player)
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
        -- Cheap early-outs first: with no open GUI (or replacement disabled)
        -- none of the work below can apply, so skip resolve_entity's
        -- LuaObject churn on idle ticks.
        if state and player.opened ~= nil
            and player.mod_settings["rh-replace-pickers"].value
            and resolve_entity(player)
            and player.opened == state.entity then
            local has_recipe = state.entity.get_recipe() ~= nil
            local circuit = machine.is_recipe_circuit_controlled(state.entity)
            -- Keep the toggle button in sync with the vanilla circuit lock:
            -- it may change while the machine window stays open (the button is
            -- only (re)built on GUI open). Rebuild when it went stale.
            local button = player.gui.relative["rh-toggle-button"]
            if button then
                if button.enabled == circuit then
                    button.enabled = not circuit
                end
            end
            if not has_recipe and state.had_recipe and not circuit then
                -- The vanilla change-recipe button just cleared the recipe and
                -- opened the vanilla chooser: replace both with our detached
                -- picker. Circuit-controlled machines are excluded: a "cleared"
                -- recipe there means the change is blocked by leftovers, the
                -- picker must not open.
                gui.open_detached_picker(player)
            elseif not has_recipe and state.circuit_recipe and not circuit then
                -- "Set recipe" circuit mode was just turned off on a machine
                -- with no recipe set (none was set, or the change was blocked
                -- by leftovers): vanilla opens its picker in response --
                -- replace it with ours, like the cleared-recipe case above.
                gui.open_detached_picker(player)
            end
            state.had_recipe = has_recipe
            state.circuit_recipe = circuit
        end
    end
end)

-- When a machine gets built where our bound ghost used to be, the ghost
-- dies and the game may swap the open window to the real entity without
-- firing on_gui_opened. Rebind to the built entity (same name, same tile)
-- and rebuild our GUIs so the picker keeps working.
--- Rebind the just-built machine when it replaced our bound ghost at the
--- same position (bots construct without on_gui_opened).
--- @param event EventData.on_built_entity|EventData.on_robot_built_entity
---     |EventData.script_raised_built
local function on_entity_built(event)
    local built = event.entity
    -- Same whitelist as everywhere else: supported machine type AND at least
    -- one crafting category (machines with none have nothing to pick).
    if not built or not built.valid or not machine.is_supported(built) then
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
                state.circuit_recipe = machine.is_recipe_circuit_controlled(built)
                if state.window_open then
                    -- Re-render the open picker against the real entity.
                    gui.build_window(player, gui.is_detached(player))
                elseif player.opened == built then
                    gui.build_side_window_button(player)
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
    -- Recipe names may have changed (mod updates): rebuild the flib storage
    -- and the dictionary; flib re-translates the queued languages.
    flib_dictionary.on_init()
    dictionary.build()
    for _, player in pairs(game.players) do
        gui.destroy_guis(player)
        local state = get_state(player)
        state.window_open = false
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
        if state and state.window_open then
            local detached = player.gui.screen["rh-window"] ~= nil
            -- Detached windows belong to the replacement logic, the button
            -- panel to the button setting.
            local allowed
            if detached then
                allowed = player.mod_settings["rh-replace-pickers"].value
            else
                allowed = player.mod_settings["rh-show-button"].value
            end
            if not allowed then
                state.window_open = false
                gui.destroy_guis(player)
                if player.opened == state.entity then
                    gui.build_side_window_button(player)
                end
            end
        end
    end
end)
