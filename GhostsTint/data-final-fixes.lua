local uc = data.raw["utility-constants"] and data.raw["utility-constants"].default
if not uc then
  return
end

if uc.ghost_shader_tint then
  uc.ghost_shader_tint.ghost_tint = settings.startup["gt-ghost-shader-tint"].value
  uc.ghost_shader_tint.ghost_delivery_tint = settings.startup["gt-ghost-shader-delivery-tint"].value
  uc.ghost_shader_tint.tile_ghost_tint = settings.startup["gt-ghost-shader-tile-tint"].value
  uc.ghost_shader_tint.tile_ghost_delivery_tint = settings.startup["gt-ghost-shader-tile-delivery-tint"].value
  uc.ghost_shader_tint.wire_tint = settings.startup["gt-ghost-shader-wire-tint"].value
end

if uc.ghost_shaderless_tint then
  uc.ghost_shaderless_tint.ghost_tint = settings.startup["gt-ghost-shaderless-tint"].value
  uc.ghost_shaderless_tint.ghost_delivery_tint = settings.startup["gt-ghost-shaderless-delivery-tint"].value
  uc.ghost_shaderless_tint.tile_ghost_tint = settings.startup["gt-ghost-shaderless-tile-tint"].value
  uc.ghost_shaderless_tint.tile_ghost_delivery_tint = settings.startup["gt-ghost-shaderless-tile-delivery-tint"].value
  uc.ghost_shaderless_tint.wire_tint = settings.startup["gt-ghost-shaderless-wire-tint"].value
end

if uc.ghost_shimmer_settings then
  uc.ghost_shimmer_settings.tint = settings.startup["gt-ghost-shimmer-tint"].value
end
