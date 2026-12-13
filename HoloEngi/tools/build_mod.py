"""Builds all 4 armor tiers (T1-T4) of rendered sprite sheets, light layers, icons, thumbnail, and Lua defs."""
import glob
import math
import os
import sys
import time
from typing import Callable, List, Optional, Tuple
import numpy as np
from PIL import Image, ImageFilter

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(TOOLS_DIR)
sys.path.insert(0, TOOLS_DIR)

from pmx_loader import load_pmx
from renderer import PMXRenderer
from animator import HoloAnimator, rot_y
from armor_props import get_hybrid_with_legs


PMX_PATH = os.path.join(REPO_ROOT, "MMD Spice Wolf  VR Holo (Ske7ch)", "Holo PantsVer (MMD Size).pmx")
MOD_DIR = os.path.join(REPO_ROOT, "holo-character")
GFX_DIR = os.path.join(MOD_DIR, "graphics")
PROTO_DIR = os.path.join(MOD_DIR, "prototypes")

# Scale: 7.5 HR pixels per PMX world unit -> Holo is ~102 HR px (~51 game px) tall, matching vanilla/Gear Girl!
PPU = 7.5
SS = 2  # 2x supersampling on top of 8x MSAA
MAX_SHEET_DIM = 4096

KEY_LIGHT = (-0.82, 0.58, 0.28)
SHADOW_LIGHT = (-0.64, 0.76, -0.09)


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
        # Combine crisp core + soft bloom (premultiplied RGB + max/sum alpha, then un-premultiply cleanly)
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


def flip_x_mat() -> np.ndarray:
    m = np.eye(4, dtype=np.float32)
    m[0, 0] = -1.0
    return m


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
    kind: str = "color",  # "color", "shadow", "light"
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
            return None  # No glowing pixels in this animation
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
    if num_frames <= max_cols_per_stripe and num_dirs * ch <= MAX_SHEET_DIM:
        sheet = Image.new("RGBA", (num_frames * cw, num_dirs * ch), (0, 0, 0, 0))
        for d in range(num_dirs):
            for f in range(num_frames):
                crop = frames_grid[d][f].crop((x0, y0, x1, y1))
                sheet.paste(crop, (f * cw, d * ch))
        fname = f"holo_{name}.png"
        sheet.save(os.path.join(GFX_DIR, fname), optimize=True)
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

    print(
        f"  Packed {name:34s}: {cw:3d}x{ch:3d} x {num_frames:2d}f x {num_dirs:2d}d  shift=({shift_x_px:6.2f}, {shift_y_px:6.2f})"
        + (f"  [{len(spec['stripes'])} stripes]" if "stripes" in spec else ""),
        flush=True,
    )
    return spec


def _smoothstep(e0: float, e1: float, x: float) -> float:
    u = max(0.0, min(1.0, (x - e0) / max(e1 - e0, 1e-6)))
    return u * u * (3.0 - 2.0 * u)


