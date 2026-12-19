"""Builds the 4 showcase WebM videos in preview/ and keyframe stills in out/gallery/
using the actual baked sprites in holo-character/ and vanilla Factorio graphics.

Usage:
  python tools/build_previews.py
"""
import argparse
import math
import os
import re
import subprocess
import sys
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(TOOLS_DIR)
MOD_DIR = os.path.join(REPO_ROOT, "holo-character")
GFX_DIR = os.path.join(MOD_DIR, "graphics")
LUA_PATH = os.path.join(MOD_DIR, "prototypes", "holo-animations.lua")
PREVIEW_DIR = os.path.join(REPO_ROOT, "preview")
GALLERY_DIR = os.path.join(REPO_ROOT, "out", "gallery")

FACTORIO_CANDIDATES = [
    os.environ.get("FACTORIO_GRAPHICS_DIR", ""),
    r"C:\Program Files (x86)\Steam\steamapps\common\Factorio\data\base\graphics",
    r"C:\Games\Factorio 2.0\data\base\graphics",
    r"C:\Games\Factorio 1.1\data\base\graphics",
]
FFMPEG_CANDIDATES = [
    os.environ.get("FFMPEG_EXE", ""),
    r"C:\Program Files\kdenlive\bin\ffmpeg.exe",
    r"C:\Program Files\ShareX\ffmpeg.exe",
]

W, H = 1280, 720
HEADER_H = 74
LINE_Y = 74
ZOOM = 1.75  # Display zoom relative to HR sprite pixels (Holo ~102 HR px -> ~178 px tall)

HEADER_BG = (33, 35, 38)
ORANGE = (220, 140, 41)
PILL_BG = (24, 26, 30, 224)

PLAYER_COLORS = {
    "Crimson": (0.85, 0.14, 0.14),
    "Amber":   (0.95, 0.70, 0.16),
    "Cyan":    (0.14, 0.72, 0.92),
    "Emerald": (0.16, 0.68, 0.30),
    "Violet":  (0.50, 0.16, 0.88),
}


def _find_first(paths: List[str], check_dir: bool = True) -> str:
    for p in paths:
        if not p:
            continue
        if (os.path.isdir(p) if check_dir else os.path.isfile(p)):
            return p
    raise FileNotFoundError(f"Could not find required path among: {paths}")


def _load_font(bold: bool, size: int) -> ImageFont.FreeTypeFont:
    names = ["segoeuib.ttf", "arialbd.ttf"] if bold else ["segoeui.ttf", "arial.ttf"]
    for fn in names:
        fp = os.path.join(r"C:\Windows\Fonts", fn)
        if os.path.isfile(fp):
            return ImageFont.truetype(fp, size)
    return ImageFont.load_default()


# ---------------------------------------------------------------------------
# Lua Animation Table Parser (reads holo-character/prototypes/holo-animations.lua)
# ---------------------------------------------------------------------------

