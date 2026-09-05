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
local CONTENT_NAME = constants.CONTENT_NAME

local get_state = state.get_state

-- Vanilla service constant: items per row in slot tables (inventory, trash
-- slots, etc.). The whole recipe grid is ONE table like vanilla; a subgroup
-- change pads the current row with invisible fillers. Fallback 10 in case
-- the constant is missing in older 2.0 minors (unknown keys raise).
local COLUMNS = 10
pcall(function() COLUMNS = prototypes.utility_constants.inventory_width end)
-- Vanilla slot_size (style.lua, data stage only — no runtime constant).
local SLOT_SIZE = 40

-- Vanilla-style tooltip for a choose-elem-button cell.
local function set_cell_tooltip(cell, recipe_name, quality_name)
    -- "recipe-with-quality" shows the full vanilla recipe tooltip incl. quality.
    cell.elem_tooltip = { type = "recipe-with-quality", name = recipe_name, quality = quality_name }
end

-- Shared tab styling: dim groups without search matches, highlight selected.
-- counts may be nil/empty when not searching.
local function update_tab_styles(tabs, state, counts, searching)
    for _, tab in ipairs(tabs.children) do
        if tab.tags and tab.tags.action == "group" then
            local has_matches = not searching or (counts and counts[tab.tags.group]) ~= nil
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

