"""Sprite sheet packing, downsampling, and Factorio Lua animation generator for Holo Engineer."""
import math
import os
from typing import List, Optional, Tuple

import numpy as np
from PIL import Image, ImageFilter

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(TOOLS_DIR)
MOD_DIR = os.path.join(REPO_ROOT, "holo-character")
GFX_DIR = os.path.join(MOD_DIR, "graphics")
PROTO_DIR = os.path.join(MOD_DIR, "prototypes")

# Scale: 7.5 HR pixels per PMX world unit -> Holo is ~102 HR px (~51 game px) tall
PPU = 7.5
MAX_SHEET_DIM = 4096


def downsample_rgba(im: Image.Image, target_w: int, target_h: int, mode: str = "color") -> Image.Image:
    """High-quality downsampling tailored to color (un-premultiplied), shadow (alpha-only), or additive light."""
    if im.size == (target_w, target_h):
        return im
    arr = np.array(im, dtype=np.float32)

    if mode == "shadow":
        a = Image.fromarray(arr[:, :, 3].astype(np.uint8), mode="L").resize((target_w, target_h), Image.Resampling.LANCZOS)
        a_arr = np.array(a)
        a_arr[a_arr < 12] = 0
        out = np.zeros((target_h, target_w, 4), dtype=np.uint8)
        out[:, :, 3] = a_arr
        return Image.fromarray(out, mode="RGBA")

    if mode == "light":
        # Premultiply -> resize -> add soft halo bloom for Factorio additive draw_as_light
        a = arr[:, :, 3:4] / 255.0
        pm = np.empty_like(arr)
        pm[:, :, :3] = arr[:, :, :3] * a
        pm[:, :, 3] = arr[:, :, 3]
        pm_im = Image.fromarray(np.clip(pm, 0, 255).astype(np.uint8), mode="RGBA")
        resized = pm_im.resize((target_w, target_h), Image.Resampling.LANCZOS)
        bloom = resized.filter(ImageFilter.GaussianBlur(radius=2.2))
        r_arr = np.array(resized, dtype=np.float32)
        b_arr = np.array(bloom, dtype=np.float32)
        comb_rgb = np.clip(r_arr[:, :, :3] * 0.85 + b_arr[:, :, :3] * 0.90, 0, 255)
        comb_a = np.clip(r_arr[:, :, 3:4] * 0.85 + b_arr[:, :, 3:4] * 0.85, 0, 255)
        af = comb_a / 255.0
        mask = af > (2.0 / 255.0)
        straight_rgb = np.where(mask, np.clip(comb_rgb / np.maximum(af, 1e-4), 0.0, 255.0), 0.0)
        out = np.empty((target_h, target_w, 4), dtype=np.uint8)
        out[:, :, :3] = straight_rgb.astype(np.uint8)
        out[:, :, 3] = np.where(mask[:, :, 0], comb_a[:, :, 0], 0.0).astype(np.uint8)
        return Image.fromarray(out, mode="RGBA")

    # Color mode: premultiplied-alpha-aware Lanczos -> un-premultiply to avoid dark edge halo
    a = arr[:, :, 3:4] / 255.0
    pm = np.empty_like(arr)
    pm[:, :, :3] = arr[:, :, :3] * a
    pm[:, :, 3] = arr[:, :, 3]
    pm_im = Image.fromarray(np.clip(pm, 0, 255).astype(np.uint8), mode="RGBA")
    resized = np.array(pm_im.resize((target_w, target_h), Image.Resampling.LANCZOS), dtype=np.float32)
    ra = resized[:, :, 3:4] / 255.0
    mask = ra > (1.5 / 255.0)
    rgb = np.where(mask, np.clip(resized[:, :, :3] / np.maximum(ra, 1e-4), 0.0, 255.0), 0.0)
    out = np.empty((target_h, target_w, 4), dtype=np.uint8)
    out[:, :, :3] = rgb.astype(np.uint8)
    out[:, :, 3] = np.clip(resized[:, :, 3], 0, 255).astype(np.uint8)
    return Image.fromarray(out, mode="RGBA")


def compute_origin_px(w: int, h: int, cam_target: Tuple[float, float, float]) -> Tuple[float, float]:
    tx, ty, tz = cam_target
    s45 = math.sqrt(0.5)
    ox = w * 0.5 - tx * PPU
    oy = h * 0.5 - (-ty * s45 + tz * s45) * PPU
    return ox, oy


