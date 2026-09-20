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
        gui.build_side_window_button(player)
    end
end

--- action: "toggle" (the side-window button).
--- @param player LuaPlayer
function actions.toggle(player)
    -- Circuit-controlled machines have the picker fully blocked, like the
    -- vanilla change-recipe button (also covers a stale enabled button:
    -- the lock was set while the button was already on screen).
    local entity = resolve_entity(player)
    if entity and not machine.is_recipe_circuit_controlled(entity) then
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
    state.group = group
    -- Remember the selection per machine type (vanilla behavior).
    state.groups = state.groups or {}
    local entity = state.entity
    if entity and entity.valid then
        state.groups[machine.machine_key(entity)] = group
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
    local proto = prototypes.recipe[recipe_name]
    if entity and entity.valid and proto then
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
        -- Fluid-only recipes always get "normal": fluid products have no
        -- quality, so a higher recipe quality would only make the machine
        -- consume higher-quality item ingredients for nothing.
        local q = machine.recipe_quality(proto, selected)
        -- Primitive params: positional call (set_recipe(recipe, quality)).
        -- Returns items removed from the machine (e.g. old ingredients).
        local removed = entity.set_recipe(recipe_name, q)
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
            -- Vanilla does not play the window-close sound on a recipe
            -- pick: suppress the close triggered by switching opened.
            state.suppress_close_sound = true
            player.opened = entity
            return
        end
        state.window_open = false
        gui.build_side_window_button(player)
    end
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
