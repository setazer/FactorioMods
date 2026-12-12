-- GUI click actions for the picker: the bodies of the on_gui_click handler
-- (and the per-action branches), factored out so tests can exercise them
-- directly -- real mouse clicks cannot be simulated in headless FactorioTest
-- runs. handle_action takes the tag table exactly as the event handler
-- receives it; the individual actions take plain values extracted from tags.

local machine = require("scripts.machine")
local quality = require("scripts.quality")
local state = require("scripts.state")
local gui = require("scripts.gui")

-- Frequently used module functions, kept as locals: action code can use its
-- own "state" local without shadowing these.
local get_state = state.get_state
local resolve_entity = state.resolve_entity

local actions = {}

--- action: "close" (the X button).
--- @param player LuaPlayer
function actions.close(player)
    local state = get_state(player)
    local panel = gui.get_panel(player)
    if panel and player.opened == panel then
        -- Detached window: hand the close to the engine so on_gui_closed
        -- performs the cleanup (X behaves like vanilla Esc/E).
        player.opened = nil
    else
        state.window_open = false
        gui.destroy_guis(player)
        if state.entity and state.entity.valid and player.opened == state.entity then
            gui.build_side_window_button(player)
        else
            state.entity = nil
            state.entity_signature = nil
        end
    end
end

--- action: "toggle" (the side-window button).
--- @param player LuaPlayer
function actions.toggle(player)
    -- Circuit-controlled or recipe-locked machines have the picker blocked,
    -- like the vanilla change-recipe button (also covers a stale enabled
    -- button when the lock changed while the button was already on screen).
    local entity = resolve_entity(player)
    if entity
        and machine.can_player_edit_recipe(player, entity)
        and not machine.is_recipe_change_blocked(entity) then
        gui.toggle_panel(player)
    end
end

--- action: "search-toggle" (the header search button).
--- @param player LuaPlayer
function actions.search_toggle(player)
    local state = get_state(player)
    -- Vanilla-style header search: toggling off also clears the query.
    -- No panel rebuild: the (always created, hidden) field just becomes
    -- visible / hidden in place, like the vanilla popup.
    gui.set_search_open(player, not state.search_open)
end

--- action: "group" (a recipe category tab). `group` is tags.group.
--- @param player LuaPlayer
--- @param group string Item group name.
function actions.select_group(player, group)
    local state = get_state(player)
    local entity = state.entity
    if not entity or not entity.valid then
        if gui.get_panel(player) then
            actions.close(player)
        end
        return
    end
    state.group = group
    -- Remember the selection per machine type (vanilla behavior).
    state.groups = state.groups or {}
    state.groups[machine.machine_key(entity)] = group
    local panel = gui.get_panel(player)
    local tabs = panel and gui.get_tabs(player)
    if tabs then
        local scroll = gui.get_scroll(player)
        if scroll then
            local recipes = machine.all_machine_recipes(entity, player)
            local search = state.search or ""
            -- Re-render tab highlight + grid.
            gui.update_tab_states(tabs, state,
                machine.group_match_counts(entity, player, search, recipes),
                search ~= "")
            gui.build_grid(player, scroll, recipes)
            -- Fresh category = grid starts from the top (vanilla picker
            -- behavior); without this the pane keeps the old offset.
            scroll.scroll_to_top()
        end
    end
end

--- action: "set-quality" (a quality row button). `quality_name` is tags.quality.
--- @param player LuaPlayer
--- @param quality_name string QualityID.
function actions.set_quality(player, quality_name)
    local state = get_state(player)
    -- Buttons only exist for available qualities; the guard is defensive
    -- (stale tags, scripted clicks).
    local available = quality.available_qualities(
        player.force,
        player.controller_type == defines.controllers.editor)
    if quality.quality_index(available, quality_name) then
        state.quality = quality_name
        gui.apply_quality_change(player)
    end
end

--- action: "recipe" (a recipe cell in the grid). `recipe_name` is tags.recipe.
--- @param player LuaPlayer
--- @param recipe_name string Recipe prototype name.
function actions.pick_recipe(player, recipe_name)
    local state = get_state(player)
    local entity = state.entity
    if not entity or not entity.valid then
        if gui.is_detached(player) then
            state.window_open = false
            gui.destroy_guis(player)
            state.entity = nil
            state.entity_signature = nil
        end
        return
    end
    local proto = prototypes.recipe[recipe_name]
    if not proto
        or not machine.can_player_edit_recipe(player, entity)
        or machine.is_recipe_change_blocked(entity) then
        return
    end

    -- Surface conditions (base-game feature; the vanilla recipes with
    -- conditions live in the space-age mod): the engine silently
    -- refuses to craft such a recipe while still accepting set_recipe,
    -- so the guard lives here, like in the vanilla picker: error sound +
    -- flying text with the reason, no recipe change.
    local unmet, value =
        machine.unmet_surface_condition(entity.surface, proto)
    if unmet then
        -- "utility/cannot_build": vanilla scripts use slash notation
        -- ("utility/research_completed"); the dot form raises
        -- "Unknown sound". Headless clients have no sounds at all, so a
        -- failed play must never block the picker -> pcall.
        pcall(function()
            player.play_sound { path = "utility/cannot_build" }
        end)
        player.create_local_flying_text {
            -- At the cursor: vanilla picker feedback floats up from the
            -- mouse position, above the GUI windows.
            create_at_cursor = true,
            text = {
                "",
                { "bad-surface-condition-recipe", proto.localised_name },
                " ",
                machine.surface_condition_fail_text(unmet, value),
            },
        }
        return
    end
    local available = quality.available_qualities(
        player.force,
        player.controller_type == defines.controllers.editor)
    -- A quality picked before it got locked (or from an older save)
    -- falls back to "normal".
    local selected = quality.quality_index(available, state.quality)
        and state.quality or "normal"
    -- Fluid-only / can_set_quality=false recipes always get "normal".
    local q = machine.recipe_quality(proto, selected)
    machine.apply_recipe(player, entity, recipe_name, q)
    state.had_recipe = true

    -- If the picker was detached (empty-machine flow), switch back to the
    -- normal mode: destroy the screen window and open the machine window;
    -- on_gui_opened rebuilds the panel next to it.
    if player.gui.screen["rh-window"] then
        -- Vanilla does not play the window-close sound on a recipe pick:
        -- suppress the close triggered by switching player.opened.
        state.suppress_close_sound = true
        player.opened = entity
        return
    end
    state.window_open = false
    gui.build_side_window_button(player)
end

--- Dispatch an on_gui_click event to its action via the element tags.
--- @param player LuaPlayer
--- @param tags table Element tags (event.element.tags or {}).
function actions.handle_action(player, tags)
    local action = tags.action
    if action == "close" then
        actions.close(player)
    elseif action == "toggle" then
        actions.toggle(player)
    elseif action == "search-toggle" then
        actions.search_toggle(player)
    elseif action == "group" then
        actions.select_group(player, tags.group)
    elseif action == "set-quality" then
        actions.set_quality(player, tags.quality)
    elseif action == "recipe" then
        actions.pick_recipe(player, tags.recipe)
    end
end

return actions
