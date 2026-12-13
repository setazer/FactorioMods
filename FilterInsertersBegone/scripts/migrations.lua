local conversions_mod = require("scripts.conversions")
local helpers = require("scripts.helpers")

local function is_authorized(event)
	if not event or not event.player_index then
		return true
	end
	local player = game.get_player(event.player_index)
	if player and player.valid and player.admin then
		return true
	end
	if player and player.valid then
		player.print({ "fib-message.admin-only" })
	end
	return false
end

local function blacklist_inserters(silent)
	local conversions = conversions_mod.get_conversions(script.active_mods)
	local count = 0
	for _, surface in pairs(game.surfaces) do
		for _, inserter in pairs(surface.find_entities_filtered({ type = "inserter" })) do
			if helpers.should_blacklist(inserter, conversions) then
				inserter.inserter_filter_mode = "blacklist"
				count = count + 1
			end
		end

		for _, ghost in pairs(surface.find_entities_filtered({ type = "entity-ghost", ghost_type = "inserter" })) do
			if helpers.should_blacklist(ghost, conversions) then
				ghost.inserter_filter_mode = "blacklist"
				count = count + 1
			end
		end
	end
	if not silent then
		game.print({ "fib-message.blacklisted", count })
	end
	return count
end

local function migrate_filter_inserters(event)
	if event and not is_authorized(event) then
		return
	end
	local conversions = conversions_mod.get_conversions(script.active_mods)
	local names = {}
	for k in pairs(conversions) do
		names[#names + 1] = k
	end

	local entity_count = 0
	local ghost_count = 0
	for _, surface in pairs(game.surfaces) do
		for _, inserter in pairs(surface.find_entities_filtered({ type = "inserter", name = names })) do
			local target_name = conversions[inserter.name]
			if target_name then
				local pos = inserter.position
				local replacement = helpers.replace_inserter_entity(inserter, target_name)
				if replacement then
					entity_count = entity_count + 1
				else
					game.print({ "fib-message.migrate-failed", serpent.line(pos) })
				end
			end
		end

		for _, ghost in pairs(surface.find_entities_filtered({ type = "entity-ghost", ghost_name = names })) do
			local target_name = conversions[ghost.ghost_name]
			if target_name then
				local pos = ghost.position
				local replacement = helpers.replace_inserter_ghost(ghost, target_name)
				if replacement then
					ghost_count = ghost_count + 1
				else
					game.print({ "fib-message.migrate-failed", serpent.line(pos) })
				end
			end
		end
	end

	game.print({ "fib-message.migrated", entity_count, ghost_count })
end

local function full_migration(event)
	if event and not is_authorized(event) then
		return
	end
	blacklist_inserters(false)
	migrate_filter_inserters(nil)
end

commands.add_command("fib", { "fib-command.fib-help" }, migrate_filter_inserters)
commands.add_command("fib-full", { "fib-command.fib-full-help" }, full_migration)

return {
	blacklist_inserters = blacklist_inserters,
	migrate_filter_inserters = migrate_filter_inserters,
	full_migration = full_migration,
}
