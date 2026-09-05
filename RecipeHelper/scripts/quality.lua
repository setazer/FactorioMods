-- Quality-related helpers: the sorted list of qualities, indexing and the
-- tech unlock check.

local function sorted_qualities()
    local list = {}
    for _, quality in pairs(prototypes.quality) do
        if not quality.hidden then
            list[#list + 1] = quality
        end
    end
    table.sort(list, function(a, b) return a.order < b.order end)
    return list
end

local function quality_index(qualities, name)
    for i, q in ipairs(qualities) do
        if q.name == name then return i end
    end
    return nil
end

local function quality_unlocked_for(force, name)
    -- "normal" is always available and is not gated by any tech.
    if name == "normal" then return true end
    -- Vanilla unlocks qualities via technologies with the "unlock-quality"
    -- effect (quality-module -> uncommon/rare, epic-quality -> epic,
    -- legendary-quality -> legendary). LuaForce.is_quality_unlocked also
    -- covers scripted unlocks (LuaForce.unlock_quality); the fallback below
    -- scans researched tech effects for API versions without the method.
    local ok, unlocked = pcall(force.is_quality_unlocked, name)
    if ok then return unlocked end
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

-- Qualities shown in the quality row. In the map editor research does not
-- gate the picker (vanilla shows everything there too), otherwise only the
-- qualities unlocked for the force.
local function available_qualities(force, editor)
    local list = sorted_qualities()
    if editor then return list end
    local result = {}
    for _, q in ipairs(list) do
        if quality_unlocked_for(force, q.name) then
            result[#result + 1] = q
        end
    end
    return result
end

-- True when at least one quality beyond "normal" is available, i.e. the
-- quality row is worth showing at all.
local function quality_unlocked(force)
    for _, q in ipairs(sorted_qualities()) do
        if q.name ~= "normal" and quality_unlocked_for(force, q.name) then
            return true
        end
    end
    return false
end

-- Defensive check for click/wheel handlers: is one concrete quality usable
-- by this player right now?
local function quality_available(force, name, editor)
    if editor then return true end
    return quality_unlocked_for(force, name)
end

return {
    sorted_qualities = sorted_qualities,
    quality_index = quality_index,
    quality_unlocked = quality_unlocked,
    available_qualities = available_qualities,
    quality_available = quality_available,
}
