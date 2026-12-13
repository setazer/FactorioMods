data:extend({
  {
    type = "item-subgroup",
    name = "storage-chests",
    group = "logistics",
    order = "a[chest]",
  },
  {
    type = "item-subgroup",
    name = "storage-storehouses",
    group = "logistics",
    order = "a[storehouse]",
  },
  {
    type = "item-subgroup",
    name = "storage-warehouses",
    group = "logistics",
    order = "a[warehouse]",
  },
})

local LOGISTIC_MODE_ORDER = {
  ["active-provider"] = "b[logistic]-a[active]",
  ["passive-provider"] = "b[logistic]-b[passive]",
  ["storage"] = "b[logistic]-c[storage]",
  ["buffer"] = "b[logistic]-d[buffer]",
  ["requester"] = "b[logistic]-e[requester]",
}

local NAME_FALLBACK_ORDER = {
  { key = "active", prefix = "b[logistic]-a[active]" },
  { key = "passive", prefix = "b[logistic]-b[passive]" },
  { key = "storage", prefix = "b[logistic]-c[storage]" },
  { key = "buffer", prefix = "b[logistic]-d[buffer]" },
  { key = "requester", prefix = "b[logistic]-e[requester]" },
}

local function get_container_kind(item)
  local place_result = item.place_result
  if not place_result then
    return nil, nil
  end
  local logistic_entity = data.raw["logistic-container"] and data.raw["logistic-container"][place_result]
  if logistic_entity then
    return "logistic", logistic_entity.logistic_mode
  end
  local container_entity = data.raw["container"] and data.raw["container"][place_result]
  if container_entity then
    return "basic", nil
  end
  return nil, nil
end

local function set_subgroup_and_order(item, subgroup, order)
  if not item then
    return
  end
  item.subgroup = subgroup
  if order then
    item.order = order
  end
  local recipe = data.raw.recipe and data.raw.recipe[item.name]
  if recipe then
    if recipe.subgroup then
      recipe.subgroup = subgroup
    end
    if order and recipe.order then
      recipe.order = order
    end
  end
end

local function order_for(item_name, kind, logistic_mode)
  if kind == "logistic" and logistic_mode and LOGISTIC_MODE_ORDER[logistic_mode] then
    return LOGISTIC_MODE_ORDER[logistic_mode] .. "-" .. item_name
  end
  if kind == "basic" then
    return "a[basic]-" .. item_name
  end
  for _, entry in ipairs(NAME_FALLBACK_ORDER) do
    if item_name:find(entry.key, 1, true) then
      return entry.prefix .. "-" .. item_name
    end
  end
  return nil
end

local items = data.raw.item or {}
set_subgroup_and_order(items["steel-chest"], "storage-chests", "a[basic]-steel-chest")
set_subgroup_and_order(items["iron-chest"], "storage-chests", "z[items]-y[iron-chest]")
set_subgroup_and_order(items["wooden-chest"], "storage-chests", "z[items]-z[wooden-chest]")

local VANILLA_BASIC_CHESTS = {
  ["wooden-chest"] = true,
  ["iron-chest"] = true,
  ["steel-chest"] = true,
}

for _, item in pairs(items) do
  local item_name = item.name
  if not VANILLA_BASIC_CHESTS[item_name] then
    local kind, logistic_mode = get_container_kind(item)
    if kind then
      if item_name:find("^storehouse") then
        set_subgroup_and_order(item, "storage-storehouses", order_for(item_name, kind, logistic_mode))
      elseif item_name:find("^warehouse") then
        set_subgroup_and_order(item, "storage-warehouses", order_for(item_name, kind, logistic_mode))
      elseif item_name:find("chest$") and kind == "logistic" then
        set_subgroup_and_order(item, "storage-chests", order_for(item_name, kind, logistic_mode))
      end
    end
  end
end
