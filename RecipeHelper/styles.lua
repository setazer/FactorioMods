-- RecipeHelper: GUI styles (data stage).
local styles = data.raw["gui-style"].default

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

-- Invisible filler: pads the rows so next subgroups starts on new row
styles["rh_slot_filler"] = {
  type = "empty_widget_style",
  size = 40,
}

styles["rh_pusher_filler"] = {
  type = "empty_widget_style",
  horizontally_stretchable = "on"
}

styles["rh_content_frame"] = {
  type = "frame_style",
  parent = "filter_frame",
}

styles["rh_group_table"] = {
  type = "table_style",
  horizontal_spacing = 0,
  vertical_spacing = 0,
  background_graphical_set = deep_slot_background_tiling(71, 72),
}

styles["rh_tab_button"] = {
  type = "button_style",
  height = 72,
  minimal_width = 71,
  horizontally_stretchable = "on",
  --parent = "filter_group_tab",
}

styles["rh_quality_button_selected"] = {
  type = "button_style",
  parent = "yellow_slot_button",
  size = 28,
}