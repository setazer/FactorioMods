-- All picker GUI construction: toggle button, panel (relative or detached),
-- recipe grid, group tabs and the quality row.

local machine = require("scripts.machine")
local quality = require("scripts.quality")
local state = require("scripts.state")
local get_state = state.get_state

local RECIPE_GRID_COLUMNS = 10
pcall(function() RECIPE_GRID_COLUMNS = prototypes.utility_constants.inventory_width end)
local GRID_WIDTH = RECIPE_GRID_COLUMNS * 40


-- Vanilla-style elem_value and tooltip for a choose-elem-button cell.
--- @param cell LuaGuiElement
--- @param recipe_name string
--- @param quality_name string QualityID.
--- @param use_quality boolean
local function set_cell_elem_and_tooltip(cell, recipe_name, quality_name, use_quality)
    if use_quality then
        -- "recipe-with-quality" shows the full vanilla recipe tooltip incl. quality.
        cell.elem_value = { name = recipe_name, quality = quality_name }
        cell.elem_tooltip = { type = "recipe-with-quality", name = recipe_name, quality = quality_name }
    else
        cell.elem_value = recipe_name
        cell.elem_tooltip = { type = "recipe", name = recipe_name }
    end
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

--- Whether the currently open picker panel displays a quality selector row.
--- @param player LuaPlayer
--- @return boolean
local function panel_uses_quality(player)
    local body = get_body(player)
    return body ~= nil and body["rh-quality-row"] ~= nil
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

    if not player.mod_settings["rh-show-button"].value then
        return
    end
    -- Vanilla parity: recipe_locked completely hides the change-recipe button,
    -- whereas circuit control keeps it visible but disabled so the player can
    -- see why changing the recipe is blocked.
    if state.entity and state.entity.valid and machine.is_recipe_locked(state.entity) then
        return
    end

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
    if state.entity and state.entity.valid
        and machine.is_recipe_circuit_controlled(state.entity) then
        button.enabled = false
    end
end

--- Rebuild the recipe grid inside `parent` (the scroll pane).
--- @param player LuaPlayer
--- @param parent LuaGuiElement
--- @param recipes LuaRecipe[]|nil Optional pre-fetched machine recipe list.
--- @param use_quality boolean|nil Optional quality-row flag (defaults from open panel).
local function build_grid(player, parent, recipes, use_quality)
    local state = get_state(player)
    local entity = state.entity
    if not entity or not entity.valid then return end
    local search = machine.lower(state.search or "")
    if use_quality == nil then
        use_quality = panel_uses_quality(player)
    end

    local grid = parent["rh-recipe-grid"]
    if grid then grid.clear() else return end

    local current, current_quality = entity.get_recipe()
    local current_recipe_name = current and current.name or nil
    local current_quality_name = current_quality and current_quality.name or "normal"

    -- Organize recipes like the vanilla picker: rows per subgroup inside the
    -- selected item group.
    recipes = recipes or machine.all_machine_recipes(entity, player)
    -- The table must stay tall enough for the LARGEST category (vanilla keeps
    -- the chooser height fixed), so switching groups or having no search
    -- matches does not shrink/rescale the view. Rows per group = sum over its
    -- subgroups of ceil(n / COLUMNS), matching the padding below.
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
    local min_grid_height = math.max(10, max_rows) * 40
    grid.style.minimal_height = min_grid_height

    local search_strings = (search ~= "") and machine.get_search_strings(player) or nil
    local by_subgroup = {}
    local subgroup_order = {}
    for _, recipe in ipairs(recipes) do
        if state.group == nil or recipe.group.name == state.group then
            if machine.search_matches(recipe, player, search, search_strings) then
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
        plate.add { type = "empty-widget", style = "rh_pusher_filler" }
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
    grid_table.style.minimal_height = min_grid_height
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
            -- Fluid-only recipes are always shown at "normal": fluids have
            -- no quality, so the quality badge would be meaningless there.
            local q = use_quality and machine.recipe_quality(recipe, state.quality) or "normal"
            local is_current = not surface_bad
                and current_recipe_name == recipe.name
                and current_quality_name == q
            local cell = grid_table.add {
                type = "choose-elem-button",
                name = "rh-recipe-" .. recipe.name,
                elem_type = use_quality and "recipe-with-quality" or "recipe",
                locked = true,
                tags = { action = "recipe", recipe = recipe.name, surface_bad = surface_bad },
                style = surface_bad and "red_slot_button"
                    or is_current and "yellow_slot_button"
                    or "slot_button",
            }
            set_cell_elem_and_tooltip(cell, recipe.name, q, use_quality)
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
--- @param preserve_session boolean|nil Keep search & quality across live rebuilds.
local function build_window(player, detached, preserve_session)
    local state = get_state(player)
    local anchor = get_anchor(state)
    if not anchor then return end
    local entity = state.entity
    if not entity or not entity.valid then return end

    -- Capture screen position BEFORE destroying the existing detached window.
    local old_panel = detached and player.gui.screen["rh-window"] or nil
    local old_location = old_panel and old_panel.location or nil
    local was_opened = old_panel ~= nil and player.opened == old_panel

    local available_qualities = get_available_qualities(player)
    local use_quality = #available_qualities > 1

    if preserve_session then
        state.search = state.search or ""
        state.search_open = state.search_open == true
        if not use_quality or not quality.quality_index(available_qualities, state.quality) then
            state.quality = "normal"
        end
    else
        -- Fresh open: the picker starts from Normal quality and an empty,
        -- closed search field.
        state.quality = "normal"
        state.search = ""
        state.search_open = false
    end

    if was_opened then
        -- Prevent the synchronous on_gui_closed triggered by clearing
        -- player.opened from closing state.window_open or playing a sound.
        state.rebuilding = true
        player.opened = nil
    end
    destroy_guis(player)
    state.rebuilding = nil
    state.window_open = true

    local window
    if detached then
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
    window.style.width = GRID_WIDTH + 48
    window.style.vertically_stretchable = false
    local display_resolution = player.display_resolution
    local display_scale = player.display_scale

    if display_resolution and display_scale and display_scale > 0 then
        window.style.maximal_height =
            math.max(200, math.floor(display_resolution.height / display_scale) - 72)
    end

    local proto = machine.machine_prototype(entity)
    local ok_title, title_key = pcall(function() return proto.gui_title_key end)
    local title_caption = (ok_title and title_key and title_key ~= "")
        and { title_key } or { "rh.panel-title" }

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
        caption = title_caption,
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
    local recipes = machine.all_machine_recipes(entity, player)
    local groups = {}
    local seen = {}
    for _, recipe in ipairs(recipes) do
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
    local counts = machine.group_match_counts(entity, player, state.search or "", recipes)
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
            tooltip = group.localised_name,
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
    -- Vanilla geometry: RECIPE_GRID_COLUMNS columns of 40px, scrollbar outside.
    scroll.style.width = GRID_WIDTH
    scroll.add {
        type = "flow",
        name = "rh-recipe-grid",
        direction = "vertical",
        style = "packed_vertical_flow",
    }
    build_grid(player, scroll, recipes, use_quality)

    -- Quality picker row at the bottom: vanilla subfooter_frame (dark bar,
    -- 36px) with a label and a packed row of quality buttons.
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
        -- Inline [img=info] badge in the label caption, paired with the
        -- dynamic quality-cycle-hint tooltip showing the player's keybinds.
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
            selector.add {
                type = "sprite-button",
                name = "rh-set-quality-" .. q.name,
                sprite = "quality/" .. q.name,
                tooltip = q.localised_name,
                tags = { action = "set-quality", quality = q.name },
                style = (state.quality == q.name)
                    and "rh_quality_button_selected" or "tool_button",
            }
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
            button.style = selected and "rh_quality_button_selected" or "tool_button"
        end
    end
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

