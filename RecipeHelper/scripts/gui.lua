-- All picker GUI construction: toggle button, panel (relative or detached),
-- recipe grid, group tabs and the quality row.

local constants = require("scripts.constants")
local machine = require("scripts.machine")
local quality = require("scripts.quality")
local state = require("scripts.state")

local BUTTON_NAME = constants.BUTTON_NAME
local PANEL_NAME = constants.PANEL_NAME
local SEARCH_NAME = constants.SEARCH_NAME
local GRID_NAME = constants.GRID_NAME

local get_state = state.get_state

-- Vanilla-style tooltip for a choose-elem-button cell.
local function set_cell_tooltip(cell, recipe_name, quality_name)
    -- "recipe-with-quality" shows the full vanilla recipe tooltip incl. quality.
    cell.elem_tooltip = { type = "recipe-with-quality", name = recipe_name, quality = quality_name }
end

local function destroy_guis(player)
    local relative = player.gui.relative
    local button = relative[BUTTON_NAME]
    if button then button.destroy() end
    local panel = relative[PANEL_NAME]
    if panel then panel.destroy() end
    local screen_panel = player.gui.screen[PANEL_NAME]
    if screen_panel then screen_panel.destroy() end
end

-- Detached mode: the picker lives in player.gui.screen as an independent
-- window (used when the machine has no recipe, so it can coexist with the
-- vanilla chooser which we close).
local function is_detached(player)
    -- Detached whenever our picker currently lives in the screen layer.
    return player.gui.screen[PANEL_NAME] ~= nil
end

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

local function build_button(player)
    local state = get_state(player)
    local anchor = get_anchor(state)
    if not anchor then return end
    destroy_guis(player)

    if player.mod_settings["rh-show-button"].value then
        player.gui.relative.add {
            type = "sprite-button",
            name = BUTTON_NAME,
            sprite = "utility/change_recipe",
            tooltip = { "rh.open-picker" },
            tags = { action = "toggle" },
            anchor = anchor,
            style = "rh_toggle_button",
        }
    end
end

local function build_grid(player, parent)
    local state = get_state(player)
    local entity = state.entity
    if not entity or not entity.valid then return end
    local search = string.lower(state.search or "")

    local grid = parent[GRID_NAME]
    if grid then grid.clear() else return end

    local current_recipe_name
    local current = entity.get_recipe()
    if current then current_recipe_name = current.name end

    -- Organize recipes like the vanilla picker: rows per subgroup inside the
    -- selected item group.
    local recipes = machine.all_machine_recipes(entity)
    local by_subgroup = {}
    local subgroup_order = {}
    for _, recipe in ipairs(recipes) do
        if state.group == nil or recipe.group.name == state.group then
            if search == "" or string.find(string.lower(recipe.name), search, 1, true) then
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
        grid.add {
            type = "frame",
            name = "rh-not-found",
            direction = "horizontal",
            style = "rh_not_found_plate",
        }.add {
            type = "label",
            name = "rh-not-found-label",
            caption = { "rh.nothing-found" },
            style = "rh_not_found_label",
        }
        return
    end

    -- Per-subgroup tables with a fixed column count, like Placeables does:
    -- the table element lays out the grid natively (10 columns = vanilla look).
    for _, sg in ipairs(subgroup_order) do
        local recipes_in_sg = by_subgroup[sg]
        table.sort(recipes_in_sg, function(a, b)
            if a.order ~= b.order then return a.order < b.order end
            return a.name < b.name
        end)
        local table = grid.add {
            type = "table",
            name = "rh-row-" .. sg,
            column_count = 10,
            style = "rh_recipe_table",
        }
        for _, recipe in ipairs(recipes_in_sg) do
            -- No custom tooltip: choose-elem-button shows the vanilla recipe
            -- tooltip (incl. quality) automatically.
            -- "recipe-with-quality" renders the icon composited with the quality
            -- badge, like the vanilla machine slot; locked keeps the vanilla
            -- chooser from opening, so the click stays ours.
            -- NOTE: elem_value must be set AFTER creation — in add{} it is
            -- validated against the default elem_type and gets dropped.
            local cell = table.add {
                type = "choose-elem-button",
                name = "rh-recipe-" .. recipe.name,
                elem_type = "recipe-with-quality",
                locked = true,
                tags = { action = "recipe", recipe = recipe.name },
                style = (current_recipe_name == recipe.name)
                    and "rh_recipe_button_selected" or "rh_recipe_button",
            }
            -- Fluid-only recipes are always shown at "normal": fluids have
            -- no quality, so the quality badge would be meaningless there.
            local q = machine.recipe_quality(recipe, state.quality)
            cell.elem_value = { name = recipe.name, quality = q }
            set_cell_tooltip(cell, recipe.name, q)
        end
    end
