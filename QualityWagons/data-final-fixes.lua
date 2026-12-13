for _, wagon in pairs(data.raw["cargo-wagon"] or {}) do
  wagon.quality_affects_inventory_size = true
end

for _, wagon in pairs(data.raw["fluid-wagon"] or {}) do
  wagon.quality_affects_capacity = true
end