def render_8dir_anim(
    ren: PMXRenderer,
    anim: HoloAnimator,
    pose_fn: Callable[[float], Tuple[np.ndarray, np.ndarray, Optional[np.ndarray]]],
    num_frames: int,
    prop: Optional[str],
    color_box: Tuple[int, int, Tuple[float, float, float]],
    shadow_box: Tuple[int, int, Tuple[float, float, float]],
    name: str,
    speed: float,
    compiled_att: Optional[list],
    has_light: bool,
    has_mask: bool = False,
    att_fn: Optional[Callable[[float], list]] = None,
) -> dict:
    cw, ch, ct = color_box
    sw, sh, st = shadow_box
    color_grid = [[None] * num_frames for _ in range(8)]
    shadow_grid = [[None] * num_frames for _ in range(8)]
    mask_grid = [[None] * num_frames for _ in range(8)] if has_mask else None
    light_grid = [[None] * num_frames for _ in range(8)] if has_light else None

    for f in range(num_frames):
        t = f / float(num_frames)
        skin, world, pm = pose_fn(t)
        ren.update_skinning(skin)
        cur_att = ren.compile_attachments(att_fn(t)) if att_fn is not None else compiled_att
        try:
            for d in range(8):
                yaw = 180.0 - d * 45.0
                mmat = rot_y(yaw)
                im_c = ren.render(
                    cw * SS, ch * SS, ortho_height=ch / PPU, cam_target=ct,
                    cam_pitch_deg=45.0, model_mat=mmat, light_dir=KEY_LIGHT,
                    shadow_light_dir=SHADOW_LIGHT, mode=0, prop=prop, prop_mat=pm,
                    compiled_attachments=cur_att, bone_world_mats=world, bone_map=anim.B,
                )
                color_grid[d][f] = downsample_rgba(im_c, cw, ch, mode="color")

                im_s = ren.render(
                    sw * SS, sh * SS, ortho_height=sh / PPU, cam_target=st,
                    cam_pitch_deg=45.0, model_mat=mmat, light_dir=KEY_LIGHT,
                    shadow_light_dir=SHADOW_LIGHT, mode=1, prop=prop, prop_mat=pm,
                    compiled_attachments=cur_att, bone_world_mats=world, bone_map=anim.B,
                )
                shadow_grid[d][f] = downsample_rgba(im_s, sw, sh, mode="shadow")

                if has_mask:
                    im_m = ren.render(
                        cw * SS, ch * SS, ortho_height=ch / PPU, cam_target=ct,
                        cam_pitch_deg=45.0, model_mat=mmat, light_dir=KEY_LIGHT,
                        shadow_light_dir=SHADOW_LIGHT, mode=2, prop=prop, prop_mat=pm,
                        compiled_attachments=cur_att, bone_world_mats=world, bone_map=anim.B,
                    )
                    mask_grid[d][f] = downsample_rgba(im_m, cw, ch, mode="color")

                if has_light:
                    im_l = ren.render(
                        cw * SS, ch * SS, ortho_height=ch / PPU, cam_target=ct,
                        cam_pitch_deg=45.0, model_mat=mmat, light_dir=KEY_LIGHT,
                        shadow_light_dir=SHADOW_LIGHT, mode=3, prop=prop, prop_mat=pm,
                        compiled_attachments=cur_att, bone_world_mats=world, bone_map=anim.B,
                    )
                    light_grid[d][f] = downsample_rgba(im_l, cw, ch, mode="light")
        finally:
            if att_fn is not None:
                ren.release_attachments(cur_att)

    res = {
        "color": pack_animation(name, color_grid, ct, cw, ch, speed, kind="color"),
        "mask": pack_animation(f"{name}_mask", mask_grid, ct, cw, ch, speed, kind="mask") if has_mask else None,
        "shadow": pack_animation(f"{name}_shadow", shadow_grid, st, sw, sh, speed, kind="shadow"),
        "light": pack_animation(f"{name}_light", light_grid, ct, cw, ch, speed, kind="light") if has_light else None,
    }
    return res


