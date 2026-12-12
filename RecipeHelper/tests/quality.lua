-- Tests for scripts/quality.lua. The bundled save has no researched
-- technologies, so "unlocked" is { normal } when the quality mod is loaded
-- (or empty when running base-only without the quality mod) until a test
-- researches the quality tech (and undoes it afterwards).
local quality = require("scripts.quality")

local force

before_all(function()
    force = game.players[1].force
end)

describe("quality.quality_index", function()
    test("is 1-based and consistent with the list", function()
        local all = quality.available_qualities(force, true) -- editor: all non-hidden
        local expected = 0
        for _, q in pairs(prototypes.quality) do
            if not q.hidden then expected = expected + 1 end
        end
        assert.are_equal(expected, #all)
        for i, q in ipairs(all) do
            assert.are_equal(i, quality.quality_index(all, q.name))
        end
    end)

    test("nil for a name not in the list", function()
        local unlocked = quality.available_qualities(force, false)
        assert.is_nil(quality.quality_index(unlocked, "legendary"))
        assert.is_nil(quality.quality_index(unlocked, "does-not-exist"))
    end)
end)

describe("quality.available_qualities", function()
    test("sorted by order", function()
        local all = quality.available_qualities(force, true)
        for i = 2, #all do
            assert.is_true(all[i - 1].order <= all[i].order)
        end
    end)

    test("non-editor mode on a fresh force: only normal (or empty without quality mod)", function()
        local list = quality.available_qualities(force, false)
        local normal_proto = prototypes.quality["normal"]
        if normal_proto and normal_proto.hidden then
            assert.are_equal(0, #list)
            assert.are_equal(0, #quality.available_qualities(force, true))
        else
            assert.are_equal(1, #list)
            assert.are_equal("normal", list[1].name)
        end
    end)

    test("editor mode lists every non-hidden prototype", function()
        local list = quality.available_qualities(force, true)
        local expected = 0
        for _, q in pairs(prototypes.quality) do
            if not q.hidden then expected = expected + 1 end
        end
        assert.are_equal(expected, #list)
    end)

    if prototypes.technology["quality-module"] then
        -- quality-module (vanilla quality mod) unlocks uncommon and rare.
        test("researching the quality tech unlocks qualities", function()
            local tech = force.technologies["quality-module"]
            assert.is_not_nil(tech, "quality-module tech must exist")
            tech.researched = true

            local list = quality.available_qualities(force, false)
            local names = {}
            for _, q in ipairs(list) do names[q.name] = true end

            assert.is_true(names["normal"])
            assert.is_true(names["uncommon"])
            assert.is_true(names["rare"])
            -- Epic and legendary stay locked behind their own techs.
            assert.is_not_true(names["epic"])
            assert.is_not_true(names["legendary"])

            -- The picker's quality_index must find them now.
            assert.is_not_nil(quality.quality_index(list, "uncommon"))

            tech.researched = false
        end)
    end
end)
