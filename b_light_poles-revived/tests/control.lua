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
		raise_built = true,
	})
	assert.is_not_nil(pole)
	created[#created + 1] = pole
	return pole
end

local function find_lamps_at(position)
	return surface.find_entities_filtered({
		position = position,
		radius = 0.2,
		name = { "lamp-w", "lamp-r", "lamp-g", "lamp-b", "lamp-o" },
	})
end

after_each(function()
	settings.global["lamp-tick"] = { value = 120 }
	for _, entity in ipairs(created) do
		if entity.valid then
			entity.destroy()
		end
	end
	created = {}
end)

describe("b_light_poles-revived", function()
	test("spawns matching hidden lamp for each static color pole", function()
		local cases = {
			{ pole = "light_pole-w", lamp = "lamp-w", x = 10 },
			{ pole = "light_pole-r", lamp = "lamp-r", x = 12 },
			{ pole = "light_pole-g", lamp = "lamp-g", x = 14 },
			{ pole = "light_pole-b", lamp = "lamp-b", x = 16 },
			{ pole = "light_pole-o", lamp = "lamp-o", x = 18 },
		}
		for _, c in ipairs(cases) do
			local pole = spawn_pole(c.pole, { c.x, 10 })
			local lamps = find_lamps_at(pole.position)
			assert.are_equal(1, #lamps)
			assert.are_equal(c.lamp, lamps[1].name)
			assert.is_false(lamps[1].destructible)
			assert.is_false(lamps[1].minable_flag)
		end
	end)

	test("destroying a pole removes its hidden lamp via on_object_destroyed", function()
		async(30)
		local pole = spawn_pole("light_pole-w", { 22, 10 })
		local pos = pole.position
		assert.are_equal(1, #find_lamps_at(pos))

		pole.destroy()
		after_ticks(2, function()
			assert.are_equal(0, #find_lamps_at(pos))
			done()
		end)
	end)

	test("cloning a pole deduplicates and attaches a fresh hidden lamp", function()
		local pole = spawn_pole("light_pole-g", { 24, 10 })
		local cloned = pole.clone({ position = { 24, 14 }, surface = surface, force = player.force })
		assert.is_not_nil(cloned)
		created[#created + 1] = cloned
		local lamps = find_lamps_at(cloned.position)
		assert.are_equal(1, #lamps)
		assert.are_equal("lamp-g", lamps[1].name)
	end)

	test("RGB pole cycles to a different lamp color when lamp-tick changes", function()
		async(30)
		settings.global["lamp-tick"] = { value = 5 }
		local pole = spawn_pole("light_pole-rgb", { 26, 10 })
		local initial_lamps = find_lamps_at(pole.position)
		assert.are_equal(1, #initial_lamps)
		local initial_name = initial_lamps[1].name

		-- Exactly one multiple of 5 occurs in the next 5 ticks
		after_ticks(5, function()
			local updated_lamps = find_lamps_at(pole.position)
			assert.are_equal(1, #updated_lamps)
			assert.is_not_nil(storage.rgb_poles[storage.pole_to_reg[pole.unit_number]])
			assert.are_not_equal(initial_name, updated_lamps[1].name)
			done()
		end)
	end)
end)