def _extract_brace_block(text: str, open_brace_pos: int) -> Tuple[str, int]:
    depth = 0
    for i in range(open_brace_pos, len(text)):
        ch = text[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[open_brace_pos:i + 1], i + 1
    raise ValueError("Unbalanced braces in Lua file")


def _parse_layer_dict(block: str) -> dict:
    def grab_int(key, default=1):
        m = re.search(rf"\b{key}\s*=\s*(-?\d+)", block)
        return int(m.group(1)) if m else default

    def grab_float(key, default=1.0):
        m = re.search(rf"\b{key}\s*=\s*(-?\d+(?:\.\d+)?)", block)
        return float(m.group(1)) if m else default

    def grab_bool(key):
        return bool(re.search(rf"\b{key}\s*=\s*true\b", block))

    m_sh = re.search(r"shift\s*=\s*util\.by_pixel\(\s*([-0-9.]+)\s*,\s*([-0-9.]+)\s*\)", block)
    shift = (float(m_sh.group(1)), float(m_sh.group(2))) if m_sh else (0.0, 0.0)

    stripes = []
    m_st = re.search(r"stripes\s*=\s*\{", block)
    if m_st:
        st_blk, _ = _extract_brace_block(block, m_st.end() - 1)
        pos = 1
        while True:
            nxt = st_blk.find("{", pos)
            if nxt < 0:
                break
            sb, pos = _extract_brace_block(st_blk, nxt)
            mf = re.search(r'filename\s*=\s*graphics\s*\.\.\s*"([^"]+)"', sb)
            mw = re.search(r"width_in_frames\s*=\s*(\d+)", sb)
            mh = re.search(r"height_in_frames\s*=\s*(\d+)", sb)
            if mf:
                stripes.append({
                    "filename": mf.group(1),
                    "width_in_frames": int(mw.group(1)) if mw else 1,
                    "height_in_frames": int(mh.group(1)) if mh else 1,
                })

    fn = None
    if not stripes:
        mf = re.search(r'filename\s*=\s*graphics\s*\.\.\s*"([^"]+)"', block)
        if mf:
            fn = mf.group(1)

    kind = "color"
    if grab_bool("draw_as_shadow"):
        kind = "shadow"
    elif grab_bool("apply_runtime_tint"):
        kind = "mask"
    elif grab_bool("draw_as_light"):
        kind = "light"

    return {
        "filename": fn,
        "stripes": stripes,
        "width": grab_int("width"),
        "height": grab_int("height"),
        "shift": shift,
        "frame_count": grab_int("frame_count"),
        "line_length": grab_int("line_length", 0),
        "direction_count": grab_int("direction_count", 8),
        "scale": grab_float("scale", 0.5),
        "kind": kind,
    }


def parse_holo_animations(lua_path: str) -> Dict[int, Dict[str, List[dict]]]:
    with open(lua_path, "r", encoding="utf-8") as f:
        txt = f.read()

    tiers: Dict[int, Dict[str, List[dict]]] = {}
    for tier_n in (1, 2, 3, 4):
        m = re.search(rf"local\s+tier{tier_n}\s*=\s*\{{", txt)
        if not m:
            continue
        t_blk, _ = _extract_brace_block(txt, m.end() - 1)
        anims: Dict[str, List[dict]] = {}
        for m_anim in re.finditer(r"^\s{2}([a-zA-Z0-9_]+)\s*=\s*\{", t_blk, flags=re.M):
            aname = m_anim.group(1)
            if aname == "smoke_in_air":
                continue
            a_blk, _ = _extract_brace_block(t_blk, m_anim.end() - 1)
            ml = re.search(r"layers\s*=\s*\{", a_blk)
            if not ml:
                continue
            l_blk, _ = _extract_brace_block(a_blk, ml.end() - 1)
            layers = []
            pos = 1
            while True:
                nxt = l_blk.find("{", pos)
                if nxt < 0:
                    break
                one_layer, pos = _extract_brace_block(l_blk, nxt)
                layers.append(_parse_layer_dict(one_layer))
            anims[aname] = layers
        tiers[tier_n] = anims
    return tiers


# ---------------------------------------------------------------------------
# Sprite Sheet Slicer & Factorio-Accurate Compositor
# ---------------------------------------------------------------------------

class SpriteLib:
    def __init__(self, lua_path: str, gfx_dir: str):
        self.tiers = parse_holo_animations(lua_path)
        self.gfx_dir = gfx_dir
        self._sheet_cache: Dict[str, Image.Image] = {}
        self._frame_cache: Dict[tuple, Image.Image] = {}

    def _sheet(self, rel_fn: str) -> Image.Image:
        if rel_fn not in self._sheet_cache:
            self._sheet_cache[rel_fn] = Image.open(os.path.join(self.gfx_dir, rel_fn)).convert("RGBA")
        return self._sheet_cache[rel_fn]

    def get_layer_frame(self, layer: dict, direction: int, frame: int, zoom: float = ZOOM, flip_x: bool = False) -> Image.Image:
        f_idx = frame % max(1, layer["frame_count"])
        d_idx = direction % max(1, layer["direction_count"])
        key = (layer["filename"] or layer["stripes"][0]["filename"], d_idx, f_idx, round(zoom, 3), flip_x, layer["kind"])
        if key in self._frame_cache:
            return self._frame_cache[key]

        w, h = layer["width"], layer["height"]
        if layer["stripes"]:
            cur = f_idx
            sheet_fn = layer["stripes"][0]["filename"]
            local_f = cur
            for st in layer["stripes"]:
                if cur < st["width_in_frames"]:
                    sheet_fn = st["filename"]
                    local_f = cur
                    break
                cur -= st["width_in_frames"]
            im = self._sheet(sheet_fn)
            crop = im.crop((local_f * w, d_idx * h, (local_f + 1) * w, (d_idx + 1) * h))
        else:
            im = self._sheet(layer["filename"])
            ll = layer.get("line_length", 0)
            if ll and ll > 0:
                linear = d_idx * max(1, layer["frame_count"]) + f_idx
                col = linear % ll
                row = linear // ll
                crop = im.crop((col * w, row * h, (col + 1) * w, (row + 1) * h))
            else:
                crop = im.crop((f_idx * w, d_idx * h, (f_idx + 1) * w, (d_idx + 1) * h))

        if flip_x:
            crop = crop.transpose(Image.FLIP_LEFT_RIGHT)
        if abs(zoom - 1.0) > 1e-3:
            tw, th = max(1, int(round(w * zoom))), max(1, int(round(h * zoom)))
            crop = crop.resize((tw, th), Image.Resampling.LANCZOS)

        self._frame_cache[key] = crop
        return crop

    def draw_character(
        self,
        canvas_arr: np.ndarray,
        tier: int,
        anim_name: str,
        direction: int,
        frame: int,
        anchor_x: float,
        anchor_y: float,
        tint_rgb: Tuple[float, float, float] = (0.85, 0.14, 0.14),
        zoom: float = ZOOM,
        light_gain: float = 0.60,
        flip_x: bool = False,
        ambient_mul: Optional[Tuple[float, float, float]] = None,
        draw_shadow: bool = True,
        draw_light: bool = True,
    ) -> None:
        """Composites shadow, color, runtime tint mask, and additive light onto float32 RGB canvas_arr (H, W, 3)."""
        layers = self.tiers[tier][anim_name]
        ch, cw, _ = canvas_arr.shape

        def _paste_layer(layer: dict, mode: str):
            crop = self.get_layer_frame(layer, direction, frame, zoom=zoom, flip_x=flip_x)
            arr = np.asarray(crop, dtype=np.float32)
            lh, lw, _ = arr.shape
            sx, sy = layer["shift"]
            if flip_x:
                sx = -sx
            inv_s = 1.0 / max(layer["scale"], 1e-4)
            cx = anchor_x + sx * inv_s * zoom
            cy = anchor_y + sy * inv_s * zoom
            x0 = int(round(cx - lw * 0.5))
            y0 = int(round(cy - lh * 0.5))
            x1, y1 = x0 + lw, y0 + lh

            # Clip against canvas bounds
            cx0, cy0 = max(0, x0), max(0, y0)
            cx1, cy1 = min(cw, x1), min(ch, y1)
            if cx1 <= cx0 or cy1 <= cy0:
                return
            sub = arr[(cy0 - y0):(cy1 - y0), (cx0 - x0):(cx1 - x0)]
            a = sub[:, :, 3:4] / 255.0
            dst = canvas_arr[cy0:cy1, cx0:cx1]

            if mode == "shadow":
                dst *= (1.0 - a * 0.52)
            elif mode == "color":
                rgb = sub[:, :, :3]
                if ambient_mul is not None:
                    rgb = rgb * np.array(ambient_mul, dtype=np.float32)
                dst[:] = rgb * a + dst * (1.0 - a)
            elif mode == "mask":
                tr = np.array(tint_rgb, dtype=np.float32)
                rgb = sub[:, :, :3] * tr
                if ambient_mul is not None:
                    rgb = rgb * np.array(ambient_mul, dtype=np.float32)
                dst[:] = np.clip(dst * (1.0 - a * 0.5) + rgb * a, 0.0, 255.0)
            elif mode == "light":
                rgb = sub[:, :, :3] * a * light_gain
                dst[:] = np.clip(dst + rgb, 0.0, 255.0)

        for lyr in layers:
            if lyr["kind"] == "shadow" and draw_shadow:
                _paste_layer(lyr, "shadow")
        for lyr in layers:
            if lyr["kind"] == "color":
                _paste_layer(lyr, "color")
        for lyr in layers:
            if lyr["kind"] == "mask":
                _paste_layer(lyr, "mask")
        if draw_light:
            for lyr in layers:
                if lyr["kind"] == "light":
                    _paste_layer(lyr, "light")


# ---------------------------------------------------------------------------
# Factorio Vanilla Terrain, Belt, Ore & UI Chrome Builders
# ---------------------------------------------------------------------------

class FactorioEnv:
    def __init__(self, gfx_root: str):
        self.gfx_root = gfx_root
        self.concrete = Image.open(os.path.join(gfx_root, "terrain", "concrete", "concrete.png")).convert("RGB")
        self.hazard = Image.open(os.path.join(gfx_root, "terrain", "hazard-concrete-left", "hazard-concrete-left.png")).convert("RGB")
        self.grass = Image.open(os.path.join(gfx_root, "terrain", "grass-1.png")).convert("RGBA")
        self.belt = Image.open(os.path.join(gfx_root, "entity", "transport-belt", "transport-belt.png")).convert("RGBA")
        self.ore = Image.open(os.path.join(gfx_root, "entity", "iron-ore", "iron-ore.png")).convert("RGBA")
        self.font_title = _load_font(True, 28)
        self.font_sub = _load_font(False, 16)
        self.font_pill_b = _load_font(True, 16)
        self.font_pill_s = _load_font(False, 13)

    def tile_concrete(self, tw: int, th: int, scale: float = 1.25) -> Image.Image:
        # Concrete variation (512x512 seamless 8x8 tile block)
        tile = self.concrete.crop((0, 0, 512, 512))
        s = max(64, int(round(512 * scale)))
        tile = tile.resize((s, s), Image.Resampling.LANCZOS)
        out = Image.new("RGB", (tw, th))
        for y in range(0, th, s):
            for x in range(0, tw, s):
                out.paste(tile, (x, y))
        return out

    def tile_hazard_band(self, tw: int, band_h: int = 108) -> Image.Image:
        tile = self.hazard.crop((0, 0, 512, 512)).resize((int(512 * 1.25), int(512 * 1.25)), Image.Resampling.LANCZOS)
        s = tile.width
        strip = tile.crop((0, 0, s, min(band_h, tile.height)))
        out = Image.new("RGB", (tw, band_h))
        for x in range(0, tw, s):
            out.paste(strip, (x, 0))
        return out

    def tile_grass(self, tw: int, th: int, scale: float = 1.45) -> Image.Image:
        # y=320..576 in grass-1.png is the seamless 256x256 4x4 grass block
        tile = self.grass.crop((0, 320, 256, 576)).convert("RGB")
        s = int(round(256 * scale))
        tile = tile.resize((s, s), Image.Resampling.LANCZOS)
        out = Image.new("RGB", (tw, th))
        for y in range(0, th, s):
            for x in range(0, tw, s):
                out.paste(tile, (x, y))
        return out

    def paste_belt_row(self, bg_rgba: Image.Image, y_center: int, frame_idx: int, x0: int = 0, x1: int = W, zoom: float = ZOOM) -> None:
        bf = (frame_idx * 2) % 16
        cell = self.belt.crop((bf * 128, 0, (bf + 1) * 128, 128))
        sz = int(round(128 * zoom))
        step = int(round(64 * zoom))
        cell = cell.resize((sz, sz), Image.Resampling.LANCZOS)
        y_top = int(round(y_center - sz * 0.5))
        for x in range(x0 - step, x1 + step, step):
            bg_rgba.alpha_composite(cell, (x, y_top))

    def paste_ore_patch(self, bg_rgba: Image.Image, cx: int, cy: int) -> None:
        # Scatter authentic Factorio iron-ore chunks around mining target
        spots = [
            (0, 4, -82, -56, 1.3),
            (3, 5,  48, -68, 1.25),
            (5, 6, -40,  10, 1.45),
            (2, 7,  64,  28, 1.2),
            (6, 5, -96,  42, 1.15),
        ]
        for gx, gy, dx, dy, sc in spots:
            ch = self.ore.crop((gx * 128, gy * 128, (gx + 1) * 128, (gy + 1) * 128))
            sz = int(round(128 * sc))
            ch = ch.resize((sz, sz), Image.Resampling.LANCZOS)
            bg_rgba.alpha_composite(ch, (cx + dx - sz // 2, cy + dy - sz // 2))

    def make_header(self, title: str, subtitle: str) -> Image.Image:
        im = Image.new("RGB", (W, H), HEADER_BG)
        d = ImageDraw.Draw(im)
        d.text((24, 10), title, font=self.font_title, fill=(242, 244, 247))
        d.text((24, 44), subtitle, font=self.font_sub, fill=(182, 188, 198))
        d.rectangle([0, LINE_Y, W, LINE_Y + 2], fill=ORANGE)
        return im

    def draw_pill(self, im: Image.Image, cx: int, cy: int, line1: str, line2: Optional[str] = None, outline=ORANGE, min_w: int = 0) -> None:
        ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        b1 = d.textbbox((0, 0), line1, font=self.font_pill_b)
        w1, h1 = b1[2] - b1[0], b1[3] - b1[1]
        if line2:
            b2 = d.textbbox((0, 0), line2, font=self.font_pill_s)
            w2, h2 = b2[2] - b2[0], b2[3] - b2[1]
            pw = max(min_w, max(w1, w2) + 28)
            ph = h1 + h2 + 22
        else:
            pw = max(min_w, w1 + 26)
            ph = h1 + 16
        x0, y0 = cx - pw // 2, cy - ph // 2
        x1, y1 = x0 + pw, y0 + ph
        d.rounded_rectangle([x0, y0, x1, y1], radius=8, fill=PILL_BG, outline=outline + (255,), width=2)
        d.text((cx - w1 // 2, y0 + 7), line1, font=self.font_pill_b, fill=(244, 246, 249, 255))
        if line2:
            d.text((cx - w2 // 2, y0 + h1 + 13), line2, font=self.font_pill_s, fill=(185, 192, 202, 255))
        im.paste(Image.alpha_composite(im.convert("RGBA"), ov).convert("RGB"))


# ---------------------------------------------------------------------------
# FFmpeg VP9 Writer
# ---------------------------------------------------------------------------

def encode_webm(frames: List[Image.Image], out_path: str, fps: int, ffmpeg_exe: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    cmd = [
        ffmpeg_exe, "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
        "-c:v", "libvpx-vp9", "-crf", "26", "-b:v", "0",
        "-pix_fmt", "yuv420p", "-deadline", "good", "-cpu-used", "2",
        out_path,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    for fr in frames:
        proc.stdin.write(fr.convert("RGB").tobytes())
    proc.stdin.close()
    err = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg failed ({rc}) on {out_path}: {err}")


# ---------------------------------------------------------------------------
# 4 Showcase Generators
# ---------------------------------------------------------------------------

def build_01_armor_tiers(sl: SpriteLib, env: FactorioEnv) -> Tuple[List[Image.Image], Image.Image]:
    bg = env.make_header(
        "Holo Engineer \u2014 4 Armor Tiers",
        "Blender-modeled 3D armor, Space Age Mech Jetpacks & player-colored mantle",
    )
    bg.paste(env.tile_concrete(W, H - 77), (0, 77))
    bg.paste(env.tile_hazard_band(W, 106), (0, 77))

    env.draw_pill(bg, 68, 224, "Back 3/4", outline=(90, 96, 108), min_w=88)
    env.draw_pill(bg, 68, 434, "Front 3/4", outline=(90, 96, 108), min_w=88)

    cols_x = [245, 515, 785, 1055]
    tiers_meta = [
        (1, "Tier 1", "No / Light Armor"),
        (2, "Tier 2", "Heavy / Modular Armor"),
        (3, "Tier 3", "Power Armor / MK2"),
        (4, "Tier 4", "Mech Armor (Space Age)"),
    ]
    for cx, (t, l1, l2) in zip(cols_x, tiers_meta):
        env.draw_pill(bg, cx, 646, l1, l2)

    base_arr = np.asarray(bg, dtype=np.float32)
    frames = []
    n_cycle = 22
    for rep in range(3):
        for f in range(n_cycle):
            arr = base_arr.copy()
            for cx, (t, _, _) in zip(cols_x, tiers_meta):
                sl.draw_character(arr, t, "idle", 1, f, cx, 304, tint_rgb=PLAYER_COLORS["Crimson"], zoom=ZOOM)
                sl.draw_character(arr, t, "idle", 3, f, cx, 558, tint_rgb=PLAYER_COLORS["Crimson"], zoom=ZOOM)
            frames.append(Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB"))
    return frames, frames[3]


def build_02_colors_and_actions(sl: SpriteLib, env: FactorioEnv) -> Tuple[List[Image.Image], Image.Image]:
    bg_rgb = env.make_header(
        "Player Color Tinting (/color) & Actions",
        "Dynamic mantle color on Tiers 2-4  |  Mining, Running, and Weapon Aiming",
    )
    split_y = 408
    bg_rgb.paste(env.tile_concrete(W, split_y - 77), (0, 77))
    bg_rgb.paste(env.tile_hazard_band(W, 64), (0, split_y - 64))

    grass_rgba = env.tile_grass(W, H - split_y).convert("RGBA")
    env.paste_ore_patch(grass_rgba, 200, 148)
    bg_rgb.paste(grass_rgba.convert("RGB"), (0, split_y))

    color_cols = [
        (150,  "Crimson", (215, 45, 45),  3),
        (395,  "Amber",   (235, 175, 45), 3),
        (640,  "Cyan",    (45, 185, 235), 0),
        (885,  "Emerald", (45, 175, 80),  3),
        (1130, "Violet",  (145, 55, 235), 3),
    ]
    for cx, cname, outline, _d in color_cols:
        env.draw_pill(bg_rgb, cx, 326, cname, outline=outline, min_w=92)

    actions = [
        (175,  "Pickaxe Mining",  "Ore strike impact",    2, "mining_with_tool", 2, PLAYER_COLORS["Crimson"], False),
        (485,  "Running",         "Fluid S-wave tail",    1, "running",          2, PLAYER_COLORS["Crimson"], False),
        (805,  "Run & Shoot",     "18-dir weapon aim",    3, "running_with_gun", 13, PLAYER_COLORS["Cyan"],   False),
        (1105, "Combat Stance",   "Two-handed rifle grip",4, "idle_with_gun",    5, PLAYER_COLORS["Cyan"],    False),
    ]
    for cx, l1, l2, *_rest in actions:
        env.draw_pill(bg_rgb, cx, 650, l1, l2)

    base_arr = np.asarray(bg_rgb, dtype=np.float32)
    frames = []
    n_cycle = 22
    for rep in range(3):
        for f in range(n_cycle):
            arr = base_arr.copy()
            for cx, cname, _out, d in color_cols:
                sl.draw_character(arr, 2, "idle", d, f, cx, 266, tint_rgb=PLAYER_COLORS[cname], zoom=ZOOM * 0.92)
            for cx, _l1, _l2, tier, aname, d, trgb, fx in actions:
                f_idx = (f * sl.tiers[tier][aname][0]["frame_count"]) // n_cycle
                sl.draw_character(arr, tier, aname, d, f_idx, cx, 578, tint_rgb=trgb, zoom=ZOOM * 0.95, flip_x=fx)
            frames.append(Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB"))
    return frames, frames[6]


def build_03_space_age_flight(sl: SpriteLib, env: FactorioEnv) -> Tuple[List[Image.Image], Image.Image]:
    hdr = env.make_header(
        "Space Age Mech Armor \u2014 Day & Night Flight",
        "Unfolding wings, minimalist jetpack fire, belt travel & additive night glow",
    )
    mid_x = W // 2
    ground_day = Image.new("RGB", (W, H))
    ground_day.paste(hdr.crop((0, 0, W, 77)), (0, 0))
    ground_day.paste(env.tile_concrete(W, H - 77), (0, 77))
    ground_day.paste(env.tile_hazard_band(W, 118), (0, 148))
    ground_day.paste(env.tile_hazard_band(W, 118), (0, 468))

    n_frames_cycle = 24
    frames = []
    # Night multiplier matching Factorio deep night
    night_mul = (0.28, 0.32, 0.44)

    for rep in range(3):
        for f in range(n_frames_cycle):
            scene_rgba = ground_day.convert("RGBA")
            env.paste_belt_row(scene_rgba, 310, f, 0, W, zoom=ZOOM)
            env.paste_belt_row(scene_rgba, 418, f, 0, W, zoom=ZOOM)

            day_arr = np.asarray(scene_rgba.convert("RGB"), dtype=np.float32)
            night_arr = day_arr.copy()
            # Apply night tint only to right half of ground + belts
            night_arr[77:, mid_x:, :] *= np.array(night_mul, dtype=np.float32)

            # Animate gentle vertical hover bobbing & slow glide across belts
            bob = 6.0 * math.sin(2.0 * math.pi * f / n_frames_cycle)
            fly_f = f % sl.tiers[4]["flying"][0]["frame_count"]
            take_f = f % sl.tiers[4]["take_off"][0]["frame_count"]
            gun_f = f % sl.tiers[4]["flying_with_gun"][0]["frame_count"]

            # Left half (Daytime) flyers
            day_flyers = [
                (118, 442 + bob,        "take_off",        1, take_f),
                (310, 340 - bob * 0.8,  "flying",          0, fly_f),
                (505, 432 + bob * 0.6,  "flying_with_gun", 13, gun_f),
            ]
            for cx, cy, aname, d, ff in day_flyers:
                sl.draw_character(day_arr, 4, aname, d, ff, cx, cy, tint_rgb=PLAYER_COLORS["Crimson"], zoom=ZOOM, light_gain=0.55)

            # Right half (Nighttime) flyers - drawn with night-tinted base & bright additive lights!
            night_flyers = [
                (mid_x + 145, 340 - bob * 0.8, "flying",          0, fly_f),
                (mid_x + 345, 442 + bob,       "take_off",        0, take_f),
                (mid_x + 525, 358 + bob * 0.6, "flying_with_gun", 13, gun_f),
            ]
            for cx, cy, aname, d, ff in night_flyers:
                sl.draw_character(night_arr, 4, aname, d, ff, cx, cy, tint_rgb=PLAYER_COLORS["Crimson"], zoom=ZOOM, light_gain=1.45, ambient_mul=night_mul)

            # Merge left day + right night cleanly along mid_x
            comb = day_arr.copy()
            comb[77:, mid_x:, :] = night_arr[77:, mid_x:, :]
            im = Image.fromarray(np.clip(comb, 0, 255).astype(np.uint8), "RGB")

            d = ImageDraw.Draw(im)
            d.rectangle([mid_x - 1, 77, mid_x + 1, H], fill=ORANGE)
            env.draw_pill(im, 320, 650, "Daytime Flight", "Take-off, Hover & Cruise over belts")
            env.draw_pill(im, 960, 650, "Nighttime Glow", "Additive light layers (T3 & T4)")
            frames.append(im)
    return frames, frames[6]


def build_04_8dir_turnaround(sl: SpriteLib, env: FactorioEnv) -> Tuple[List[Image.Image], Image.Image]:
    bg = env.make_header(
        "Full 8-Direction Animations",
        "Smooth 360-degree silhouettes with vanilla-matched shadows",
    )
    bg.paste(env.tile_concrete(W, H - 77), (0, 77))
    bg.paste(env.tile_hazard_band(W, 112), (0, 404))

    env.draw_pill(bg, 125, 108, "Tier 1 \u2014 Running", outline=(90, 96, 108), min_w=200)
    env.draw_pill(bg, 155, 368, "Tier 4 \u2014 Mech Armor Flight", outline=(90, 96, 108), min_w=255)

    dirs = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    xs = [92 + i * 156 for i in range(8)]
    for cx, dlbl in zip(xs, dirs):
        env.draw_pill(bg, cx, 686, dlbl, min_w=48)

    base_arr = np.asarray(bg, dtype=np.float32)
    frames = []
    n_cycle = 22
    for rep in range(3):
        for f in range(n_cycle):
            arr = base_arr.copy()
            f_fly = (f * sl.tiers[4]["flying"][0]["frame_count"]) // n_cycle
            for d_idx, cx in enumerate(xs):
                sl.draw_character(arr, 1, "running", d_idx, f, cx, 292, zoom=ZOOM * 0.88)
                sl.draw_character(arr, 4, "flying", d_idx, f_fly, cx, 606, tint_rgb=PLAYER_COLORS["Crimson"], zoom=ZOOM * 0.88)
            frames.append(Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB"))
    return frames, frames[4]


def main():
    parser = argparse.ArgumentParser(description="Build 4 Factorio showcase WebM videos & gallery PNGs")
    parser.add_argument("--only", nargs="*", default=None, help="Optional filter e.g. 01 03")
    args = parser.parse_args()

    gfx_root = _find_first(FACTORIO_CANDIDATES, check_dir=True)
    ffmpeg_exe = _find_first(FFMPEG_CANDIDATES, check_dir=False)
    print(f"Using Factorio graphics: {gfx_root}")
    print(f"Using FFmpeg: {ffmpeg_exe}")

    sl = SpriteLib(LUA_PATH, GFX_DIR)
    env = FactorioEnv(gfx_root)
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    os.makedirs(GALLERY_DIR, exist_ok=True)

    jobs = [
        ("01_armor_tiers_showcase",       14, build_01_armor_tiers),
        ("02_player_colors_and_actions",  15, build_02_colors_and_actions),
        ("03_space_age_flight_day_night", 13, build_03_space_age_flight),
        ("04_8dir_turnaround",            15, build_04_8dir_turnaround),
    ]

    for stem, fps, fn in jobs:
        if args.only and not any(tok in stem for tok in args.only):
            continue
        frames, key_png = fn(sl, env)
        webm_p = os.path.join(PREVIEW_DIR, f"{stem}.webm")
        png_p = os.path.join(GALLERY_DIR, f"{stem}.png")
        key_png.save(png_p, optimize=True)
        encode_webm(frames, webm_p, fps, ffmpeg_exe)
        kb = os.path.getsize(webm_p) / 1024.0
        print(f"BUILT {stem}.webm ({len(frames)} frames @ {fps}fps, {kb:.1f} KB) + {stem}.png", flush=True)


if __name__ == "__main__":
    main()
