-- Shared constants: version gates, GUI type mapping and element names.

-- The game version this build targets; must match factorio_version in
-- info.json. Controls version-specific code paths (see below).
local FACTORIO_VERSION = "2.1"

-- 2.1 added LuaRecipe.categories (array); 2.0 only has the single string
-- .category. LuaObjects raise on unknown keys, so the field must not be
-- touched before the version is known.
local HAS_RECIPE_CATEGORIES = FACTORIO_VERSION == "2.1"

local BUTTON_NAME = "rh-toggle-button"
local PANEL_NAME = "rh-panel"
local SEARCH_NAME = "rh-search"
local GRID_NAME = "rh-recipe-grid"

return {
    FACTORIO_VERSION = FACTORIO_VERSION,
    HAS_RECIPE_CATEGORIES = HAS_RECIPE_CATEGORIES,
    BUTTON_NAME = BUTTON_NAME,
    PANEL_NAME = PANEL_NAME,
    SEARCH_NAME = SEARCH_NAME,
    GRID_NAME = GRID_NAME,
}
