local MinPriorityQueue = require "MinPriorityQueue"

---A* search
---@generic T
---@param src T
---@param dst T
---@param id fun(n:T):any Identifier for node that can be used as table key
---@param neighbors fun(n:T):T[]
---@param cost fun(from:T,to:T):number
---@param approx_cost_to_dst fun(from:T):number Heuristic
---@return T[]|nil path
return function(src, dst, id, neighbors, cost, approx_cost_to_dst)
	---Nodes that need to be examined, with best-guess cost of path through node as key
	local examine = MinPriorityQueue.new()
	local src_id = id(src)
	local dst_id = id(dst)
	examine:insert(approx_cost_to_dst(src), src, src_id)

	---Preceding node on current cheapest path, by lookup ID
	---@type table<any,any>
	local prev = {}

	---Cost of cheapest-known path from src to node, by lookup ID
	---@type table<any,number>
	local cost_from_start = { [src_id] = 0 }

	while #examine ~= 0 do
		local cur = select(2, examine:extract())
		local cur_id = id(cur)
		if cur == dst or cur_id == dst_id then -- Reached destination!
			-- Determine path we took
			local path = { cur }
			while true do
				local a_prev = prev[id(cur)]
				if not a_prev then return path end
				path[#path + 1] = a_prev
				cur = a_prev
			end
		end

		local cur_cost_from_start = cost_from_start[cur_id]
		local prev_node = prev[cur_id]
		local prev_id = prev_node and id(prev_node) or nil
		for _, neighbor in pairs(neighbors(cur)) do
			local neighbor_id = id(neighbor)
			if neighbor_id ~= prev_id then -- Quick exit
				local edge_cost = cost(cur, neighbor)
				assert(edge_cost >= 0, "cost must be nonnegative")
				local neighbor_cost_from_start = cur_cost_from_start + edge_cost
				-- Did we find a shorter way to reach neighbor?
				if neighbor_cost_from_start < (cost_from_start[neighbor_id] or math.huge) then
					-- Update our data, possibly moving neighbor forward in the examine queue
					prev[neighbor_id] = cur
					cost_from_start[neighbor_id] = neighbor_cost_from_start
					examine:insert_or_decrease_key(neighbor_cost_from_start + approx_cost_to_dst(neighbor),
						neighbor, neighbor_id)
				end
			end
		end
	end
	return nil
end