def render_18dir_anim(
    ren: PMXRenderer,
    anim: HoloAnimator,
    pose_fn: Callable[[float, float], Tuple[np.ndarray, np.ndarray, Optional[np.ndarray]]],
    num_frames: int,
    prop: Optional[str],
    color_box: Tuple[int, int, Tuple[float, float, float]],
    shadow_box: Tuple[int, int, Tuple[float, float, float]],
    name: str,
    speed: float,
    compiled_att: Optional[list],
    has_light: bool,
    need_flipped_shadow: bool = True,
    has_mask: bool = False,
    att_fn: Optional[Callable[[float], list]] = None,
) -> dict:
    cw, ch, ct = color_box
    sw, sh, st = shadow_box
    dirs = anim.RUNNING_GUN_18_DIRS
    n_dirs = len(dirs)
    color_grid = [[None] * num_frames for _ in range(n_dirs)]
    shadow_grid = [[None] * num_frames for _ in range(n_dirs)]
    fshadow_grid = [[None] * num_frames for _ in range(n_dirs)] if need_flipped_shadow else None
    mask_grid = [[None] * num_frames for _ in range(n_dirs)] if has_mask else None
    light_grid = [[None] * num_frames for _ in range(n_dirs)] if has_light else None

    frame_atts = [ren.compile_attachments(att_fn(f / float(num_frames))) for f in range(num_frames)] if att_fn is not None else None
    fx = flip_x_mat()
    try:
        for d, (gun_yaw, leg_yaw) in enumerate(dirs):
            twist = gun_yaw - leg_yaw
            mmat = rot_y(leg_yaw)
            mmat_flipped = fx @ mmat
            for f in range(num_frames):
                t = f / float(num_frames)
                skin, world, pm = pose_fn(t, twist)
                ren.update_skinning(skin)
                cur_att = frame_atts[f] if frame_atts is not None else compiled_att

                im_c = ren.render(
                    cw * SS, ch * SS, ortho_height=ch / PPU, cam_target=ct,
                    cam_pitch_deg=45.0, model_mat=mmat, light_dir=KEY_LIGHT,
                    shadow_light_dir=SHADOW_LIGHT, mode=0, prop=prop, prop_mat=pm,
                    compiled_attachments=cur_att, bone_world_mats=world, bone_map=anim.B,
                )
                color_grid[d][f] = downsample_rgba(im_c, cw, ch, mode="color")

                im_s = ren.render(
                    sw * SS, sh * SS, ortho_height=sh / PPU, cam_target=st,
                    cam_pitch_deg=45.0, model_mat=mmat, light_dir=KEY_LIGHT,
                    shadow_light_dir=SHADOW_LIGHT, mode=1, prop=prop, prop_mat=pm,
                    compiled_attachments=cur_att, bone_world_mats=world, bone_map=anim.B,
                )
                shadow_grid[d][f] = downsample_rgba(im_s, sw, sh, mode="shadow")

                if need_flipped_shadow:
                    im_fs = ren.render(
                        sw * SS, sh * SS, ortho_height=sh / PPU, cam_target=st,
                        cam_pitch_deg=45.0, model_mat=mmat_flipped, light_dir=KEY_LIGHT,
                        shadow_light_dir=SHADOW_LIGHT, mode=1, prop=prop, prop_mat=pm,
                        compiled_attachments=cur_att, bone_world_mats=world, bone_map=anim.B,
                    )
                    fshadow_grid[d][f] = downsample_rgba(im_fs, sw, sh, mode="shadow")

                if has_mask:
                    im_m = ren.render(
                        cw * SS, ch * SS, ortho_height=ch / PPU, cam_target=ct,
                        cam_pitch_deg=45.0, model_mat=mmat, light_dir=KEY_LIGHT,
                        shadow_light_dir=SHADOW_LIGHT, mode=2, prop=prop, prop_mat=pm,
                        compiled_attachments=cur_att, bone_world_mats=world, bone_map=anim.B,
                    )
                    mask_grid[d][f] = downsample_rgba(im_m, cw, ch, mode="color")

                if has_light:
                    im_l = ren.render(
                        cw * SS, ch * SS, ortho_height=ch / PPU, cam_target=ct,
                        cam_pitch_deg=45.0, model_mat=mmat, light_dir=KEY_LIGHT,
                        shadow_light_dir=SHADOW_LIGHT, mode=3, prop=prop, prop_mat=pm,
                        compiled_attachments=cur_att, bone_world_mats=world, bone_map=anim.B,
                    )
                    light_grid[d][f] = downsample_rgba(im_l, cw, ch, mode="light")
    finally:
        if frame_atts is not None:
            for fa in frame_atts:
                ren.release_attachments(fa)

    return {
        "color": pack_animation(name, color_grid, ct, cw, ch, speed, kind="color"),
        "mask": pack_animation(f"{name}_mask", mask_grid, ct, cw, ch, speed, kind="mask") if has_mask else None,
        "shadow": pack_animation(f"{name}_shadow", shadow_grid, st, sw, sh, speed, kind="shadow"),
        "flipped_shadow": pack_animation(f"{name}_shadow_flipped", fshadow_grid, st, sw, sh, speed, kind="shadow") if need_flipped_shadow else None,
        "light": pack_animation(f"{name}_light", light_grid, ct, cw, ch, speed, kind="light") if has_light else None,
    }


