-- All picker GUI construction: toggle button, panel (relative or detached),
-- recipe grid, group tabs and the quality row.

local machine = require("scripts.machine")
local quality = require("scripts.quality")
local state = require("scripts.state")
local get_state = state.get_state

local RECIPE_GRID_COLUMNS = 10
pcall(function() RECIPE_GRID_COLUMNS = prototypes.utility_constants.inventory_width end)


-- Vanilla-style tooltip for a choose-elem-button cell.
--- @param cell LuaGuiElement
--- @param recipe_name string
--- @param quality_name string QualityID.
local function set_cell_tooltip(cell, recipe_name, quality_name)
    -- "recipe-with-quality" shows the full vanilla recipe tooltip incl. quality.
    cell.elem_tooltip = { type = "recipe-with-quality", name = recipe_name, quality = quality_name }
end

-- Shared tab styling: dim groups without search matches, highlight selected.
-- counts may be nil/empty when not searching.
--- @param tabs LuaGuiElement
--- @param state RhPlayerState
--- @param counts table<string, integer>|nil Item group name -> match count.
--- @param searching boolean
local function update_tab_states(tabs, state, counts, searching)
    for _, tab in ipairs(tabs.children) do
        if tab.tags and tab.tags.action == "group" then
            local has_matches = not searching or (counts and counts[tab.tags.group]) ~= nil
            tab.enabled = true
            tab.toggled = false
            if searching and not has_matches then
                tab.enabled = false
            elseif tab.tags.group == state.group then
                tab.toggled = true
            else
                tab.toggled = false
            end
        end
    end
end

-- Available qualities for this player: everything in the editor, otherwise
-- only what the force has unlocked.
--- @param player LuaPlayer
--- @return LuaQualityPrototype[]
local function get_available_qualities(player)
    -- player.force is typed string|integer|LuaForce in the stubs; at runtime
    -- for a connected player it is always the LuaForce.
    local force = player.force --[[@as LuaForce]]
    return quality.available_qualities(
        force,
        player.controller_type == defines.controllers.editor)
end

--- @param player LuaPlayer
--- The engine plays the machine-window sounds only for built-in GUIs;
--- scripted GUIs get none, so play the vanilla window-close sound manually
--- where we close the picker ourselves (Esc/E arrives via on_gui_closed).
--- pcall: headless clients have no sound files loaded.
--- @param player LuaPlayer
local function play_close_sound(player)
    pcall(function()
        player.play_sound { path = "utility/machine_gui_close" }
    end)
end

local function destroy_guis(player)
    local relative = player.gui.relative
    local button = relative["rh-toggle-button"]
    if button then button.destroy() end
    local panel = relative["rh-window"]
    if panel then panel.destroy() end
    local screen_panel = player.gui.screen["rh-window"]
    if screen_panel then screen_panel.destroy() end
end


--- @param player LuaPlayer
--- @return boolean
local function is_detached(player)
    return player.gui.screen["rh-window"] ~= nil
end

--- @param state RhPlayerState
--- @return GuiAnchor|nil
local function get_anchor(state)
    local entity = state.entity
    if not entity or not entity.valid then return nil end
    local gui_type = machine.machine_gui_type(entity)
    if not gui_type then return nil end
    return {
        gui = gui_type,
        position = defines.relative_gui_position.right,
    }
end

--- @param player LuaPlayer
local function build_side_window_button(player)
    local state = get_state(player)
    local anchor = get_anchor(state)
    if not anchor then return end
    destroy_guis(player)

    if player.mod_settings["rh-show-button"].value then
        local button = player.gui.relative.add {
            type = "sprite-button",
            name = "rh-toggle-button",
            sprite = "utility/change_recipe",
            tooltip = { "rh.open-picker" },
            tags = { action = "toggle" },
            anchor = anchor,
            style = "green_button",
        }
        button.style.size = 40
        button.style.padding = 0
        -- Vanilla parity: with the recipe set from the circuit network the
        -- change-recipe button is blocked (and a blocked change with items
        -- still inside leaves the machine without a recipe until emptied).
        if state.entity and state.entity.valid
            and machine.is_recipe_circuit_controlled(state.entity) then
            button.enabled = false
        end
    end
end

