-- RecipeHelper: GUI styles (data stage).
-- Adds styles into the vanilla default gui-style table.
--
-- Everything else in the picker uses vanilla styles directly (frame,
-- search_popup_textfield, deep_slots_scroll_pane, filter_slot_table,
-- slot_button, yellow_slot_button, subfooter_frame,
-- player_input_horizontal_flow, tool_button, packed_vertical_flow,
-- negative_message_frame, green_button).
--
-- The styles below are the irreducible minimum: vanilla renders the chooser
-- tab row inside the engine, so its tiles are not exposed as named button
-- styles (filter_group_slot_tab is a tab_style, and tabs cannot show sprites).
--
-- Visual reference: docs/vanilla-picker-styles.md, docs/debug-screenshots/NOTES.md.

local styles = data.raw["gui-style"].default

-- Inlined core helpers (core/prototypes/style.lua has them as local functions,
-- mods cannot require them).
local default_dirt_color = {15, 7, 3, 100}
local default_glow_color = {225, 177, 106, 255}

local function default_glow(tint_value, scale_value)
  return { position = {200, 128}, corner_size = 8, tint = tint_value, scale = scale_value, draw_type = "outer" }
end

local function offset_by_2_default_glow(tint_value, scale_value)
  return {
    position = {280, 736}, corner_size = 16,
    tint = tint_value, scale = scale_value,
    top_outer_border_shift = 4, bottom_outer_border_shift = -4,
    left_outer_border_shift = 4, right_outer_border_shift = -4,
    draw_type = "outer",
  }
end

-- Per-cell deep slot tiling, like deep_slot_background_tiling(w, h):
-- the background tiles into table cells of w x h with the built-in 8px gaps.
local function deep_slot_background_tiling(width, height)
  return {
    position = {282, 17}, corner_size = 8,
    overall_tiling_horizontal_size = width - 8,
    overall_tiling_vertical_size = height - 8,
    overall_tiling_horizontal_padding = 4,
    overall_tiling_vertical_padding = 4,
    overall_tiling_horizontal_spacing = 8,
    overall_tiling_vertical_spacing = 8,
  }
end

local default_dirt = default_glow(default_dirt_color, 0.5)

-- Invisible filler: pads the last row of a subgroup to the full grid width
-- (utility_constants.inventory_width) so the next subgroup starts on a
-- fresh line, like the vanilla picker.
styles["rh_slot_filler"] = {
  type = "empty_widget_style",
  size = 40,
}

-- Content frame under the tabs: vanilla tab_content_frame is "filter_frame
-- parent + graphical_set redefined" (per the Ctrl+F6 inspector) — it draws no
-- graphics of its own; the dark margin and the inset look around the grid
-- come from the body frame and the scroll pane's own graphical_set.
-- filter_frame provides the 12px side / 8px top-bottom padding.
styles["rh_content_frame"] = {
  type = "frame_style",
  parent = "filter_frame",
}

-- Group tabs: a table so cells tile the deep slot background exactly like
-- filter_tabbed_pane.tab_container (deep_slot_background_tiling(71, 72));
-- column_count = 6 is set on the element (vanilla: up to 6 groups per row).
styles["rh_group_table"] = {
  type = "table_style",
  horizontal_spacing = 0,
  vertical_spacing = 0,
  background_graphical_set = deep_slot_background_tiling(71, 72),
}

-- Group tab, unselected: vanilla filter_group_slot_tab geometry
-- (71x72, paddings 3/4/4/4 -> exactly 64x64 icon space).
styles["rh_tab_button"] = {
  type = "button_style",
  size = {71, 72},
  left_padding = 3, right_padding = 4, top_padding = 4, bottom_padding = 4,
  default_graphical_set = { base = {position = {0, 17}, corner_size = 8}, shadow = default_dirt },
  hovered_graphical_set = {
    base = {position = {0, 17}, corner_size = 8},
    shadow = default_dirt,
    glow = offset_by_2_default_glow(default_glow_color, 0.5),
  },
  clicked_graphical_set = { base = {position = {0, 17}, corner_size = 8}, shadow = default_dirt },
  disabled_graphical_set = { base = {position = {208, 17}, corner_size = 8}, shadow = default_dirt },
  clicked_vertical_offset = 0,
}

-- Selected group tab: vanilla selected tile {363,744} + offset dirt glow.
styles["rh_tab_button_selected"] = {
  type = "button_style",
  parent = "rh_tab_button",
  default_graphical_set = {
    base = {position = {363, 744}, corner_size = 8},
    shadow = offset_by_2_default_glow(default_dirt_color, 0.5),
  },
  hovered_graphical_set = {
    base = {position = {363, 744}, corner_size = 8},
    shadow = offset_by_2_default_glow(default_dirt_color, 0.5),
  },
  clicked_graphical_set = {
    base = {position = {363, 744}, corner_size = 8},
    shadow = offset_by_2_default_glow(default_dirt_color, 0.5),
  },
}

-- Dimmed tab during search: disabled tile, grayscale icon (vanilla search dims
-- non-matching groups the same way).
styles["rh_tab_button_dimmed"] = {
  type = "button_style",
  parent = "rh_tab_button",
  draw_grayscale_picture = true,
}
