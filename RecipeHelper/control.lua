-- RecipeHelper: control stage (event wiring).
--
-- Modules:
--   scripts/machine.lua   -- machine/recipe queries, safe recipe switching & disposal
--   scripts/quality.lua   -- quality helpers (used from actions.lua / gui.lua)
--   scripts/state.lua     -- per-player state and entity binding
--   scripts/gui.lua       -- picker GUI construction
--   scripts/actions.lua   -- on_gui_click action bodies (shared with tests)

local machine = require("scripts.machine")
local state = require("scripts.state")
local gui = require("scripts.gui")
local actions = require("scripts.actions")
local dictionary = require("scripts.dictionary")
local flib_dictionary = require("__flib__.dictionary")

-- Frequently used module functions, kept as locals: handler code below can
-- use its own "state" local without shadowing these.
local get_state = state.get_state
local bind_entity = state.bind_entity
local resolve_entity = state.resolve_entity

-- Rebuild open machine side buttons deterministically in on_init and
-- on_configuration_changed (avoids on_load mutating state on a single peer).
local function rebuild_opened_guis()
    for _, player in pairs(game.players) do
        gui.destroy_guis(player)
        local state = get_state(player)
        state.window_open = false
        state.rebuilding = nil
        local entity = player.opened
        if entity and entity.valid
            and machine.is_supported(entity)
            and machine.can_player_edit_recipe(player, entity) then
            bind_entity(state, entity)
            state.had_recipe = entity.get_recipe() ~= nil
            state.circuit_recipe = machine.is_recipe_circuit_controlled(entity)
            gui.build_side_window_button(player)
        else
            state.entity = nil
            state.entity_signature = nil
        end
    end
end

script.on_init(function()
    storage.players = {}
    -- flib first (resets its translation storage), then the dictionary:
    -- flib starts translating on the next tick.
    flib_dictionary.on_init()
    dictionary.build()
    rebuild_opened_guis()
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

    local state = get_state(player)
    local entity = event.entity
    if entity and entity.valid
        and machine.is_supported(entity)
        and machine.can_player_edit_recipe(player, entity) then
        if state.entity ~= entity then
            state.groups = state.groups or {}
            state.group = state.groups[machine.machine_key(entity)] or nil
        end
        bind_entity(state, entity)
        local has_recipe = entity.get_recipe() ~= nil
        local circuit = machine.is_recipe_circuit_controlled(entity)
        local blocked = circuit or machine.is_recipe_locked(entity)
        state.had_recipe = has_recipe
        state.circuit_recipe = circuit
        local replace = player.mod_settings["rh-replace-pickers"].value
        if state.window_open then
            -- A previous picker may still live as a detached window.
            local screen_panel = player.gui.screen["rh-window"]
            if screen_panel then
                screen_panel.destroy()
            end
            if not has_recipe and replace and not blocked then
                -- build_window also binds the window to player.opened, which
                -- dismisses the machine window in the same step.
                gui.build_window(player, true)
            else
                -- Recipe picked (or replacement disabled / machine locked):
                -- reopen with just the toggle button, not an already-expanded panel.
                state.window_open = false
                gui.destroy_guis(player)
                gui.build_side_window_button(player)
            end
        else
            gui.build_side_window_button(player)
            -- Open our picker right away when the machine has no recipe set
            -- (replaces the need to click the vanilla empty slot); blocked
            -- machines (circuit-set or recipe_locked) behave like vanilla:
            -- the plain machine interface, no picker.
            if not has_recipe and replace and not blocked then
                state.window_open = true
                gui.build_window(player, true)
            end
        end
    else
        state.window_open = false
        state.entity = nil
        state.entity_signature = nil
        gui.destroy_guis(player)
    end
end)

script.on_event(defines.events.on_gui_closed, function(event)
    local player = game.get_player(event.player_index)
    if not player then return end
    local state = get_state(player)
    if state.rebuilding then
        state.rebuilding = nil
        return
    end
    -- Keep a detached picker alive when the machine window (or the vanilla
    -- chooser on top of it) is dismissed; it is an independent window.
    if player.gui.screen["rh-window"] then
        if event.element ~= nil and event.element.valid
            and event.element.name == "rh-window" then
            -- The player closed our own window (Esc/E or the close button):
            -- destroy it and clean up; only rebuild the toggle button when
            -- the underlying machine window is still open.
            state.window_open = false
            local suppressed = state.suppress_close_sound
            state.suppress_close_sound = nil
            if not suppressed then
                gui.play_close_sound(player)
            end
            gui.destroy_guis(player)
            if state.entity and state.entity.valid and player.opened == state.entity then
                gui.build_side_window_button(player)
            elseif not suppressed then
                state.entity = nil
                state.entity_signature = nil
            end
        end
        return
    end
    state.window_open = false
    state.entity = nil
    state.entity_signature = nil
    gui.destroy_guis(player)
end)

