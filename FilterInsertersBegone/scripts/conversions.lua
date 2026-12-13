local M = {}

---@param active_mods table<string, any>
---@return table<string, string>
function M.get_conversions(active_mods)
	local conversions = {
		["filter-inserter"] = "fast-inserter",
		["stack-filter-inserter"] = "stack-inserter",
	}
	if active_mods["Krastorio2"] then
		conversions["kr-superior-filter-inserter"] = "kr-superior-inserter"
		conversions["kr-superior-long-filter-inserter"] = "kr-superior-long-inserter"
	end
	if active_mods["exotic-industries"] then
		conversions["ei_small-inserter"] = "ei_small-inserter-normal"
		conversions["ei_big-inserter"] = "ei_big-inserter-normal"
	end
	if active_mods["boblogistics"] then
		conversions["yellow-filter-inserter"] = "inserter"
		conversions["red-filter-inserter"] = "red-inserter"
		conversions["red-stack-filter-inserter"] = "red-stack-inserter"
		conversions["turbo-filter-inserter"] = "turbo-inserter"
		conversions["turbo-stack-filter-inserter"] = "turbo-stack-inserter"
		conversions["express-filter-inserter"] = "express-inserter"
		conversions["express-stack-filter-inserter"] = "express-stack-inserter"
	end
	return conversions
end

---@param name string
---@param conversions table<string, string>
---@return boolean
function M.is_filter_inserter_name(name, conversions)
	return conversions[name] ~= nil or name:find("filter", 1, true) ~= nil
end

---@param name string
---@return boolean
function M.is_excluded_inserter_name(name)
	return name == "miniloader-inserter"
		or name:find("%-miniloader%-inserter$") ~= nil
		or name:find("^railloader%-") ~= nil
		or name:find("^railunloader%-") ~= nil
end

return M