--- Open or focus the search field inside an already-open picker panel.
--- @param player LuaPlayer
local function focus_search(player)
    local panel = get_panel(player)
    if not panel then return end
    local state = get_state(player)
    if not state.search_open then
        set_search_open(player, true)
        return
    end
    local title = panel["rh-title"]
    local search_box = title and title["rh-search"]
    if search_box and search_box.valid then
        search_box.focus()
        search_box.select_all()
    end
end

--- @param player LuaPlayer
local function apply_quality_change(player)
    local panel = get_panel(player)
    if not panel then return end
    local state = get_state(player)
    update_quality_row(panel, state.quality)
    pcall(function()
        player.play_sound { path = "utility/change_quality" }
    end)

    local scroll = get_scroll(player)
    local grid = scroll and scroll["rh-recipe-grid"]
    local grid_table = grid and grid["rh-recipe-table"]
    local entity = state.entity
    if not grid_table or not entity or not entity.valid then return end

    local use_quality = panel_uses_quality(player)
    local current, current_quality = entity.get_recipe()
    local current_recipe_name = current and current.name or nil
    local current_quality_name = current_quality and current_quality.name or "normal"

    -- Update cells in place instead of rebuilding the whole grid: preserves
    -- scroll offset and avoids re-scanning entity.force.recipes.
    for _, cell in ipairs(grid_table.children) do
        local tags = cell.tags
        if tags and tags.action == "recipe" then
            local recipe_name = tags.recipe --[[@as string]]
            local proto = prototypes.recipe[recipe_name]
            local q = (use_quality and proto)
                and machine.recipe_quality(proto, state.quality) or "normal"
            set_cell_elem_and_tooltip(cell, recipe_name, q, use_quality)
            if not tags.surface_bad then
                local is_current = current_recipe_name == recipe_name
                    and current_quality_name == q
                cell.style = is_current and "yellow_slot_button" or "slot_button"
            end
        end
    end
end

--- Cycle the selected quality with the mouse wheel / controls; no wrap-around.
--- @param player LuaPlayer
--- @param direction integer +1 = higher quality, -1 = lower.
local function cycle_quality(player, direction)
    local state = get_state(player)
    local qualities = get_available_qualities(player)
    if #qualities <= 1 then return end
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
    focus_search = focus_search,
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