-- Click handling lives in scripts/actions.lua, factored out so tests can
-- call the action logic directly (headless runs cannot simulate clicks).
-- Ignore right/middle clicks and Alt+clicks (reserved for Factoriopedia).
script.on_event(defines.events.on_gui_click, function(event)
    if event.button ~= defines.mouse_button_type.left or event.alt then return end
    if not event.element or not event.element.valid then return end
    local player = game.get_player(event.player_index)
    if not player then return end
    actions.handle_action(player, event.element.tags or {})
end)

-- Re-render the open picker's grid and tab dimming for the current search
-- query (shared by text input and dictionary-ready arrivals).
--- @param player LuaPlayer
local function refresh_search_results(player)
    local state = get_state(player)
    local scroll = gui.get_panel(player) and gui.get_scroll(player)
    if not scroll then return end
    local entity = state.entity
    local recipes
    if entity and entity.valid then
        recipes = machine.all_machine_recipes(entity, player)
        -- Dim/disable tabs of groups with no search matches; auto-switch if the
        -- selected group has none (vanilla behavior).
        local search = state.search or ""
        local searching = search ~= ""
        local counts = machine.group_match_counts(entity, player, search, recipes)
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
    gui.build_grid(player, scroll, recipes)
end

script.on_event(defines.events.on_gui_text_changed, function(event)
    if event.element.name ~= "rh-search" then return end
    local player = game.get_player(event.player_index)
    if not player then return end
    get_state(player).search = event.text
    refresh_search_results(player)
end)

-- Confirming search with Enter picks the recipe when there is a single match.
script.on_event(defines.events.on_gui_confirmed, function(event)
    local element = event.element
    if not element or not element.valid or element.name ~= "rh-search" then return end
    local player = game.get_player(event.player_index)
    if not player then return end
    local state = get_state(player)
    local query = machine.lower(state.search or "")
    if query == "" then return end
    local entity = state.entity
    if not entity or not entity.valid then return end
    local search_strings = machine.get_search_strings(player)
    local match
    for _, recipe in ipairs(machine.all_machine_recipes(entity, player)) do
        if machine.search_matches(recipe, player, query, search_strings) then
            if match then
                return
            end
            match = recipe
        end
    end
    if match then
        actions.pick_recipe(player, match.name)
    end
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
    if player and gui.get_panel(player) then
        gui.cycle_quality(player, 1) -- higher quality
    end
end)

script.on_event("rh-wheel-down", function(event)
    local player = game.get_player(event.player_index)
    if player and gui.get_panel(player) then
        gui.cycle_quality(player, -1) -- lower quality
    end
end)

script.on_event("rh-focus-search", function(event)
    local player = game.get_player(event.player_index)
    if player and gui.get_panel(player) then
        gui.focus_search(player)
    end
end)

script.on_event(defines.events.on_tick, function()
    -- Drives flib's per-language translation batches.
    flib_dictionary.on_tick()

    -- The vanilla recipe chooser is invisible to player.opened/opened_gui_type
    -- and fires no events (anchored select_recipe GUIs track the machine window
    -- itself, not the chooser). But clicking the vanilla change-recipe button
    -- clears the machine's recipe while its window stays open -- watch for that
    -- transition and open our picker in the chooser's place.
    for _, player in ipairs(game.connected_players) do
        local state = storage.players and storage.players[player.index]
        if state then
            -- Close a detached picker if its target entity died, became uneditable, or locked.
            if state.window_open and player.gui.screen["rh-window"] then
                local ent = state.entity
                if not ent or not ent.valid
                    or not machine.can_player_edit_recipe(player, ent)
                    or machine.is_recipe_change_blocked(ent) then
                    state.window_open = false
                    state.entity = nil
                    state.entity_signature = nil
                    gui.destroy_guis(player)
                end
            end

            if player.opened_gui_type == defines.gui_type.entity
                and resolve_entity(player)
                and player.opened == state.entity then
                local ent = state.entity
                local has_recipe = ent.get_recipe() ~= nil
                local circuit = machine.is_recipe_circuit_controlled(ent)
                local locked = machine.is_recipe_locked(ent)
                local blocked = circuit or locked

                -- Keep the toggle button and inline picker in sync with
                -- circuit lock / recipe_locked even if rh-replace-pickers is off.
                local button = player.gui.relative["rh-toggle-button"]
                if locked then
                    if button then
                        button.destroy()
                    end
                    if player.gui.relative["rh-window"] then
                        state.window_open = false
                        gui.destroy_guis(player)
                    end
                else
                    if circuit and player.gui.relative["rh-window"] then
                        state.window_open = false
                        gui.destroy_guis(player)
                        gui.build_side_window_button(player)
                        button = player.gui.relative["rh-toggle-button"]
                    elseif not button and not player.gui.relative["rh-window"]
                        and not state.window_open
                        and player.mod_settings["rh-show-button"].value
                        and machine.can_player_edit_recipe(player, ent) then
                        gui.build_side_window_button(player)
                        button = player.gui.relative["rh-toggle-button"]
                    end
                    if button and button.enabled == circuit then
                        button.enabled = not circuit
                    end
                end

                if player.mod_settings["rh-replace-pickers"].value and not blocked then
                    if not has_recipe and state.had_recipe then
                        -- The vanilla change-recipe button just cleared the recipe and
                        -- opened the vanilla chooser: replace both with our detached picker.
                        gui.open_detached_picker(player)
                    elseif not has_recipe and state.circuit_recipe and not circuit then
                        -- "Set recipe" circuit mode was just turned off on a machine
                        -- with no recipe set: vanilla opens its picker -- replace it.
                        gui.open_detached_picker(player)
                    end
                end

                state.had_recipe = has_recipe
                state.circuit_recipe = circuit
            end
        end
    end
end)

