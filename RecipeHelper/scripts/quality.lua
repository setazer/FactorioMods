-- Quality-related helpers: the sorted list of qualities, indexing and the
-- per-quality tech unlock check.

-- prototypes.quality is fixed at runtime, so the sorted list is built once.
--- @type LuaQualityPrototype[]
local sorted_cache

--- Sorted (by .order) list of non-hidden quality prototypes.
--- @return LuaQualityPrototype[]
local function sorted_qualities()
    if sorted_cache then return sorted_cache end
    local list = {}
    for _, quality in pairs(prototypes.quality) do
        if not quality.hidden then
            list[#list + 1] = quality
        end
    end
    table.sort(list, function(a, b) return a.order < b.order end)
    sorted_cache = list
    return list
end

--- 1-based index of `name` in a quality list, or nil.
--- @param qualities LuaQualityPrototype[]
--- @param name string
--- @return integer|nil
local function quality_index(qualities, name)
    for i, q in ipairs(qualities) do
        if q.name == name then return i end
    end
    return nil
end

-- Probed once, like machine.recipe_categories: LuaObjects raise on unknown
-- keys, so the 2.1-only LuaForce.is_quality_unlocked must be pcall-probed.
--- @type boolean|nil
local has_is_quality_unlocked

--- Is the quality unlocked for this force? "normal" is never gated.
--- @param force LuaForce
--- @param name string QualityID
--- @return boolean
local function quality_unlocked(force, name)
    -- "normal" is always available and is not gated by any tech.
    if name == "normal" then return true end
    -- Vanilla unlocks qualities via technologies with the "unlock-quality"
    -- effect (quality-module -> uncommon/rare, epic-quality -> epic,
    -- legendary-quality -> legendary).
    if has_is_quality_unlocked == nil then
        has_is_quality_unlocked = pcall(function() return force.is_quality_unlocked end)
    end
    if has_is_quality_unlocked then
        return force.is_quality_unlocked(name)
    end
    -- Fallback for API versions without the method: scan researched techs.
    for _, tech in pairs(force.technologies) do
        if tech.researched then
            for _, effect in pairs(tech.effects or {}) do
                if effect.type == "unlock-quality" and effect.quality == name then
                    return true
                end
            end
        end
    end
    return false
end

--- Qualities shown in the quality row: all of them in the map editor
--- (research does not gate the picker there), otherwise only the qualities
--- unlocked for the force.
--- @param force LuaForce
--- @param editor boolean
--- @return LuaQualityPrototype[]
local function available_qualities(force, editor)
    local list = sorted_qualities()
    if editor then return list end
    local result = {}
    for _, q in ipairs(list) do
        if quality_unlocked(force, q.name) then
            result[#result + 1] = q
        end
    end
    return result
end

return {
    sorted_qualities = sorted_qualities,
    quality_index = quality_index,
    available_qualities = available_qualities,
}