end

local function build_panel(player, detached)
    local state = get_state(player)
    local anchor = get_anchor(state)
    if not anchor then return end
    local entity = state.entity
    if not entity or not entity.valid then return end

    -- Normalize stored quality (e.g. leftover "quality-unknown" from older saves).
    local all_qualities = quality.sorted_qualities()
    if not quality.quality_index(all_qualities, state.quality) then
        state.quality = "normal"
    end

    local use_quality = quality.quality_unlocked(player.force)
    -- Without "remember quality" the picker always starts from Normal.
    local remember = player.mod_settings["rh-remember-quality"].value
    if not use_quality or not remember then
        state.quality = "normal"
    end

    local panel
    if detached then
        -- Preserve screen position across rebuilds (e.g. search toggle):
        -- force_auto_center only on the very first open, otherwise the window
        -- jumps back to the center of the screen.
        local old_panel = player.gui.screen[PANEL_NAME]
        local old_location = old_panel and old_panel.location or nil
        destroy_guis(player)
        -- Independent screen window: survives closing the machine window and
        -- floats above the vanilla chooser backdrop.
        panel = player.gui.screen.add {
            type = "frame",
            name = PANEL_NAME,
            direction = "vertical",
            style = "rh_panel",
        }
        if old_location then
            panel.location = old_location
        else
            panel.force_auto_center()
        end
    else
        destroy_guis(player)
        panel = player.gui.relative.add {
            type = "frame",
            name = PANEL_NAME,
            direction = "vertical",
            anchor = anchor,
            style = "rh_panel",
        }
    end

    -- Title bar, built like vanilla windows: frame_header_flow (spacing 8,
    -- bottom pad 4) with title label + stretching spacer, search field and
    -- action buttons on the right.
    local title_flow = panel.add {
        type = "flow",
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
        -- Screen windows can be dragged by their header.
        pusher.drag_target = panel
    end
    local search = title_flow.add {
        type = "textfield",
        name = SEARCH_NAME,
        text = state.search or "",
        visible = state.search_open or (state.search or "") ~= "",
        tags = { action = "search" },
        style = "rh_search",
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

    -- Body: vanilla wraps tabs + scroll + subfooter into inside_deep_frame
    -- (dark inset frame, tile {17,0}, padding 0) — the whole picker content
    -- sits inside it, on the filter_frame window.
    local body = panel.add {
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
    for _, recipe in ipairs(machine.all_machine_recipes(entity)) do
        local g = recipe.group.name
        if not seen[g] then
            seen[g] = true
            groups[#groups + 1] = recipe.group
        end
    end
    table.sort(groups, function(a, b) return a.order < b.order end)
    -- Fall back to the first group when there is no remembered group or the
    -- remembered one does not exist for this machine type.
    if not state.group or not seen[state.group] then
        state.group = groups[1] and groups[1].name or nil
    end
    local counts = machine.group_match_counts(entity, state.search or "")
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
    for _, group in ipairs(groups) do
        local has_matches = not searching or counts[group.name] ~= nil
        local style
        if searching and not has_matches then
            style = "rh_tab_button_dimmed"
        elseif state.group == group.name then
            style = "rh_tab_button_selected"
        else
            style = "rh_tab_button"
        end
        tabs.add {
            type = "sprite-button",
            name = "rh-group-" .. group.name,
            sprite = "item-group/" .. group.name,
            tooltip = { "item-group-name." .. group.name },
            tags = { action = "group", group = group.name },
            style = style,
            enabled = has_matches,
        }
    end

    local scroll = body.add {
        type = "scroll-pane",
        name = "rh-scroll",
        style = "rh_grid_scroll",
    }
    scroll.vertical_scroll_policy = "auto"
    scroll.horizontal_scroll_policy = "never"
    scroll.add {
        type = "flow",
        name = GRID_NAME,
        direction = "vertical",
        style = "rh_grid_flow",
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
            style = "rh_quality_row",
        }
        local inner = row.add {
            type = "flow",
            name = "rh-quality-inner",
            direction = "horizontal",
            style = "rh_quality_flow",
        }
        inner.add {
            type = "label",
            caption = { "rh.quality-label" },
            style = "label",
        }
        local selector = inner.add {
            type = "flow",
            name = "rh-quality-selector",
            direction = "horizontal",
            style = "packed_horizontal_flow",
        }
        for _, q in ipairs(quality.sorted_qualities()) do
            selector.add {
                type = "sprite-button",
                name = "rh-set-quality-" .. q.name,
                sprite = "quality/" .. q.name,
                tooltip = { "quality-name." .. q.name },
                tags = { action = "set-quality", quality = q.name },
                style = (state.quality == q.name)
                    and "rh_quality_button_selected" or "rh_quality_button",
            }
        end
    end
end

local function toggle_panel(player)
    local state = get_state(player)
    state.open = not state.open
    if state.open then
        -- Fresh open: vanilla-like, search state is not preserved.
        state.search = ""
        state.search_open = false
        local detached = is_detached(player)
        build_panel(player, detached)
        if detached and player.opened == state.entity then
            -- Machine window (and the vanilla chooser on top of it) is about
            -- to be dismissed; our screen window survives it.
            player.opened = nil
        end
    else
        build_button(player)
    end
end

local function update_quality_row(panel, selected_quality)
    local body = panel["rh-body"]
    local row = body and body["rh-quality-row"] or nil
    if not row then return end
    local inner = row["rh-quality-inner"]
    local selector = inner and inner["rh-quality-selector"]
    if not selector then return end
    for _, button in ipairs(selector.children) do
        if button.tags and button.tags.action == "set-quality" then
            button.style = (button.tags.quality == selected_quality)
                and "rh_quality_button_selected" or "rh_quality_button"
        end
    end
end

local function get_panel(player)
    return player.gui.screen[PANEL_NAME] or player.gui.relative[PANEL_NAME]
end

-- Picker content (tabs, scroll, quality row) lives inside the
-- inside_deep_frame wrapper ("rh-body").
local function get_body(player)
    local panel = get_panel(player)
    return panel and panel["rh-body"] or nil
end

local function get_scroll(player)
    local body = get_body(player)
    return body and body["rh-scroll"] or nil
end

local function get_tabs(player)
    local body = get_body(player)
    return body and body["rh-group-tabs"] or nil
end

local function apply_quality_change(player)
    local panel = get_panel(player)
    if not panel then return end
    update_quality_row(panel, get_state(player).quality)
    local scroll = get_scroll(player)
    if scroll then
        build_grid(player, scroll)
    end
end

local function cycle_quality(player, direction)
    local state = get_state(player)
    local qualities = quality.sorted_qualities()
    local index = quality.quality_index(qualities, state.quality) or 1
    -- No wrap-around: clamp at the bottom (normal) and top (highest quality).
    local new_index = index + direction
    if new_index < 1 or new_index > #qualities then return end
    state.quality = qualities[new_index].name
    apply_quality_change(player)
end

return {
    set_cell_tooltip = set_cell_tooltip,
    destroy_guis = destroy_guis,
    is_detached = is_detached,
    get_anchor = get_anchor,
    get_panel = get_panel,
    get_scroll = get_scroll,
    get_tabs = get_tabs,
    build_button = build_button,
    build_grid = build_grid,
    build_panel = build_panel,
    toggle_panel = toggle_panel,
    update_quality_row = update_quality_row,
    get_panel = get_panel,
    apply_quality_change = apply_quality_change,
    cycle_quality = cycle_quality,
}