def pack_animation(
    name: str,
    frames_grid: List[List[Image.Image]],
    cam_target: Tuple[float, float, float],
    raw_w: int,
    raw_h: int,
    animation_speed: float,
    kind: str = "color",  # "color", "mask", "shadow", "light"
    pad: int = 2,
) -> Optional[dict]:
    num_dirs = len(frames_grid)
    num_frames = len(frames_grid[0])

    min_x, min_y = raw_w, raw_h
    max_x, max_y = 0, 0
    for row in frames_grid:
        for im in row:
            bb = im.getbbox()
            if bb:
                min_x = min(min_x, bb[0])
                min_y = min(min_y, bb[1])
                max_x = max(max_x, bb[2])
                max_y = max(max_y, bb[3])

    if max_x <= min_x or max_y <= min_y:
        if kind == "light":
            return None
        min_x, min_y, max_x, max_y = 0, 0, 16, 16

    x0 = max(0, min_x - pad)
    y0 = max(0, min_y - pad)
    x1 = min(raw_w, max_x + pad)
    y1 = min(raw_h, max_y + pad)

    cw = x1 - x0
    ch = y1 - y0
    if cw % 2 == 1:
        if x1 < raw_w:
            x1 += 1
        elif x0 > 0:
            x0 -= 1
        cw = x1 - x0
    if ch % 2 == 1:
        if y1 < raw_h:
            y1 += 1
        elif y0 > 0:
            y0 -= 1
        ch = y1 - y0

    ox, oy = compute_origin_px(raw_w, raw_h, cam_target)
    shift_x_px = round(((x0 + cw * 0.5) - ox) * 0.5, 2)
    shift_y_px = round(((y0 + ch * 0.5) - oy) * 0.5, 2)

    max_cols_per_stripe = max(1, MAX_SHEET_DIM // cw)

    # Prefer a single PNG (optionally wrapped with `line_length`) over `stripes`,
    # since multi-stripe `draw_as_shadow` rotated animations can drop frames in Factorio.
    chosen_line_length: Optional[int] = None
    if num_frames <= max_cols_per_stripe and num_dirs * ch <= MAX_SHEET_DIM:
        chosen_line_length = 0
    else:
        divisors = [ll for ll in range(min(num_frames - 1, max_cols_per_stripe), 0, -1) if num_frames % ll == 0]
        for ll in divisors:
            total_rows = (num_frames // ll) * num_dirs
            if total_rows * ch <= MAX_SHEET_DIM:
                chosen_line_length = ll
                break
        if chosen_line_length is None:
            ll = max_cols_per_stripe
            total_rows = math.ceil((num_frames * num_dirs) / ll)
            if total_rows * ch <= MAX_SHEET_DIM:
                chosen_line_length = ll

    if chosen_line_length is not None:
        if chosen_line_length == 0:
            cols_sheet = num_frames
            rows_sheet = num_dirs
        else:
            cols_sheet = chosen_line_length
            rows_sheet = math.ceil((num_frames * num_dirs) / chosen_line_length)

        sheet = Image.new("RGBA", (cols_sheet * cw, rows_sheet * ch), (0, 0, 0, 0))
        for d in range(num_dirs):
            for f in range(num_frames):
                crop = frames_grid[d][f].crop((x0, y0, x1, y1))
                if chosen_line_length == 0:
                    col, row = f, d
                else:
                    linear = d * num_frames + f
                    col, row = linear % chosen_line_length, linear // chosen_line_length
                sheet.paste(crop, (col * cw, row * ch))

        fname = f"holo_{name}.png"
        sheet.save(os.path.join(GFX_DIR, fname), optimize=True)
        si_old = 1
        while True:
            stale = os.path.join(GFX_DIR, f"holo_{name}-{si_old}.png")
            if os.path.isfile(stale):
                os.remove(stale)
                si_old += 1
            else:
                break

        spec = {
            "filename": fname,
            "width": cw,
            "height": ch,
            "shift": (shift_x_px, shift_y_px),
            "frame_count": num_frames,
            "direction_count": num_dirs,
            "animation_speed": animation_speed,
            "kind": kind,
        }
        if chosen_line_length > 0:
            spec["line_length"] = chosen_line_length
    else:
        n_stripes = math.ceil(num_frames / max_cols_per_stripe)
        base_cols = num_frames // n_stripes
        rem = num_frames % n_stripes
        stripes = []
        f_cursor = 0
        for si in range(n_stripes):
            cols = base_cols + (1 if si < rem else 0)
            sheet = Image.new("RGBA", (cols * cw, num_dirs * ch), (0, 0, 0, 0))
            for d in range(num_dirs):
                for c in range(cols):
                    crop = frames_grid[d][f_cursor + c].crop((x0, y0, x1, y1))
                    sheet.paste(crop, (c * cw, d * ch))
            fname = f"holo_{name}-{si + 1}.png"
            sheet.save(os.path.join(GFX_DIR, fname), optimize=True)
            stripes.append({
                "filename": fname,
                "width_in_frames": cols,
                "height_in_frames": num_dirs,
            })
            f_cursor += cols
        spec = {
            "stripes": stripes,
            "width": cw,
            "height": ch,
            "shift": (shift_x_px, shift_y_px),
            "frame_count": num_frames,
            "direction_count": num_dirs,
            "animation_speed": animation_speed,
            "kind": kind,
        }

    extra_tag = ""
    if "stripes" in spec:
        extra_tag = f"  [{len(spec['stripes'])} stripes]"
    elif "line_length" in spec:
        extra_tag = f"  [line_length={spec['line_length']}]"
    print(
        f"  Packed {name:34s}: {cw:3d}x{ch:3d} x {num_frames:2d}f x {num_dirs:2d}d  shift=({shift_x_px:6.2f}, {shift_y_px:6.2f}){extra_tag}",
        flush=True,
    )
    return spec


def lua_sprite_block(spec: dict, indent: str = "      ", include_dir: bool = True) -> str:
    lines = ["{"]
    if "stripes" in spec:
        lines.append(f"{indent}  stripes = {{")
        for st in spec["stripes"]:
            lines.append(f"{indent}    {{")
            lines.append(f'{indent}      filename = graphics .. "{st["filename"]}",')
            lines.append(f'{indent}      width_in_frames = {st["width_in_frames"]},')
            lines.append(f'{indent}      height_in_frames = {st["height_in_frames"]},')
            lines.append(f"{indent}    }},")
        lines.append(f"{indent}  }},")
    else:
        lines.append(f'{indent}  filename = graphics .. "{spec["filename"]}",')
    lines.append(f'{indent}  width = {spec["width"]},')
    lines.append(f'{indent}  height = {spec["height"]},')
    sx, sy = spec["shift"]
    lines.append(f"{indent}  shift = util.by_pixel({sx}, {sy}),")
    lines.append(f'{indent}  frame_count = {spec["frame_count"]},')
    if spec.get("line_length"):
        lines.append(f'{indent}  line_length = {spec["line_length"]},')
    if include_dir:
        lines.append(f'{indent}  direction_count = {spec["direction_count"]},')
    if spec["animation_speed"] != 1.0 or include_dir:
        lines.append(f'{indent}  animation_speed = {spec["animation_speed"]},')
    if spec["kind"] == "shadow":
        lines.append(f"{indent}  draw_as_shadow = true,")
    elif spec["kind"] == "mask":
        lines.append(f"{indent}  apply_runtime_tint = true,")
    elif spec["kind"] == "light":
        lines.append(f'{indent}  blend_mode = "additive",')
        lines.append(f"{indent}  draw_as_light = true,")
    lines.append(f"{indent}  scale = 0.5,")
    lines.append(f'{indent}  usage = "player",')
    lines.append(f"{indent}}}")
    return "\n".join(lines)


def lua_layered_anim(entry: dict, include_dir: bool = True, indent: str = "    ") -> str:
    layers = [
        lua_sprite_block(entry["color"], indent=indent + "    ", include_dir=include_dir),
    ]
    if entry.get("mask"):
        layers.append(lua_sprite_block(entry["mask"], indent=indent + "    ", include_dir=include_dir))
    layers.append(lua_sprite_block(entry["shadow"], indent=indent + "    ", include_dir=include_dir))
    if entry.get("light"):
        layers.append(lua_sprite_block(entry["light"], indent=indent + "    ", include_dir=include_dir))
    joined = f",\n{indent}    ".join(layers)
    return f"{{\n{indent}  layers = {{\n{indent}    {joined},\n{indent}  }}\n{indent}}}"


def lua_single_layer(spec: dict, include_dir: bool = True, indent: str = "    ") -> str:
    blk = lua_sprite_block(spec, indent=indent + "    ", include_dir=include_dir)
    return f"{{\n{indent}  layers = {{\n{indent}    {blk},\n{indent}  }}\n{indent}}}"


def write_animations_lua(tiers_data: dict):
    os.makedirs(PROTO_DIR, exist_ok=True)
    out_path = os.path.join(PROTO_DIR, "holo-animations.lua")

    def build_tier_lua(tier_num: int, armors_lua: Optional[str]) -> str:
        td = tiers_data[tier_num]
        fields = []
        if armors_lua:
            fields.append(f"  armors = {armors_lua},")
        fields.append(f'  idle = {lua_layered_anim(td["idle"])},')
        fields.append(f'  idle_with_gun = {lua_layered_anim(td["idle_gun"])},')
        fields.append(f'  running = {lua_layered_anim(td["running"])},')
        fields.append(f'  running_with_gun = {lua_layered_anim(td["running_gun"])},')
        fields.append(f'  flipped_shadow_running_with_gun = {lua_single_layer(td["running_gun"]["flipped_shadow"])},')
        fields.append(f'  mining_with_tool = {lua_layered_anim(td["mining_tool"])},')
        fields.append("  mining_with_tool_particles_animation_positions = { 17, 19 },")
        if "idle_air" in td:
            fields.append(f'  idle_in_air = {lua_layered_anim(td["idle_air"])},')
            fields.append(f'  idle_with_gun_in_air = {lua_layered_anim(td["idle_gun_air"])},')
            fields.append(f'  flying = {lua_layered_anim(td["flying"])},')
            fields.append(f'  flying_with_gun = {lua_layered_anim(td["flying_gun"])},')
            fields.append(f'  take_off = {lua_layered_anim(td["take_off"])},')
            fields.append(f'  landing = {lua_layered_anim(td["landing"])},')
            fields.append("  smoke_cycles_per_tick = 0.25,")
            fields.append("  extra_smoke_cycles_per_tile = 1.5,")
            fields.append("""  smoke_in_air = {
    {
      name = "holo-jetpack-smoke",
      deviation = { 0.12, 0.12 },
      frequency = 5,
      position = { 0.15, 0.80 },
      has_8_directions = true,
      north_position = { 0.0, 0.92 },
      north_east_position = { -0.40, 0.72 },
      east_position = { -0.68, 0.62 },
      south_east_position = { -0.32, 0.05 },
      south_position = { 0.0, 0.40 },
      south_west_position = { 0.40, -0.25 },
      west_position = { 0.72, 0.62 },
      north_west_position = { 0.32, 0.80 },
      starting_frame = 0,
      starting_frame_deviation = 60,
      starting_vertical_speed = -0.09,
      starting_vertical_speed_deviation = 0.03,
      height = 0.95,
    },
  },""")
        return "{\n" + "\n".join(fields) + "\n}"

    t1_lua = build_tier_lua(1, None)
    t2_lua = build_tier_lua(2, '{ "heavy-armor", "modular-armor" }')
    t3_lua = build_tier_lua(3, '{ "power-armor", "power-armor-mk2" }')
    t4_lua = build_tier_lua(4, '{ "mech-armor" }')

    c1_lua = lua_layered_anim(tiers_data[1]["dead"], include_dir=False, indent="  ")
    c2_lua = lua_layered_anim(tiers_data[2]["dead"], include_dir=False, indent="  ")
    c3_lua = lua_layered_anim(tiers_data[3]["dead"], include_dir=False, indent="  ")
    c4_lua = lua_layered_anim(tiers_data[4]["dead"], include_dir=False, indent="  ")

    lua = f'''local util = require("util")

local graphics = "__holo_engineer__/graphics/"

local tier1 = {t1_lua}

local tier2 = {t2_lua}

local tier3 = {t3_lua}

local tier4 = {t4_lua}

local armor_animations = {{
  tier1,
  tier2,
  tier3,
}}

local corpse_pictures = {{
  {c1_lua},
  {c2_lua},
  {c3_lua},
}}

if mods["space-age"] then
  table.insert(armor_animations, tier4)
  table.insert(corpse_pictures, {c4_lua})
end

local holo_water_reflection = {{
  pictures = {{
    filename = graphics .. "character-reflection.png",
    priority = "extra-high",
    width = 13,
    height = 19,
    shift = util.by_pixel(0, 67 * 0.5),
    scale = 5,
    variation_count = 1,
  }},
  rotate = false,
  orientation_to_variation = false,
}}

return {{
  armor_animations = armor_animations,
  corpse_pictures = corpse_pictures,
  water_reflection = holo_water_reflection,
}}
'''
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(lua)
    print(f"Wrote {out_path}", flush=True)