def render_dead(ren: PMXRenderer, anim: HoloAnimator, prefix: str, compiled_att: Optional[list], has_light: bool, has_mask: bool = False) -> dict:
    cw, ch, ct = 220, 200, (0.0, 1.5, 0.0)
    sw, sh, st = 240, 200, (1.5, 1.5, 0.0)
    c_frames, s_frames = [], []
    m_frames = [] if has_mask else None
    l_frames = [] if has_light else None
    for v in range(2):
        skin, world, _ = anim.pose_dead(v)
        ren.update_skinning(skin)
        im_c = ren.render(
            cw * SS, ch * SS, ortho_height=ch / PPU, cam_target=ct,
            cam_pitch_deg=45.0, light_dir=KEY_LIGHT, shadow_light_dir=SHADOW_LIGHT, mode=0,
            compiled_attachments=compiled_att, bone_world_mats=world, bone_map=anim.B,
        )
        c_frames.append(downsample_rgba(im_c, cw, ch, mode="color"))
        im_s = ren.render(
            sw * SS, sh * SS, ortho_height=sh / PPU, cam_target=st,
            cam_pitch_deg=45.0, light_dir=KEY_LIGHT, shadow_light_dir=SHADOW_LIGHT, mode=1,
            compiled_attachments=compiled_att, bone_world_mats=world, bone_map=anim.B,
        )
        s_frames.append(downsample_rgba(im_s, sw, sh, mode="shadow"))
        if has_mask:
            im_m = ren.render(
                cw * SS, ch * SS, ortho_height=ch / PPU, cam_target=ct,
                cam_pitch_deg=45.0, light_dir=KEY_LIGHT, shadow_light_dir=SHADOW_LIGHT, mode=2,
                compiled_attachments=compiled_att, bone_world_mats=world, bone_map=anim.B,
            )
            m_frames.append(downsample_rgba(im_m, cw, ch, mode="color"))
        if has_light:
            im_l = ren.render(
                cw * SS, ch * SS, ortho_height=ch / PPU, cam_target=ct,
                cam_pitch_deg=45.0, light_dir=KEY_LIGHT, shadow_light_dir=SHADOW_LIGHT, mode=3,
                compiled_attachments=compiled_att, bone_world_mats=world, bone_map=anim.B,
            )
            l_frames.append(downsample_rgba(im_l, cw, ch, mode="light"))

    return {
        "color": pack_animation(f"{prefix}_dead", [c_frames], ct, cw, ch, 1.0, kind="color"),
        "mask": pack_animation(f"{prefix}_dead_mask", [m_frames], ct, cw, ch, 1.0, kind="mask") if has_mask else None,
        "shadow": pack_animation(f"{prefix}_dead_shadow", [s_frames], st, sw, sh, 1.0, kind="shadow"),
        "light": pack_animation(f"{prefix}_dead_light", [l_frames], ct, cw, ch, 1.0, kind="light") if has_light else None,
    }


def render_icons_and_reflection(ren: PMXRenderer, anim: HoloAnimator):
    """Generates character.png (120x64 mipmap icon), character-reflection.png (13x19), and thumbnail.png (256x256)."""
    skin, world, _ = anim.pose_idle(0.15)
    ren.update_skinning(skin)

    # 1. Portrait close-up for character.png (120x64 Factorio 4-level mipmap strip)
    hi_icon = ren.render(
        512, 512, ortho_height=8.2, cam_target=(0.0, 15.6, 0.0),
        cam_pitch_deg=12.0, model_mat=rot_y(-18.0), light_dir=(-0.55, 0.55, 0.62), mode=0,
    )
    mip_strip = Image.new("RGBA", (120, 64), (0, 0, 0, 0))
    x = 0
    for sz in (64, 32, 16, 8):
        mip = downsample_rgba(hi_icon, sz, sz, mode="color")
        mip_strip.paste(mip, (x, 0))
        x += sz
    mip_strip.save(os.path.join(GFX_DIR, "character.png"), optimize=True)
    print("  Saved character.png (120x64 mipmap icon)", flush=True)

    # 2. Mod Manager thumbnail.png (256x256 showing T3 Holo in her iconic crimson cape + engineer goggles!)
    arr_bg = np.zeros((512, 512, 4), dtype=np.uint8)
    yy, xx = np.mgrid[0:512, 0:512]
    dist = np.sqrt(((xx - 256) / 260.0) ** 2 + ((yy - 230) / 260.0) ** 2)
    t = np.clip(1.0 - dist, 0.0, 1.0)
    arr_bg[:, :, 0] = np.clip(38 + 95 * t, 0, 255).astype(np.uint8)
    arr_bg[:, :, 1] = np.clip(30 + 62 * t, 0, 255).astype(np.uint8)
    arr_bg[:, :, 2] = np.clip(24 + 28 * t, 0, 255).astype(np.uint8)
    arr_bg[:, :, 3] = 255
    bg = Image.fromarray(arr_bg, mode="RGBA")

    t3_comp = ren.compile_attachments(get_hybrid_with_legs("clean_boots", 3, tint_cape=False))
    thumb_holo = ren.render(
        512, 512, ortho_height=16.5, cam_target=(0.0, 12.2, 0.0),
        cam_pitch_deg=14.0, model_mat=rot_y(-24.0), light_dir=(-0.55, 0.55, 0.62), mode=0,
        compiled_attachments=t3_comp, bone_world_mats=world, bone_map=anim.B,
    )
    bg.alpha_composite(thumb_holo)
    thumb = bg.resize((256, 256), Image.Resampling.LANCZOS).convert("RGB")
    thumb.save(os.path.join(MOD_DIR, "thumbnail.png"), optimize=True)
    print("  Saved thumbnail.png (256x256)", flush=True)

    # 3. Water reflection (13x19 RGB matching vanilla)
    ref_hi = ren.render(
        104, 152, ortho_height=20.0, cam_target=(0.0, 9.5, 0.0),
        cam_pitch_deg=35.0, model_mat=rot_y(0.0), light_dir=KEY_LIGHT, mode=0,
    )
    ref_flip = ref_hi.transpose(Image.FLIP_TOP_BOTTOM).filter(ImageFilter.GaussianBlur(radius=3.5))
    ref_small = Image.new("RGB", (13, 19), (0, 0, 0))
    ref_down = downsample_rgba(ref_flip, 13, 19, mode="color")
    ref_small.paste(ref_down, (0, 0), ref_down)
    ref_small.save(os.path.join(GFX_DIR, "character-reflection.png"), optimize=True)
    print("  Saved character-reflection.png (13x19)", flush=True)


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