-- Fresh open: vanilla-like, search state is not preserved and without
-- "remember quality" the picker starts from Normal.
local function reset_picker_state(player)
    local state = get_state(player)
    state.search = ""
    state.search_open = false
    -- The remembered quality survives only when "remember quality" is on AND
    -- the quality is unlocked for the force; the editor sees all qualities.
    local editor = player.controller_type == defines.controllers.editor
    local available = quality.available_qualities(player.force, editor)
    if not player.mod_settings["rh-remember-quality"].value
        or not quality.quality_index(available, state.quality) then
        state.quality = "normal"
    end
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
        local button = player.gui.relative.add {
            type = "sprite-button",
            name = BUTTON_NAME,
            sprite = "utility/change_recipe",
            tooltip = { "rh.open-picker" },
            tags = { action = "toggle" },
            anchor = anchor,
            style = "green_button",
        }
        -- 40x40 square action button (vanilla green_button is a wide bar).
        button.style.size = 40
        button.style.padding = 0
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
                rows_in_group = rows_in_group + math.ceil(count / COLUMNS)
            end
            if rows_in_group > max_rows then max_rows = rows_in_group end
        end
    end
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
        local plate = grid.add {
            type = "frame",
            name = "rh-not-found",
            direction = "horizontal",
            style = "negative_message_frame",
        }
        local label = plate.add {
            type = "label",
            name = "rh-not-found-label",
            caption = { "rh.nothing-found" },
            style = "bold_label",
        }
        label.style.horizontally_stretchable = true
        label.style.horizontal_align = "center"
        return
    end

    -- Per-subgroup rows in ONE shared table (vanilla approach): subgroup
    -- changes pad the current row to the full width with invisible fillers,
    -- so the next subgroup starts on a fresh line.
    local grid_table = grid.add {
        type = "table",
        name = "rh-recipe-table",
        column_count = COLUMNS,
        style = "filter_slot_table",
    }
    -- Tallest category determines the height, so the grid area (and its
    -- scrollbar) does not jump when switching groups or searching.
    grid_table.style.minimal_height = max_rows * SLOT_SIZE
    local column = 0
    for _, sg in ipairs(subgroup_order) do
        local recipes_in_sg = by_subgroup[sg]
        table.sort(recipes_in_sg, function(a, b)
            if a.order ~= b.order then return a.order < b.order end
            return a.name < b.name
        end)
        for _, recipe in ipairs(recipes_in_sg) do
            -- No custom tooltip: choose-elem-button shows the vanilla recipe
            -- tooltip (incl. quality) automatically.
            -- "recipe-with-quality" renders the icon composited with the quality
            -- badge, like the vanilla machine slot; locked keeps the vanilla
            -- chooser from opening, so the click stays ours.
            -- NOTE: elem_value must be set AFTER creation — in add{} it is
            -- validated against the default elem_type and gets dropped.
            local cell = grid_table.add {
                type = "choose-elem-button",
                name = "rh-recipe-" .. recipe.name,
                elem_type = "recipe-with-quality",
                locked = true,
                tags = { action = "recipe", recipe = recipe.name },
                style = (current_recipe_name == recipe.name)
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
        if column % COLUMNS ~= 0 then
            repeat
                grid_table.add { type = "empty-widget", style = "rh_slot_filler" }
                column = column + 1
            until column % COLUMNS == 0
        end
    end
end

local function build_panel(player, detached)
    local state = get_state(player)
    local anchor = get_anchor(state)
    if not anchor then return end
    local entity = state.entity
    if not entity or not entity.valid then return end

    -- Normalize stored quality (e.g. leftover "quality-unknown" from older
    -- saves, or a quality that is not unlocked for this force). Deliberately
    -- does NOT apply the "remember quality" reset here: build_panel also runs
    -- on in-place rebuilds (search toggle, entity rebinding), which must keep
    -- the picked quality. That reset happens at fresh-open sites (toggle_panel
    -- / control.lua) instead.
    local editor = player.controller_type == defines.controllers.editor
    local available_qualities = quality.available_qualities(player.force, editor)
    if not quality.quality_index(available_qualities, state.quality) then
        state.quality = "normal"
    end

    local use_quality = editor or quality.quality_unlocked(player.force)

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
            style = "frame",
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
            style = "frame",
        }
    end
    -- Vanilla chooser window is 448 logical px wide; frame style itself has
    -- no width, so set it per element.
    panel.style.width = 448
    panel.style.vertically_stretchable = false
    -- Clamp the window to the screen height like the vanilla picker: its
    -- engine wrapper squashes the window to the screen (style inspector
    -- shows maximum_vertical_squash_size) and the inner grid scrolls.
    -- Our scroll pane is vertically squashable, so a maximal height on the
    -- panel makes it absorb the difference; title/tabs/quality keep size.
    -- Styles are in logical px; display_resolution is in physical px.
    -- 36 px margin at the top AND at the bottom of the screen.
    local display_resolution = player.display_resolution
    local display_scale = player.display_scale
    if display_resolution and display_scale and display_scale > 0 then
        panel.style.maximal_height =
            math.max(200, math.floor(display_resolution.height / display_scale) - 72)
    end

    -- Title bar, built like vanilla windows: frame_header_flow (spacing 8,
    -- bottom pad 4) with title label + stretching spacer, search field and
    -- action buttons on the right.
    local title_flow = panel.add {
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
        -- Screen windows can be dragged by their header.
        pusher.drag_target = panel
    end
    local search = title_flow.add {
        type = "textfield",
        name = SEARCH_NAME,
        text = state.search or "",
        visible = state.search_open or (state.search or "") ~= "",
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
    for _, recipe in ipairs(machine.all_machine_recipes(entity, player)) do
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
    -- NOTE: button styles/enabled are set by update_tab_styles below.
    for _, group in ipairs(groups) do
        tabs.add {
            type = "sprite-button",
            name = "rh-group-" .. group.name,
            sprite = "item-group/" .. group.name,
            tooltip = { "item-group-name." .. group.name },
            tags = { action = "group", group = group.name },
        }
    end
    update_tab_styles(tabs, state, counts, searching)

    -- Content frame under the tabs: vanilla tab_content_frame geometry
    -- (rh_content_frame = filter_frame padding, no own graphics). The dark
    -- margin comes from the body frame; the inset border, inner shadow and
    -- scrollbar well around the grid come from the scroll pane itself.
    local content = body.add {
        type = "frame",
        name = CONTENT_NAME,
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
    --scroll.style.height = 600
    scroll.add {
        type = "flow",
        name = GRID_NAME,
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
            caption = { "", { "rh.quality-label" }, "  [font=default-tiny-bold][img=info_no_border][/font]" },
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
end

local function toggle_panel(player)
    local state = get_state(player)
    state.open = not state.open
    if state.open then
        reset_picker_state(player)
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
            local selected = (button.tags.quality == selected_quality)
            button.style = selected and "yellow_slot_button" or "tool_button"
            if selected then
                button.style.size = 28
            end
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
    return body and body[CONTENT_NAME] and body[CONTENT_NAME]["rh-scroll"] or nil
end

local function get_tabs(player)
    local body = get_body(player)
    return body and body["rh-group-tabs"] or nil
end

-- Vanilla-like search toggle: the field already exists in the header (hidden),
-- so opening/closing it does NOT rebuild the panel — the popup just shows over
-- the header, like the vanilla chooser. Re-renders the grid/tabs when needed.
local function set_search_open(player, open)
    local state = get_state(player)
    state.search_open = open
    if not open then
        state.search = ""
    end
    local panel = get_panel(player)
    if not panel then return end
    local title = panel["rh-title"]
    local search = title and title[SEARCH_NAME]
    local toggle = title and title["rh-search-toggle"]
    if toggle then
        toggle.toggled = open
    end
    if search then
        search.visible = open or (state.search or "") ~= ""
        if open then
            search.focus()
        end
    end
    -- Without a query everything matches: restore the tab highlight.
    local entity = state.entity
    if entity and entity.valid then
        local tabs = get_tabs(player)
        if tabs then
            update_tab_styles(tabs, state, nil, false)
        end
    end
    local scroll = get_scroll(player)
    if scroll then
        build_grid(player, scroll)
    end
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
    -- Wheel cycles only through qualities unlocked for the force
    -- (all of them in the editor).
    local qualities = quality.available_qualities(
        player.force,
        player.controller_type == defines.controllers.editor)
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
    get_scroll = get_scroll,
    get_tabs = get_tabs,
    set_search_open = set_search_open,
    build_button = build_button,
    build_grid = build_grid,
    build_panel = build_panel,
    toggle_panel = toggle_panel,
    get_panel = get_panel,
    apply_quality_change = apply_quality_change,
    cycle_quality = cycle_quality,
    update_tab_styles = update_tab_styles,
    reset_picker_state = reset_picker_state,
}