--- Rebuild the recipe grid inside `parent` (the scroll pane).
--- @param player LuaPlayer
--- @param parent LuaGuiElement
local function build_grid(player, parent)
    local state = get_state(player)
    local entity = state.entity
    if not entity or not entity.valid then return end
    local search = machine.lower(state.search or "")

    local grid = parent["rh-recipe-grid"]
    if grid then grid.clear() else return end

    local current_recipe_name
    local current = entity.get_recipe()
    if current then current_recipe_name = current.name end

    -- Organize recipes like the vanilla picker: rows per subgroup inside the
    -- selected item group.
    local recipes = machine.all_machine_recipes(entity, player)
    -- The table must stay tall enough for the LARGEST category (vanilla keeps
    -- the chooser height fixed), so switching groups does not shrink/rescale
    -- the view. Rows per group = sum over its subgroups of ceil(n / COLUMNS),
    -- exactly how the padding below lays them out.
    local max_rows = 0
    do
        local per_group = {} -- group name -> subgroup name -> recipe count
        for _, recipe in ipairs(recipes) do
            local g = recipe.group.name
            local sg = recipe.subgroup.name
            local counts = per_group[g]
            if not counts then
                counts = {}
                per_group[g] = counts
            end
            counts[sg] = (counts[sg] or 0) + 1
        end
        for _, counts in pairs(per_group) do
            local rows_in_group = 0
            for _, count in pairs(counts) do
                rows_in_group = rows_in_group + math.ceil(count / RECIPE_GRID_COLUMNS)
            end
            if rows_in_group > max_rows then max_rows = rows_in_group end
        end
    end
    local by_subgroup = {}
    local subgroup_order = {}
    for _, recipe in ipairs(recipes) do
        if state.group == nil or recipe.group.name == state.group then
            if machine.search_matches(recipe, player, search) then
                local sg = recipe.subgroup.name
                if not by_subgroup[sg] then
                    by_subgroup[sg] = {}
                    subgroup_order[#subgroup_order + 1] = sg
                end
                table.insert(by_subgroup[sg], recipe)
            end
        end
    end
    table.sort(subgroup_order, function(a, b)
        return by_subgroup[a][1].subgroup.order < by_subgroup[b][1].subgroup.order
    end)

    if #subgroup_order == 0 then
        local plate = grid.add {
            type = "frame",
            name = "rh-not-found",
            direction = "horizontal",
            style = "negative_message_frame",
        }
        plate.add  { type = "empty-widget", style = "rh_pusher_filler" }
        plate.add {
            type = "label",
            name = "rh-not-found-label",
            caption = { "rh.nothing-found" },
            style = "bold_label",
        }
        plate.add { type = "empty-widget", style = "rh_pusher_filler" }
        plate.style.horizontally_stretchable = true
        return
    end

    -- Per-subgroup rows in ONE shared table (vanilla approach): subgroup
    -- changes pad the current row to the full width with invisible fillers,
    -- so the next subgroup starts on a fresh line.
    local grid_table = grid.add {
        type = "table",
        name = "rh-recipe-table",
        column_count = RECIPE_GRID_COLUMNS,
        style = "filter_slot_table",
    }
    -- Tallest category determines the height, so the grid area (and its
    -- scrollbar) does not jump when switching groups or searching.
    grid_table.style.minimal_height = math.max(10, max_rows) * 40
    local column = 0
    for _, sg in ipairs(subgroup_order) do
        local recipes_in_sg = by_subgroup[sg]
        table.sort(recipes_in_sg, function(a, b)
            if a.order ~= b.order then return a.order < b.order end
            return a.name < b.name
        end)
        for _, recipe in ipairs(recipes_in_sg) do
            -- Vanilla picker behavior: recipes whose surface conditions are
            -- unmet on this surface stay in the list but get the red slot
            -- style (and picking them only plays the error feedback). With
            -- surface.ignore_surface_conditions nothing is marked red.
            local surface_bad = machine.unmet_surface_condition(
                entity.surface, recipe.prototype) ~= nil
            local cell = grid_table.add {
                type = "choose-elem-button",
                name = "rh-recipe-" .. recipe.name,
                elem_type = "recipe-with-quality",
                locked = true,
                tags = { action = "recipe", recipe = recipe.name },
                style = surface_bad and "red_slot_button"
                    or (current_recipe_name == recipe.name)
                    and "yellow_slot_button" or "slot_button",
            }
            -- Fluid-only recipes are always shown at "normal": fluids have
            -- no quality, so the quality badge would be meaningless there.
            local q = machine.recipe_quality(recipe, state.quality)
            cell.elem_value = { name = recipe.name, quality = q }
            set_cell_tooltip(cell, recipe.name, q)
            column = column + 1
        end
        -- Pad to the end of the row so the next subgroup starts on a new line.
        if column % RECIPE_GRID_COLUMNS ~= 0 then
            repeat
                grid_table.add { type = "empty-widget", style = "rh_slot_filler" }
                column = column + 1
            until column % RECIPE_GRID_COLUMNS == 0
        end
    end
end

--- @param player LuaPlayer
--- @param detached boolean
local function build_window(player, detached)
    local state = get_state(player)
    local anchor = get_anchor(state)
    if not anchor then return end
    local entity = state.entity
    if not entity or not entity.valid then return end

    -- Fresh open: the picker always starts from Normal quality and an empty,
    -- closed search field (state lives only until the picker is closed;
    -- wheel/quality buttons and typing update them in place without a
    -- rebuild).
    state.quality = "normal"
    state.search = ""
    state.search_open = false
    local editor = player.controller_type == defines.controllers.editor
    local available_qualities = get_available_qualities(player)

    local use_quality = editor or #available_qualities > 1
    local window
    destroy_guis(player)
    if detached then
        -- Preserve screen position across rebuilds (e.g. search toggle):
        -- force_auto_center only on the very first open, otherwise the window
        -- jumps back to the center of the screen.
        local old_panel = player.gui.screen["rh-window"]
        local old_location = old_panel and old_panel.location or nil
        -- Independent screen window: survives closing the machine window and
        -- floats above the vanilla chooser backdrop.
        window = player.gui.screen.add {
            type = "frame",
            name = "rh-window",
            direction = "vertical",
            style = "frame",
        }
        if old_location then
            window.location = old_location
        else
            window.force_auto_center()
        end
    else
        window = player.gui.relative.add {
            type = "frame",
            name = "rh-window",
            direction = "vertical",
            anchor = anchor,
            style = "frame",
        }
    end
    window.style.width = 448
    window.style.vertically_stretchable = false
    local display_resolution = player.display_resolution
    local display_scale = player.display_scale

    if display_resolution and display_scale and display_scale > 0 then
        window.style.maximal_height =
            math.max(200, math.floor(display_resolution.height / display_scale) - 72)
    end

    -- Title bar, built like vanilla windows: frame_header_flow (spacing 8,
    -- bottom pad 4) with title label + stretching spacer, search field and
    -- action buttons on the right.
    local title_flow = window.add {
        type = "flow",
        name = "rh-title",
        direction = "horizontal",
        style = "frame_header_flow",
    }
    title_flow.add {
        type = "label",
        style = "frame_title",
        caption = { "rh.panel-title" },
    }
    local pusher = title_flow.add {
        type = "empty-widget",
        style = "draggable_space_header",
    }
    pusher.style.horizontally_stretchable = true
    pusher.style.height = 24
    if detached then
        pusher.drag_target = window
    end
    local search = title_flow.add {
        type = "textfield",
        name = "rh-search",
        text = state.search or "",
        visible = state.search_open,
        tags = { action = "search" },
        style = "search_popup_textfield",
    }
    title_flow.add {
        type = "sprite-button",
        name = "rh-search-toggle",
        sprite = "utility/search",
        hovered_sprite = "utility/search",
        clicked_sprite = "utility/search",
        style = "frame_action_button",
        toggled = state.search_open or false,
        tooltip = { "rh.search-toggle" },
        tags = { action = "search-toggle" },
    }
    title_flow.add {
        type = "sprite-button",
        name = "rh-close",
        sprite = "utility/close",
        hovered_sprite = "utility/close",
        clicked_sprite = "utility/close",
        style = "close_button",
        tags = { action = "close" },
    }

    if state.search_open then
        search.focus()
    end

    local body = window.add {
        type = "frame",
        name = "rh-body",
        direction = "vertical",
        style = "inside_deep_frame",
    }

    -- Group tabs, like the vanilla picker header: a table so the deep slot
    -- background tiles per cell (rh_group_table), up to 6 groups per row.
    local tabs = body.add {
        type = "table",
        name = "rh-group-tabs",
        column_count = 6,
        style = "rh_group_table",
    }
    local groups = {}
    local seen = {}
    for _, recipe in ipairs(machine.all_machine_recipes(entity, player)) do
        local group = recipe.group.name
        if not seen[group] then
            seen[group] = true
            groups[#groups + 1] = recipe.group
        end
    end
    table.sort(groups, function(a, b) return a.order < b.order end)
    -- Fall back to the first group when there is no remembered group or the
    -- remembered one does not exist for this machine type.
    if not state.group or not seen[state.group] then
        state.group = groups[1] and groups[1].name or nil
    end
    local counts = machine.group_match_counts(entity, player, state.search or "")
    local searching = (state.search or "") ~= ""
    -- Vanilla behavior: auto-switch to the first group with matches.
    if searching and state.group and not counts[state.group] then
        for _, group in ipairs(groups) do
            if counts[group.name] then
                state.group = group.name
                break
            end
        end
    end
    -- NOTE: button styles/enabled are set by update_tab_states below.
    for _, group in ipairs(groups) do
        tabs.add {
            type = "sprite-button",
            name = "rh-group-" .. group.name,
            sprite = "item-group/" .. group.name,
            tooltip = { "item-group-name." .. group.name },
            tags = { action = "group", group = group.name },
            style = "rh_tab_button",
        }
    end
    update_tab_states(tabs, state, counts, searching)

    -- Content frame under the tabs: vanilla tab_content_frame geometry
    -- (rh_content_frame = filter_frame padding, no own graphics). The dark
    -- margin comes from the body frame; the inset border, inner shadow and
    -- scrollbar well around the grid come from the scroll pane itself.
    local content = body.add {
        type = "frame",
        name = "rh-content",
        direction = "vertical",
        style = "rh_content_frame",
    }
    content.style.horizontally_stretchable = true

    local scroll = content.add {
        type = "scroll-pane",
        name = "rh-scroll",
        style = "deep_slots_scroll_pane",
    }
    scroll.vertical_scroll_policy = "auto"
    scroll.horizontal_scroll_policy = "never"
    -- Vanilla geometry: exactly 10 columns of 40px, scrollbar outside.
    scroll.style.width = 400
    scroll.add {
        type = "flow",
        name = "rh-recipe-grid",
        direction = "vertical",
        style = "packed_vertical_flow",
    }
    build_grid(player, scroll)

    -- Quality picker row at the bottom: vanilla subfooter_frame (dark bar,
    -- 36px) with a label and a packed row of tool_button quality buttons.
    -- Sits inside the deep body frame, at its bottom (like the vanilla
    -- subfooter at y = tabbed-pane height).
    if use_quality then
        local row = body.add {
            type = "frame",
            name = "rh-quality-row",
            direction = "horizontal",
            style = "subfooter_frame",
        }
        row.style.horizontally_stretchable = true
        local inner = row.add {
            type = "flow",
            name = "rh-quality-inner",
            direction = "horizontal",
            style = "player_input_horizontal_flow",
        }
        -- Hint tooltip on the label; the ⓘ marker is colored text in the
        -- vanilla info_label style (blue, like RecipeBook's section counts).
        -- Rich text [img=...] would render at the sprite prototype's fixed
        -- (too large) size, and a separate sprite element can't be scaled
        -- down either.
        inner.add {
            type = "label",
            caption = { "rh.quality-label-with-info" },
            tooltip = { "rh.quality-cycle-hint" },
            style = "label",
        }
        local selector = inner.add {
            type = "flow",
            name = "rh-quality-selector",
            direction = "horizontal",
            style = "packed_horizontal_flow",
        }
        for _, q in ipairs(available_qualities) do
            local button = selector.add {
                type = "sprite-button",
                name = "rh-set-quality-" .. q.name,
                sprite = "quality/" .. q.name,
                tooltip = { "quality-name." .. q.name },
                tags = { action = "set-quality", quality = q.name },
                style = (state.quality == q.name)
                    and "yellow_slot_button" or "tool_button",
            }
            if state.quality == q.name then
                -- yellow_slot_button is a 40px slot; shrink to quality size.
                button.style.size = 28
            end
        end
    end

    if detached then
        -- Vanilla-like closing: binding the window to player.opened makes the
        -- engine ask it to close (fires on_gui_closed) on Esc/E. Writing also
        -- dismisses the machine window that was open underneath.
        player.opened = window
    end
end

--- Open the detached picker in place of the vanilla chooser (the machine was
--- opened without a recipe, or the vanilla change-recipe button just cleared
--- it): rebuilds the screen window.
--- @param player LuaPlayer
local function open_detached_picker(player)
    local state = get_state(player)
    state.window_open = true
    -- build_window binds the window to player.opened (Esc/E close) and
    -- dismisses the machine window with the vanilla chooser.
    build_window(player, true)
end

--- @param player LuaPlayer
local function toggle_panel(player)
    local state = get_state(player)
    state.window_open = not state.window_open
    if state.window_open then
        -- build_window binds a detached window to player.opened (Esc/E close),
        -- which also dismisses the machine window underneath.
        state.suppress_close_sound = nil
        build_window(player, is_detached(player))
    else
        if is_detached(player) then
            -- Closing the detached window from the toggle button: play the
            -- close sound here and suppress the duplicate in on_gui_closed
            -- (destroying the opened element may raise the event too). The
            -- side panel close stays silent, like vanilla's inline panels.
            play_close_sound(player)
            state.suppress_close_sound = true
        end
        build_side_window_button(player)
    end
end

--- @param panel LuaGuiElement
--- @param selected_quality string QualityID.
local function update_quality_row(panel, selected_quality)
    local body = panel["rh-body"]
    local row = body and body["rh-quality-row"] or nil
    if not row then return end
    local inner = row["rh-quality-inner"]
    local selector = inner and inner["rh-quality-selector"]
    if not selector then return end
    for _, button in ipairs(selector.children) do
        if button.tags and button.tags.action == "set-quality" then
            local selected = (button.tags.quality == selected_quality)
            button.style = selected and "yellow_slot_button" or "tool_button"
            if selected then
                button.style.size = 28
            end
        end
    end
end

--- @param player LuaPlayer
--- @return LuaGuiElement|nil
local function get_panel(player)
    return player.gui.screen["rh-window"] or player.gui.relative["rh-window"]
end

-- Picker content (tabs, scroll, quality row) lives inside the
-- inside_deep_frame wrapper ("rh-body").
--- @param player LuaPlayer
--- @return LuaGuiElement|nil
local function get_body(player)
    local panel = get_panel(player)
    return panel and panel["rh-body"] or nil
end

--- @param player LuaPlayer
--- @return LuaGuiElement|nil
local function get_scroll(player)
    local body = get_body(player)
    return body and body["rh-content"] and body["rh-content"]["rh-scroll"] or nil
end

--- @param player LuaPlayer
--- @return LuaGuiElement|nil
local function get_tabs(player)
    local body = get_body(player)
    return body and body["rh-group-tabs"] or nil
end

-- Vanilla-like search toggle: the field already exists in the header (hidden),
-- so opening/closing it does NOT rebuild the panel — the popup just shows over
-- the header, like the vanilla chooser. Re-renders the grid/tabs when needed.
--- @param player LuaPlayer
--- @param open boolean
local function set_search_open(player, open)
    local state = get_state(player)
    state.search_open = open
    state.search = ""

    local panel = get_panel(player)
    if not panel then return end
    local title = panel["rh-title"]
    local search_box = title and title["rh-search"]
    local toggle = title and title["rh-search-toggle"]
    if toggle then
        toggle.toggled = open
    end
    if search_box then
        search_box.visible = open
        search_box.text = state.search
        if open then
            search_box.focus()
        end
    end
    -- Without a query everything matches: restore the tab highlight.
    local entity = state.entity
    if entity and entity.valid then
        local tabs = get_tabs(player)
        if tabs then
            update_tab_states(tabs, state, nil, false)
        end
    end
    local scroll = get_scroll(player)
    if scroll then
        build_grid(player, scroll)
    end
end

--- @param player LuaPlayer
local function apply_quality_change(player)
    local panel = get_panel(player)
    if not panel then return end
    update_quality_row(panel, get_state(player).quality)
    local scroll = get_scroll(player)
    if scroll then
        build_grid(player, scroll)
    end
end

--- Cycle the selected quality with the mouse wheel; no wrap-around.
--- @param player LuaPlayer
--- @param direction integer +1 = higher quality, -1 = lower.
local function cycle_quality(player, direction)
    local state = get_state(player)
    -- Wheel cycles only through qualities available to the player
    -- (all of them in the editor).
    local qualities = get_available_qualities(player)
    local index = quality.quality_index(qualities, state.quality) or 1
    -- No wrap-around: clamp at the bottom (normal) and top (highest quality).
    local new_index = index + direction
    if new_index < 1 or new_index > #qualities then return end
    state.quality = qualities[new_index].name
    apply_quality_change(player)
end

return {
    destroy_guis = destroy_guis,
    is_detached = is_detached,
    play_close_sound = play_close_sound,
    get_scroll = get_scroll,
    get_tabs = get_tabs,
    set_search_open = set_search_open,
    build_side_window_button = build_side_window_button,
    build_grid = build_grid,
    build_window = build_window,
    toggle_panel = toggle_panel,
    get_panel = get_panel,
    apply_quality_change = apply_quality_change,
    cycle_quality = cycle_quality,
    update_tab_states = update_tab_states,
    open_detached_picker = open_detached_picker,
}