def main():
    t0 = time.time()
    os.makedirs(GFX_DIR, exist_ok=True)
    os.makedirs(PROTO_DIR, exist_ok=True)

    # Clean previous sprite PNGs so no stale files remain in the mod package
    for old_png in glob.glob(os.path.join(GFX_DIR, "holo_*.png")):
        os.remove(old_png)

    print("Loading Holo PMX model...", flush=True)
    model = load_pmx(PMX_PATH)
    ren = PMXRenderer(model, msaa=8)
    anim = HoloAnimator(model)

    print("Rendering icons, thumbnail, and water reflection...", flush=True)
    render_icons_and_reflection(ren, anim)

    ground_color_box = (210, 210, (0.0, 9.0, 0.0))
    ground_shadow_box = (250, 180, (5.5, 0.0, 0.0))
    gun_color_box = (230, 210, (0.0, 9.0, 0.0))
    gun_shadow_box = (260, 180, (6.0, 0.0, 0.0))
    mine_color_box = (260, 260, (0.0, 11.0, 0.0))
    mine_shadow_box = (300, 190, (6.5, 0.0, 0.0))
    air_color_box = (240, 250, (0.0, 12.5, 0.0))
    air_shadow_box = (290, 190, (8.0, 0.0, 0.0))

    tiers_data = {}

    for tier in (1, 2, 3, 4):
        prefix = f"t{tier}"
        atts = get_hybrid_with_legs("clean_boots", tier, tint_cape=True)
        comp = ren.compile_attachments(atts) if atts else None
        has_light = any(flags.get("emissive") for _bk, parts in atts for (*_, flags) in parts)
        has_mask = any(flags.get("tintable") for _bk, parts in atts for (*_, flags) in parts)
        print(f"\n=== Rendering Tier {tier} (mask={has_mask}, light={has_light}) ===", flush=True)

        td = {}
        td["idle"] = render_8dir_anim(
            ren, anim, anim.pose_idle, 22, None, ground_color_box, ground_shadow_box,
            f"{prefix}_idle", 0.15, comp, has_light, has_mask=has_mask,
        )
        td["idle_gun"] = render_8dir_anim(
            ren, anim, anim.pose_idle_gun, 22, "rifle", gun_color_box, gun_shadow_box,
            f"{prefix}_idle_gun", 0.15, comp, has_light, has_mask=has_mask,
        )
        td["running"] = render_8dir_anim(
            ren, anim, anim.pose_running, 22, None, ground_color_box, ground_shadow_box,
            f"{prefix}_running", 0.6, comp, has_light, has_mask=has_mask,
        )
        td["running_gun"] = render_18dir_anim(
            ren, anim, anim.pose_running_gun, 22, "rifle", gun_color_box, gun_shadow_box,
            f"{prefix}_running_gun", 0.6, comp, has_light, need_flipped_shadow=True, has_mask=has_mask,
        )
        td["mining_tool"] = render_8dir_anim(
            ren, anim, anim.pose_mining, 26, "pickaxe", mine_color_box, mine_shadow_box,
            f"{prefix}_mining_tool", 0.9, comp, has_light, has_mask=has_mask,
        )

        if tier == 4:
            print("  Rendering Tier 4 Mech Armor flight animations (animated wings + minimalist fire)...", flush=True)

            def _t4_hover_att(t: float):
                w = 1.0 - 0.025 * math.sin(2.0 * math.pi * t)
                fl = 0.78 + 0.14 * math.sin(4.0 * math.pi * t) + 0.05 * math.sin(6.0 * math.pi * t + 1.0)
                return get_hybrid_with_legs("clean_boots", 4, tint_cape=True, wing_open=w, flame=fl)

            def _t4_fly_att(t: float):
                w = 1.0 - 0.03 * math.sin(2.0 * math.pi * t)
                fl = 0.92 + 0.16 * math.sin(4.0 * math.pi * t) + 0.06 * math.sin(6.0 * math.pi * t + 1.0)
                return get_hybrid_with_legs("clean_boots", 4, tint_cape=True, wing_open=w, flame=fl)

            def _t4_takeoff_att(t: float):
                w = _smoothstep(0.05, 0.65, t)
                fl = _smoothstep(0.08, 0.32, t) * (1.15 - 0.20 * _smoothstep(0.45, 0.95, t))
                return get_hybrid_with_legs("clean_boots", 4, tint_cape=True, wing_open=w, flame=fl)

            def _t4_landing_att(t: float):
                w = 1.0 - _smoothstep(0.32, 0.92, t)
                fl = (1.0 - _smoothstep(0.18, 0.78, t)) * (0.85 + 0.10 * math.sin(4.0 * math.pi * t))
                return get_hybrid_with_legs("clean_boots", 4, tint_cape=True, wing_open=w, flame=fl)

            td["idle_air"] = render_8dir_anim(
                ren, anim, lambda t: anim.pose_flying(t, with_gun=False, height_offset=4.2),
                12, None, air_color_box, air_shadow_box, f"{prefix}_idle_air", 0.2, None, has_light,
                has_mask=has_mask, att_fn=_t4_hover_att,
            )
            td["idle_gun_air"] = render_8dir_anim(
                ren, anim, lambda t: anim.pose_flying(t, with_gun=True, height_offset=4.2),
                12, "rifle", air_color_box, air_shadow_box, f"{prefix}_idle_gun_air", 0.2, None, has_light,
                has_mask=has_mask, att_fn=_t4_hover_att,
            )
            td["flying"] = render_8dir_anim(
                ren, anim, lambda t: anim.pose_flying(t, with_gun=False, height_offset=4.4),
                12, None, air_color_box, air_shadow_box, f"{prefix}_flying", 0.35, None, has_light,
                has_mask=has_mask, att_fn=_t4_fly_att,
            )
            td["flying_gun"] = render_18dir_anim(
                ren, anim, lambda t, tw: anim.pose_flying(t, with_gun=True, height_offset=4.4, twist_deg=tw),
                12, "rifle", air_color_box, air_shadow_box, f"{prefix}_flying_gun", 0.35, None, has_light,
                need_flipped_shadow=False, has_mask=has_mask, att_fn=_t4_fly_att,
            )
            td["take_off"] = render_8dir_anim(
                ren, anim, anim.pose_take_off,
                12, None, air_color_box, air_shadow_box, f"{prefix}_take_off", 0.6, None, has_light,
                has_mask=has_mask, att_fn=_t4_takeoff_att,
            )
            td["landing"] = render_8dir_anim(
                ren, anim, anim.pose_landing,
                12, None, air_color_box, air_shadow_box, f"{prefix}_landing", 0.6, None, has_light,
                has_mask=has_mask, att_fn=_t4_landing_att,
            )

        td["dead"] = render_dead(ren, anim, prefix, comp, has_light, has_mask=has_mask)
        tiers_data[tier] = td

    write_animations_lua(tiers_data)
    print(f"\nAll 4 tiers rendered in {time.time() - t0:.1f}s!", flush=True)


if __name__ == "__main__":
    main()
