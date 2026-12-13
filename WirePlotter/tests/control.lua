local MinPriorityQueue = require "MinPriorityQueue"
local a_star = require "a_star"
local futils = require "factorio_utils"

local on_selected_area = script.get_event_handler(defines.events.on_player_selected_area)

local surface, player

before_all(function()
	surface = game.surfaces[1]
	player = game.players[1]
end)

local created = {}

local function spawn_pole(name, position)
	local pole = surface.create_entity({
		name = name,
		position = position,
		force = player.force,
	})
	assert.is_not_nil(pole)
	created[#created + 1] = pole
	return pole
end

local function spawn_ghost(inner_name, position)
	local ghost = surface.create_entity({
		name = "entity-ghost",
		inner_name = inner_name,
		position = position,
		force = player.force,
	})
	assert.is_not_nil(ghost)
	created[#created + 1] = ghost
	return ghost
end

local function select_pole(item, pole)
	on_selected_area({
		name = defines.events.on_player_selected_area,
		tick = game.tick,
		player_index = player.index,
		item = item,
		entities = { pole },
		tiles = {},
		surface = surface,
		area = { left_top = pole.position, right_bottom = pole.position },
	})
end

local function is_connected(pole_a, pole_b, connector_id)
	local c1 = pole_a.get_wire_connector(connector_id, false)
	local c2 = pole_b.get_wire_connector(connector_id, false)
	if not (c1 and c2) then return false end
	return c1.is_connected_to(c2)
end

after_each(function()
	player.clear_cursor()
	player.mod_settings["wp-copper-wired-only"] = { value = true }
	player.mod_settings["wp-string-to-ghosts"] = { value = false }
	futils.player_data.purge(player.index)
	for _, entity in ipairs(created) do
		if entity.valid then
			entity.destroy()
		end
	end
	created = {}
end)

describe("WirePlotter algorithms", function()
	test("MinPriorityQueue decrease_key bubbles element to the top", function()
		local pq = MinPriorityQueue.new()
		pq:insert(10, "a", "a")
		pq:insert(20, "b", "b")
		pq:insert(30, "c", "c")
		pq:decrease_key("c", 5, "c")
		local k, v = pq:extract()
		assert.are_equal(5, k)
		assert.are_equal("c", v)
		local k2, v2 = pq:extract()
		assert.are_equal(10, k2)
		assert.are_equal("a", v2)
	end)

	test("a_star finds optimal shorter path when queue key is decreased", function()
		-- Start S -> A (cost 10) -> T (cost 10) [total 20]
		-- Start S -> B (cost 1) -> A (cost 1) -> T (cost 10) [total 12]
		-- With heuristic h(A)=0, A enters queue with f=10 first, then B (f=1+0=1)
		-- updates A to g=2, f=2 via decrease_key.
		local edges = {
			S = { { to = "A", c = 10 }, { to = "B", c = 1 } },
			A = { { to = "T", c = 10 } },
			B = { { to = "A", c = 1 } },
			T = {},
		}
		local path = a_star(
			"S",
			"T",
			function(n) return n end,
			function(n)
				local out = {}
				for _, e in ipairs(edges[n]) do out[#out + 1] = e.to end
				return out
			end,
			function(u, v)
				for _, e in ipairs(edges[u]) do
					if e.to == v then return e.c end
				end
				return 999
			end,
			function() return 0 end
		)
		assert.is_not_nil(path)
		assert.are_equal(4, #path)
		assert.are_equal("T", path[1])
		assert.are_equal("A", path[2])
		assert.are_equal("B", path[3])
		assert.are_equal("S", path[4])
	end)
end)

describe("WirePlotter runtime", function()
	test("plots shortest green wire path across copper-connected poles and clears cursor", function()
		player.cursor_stack.set_stack({ name = "wp-green-select", count = 1 })
		local p1 = spawn_pole("medium-electric-pole", { 10, 10 })
		local p2 = spawn_pole("medium-electric-pole", { 15, 10 })
		local p3 = spawn_pole("medium-electric-pole", { 20, 10 })

		select_pole("wp-green-select", p1)
		assert.is_not_nil(futils.player_data.get(player.index, "wp-first_pole"))
		local box = futils.player_data.get(player.index, "wp-first_pole_selection_box")
		assert.is_not_nil(box)
		assert.is_true(box.valid)

		select_pole("wp-green-select", p3)
		assert.is_true(is_connected(p1, p2, defines.wire_connector_id.circuit_green))
		assert.is_true(is_connected(p2, p3, defines.wire_connector_id.circuit_green))
		assert.is_false(box.valid)
		assert.is_false(player.cursor_stack.valid_for_read)
	end)

	test("plots red wire across poles without copper wire when wp-copper-wired-only is false", function()
		player.mod_settings["wp-copper-wired-only"] = { value = false }
		local p1 = spawn_pole("medium-electric-pole", { 10, 20 })
		local p2 = spawn_pole("medium-electric-pole", { 16, 20 })
		local p3 = spawn_pole("medium-electric-pole", { 22, 20 })
		-- Disconnect copper between p1 and p2
		p1.get_wire_connector(defines.wire_connector_id.pole_copper, false)
			.disconnect_from(p2.get_wire_connector(defines.wire_connector_id.pole_copper, false))

		player.cursor_stack.set_stack({ name = "wp-red-select", count = 1 })
		select_pole("wp-red-select", p1)
		select_pole("wp-red-select", p3)

		assert.is_true(is_connected(p1, p2, defines.wire_connector_id.circuit_red))
		assert.is_true(is_connected(p2, p3, defines.wire_connector_id.circuit_red))
	end)

	test("cleans up highlight box on cursor change and handles ghost pathing when enabled", function()
		async(20)
		player.cursor_stack.set_stack({ name = "wp-green-select", count = 1 })
		local p1 = spawn_pole("medium-electric-pole", { 10, 30 })
		select_pole("wp-green-select", p1)
		local box = futils.player_data.get(player.index, "wp-first_pole_selection_box")
		assert.is_true(box.valid)

		-- Clearing cursor fires on_player_cursor_stack_changed and cleans up box
		player.clear_cursor()
		after_ticks(1, function()
			assert.is_false(box.valid)
			assert.is_nil(futils.player_data.get(player.index, "wp-first_pole"))

			-- Ghost routing
			player.mod_settings["wp-string-to-ghosts"] = { value = true }
			local g2 = spawn_ghost("medium-electric-pole", { 15, 30 })
			local p3 = spawn_pole("medium-electric-pole", { 20, 30 })
			player.cursor_stack.set_stack({ name = "wp-green-select", count = 1 })
			select_pole("wp-green-select", p1)
			select_pole("wp-green-select", p3)

			assert.is_true(is_connected(p1, g2, defines.wire_connector_id.circuit_green))
			assert.is_true(is_connected(g2, p3, defines.wire_connector_id.circuit_green))
			done()
		end)
	end)

	test("recovers cleanly if first pole is destroyed before selecting second pole", function()
		player.cursor_stack.set_stack({ name = "wp-red-select", count = 1 })
		local p1 = spawn_pole("medium-electric-pole", { 10, 40 })
		local p2 = spawn_pole("medium-electric-pole", { 15, 40 })
		select_pole("wp-red-select", p1)
		p1.destroy()

		-- Selecting p2 after p1 was destroyed should start fresh selection on p2 without crashing
		select_pole("wp-red-select", p2)
		assert.are_equal(p2, futils.player_data.get(player.index, "wp-first_pole"))
	end)
end)
