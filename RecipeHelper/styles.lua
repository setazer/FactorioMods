-- RecipeHelper: GUI styles (data stage).
-- Adds styles into the vanilla default gui-style table.
--
-- Visual reference: docs/vanilla-picker-styles.md (vanilla chooser prototypes
-- from core/prototypes/style.lua). All graphical_set tiles below point into
-- __core__/graphics/gui.png with the same coordinates vanilla uses.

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
local default_shadow = default_glow({0, 0, 0, 0.35}, 0.5)

-- Toggle button near the machine window (our own affordance, green = action).
styles["rh_toggle_button"] = {
  type = "button_style",
  parent = "green_button",
  size = 40,
  padding = 0,
}

-- Window: vanilla frame (the outer window style, dark, tile {0,0},
-- padding 4/8/8/8, use_header_filler).
styles["rh_panel"] = {
  type = "frame_style",
  parent = "frame",
  width = 448,
  vertically_stretchable = "off",
}

-- Search field: vanilla search_popup_textfield width.
styles["rh_search"] = {
  type = "textbox_style",
  width = 104,
  left_margin = 4,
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
  size = {71, 72},
  left_padding = 3, right_padding = 4, top_padding = 4, bottom_padding = 4,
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
  clicked_vertical_offset = 0,
}

-- Dimmed tab during search: disabled tile, grayscale icon (vanilla search dims
-- non-matching groups the same way).
styles["rh_tab_button_dimmed"] = {
  type = "button_style",
  size = {71, 72},
  left_padding = 3, right_padding = 4, top_padding = 4, bottom_padding = 4,
  default_graphical_set = { base = {position = {208, 17}, corner_size = 8}, shadow = default_dirt },
  hovered_graphical_set = { base = {position = {208, 17}, corner_size = 8}, shadow = default_dirt },
  clicked_graphical_set = { base = {position = {208, 17}, corner_size = 8}, shadow = default_dirt },
  disabled_graphical_set = { base = {position = {208, 17}, corner_size = 8}, shadow = default_dirt },
  draw_grayscale_picture = true,
  clicked_vertical_offset = 0,
}

-- Red "Nothing found" plate: vanilla negative_message_frame (tile {403,17}
-- of gui.png) + white bold label.
styles["rh_not_found_plate"] = {
  type = "frame_style",
  parent = "negative_message_frame",
  horizontally_stretchable = "on",
  top_padding = 8,
  bottom_padding = 8,
  left_padding = 8,
  right_padding = 8,
}

styles["rh_not_found_label"] = {
  type = "label_style",
  parent = "bold_label",
  font_color = {1, 1, 1},
  horizontally_stretchable = "on",
  horizontal_align = "center",
}

-- Content area: vanilla deep_slots_scroll_pane — dark frame + per-cell deep
-- 40x40 tiling background, scrollbar outside.
-- Width 412 = 10 columns of 40px + 12px outside scrollbar (like vanilla,
-- table is exactly 400 wide); height = 5 rows of 40px slots.
styles["rh_grid_scroll"] = {
  type = "scroll_pane_style",
  parent = "deep_slots_scroll_pane",
  width = 412,
  height = 200,
  vertically_stretchable = "off",
  horizontally_stretchable = "off",
  horizontal_scroll_policy = "never",
}

-- Vertical container for subgroup rows (no extra spacing: vanilla slot_table).
styles["rh_grid_flow"] = {
  type = "vertical_flow_style",
  vertically_stretchable = "on",
  horizontally_stretchable = "on",
  vertical_spacing = 0,
}

-- One table per recipe subgroup: the table element does the grid layout
-- natively (column_count = 10), like vanilla filter_slot_table
-- (wide_as_column_count, minimal column width = slot size 40).
styles["rh_recipe_table"] = {
  type = "table_style",
  parent = "slot_table",
  wide_as_column_count = true,
  column_widths = { minimal_width = 40 },
  horizontal_spacing = 0,
  vertical_spacing = 0,
}

-- Recipe cell: vanilla RecipeSlot — slot_button geometry (40x40, padding 0,
-- draw_shadow_under_picture) with the dark "dish" tiles {0,736} row.
styles["rh_recipe_button"] = {
  type = "button_style",
  parent = "slot_button",
  size = 40,
  padding = 0,
}

-- Selected recipe: the vanilla "selected slot" look — amber dish
-- (yellow_slot_button tiles {0,656} row; vanilla comment: "selected is default").
styles["rh_recipe_button_selected"] = {
  type = "button_style",
  parent = "yellow_slot_button",
  size = 40,
  padding = 0,
  clicked_vertical_offset = 0,
}

-- Quality picker row at the bottom of the panel: vanilla subfooter_frame —
-- dark bar 36px high with a top border, bottom of the chooser window.
styles["rh_quality_row"] = {
  type = "frame_style",
  parent = "subfooter_frame",
  horizontally_stretchable = "on",
}

-- Inner flow of the subfooter: vanilla player_input_horizontal_flow
-- (minimal_height 28, spacing 8, vertically centered).
styles["rh_quality_flow"] = {
  type = "horizontal_flow_style",
  parent = "player_input_horizontal_flow",
}

-- Quality button: vanilla tool_button (28x28, padding 2 -> 24px sprite
-- inside, like the vanilla QualityGui IconButtons).
styles["rh_quality_button"] = {
  type = "button_style",
  parent = "tool_button",
  size = 28,
  clicked_vertical_offset = 0,
}

-- Selected quality: amber dish (yellow_slot_button, "selected is default"),
-- same geometry as the vanilla toggled tool_button look.
styles["rh_quality_button_selected"] = {
  type = "button_style",
  parent = "yellow_slot_button",
  size = 28,
  clicked_vertical_offset = 0,
}
