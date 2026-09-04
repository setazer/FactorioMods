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

local function quality_unlocked(force)
    -- Vanilla tech for quality selection is "quality-module"; treat absence of
    -- the tech (total conversions) as unlocked.
    local tech = force.technologies["quality-module"]
    return not tech or tech.researched
end

return {
    sorted_qualities = sorted_qualities,
    quality_index = quality_index,
    quality_unlocked = quality_unlocked,
}
