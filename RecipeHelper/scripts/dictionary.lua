-- The flib "search" dictionary: recipe name -> localised name, used by the
-- picker's localised-name search (scripts/machine.lua search_matches).
--
-- flib translates the dictionary asynchronously, once per language (any
-- connected player with that locale acts as the translator, batching 50
-- strings per tick) and caches it in storage.__flib.dictionary, so all
-- players of the same locale share one translation pass.

local flib_dictionary = require("__flib__.dictionary")

-- Build the search dictionary over all non-hidden recipes. Must run after
-- flib_dictionary.on_init() (which resets the flib storage) and before the
-- next tick, when flib starts translating the queued languages. Hidden
-- recipes are excluded: they can never appear in the picker, so translating
-- them would only bloat the dictionary.
local function build()
    local strings = {}
    for name, recipe in pairs(prototypes.recipe) do
        if not recipe.hidden then
            -- "?" fallback: if the localised name cannot be translated, fall
            -- back to the internal name so the key always gets a result.
            strings[name] = { "?", recipe.localised_name, name }
        end
    end
    flib_dictionary.new("search", strings)
end

return {
    build = build,
}