-- When a machine gets built where our bound ghost used to be, the ghost
-- dies and the game may swap the open window to the real entity without
-- firing on_gui_opened. Rebind to the built entity (same name, same tile)
-- and rebuild our GUIs so the picker keeps working.
--- @param event EventData.on_built_entity|EventData.on_robot_built_entity
---     |EventData.on_space_platform_built_entity|EventData.script_raised_built
local function on_entity_built(event)
    local built = event.entity
    if not built or not built.valid or not machine.is_supported(built) then
        return
    end
    for _, player in ipairs(game.connected_players) do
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
                    -- Re-render the open picker against the real entity, keeping
                    -- current search/quality/screen position.
                    gui.build_window(player, gui.is_detached(player), true)
                elseif player.opened == built then
                    gui.build_side_window_button(player)
                end
            end
        end
    end
end

local BUILT_FILTERS = {
    { filter = "type", type = "assembling-machine" },
    { filter = "type", type = "rocket-silo" },
}

-- Player, bot and script construction all fire these in 2.0 and 2.1
-- (there is no unified built event).
script.on_event(defines.events.on_built_entity, on_entity_built, BUILT_FILTERS)
script.on_event(defines.events.on_robot_built_entity, on_entity_built, BUILT_FILTERS)
script.on_event(defines.events.on_space_platform_built_entity, on_entity_built, BUILT_FILTERS)
script.on_event(defines.events.script_raised_built, on_entity_built, BUILT_FILTERS)

script.on_configuration_changed(function()
    -- Recipe names may have changed (mod updates): rebuild the flib storage
    -- and the dictionary; flib re-translates the queued languages.
    flib_dictionary.on_init()
    dictionary.build()
    rebuild_opened_guis()
end)

-- Keep open GUIs in sync when runtime-per-user settings change.
script.on_event(defines.events.on_runtime_mod_setting_changed, function(event)
    local setting = event.setting
    if setting ~= "rh-show-button"
        and setting ~= "rh-replace-pickers"
        and setting ~= "rh-show-parameters" then
        return
    end
    local player = event.player_index and game.get_player(event.player_index)
    if not player then return end
    local state = storage.players and storage.players[player.index]
    if not state then return end

    if setting == "rh-show-parameters" then
        if state.window_open and gui.get_panel(player)
            and state.entity and state.entity.valid then
            gui.build_window(player, gui.is_detached(player), true)
        end
        return
    end

    if state.window_open then
        local detached = player.gui.screen["rh-window"] ~= nil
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
            else
                state.entity = nil
                state.entity_signature = nil
            end
        end
    elseif setting == "rh-show-button"
        and state.entity and state.entity.valid
        and player.opened == state.entity then
        gui.build_side_window_button(player)
    end
end)

--- Refresh (or close if no longer permitted) an open picker for `player`.
--- @param player LuaPlayer
local function refresh_open_picker(player)
    local state = storage.players and storage.players[player.index]
    if not state or not state.window_open or not gui.get_panel(player) then
        return
    end
    local entity = state.entity
    if not entity or not entity.valid or not machine.can_player_edit_recipe(player, entity) then
        state.window_open = false
        state.entity = nil
        state.entity_signature = nil
        gui.destroy_guis(player)
        return
    end
    gui.build_window(player, gui.is_detached(player), true)
end

local function on_research_changed(event)
    local force = event.research and event.research.force
    if not force then return end
    for _, player in ipairs(game.connected_players) do
        if player.force == force then
            refresh_open_picker(player)
        end
    end
end

script.on_event(defines.events.on_research_finished, on_research_changed)
script.on_event(defines.events.on_research_reversed, on_research_changed)

script.on_event(defines.events.on_player_controller_changed, function(event)
    local player = game.get_player(event.player_index)
    if not player then return end
    refresh_open_picker(player)
    local state = storage.players and storage.players[player.index]
    if state and not state.window_open
        and state.entity and state.entity.valid
        and player.opened == state.entity then
        if machine.can_player_edit_recipe(player, state.entity) then
            gui.build_side_window_button(player)
        else
            gui.destroy_guis(player)
        end
    end
end)

script.on_event(defines.events.on_player_removed, function(event)
    if storage.players then
        storage.players[event.player_index] = nil
    end
end)

-- FactorioTest integration: tests only load when the factorio-test mod is
-- active, so this is inert in normal play and adds no release dependency.
-- Test files live in tests/ and are excluded from release packaging.
if script.active_mods["factorio-test"] then
    require("__factorio-test__/init")({
        "tests/machine",
        "tests/quality",
        "tests/state",
        "tests/actions",
        "tests/gui",
        "tests/control",
    }, {
        load_luassert = true,
    })
end
