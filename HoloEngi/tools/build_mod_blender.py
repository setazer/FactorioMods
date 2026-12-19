"""Full production Blender 5.3.1 EEVEE + Cloth sprite baker for Holo Engineer (Tiers 1-4).

Usage:
  python tools/build_mod_blender.py                         # build all 4 tiers + icons + lua
  python tools/build_mod_blender.py --tiers 3 --anims mining_tool,running_gun,dead
  python tools/build_mod_blender.py --icons-only
"""
import argparse
import glob
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from collections import defaultdict
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(TOOLS_DIR)
OUT_DIR = os.path.join(REPO_ROOT, "out")
TMP_ROOT = os.path.join(OUT_DIR, "_blender_tmp")
SPECS_CACHE_PATH = os.path.join(OUT_DIR, "build_specs.json")
BLENDER_EXE = os.environ.get("BLENDER_EXE", r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe")

ALL_GROUND_ANIMS = ["idle", "idle_gun", "running", "running_gun", "mining_tool", "dead"]
ALL_T4_AIR_ANIMS = ["idle_air", "idle_gun_air", "flying", "flying_gun", "take_off", "landing"]
ALL_ANIMS = ALL_GROUND_ANIMS + ALL_T4_AIR_ANIMS

GROUND_COLOR_BOX = (210, 210, (0.0, 9.0, 0.0))
GROUND_SHADOW_BOX = (280, 190, (6.0, 0.0, 0.0))
GUN_COLOR_BOX = (230, 210, (0.0, 9.0, 0.0))
GUN_SHADOW_BOX = (290, 190, (6.5, 0.0, 0.0))
MINE_COLOR_BOX = (260, 260, (0.0, 11.0, 0.0))
MINE_SHADOW_BOX = (320, 200, (7.0, 0.0, 0.0))
AIR_COLOR_BOX = (250, 260, (0.0, 12.5, 0.0))
AIR_SHADOW_BOX = (320, 200, (8.5, 0.0, 0.0))
DEAD_COLOR_BOX = (220, 200, (0.0, 1.5, 0.0))
DEAD_SHADOW_BOX = (260, 200, (2.0, 1.5, 0.0))


def _smoothstep(e0: float, e1: float, x: float) -> float:
    u = max(0.0, min(1.0, (x - e0) / max(e1 - e0, 1e-6)))
    return u * u * (3.0 - 2.0 * u)


# ---------------------------------------------------------------------------
# Blender Worker Entrypoints (run inside Blender 5.3 Python)
# ---------------------------------------------------------------------------

def _render_portrait_shot(scene, setup, src_col, arm_obj, yaw_deg, pitch_deg, tgt_gl, ortho_h, w_px, h_px, light_dir_gl, out_dir, stem, br):
    import bpy
    from mathutils import Euler, Vector

    cam = setup["cam"]
    cam.data.sensor_fit = "VERTICAL"
    cam.data.ortho_scale = float(ortho_h)
    pr = math.radians(pitch_deg)
    tgt_bl = br.gl_to_bl_vec(tgt_gl)
    cam.location = tgt_bl + Vector((0.0, -400.0 * math.cos(pr), 400.0 * math.sin(pr)))
    cam.rotation_euler = Euler((math.radians(90.0 - pitch_deg), 0.0, 0.0), "XYZ")
    arm_obj.rotation_euler = Euler((0.0, 0.0, math.radians(yaw_deg)), "XYZ")

    prev_key = setup["key_sun"].rotation_euler.copy()
    setup["key_sun"].rotation_euler = br._look_rotation_from_gl_dir(light_dir_gl)
    setup["key_sun"].hide_render = False
    setup["rim_sun"].hide_render = False
    setup["shadow_sun"].hide_render = True
    setup["shadow_plane"].hide_render = True
    setup["world_bg"].inputs["Strength"].default_value = 0.78

    for o in src_col.objects:
        if not o.hide_render:
            o.visible_camera = True

    scene.render.resolution_x = int(w_px)
    scene.render.resolution_y = int(h_px)

    fo = setup["file_output"]
    sfo = setup["shadow_file_output"]
    fo.mute = False
    sfo.mute = True
    fo.directory = out_dir
    fo.file_name = f"{stem}_"
    bpy.ops.render.render(write_still=False)

    setup["key_sun"].rotation_euler = prev_key
    return os.path.join(out_dir, f"{stem}_color.png"), os.path.join(out_dir, f"{stem}_light.png")


def _blender_icons_worker():
    import bpy

    if TOOLS_DIR not in sys.path:
        sys.path.insert(0, TOOLS_DIR)
    import blender_rig as br  # noqa: E402

    argv = sys.argv[sys.argv.index("--") + 1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--tmp-dir", required=True)
    ap.add_argument("--samples", type=int, default=16)
    args = ap.parse_args(argv)

    os.makedirs(args.tmp_dir, exist_ok=True)
    meta = {}

    # 1. T1 Icon & Water Reflection
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    col1 = br._ensure_collection("HoloIconsT1")
    _m1, anim1, arm1, _b1, bnames1 = br.build_holo_rig(br.PMX_PATH, col1)
    anim1.has_backpack = False
    br.bake_animation_with_cloth(scene, arm1, anim1, bnames1, lambda _t: anim1.pose_idle(0.15), 1, None, is_loop=False, use_cloth=False)
    setup1 = br.setup_eevee_scene(scene, samples=args.samples, aov_out_dir=args.tmp_dir)

    c_icon, _ = _render_portrait_shot(
        scene, setup1, col1, arm1,
        yaw_deg=-18.0, pitch_deg=12.0, tgt_gl=(0.0, 15.6, 0.0), ortho_h=8.2,
        w_px=512, h_px=512, light_dir_gl=(-0.55, 0.55, 0.62), out_dir=args.tmp_dir, stem="icon_t1", br=br,
    )
    c_refl, _ = _render_portrait_shot(
        scene, setup1, col1, arm1,
        yaw_deg=0.0, pitch_deg=35.0, tgt_gl=(0.0, 9.5, 0.0), ortho_h=20.0,
        w_px=104, h_px=152, light_dir_gl=br.KEY_LIGHT_GL, out_dir=args.tmp_dir, stem="refl_t1", br=br,
    )
    meta["icon_color"] = c_icon
    meta["refl_color"] = c_refl

    # 2. T3 Thumbnail (Cloth settled cleanly onto standing idle T3 pose with crimson cape)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    col3 = br._ensure_collection("HoloThumbT3")
    _m3, anim3, arm3, _b3, bnames3 = br.build_holo_rig(br.PMX_PATH, col3)
    anim3.has_backpack = True
    br.build_collision_proxies(arm3, anim3, bnames3, tier=3, col=col3)
    _ar3, cape3 = br.load_tier_armor(arm3, anim3, bnames3, tier=3, col=col3, tint_cape=False)
    br.bake_animation_with_cloth(scene, arm3, anim3, bnames3, lambda _t: anim3.pose_idle(0.15), 2, cape3, is_loop=False, use_cloth=True)
    scene.frame_set(2)
    setup3 = br.setup_eevee_scene(scene, samples=max(args.samples, 16), aov_out_dir=args.tmp_dir)

    c_thumb, l_thumb = _render_portrait_shot(
        scene, setup3, col3, arm3,
        yaw_deg=-24.0, pitch_deg=14.0, tgt_gl=(0.0, 12.2, 0.0), ortho_h=16.5,
        w_px=512, h_px=512, light_dir_gl=(-0.55, 0.55, 0.62), out_dir=args.tmp_dir, stem="thumb_t3", br=br,
    )
    meta["thumb_color"] = c_thumb
    meta["thumb_light"] = l_thumb

    with open(os.path.join(args.tmp_dir, "icons_meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=1)


def _setup_anim_rig(tier: int, pose_fn, num_frames: int, prop: Optional[str], is_loop: bool, use_cloth: bool, samples: int, tmp_dir: str, wing_fn=None, flame_fn=None, br=None, mining_cloth: bool = False):
    import bpy

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    col = br._ensure_collection(f"HoloT{tier}")
    _model, anim, arm_obj, _body_obj, bone_names = br.build_holo_rig(br.PMX_PATH, col)
    anim.has_backpack = (tier >= 3)
    proxies = []
    if use_cloth and tier >= 2:
        proxies = br.build_collision_proxies(arm_obj, anim, bone_names, tier=tier, col=col)
    dynamic_t4 = (tier >= 4 and wing_fn is not None and flame_fn is not None)
    _armor, cape_obj, handles = br.load_tier_armor_with_handles(
        arm_obj, anim, bone_names, tier=tier, col=col, tint_cape=True,
        wing_open=(wing_fn(0.0) if dynamic_t4 else 0.0),
        flame=(flame_fn(0.0) if dynamic_t4 else 0.0),
        dynamic_t4=dynamic_t4,
    )
    if mining_cloth and use_cloth and cape_obj is not None and tier >= 2:
        br.prepare_mining_cape_cloth(cape_obj, arm_obj, anim, bone_names, proxies, tier, col)
    prop_mats = br.bake_animation_with_cloth(
        scene, arm_obj, anim, bone_names, pose_fn, num_frames,
        cape_obj, is_loop=is_loop, use_cloth=use_cloth,
        cloth_quality=(14 if mining_cloth else 10),
        cloth_collision_quality=(8 if mining_cloth else 5),
    )
    if prop:
        br.attach_animated_prop(prop, prop_mats, col, tier)
    if dynamic_t4:
        br.animate_t4_jetpack(handles, num_frames, wing_fn, flame_fn)
    setup = br.setup_eevee_scene(scene, samples=samples, aov_out_dir=tmp_dir)
    return scene, setup, col, anim


def _render_anim_group(
    tier: int, anim_name: str, pose_fn, num_frames: int, prop: Optional[str],
    cbox: tuple, sbox: tuple, yaws_deg: Sequence[float],
    is_loop: bool, use_cloth: bool, need_flipped_shadow: bool,
    samples: int, tmp_dir: str, stem_prefix: str, ppu: float, wing_fn=None, flame_fn=None, br=None,
    morphs: Optional[Dict[str, float]] = None, hide_eye_highlights: bool = False,
    independent_frames: bool = False, mining_cloth: bool = False,
) -> dict:
    scene, setup, col, _anim = _setup_anim_rig(
        tier, pose_fn, num_frames, prop, is_loop, use_cloth, samples, tmp_dir,
        wing_fn=wing_fn, flame_fn=flame_fn, br=br,
        morphs=morphs, hide_eye_highlights=hide_eye_highlights,
        independent_frames=independent_frames, mining_cloth=mining_cloth,
    )
    cw, ch, ct = cbox
    sw, sh, st = sbox
    ss_ppu = ppu * 2.0  # SS=2
    slot_w_px = cw * 2
    color_h_px = ch * 2
    shadow_w_px = sw * 2
    shadow_h_px = sh * 2

    inst, clocs, yaws = br.make_strip_instances(scene, col, slot_w_px / ss_ppu, yaws_deg, pitch_deg=45.0)
    frames_meta = []
    for f in range(num_frames):
        scene.frame_set(f + 1)
        res = br.render_strip_frame_pair(
            scene, setup, col, inst, clocs, yaws,
            slot_w_px, color_h_px, ct, ss_ppu, tmp_dir, f"{stem_prefix}_f{f:02d}",
            shadow_w_px, shadow_h_px, st, need_flipped_shadow=need_flipped_shadow,
        )
        frames_meta.append(res)
    return {"frames": frames_meta, "cw": cw, "ch": ch, "sw": sw, "sh": sh, "ss": 2}


def _blender_tier_worker():
    if TOOLS_DIR not in sys.path:
        sys.path.insert(0, TOOLS_DIR)
    import blender_rig as br  # noqa: E402
    from animator import HoloAnimator  # noqa: E402
    from pmx_loader import load_pmx  # noqa: E402

    argv = sys.argv[sys.argv.index("--") + 1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--tier", type=int, required=True)
    ap.add_argument("--anims", required=True)
    ap.add_argument("--tmp-dir", required=True)
    ap.add_argument("--samples", type=int, default=12)
    args = ap.parse_args(argv)

    os.makedirs(args.tmp_dir, exist_ok=True)
    tier = args.tier
    anims = [a.strip() for a in args.anims.split(",") if a.strip()]
    ppu = 7.5
    dir8_yaws = [180.0 - d * 45.0 for d in range(8)]

    def _t4_hover_w(t: float) -> float:
        return 1.0 - 0.025 * math.sin(2.0 * math.pi * t)

    def _t4_hover_fl(t: float) -> float:
        return 0.78 + 0.14 * math.sin(4.0 * math.pi * t) + 0.05 * math.sin(6.0 * math.pi * t + 1.0)

    def _t4_fly_w(t: float) -> float:
        return 1.0 - 0.03 * math.sin(2.0 * math.pi * t)

    def _t4_fly_fl(t: float) -> float:
        return 0.92 + 0.16 * math.sin(4.0 * math.pi * t) + 0.06 * math.sin(6.0 * math.pi * t + 1.0)

    def _t4_takeoff_w(t: float) -> float:
        return _smoothstep(0.05, 0.65, t)

    def _t4_takeoff_fl(t: float) -> float:
        return _smoothstep(0.08, 0.32, t) * (1.15 - 0.20 * _smoothstep(0.45, 0.95, t))

    def _t4_land_w(t: float) -> float:
        return 1.0 - _smoothstep(0.32, 0.92, t)

    def _t4_land_fl(t: float) -> float:
        return (1.0 - _smoothstep(0.18, 0.78, t)) * (0.85 + 0.10 * math.sin(4.0 * math.pi * t))

    out_meta = {"tier": tier, "anims": {}}

    pmx = load_pmx(br.PMX_PATH)
    tmp_anim = HoloAnimator(pmx)
    dirs_18 = tmp_anim.RUNNING_GUN_18_DIRS

    for a_name in anims:
        t_start = time.time()
        print(f"  [Blender T{tier}] Rendering {a_name}...", flush=True)
        if a_name == "idle":
            out_meta["anims"][a_name] = {
                "type": "8dir", "speed": 0.15, "num_frames": 22, "cbox": GROUND_COLOR_BOX, "sbox": GROUND_SHADOW_BOX,
                "data": _render_anim_group(
                    tier, a_name, lambda t: _call_pose("pose_idle", t), 22, None,
                    GROUND_COLOR_BOX, GROUND_SHADOW_BOX, dir8_yaws, True, True, False, args.samples, args.tmp_dir, f"t{tier}_idle", ppu, br=br,
                ),
            }
        elif a_name == "idle_gun":
            out_meta["anims"][a_name] = {
                "type": "8dir", "speed": 0.15, "num_frames": 22, "cbox": GUN_COLOR_BOX, "sbox": GUN_SHADOW_BOX,
                "data": _render_anim_group(
                    tier, a_name, lambda t: _call_pose("pose_idle_gun", t), 22, "rifle",
                    GUN_COLOR_BOX, GUN_SHADOW_BOX, dir8_yaws, True, True, False, args.samples, args.tmp_dir, f"t{tier}_idlegun", ppu, br=br,
                ),
            }
        elif a_name == "running":
            out_meta["anims"][a_name] = {
                "type": "8dir", "speed": 0.6, "num_frames": 22, "cbox": GROUND_COLOR_BOX, "sbox": GROUND_SHADOW_BOX,
                "data": _render_anim_group(
                    tier, a_name, lambda t: _call_pose("pose_running", t), 22, None,
                    GROUND_COLOR_BOX, GROUND_SHADOW_BOX, dir8_yaws, True, True, False, args.samples, args.tmp_dir, f"t{tier}_run", ppu, br=br,
                ),
            }
        elif a_name == "mining_tool":
            out_meta["anims"][a_name] = {
                "type": "8dir", "speed": 0.9, "num_frames": 26, "cbox": MINE_COLOR_BOX, "sbox": MINE_SHADOW_BOX,
                "data": _render_anim_group(
                    tier, a_name, lambda t: _call_pose("pose_mining", t), 26, "pickaxe",
                    MINE_COLOR_BOX, MINE_SHADOW_BOX, dir8_yaws, True, True, False, args.samples, args.tmp_dir, f"t{tier}_mine", ppu, br=br,
                    mining_cloth=True,
                ),
            }
        elif a_name == "dead":
            # 2 static corpse poses with peacefully closed eyes (Blink=1.0, eye highlights hidden)
            def _pose_dead_seq(t_val: float):
                v = 0 if t_val < 0.25 else 1
                return _call_pose("pose_dead", v)

            out_meta["anims"][a_name] = {
                "type": "1dir", "speed": 1.0, "num_frames": 2, "cbox": DEAD_COLOR_BOX, "sbox": DEAD_SHADOW_BOX,
                "data": _render_anim_group(
                    tier, a_name, _pose_dead_seq, 2, None,
                    DEAD_COLOR_BOX, DEAD_SHADOW_BOX, [0.0], False, True, False, args.samples, args.tmp_dir, f"t{tier}_dead", ppu, br=br,
                    morphs={"Blink": 1.0}, hide_eye_highlights=True, independent_frames=True,
                ),
            }
        elif a_name == "running_gun":
            groups = defaultdict(list)
            for d_idx, (gun_yaw, leg_yaw) in enumerate(dirs_18):
                tw = round(gun_yaw - leg_yaw, 4)
                groups[tw].append((d_idx, leg_yaw))
            grp_results = []
            for gi, (tw, items) in enumerate(groups.items()):
                yaws_g = [ly for _di, ly in items]
                d_indices = [di for di, _ly in items]
                g_data = _render_anim_group(
                    tier, a_name, lambda t, _tw=tw: _call_pose("pose_running_gun", t, _tw), 22, "rifle",
                    GUN_COLOR_BOX, GUN_SHADOW_BOX, yaws_g, True, True, True, args.samples, args.tmp_dir, f"t{tier}_rg_g{gi}", ppu, br=br,
                )
                grp_results.append({"dir_indices": d_indices, "data": g_data})
            out_meta["anims"][a_name] = {
                "type": "18dir", "speed": 0.6, "num_frames": 22, "cbox": GUN_COLOR_BOX, "sbox": GUN_SHADOW_BOX,
                "need_flipped_shadow": True, "groups": grp_results,
            }
        elif tier >= 4 and a_name == "idle_air":
            out_meta["anims"][a_name] = {
                "type": "8dir", "speed": 0.2, "num_frames": 12, "cbox": AIR_COLOR_BOX, "sbox": AIR_SHADOW_BOX,
                "data": _render_anim_group(
                    tier, a_name, lambda t: _call_pose("pose_flying", t, False, 4.2), 12, None,
                    AIR_COLOR_BOX, AIR_SHADOW_BOX, dir8_yaws, True, True, False, args.samples, args.tmp_dir, f"t{tier}_idle_air", ppu,
                    wing_fn=_t4_hover_w, flame_fn=_t4_hover_fl, br=br,
                ),
            }
        elif tier >= 4 and a_name == "idle_gun_air":
            out_meta["anims"][a_name] = {
                "type": "8dir", "speed": 0.2, "num_frames": 12, "cbox": AIR_COLOR_BOX, "sbox": AIR_SHADOW_BOX,
                "data": _render_anim_group(
                    tier, a_name, lambda t: _call_pose("pose_flying", t, True, 4.2), 12, "rifle",
                    AIR_COLOR_BOX, AIR_SHADOW_BOX, dir8_yaws, True, True, False, args.samples, args.tmp_dir, f"t{tier}_idlegun_air", ppu,
                    wing_fn=_t4_hover_w, flame_fn=_t4_hover_fl, br=br,
                ),
            }
        elif tier >= 4 and a_name == "flying":
            out_meta["anims"][a_name] = {
                "type": "8dir", "speed": 0.35, "num_frames": 12, "cbox": AIR_COLOR_BOX, "sbox": AIR_SHADOW_BOX,
                "data": _render_anim_group(
                    tier, a_name, lambda t: _call_pose("pose_flying", t, False, 4.4), 12, None,
                    AIR_COLOR_BOX, AIR_SHADOW_BOX, dir8_yaws, True, True, False, args.samples, args.tmp_dir, f"t{tier}_fly", ppu,
                    wing_fn=_t4_fly_w, flame_fn=_t4_fly_fl, br=br,
                ),
            }
        elif tier >= 4 and a_name == "flying_gun":
            groups = defaultdict(list)
            for d_idx, (gun_yaw, leg_yaw) in enumerate(dirs_18):
                tw = round(gun_yaw - leg_yaw, 4)
                groups[tw].append((d_idx, leg_yaw))
            grp_results = []
            for gi, (tw, items) in enumerate(groups.items()):
                yaws_g = [ly for _di, ly in items]
                d_indices = [di for di, _ly in items]
                g_data = _render_anim_group(
                    tier, a_name, lambda t, _tw=tw: _call_pose("pose_flying", t, True, 4.4, _tw), 12, "rifle",
                    AIR_COLOR_BOX, AIR_SHADOW_BOX, yaws_g, True, True, False, args.samples, args.tmp_dir, f"t{tier}_fg_g{gi}", ppu,
                    wing_fn=_t4_fly_w, flame_fn=_t4_fly_fl, br=br,
                )
                grp_results.append({"dir_indices": d_indices, "data": g_data})
            out_meta["anims"][a_name] = {
                "type": "18dir", "speed": 0.35, "num_frames": 12, "cbox": AIR_COLOR_BOX, "sbox": AIR_SHADOW_BOX,
                "need_flipped_shadow": False, "groups": grp_results,
            }
        elif tier >= 4 and a_name == "take_off":
            out_meta["anims"][a_name] = {
                "type": "8dir", "speed": 0.6, "num_frames": 12, "cbox": AIR_COLOR_BOX, "sbox": AIR_SHADOW_BOX,
                "data": _render_anim_group(
                    tier, a_name, lambda t: _call_pose("pose_take_off", t), 12, None,
                    AIR_COLOR_BOX, AIR_SHADOW_BOX, dir8_yaws, False, True, False, args.samples, args.tmp_dir, f"t{tier}_takeoff", ppu,
                    wing_fn=_t4_takeoff_w, flame_fn=_t4_takeoff_fl, br=br,
                ),
            }
        elif tier >= 4 and a_name == "landing":
            out_meta["anims"][a_name] = {
                "type": "8dir", "speed": 0.6, "num_frames": 12, "cbox": AIR_COLOR_BOX, "sbox": AIR_SHADOW_BOX,
                "data": _render_anim_group(
                    tier, a_name, lambda t: _call_pose("pose_landing", t), 12, None,
                    AIR_COLOR_BOX, AIR_SHADOW_BOX, dir8_yaws, False, True, False, args.samples, args.tmp_dir, f"t{tier}_land", ppu,
                    wing_fn=_t4_land_w, flame_fn=_t4_land_fl, br=br,
                ),
            }
        print(f"  [Blender T{tier}] Finished {a_name} in {time.time() - t_start:.1f}s", flush=True)

    with open(os.path.join(args.tmp_dir, f"tier{tier}_meta.json"), "w", encoding="utf-8") as f:
        json.dump(out_meta, f, indent=1)


# Module-level holder updated inside _setup_anim_rig? Wait: pose_fn must reference the active HoloAnimator!
# Let's avoid globals by hooking HoloAnimator inside _setup_anim_rig -> pass `anim` directly cleanly!
_ACTIVE_ANIM = None


def _call_pose(method_name: str, *args):
    return getattr(_ACTIVE_ANIM, method_name)(*args)


def _patch_setup_rig_active():
    pass


# Wrap _setup_anim_rig cleanly to bind _ACTIVE_ANIM before bake_animation_with_cloth runs:
_ORIG_SETUP_ANIM_RIG = _setup_anim_rig


def _setup_anim_rig_bound(
    tier: int, pose_fn, num_frames: int, prop: Optional[str], is_loop: bool, use_cloth: bool, samples: int, tmp_dir: str,
    wing_fn=None, flame_fn=None, br=None,
    morphs: Optional[Dict[str, float]] = None, hide_eye_highlights: bool = False,
    independent_frames: bool = False, mining_cloth: bool = False,
):
    import bpy
    global _ACTIVE_ANIM

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    col = br._ensure_collection(f"HoloT{tier}")
    _model, anim, arm_obj, _body_obj, bone_names = br.build_holo_rig(
        br.PMX_PATH, col, morphs=morphs, hide_eye_highlights=hide_eye_highlights,
    )
    _ACTIVE_ANIM = anim
    anim.has_backpack = (tier >= 3)
    proxies = []
    if use_cloth and tier >= 2:
        proxies = br.build_collision_proxies(arm_obj, anim, bone_names, tier=tier, col=col)
    dynamic_t4 = (tier >= 4 and wing_fn is not None and flame_fn is not None)
    _armor, cape_obj, handles = br.load_tier_armor_with_handles(
        arm_obj, anim, bone_names, tier=tier, col=col, tint_cape=True,
        wing_open=(wing_fn(0.0) if dynamic_t4 else 0.0),
        flame=(flame_fn(0.0) if dynamic_t4 else 0.0),
        dynamic_t4=dynamic_t4,
    )
    if mining_cloth and use_cloth and cape_obj is not None and tier >= 2:
        br.prepare_mining_cape_cloth(cape_obj, arm_obj, anim, bone_names, proxies, tier, col)
    prop_mats = br.bake_animation_with_cloth(
        scene, arm_obj, anim, bone_names, pose_fn, num_frames,
        cape_obj, is_loop=is_loop, use_cloth=use_cloth,
        independent_frames=independent_frames,
        cloth_quality=(14 if mining_cloth else 10),
        cloth_collision_quality=(8 if mining_cloth else 5),
    )
    if independent_frames and tier >= 3:
        br.bake_damped_pauldrons(scene, arm_obj, anim, bone_names, handles, col, num_frames, follow_fac=0.35)
    if prop:
        br.attach_animated_prop(prop, prop_mats, col, tier)
    if dynamic_t4:
        br.animate_t4_jetpack(handles, num_frames, wing_fn, flame_fn)
    setup = br.setup_eevee_scene(scene, samples=samples, aov_out_dir=tmp_dir)
    return scene, setup, col, anim


_setup_anim_rig = _setup_anim_rig_bound  # noqa: F811


# ---------------------------------------------------------------------------
# System Python Packing & Post-Processing
# ---------------------------------------------------------------------------

def _remove_anim_sheets(gfx_dir: str, tier: int, anim_name: str) -> None:
    stem = f"holo_t{tier}_{anim_name}"
    pat = re.compile(rf"^{re.escape(stem)}(?:-\d+|_mask(?:-\d+)?|_shadow(?:_flipped)?(?:-\d+)?|_light(?:-\d+)?)\.png$")
    if os.path.isdir(gfx_dir):
        for fn in os.listdir(gfx_dir):
            if pat.match(fn):
                try:
                    os.remove(os.path.join(gfx_dir, fn))
                except OSError:
                    pass


def _process_icons(meta_path: str) -> None:
    from PIL import Image, ImageFilter
    import sprite_packer as bm

    with open(meta_path, "r", encoding="utf-8") as f:
        meta = json.load(f)

    os.makedirs(bm.GFX_DIR, exist_ok=True)
    os.makedirs(bm.MOD_DIR, exist_ok=True)

    # 1. character.png (120x64 mipmap strip)
    hi_icon = Image.open(meta["icon_color"]).convert("RGBA")
    mip_strip = Image.new("RGBA", (120, 64), (0, 0, 0, 0))
    x = 0
    for sz in (64, 32, 16, 8):
        mip_strip.paste(bm.downsample_rgba(hi_icon, sz, sz, mode="color"), (x, 0))
        x += sz
    mip_strip.save(os.path.join(bm.GFX_DIR, "character.png"), optimize=True)
    print("  Saved character.png (120x64 mipmap icon)", flush=True)

    # 2. thumbnail.png (256x256 radial warm studio bg + EEVEE T3 Holo + soft glow)
    arr_bg = np.zeros((512, 512, 4), dtype=np.uint8)
    yy, xx = np.mgrid[0:512, 0:512]
    dist = np.sqrt(((xx - 256) / 260.0) ** 2 + ((yy - 230) / 260.0) ** 2)
    t = np.clip(1.0 - dist, 0.0, 1.0)
    arr_bg[:, :, 0] = np.clip(38 + 95 * t, 0, 255).astype(np.uint8)
    arr_bg[:, :, 1] = np.clip(30 + 62 * t, 0, 255).astype(np.uint8)
    arr_bg[:, :, 2] = np.clip(24 + 28 * t, 0, 255).astype(np.uint8)
    arr_bg[:, :, 3] = 255
    bg = Image.fromarray(arr_bg, mode="RGBA")
    thumb_holo = Image.open(meta["thumb_color"]).convert("RGBA")
    bg.alpha_composite(thumb_holo)
    thumb_l = Image.open(meta["thumb_light"]).convert("RGBA").filter(ImageFilter.GaussianBlur(radius=3.5))
    b_arr = np.asarray(bg, dtype=np.float32)
    l_arr = np.asarray(thumb_l, dtype=np.float32)
    la = l_arr[:, :, 3:4] / 255.0
    b_arr[:, :, :3] = np.clip(b_arr[:, :, :3] + l_arr[:, :, :3] * la * 0.55, 0.0, 255.0)
    thumb = Image.fromarray(b_arr.astype(np.uint8), mode="RGBA").resize((256, 256), Image.Resampling.LANCZOS).convert("RGB")
    thumb.save(os.path.join(bm.MOD_DIR, "thumbnail.png"), optimize=True)
    print("  Saved thumbnail.png (256x256)", flush=True)

    # 3. character-reflection.png (13x19 RGB)
    ref_hi = Image.open(meta["refl_color"]).convert("RGBA")
    ref_flip = ref_hi.transpose(Image.Transpose.FLIP_TOP_BOTTOM).filter(ImageFilter.GaussianBlur(radius=3.5))
    ref_small = Image.new("RGB", (13, 19), (0, 0, 0))
    ref_down = bm.downsample_rgba(ref_flip, 13, 19, mode="color")
    ref_small.paste(ref_down, (0, 0), ref_down)
    ref_small.save(os.path.join(bm.GFX_DIR, "character-reflection.png"), optimize=True)
    print("  Saved character-reflection.png (13x19)", flush=True)


def _pack_tier_outputs(tier: int, meta_path: str) -> dict:
    from PIL import Image
    import sprite_packer as bm

    with open(meta_path, "r", encoding="utf-8") as f:
        meta = json.load(f)

    os.makedirs(bm.GFX_DIR, exist_ok=True)
    has_mask = (tier >= 2)
    has_light = (tier >= 3)
    td_out = {}

    def _slice_group(g_data: dict, num_dirs: int, need_fs: bool):
        cw, ch, sw, sh = g_data["cw"], g_data["ch"], g_data["sw"], g_data["sh"]
        ss = g_data["ss"]
        nf = len(g_data["frames"])
        c_grid = [[None] * nf for _ in range(num_dirs)]
        s_grid = [[None] * nf for _ in range(num_dirs)]
        fs_grid = [[None] * nf for _ in range(num_dirs)] if need_fs else None
        m_grid = [[None] * nf for _ in range(num_dirs)] if has_mask else None
        l_grid = [[None] * nf for _ in range(num_dirs)] if has_light else None

        for f_i, fspec in enumerate(g_data["frames"]):
            scw, sch = fspec["shadow_cell_w"], fspec["shadow_cell_h"]
            c_im = Image.open(fspec["color"]).convert("RGBA")
            s_im = Image.open(fspec["shadow"]).convert("RGBA")
            fs_im = Image.open(fspec["flipped_shadow"]).convert("RGBA") if (need_fs and fspec.get("flipped_shadow")) else None
            m_im = Image.open(fspec["mask"]).convert("RGBA") if has_mask else None
            l_im = Image.open(fspec["light"]).convert("RGBA") if has_light else None

            for d_i in range(num_dirs):
                box_c = (d_i * cw * ss, 0, (d_i + 1) * cw * ss, ch * ss)
                c_grid[d_i][f_i] = bm.downsample_rgba(c_im.crop(box_c), cw, ch, mode="color")
                if m_grid is not None:
                    m_grid[d_i][f_i] = bm.downsample_rgba(m_im.crop(box_c), cw, ch, mode="color")
                if l_grid is not None:
                    l_grid[d_i][f_i] = bm.downsample_rgba(l_im.crop(box_c), cw, ch, mode="light")

                ci, ri = d_i % 4, d_i // 4
                box_s = (ci * scw, ri * sch, (ci + 1) * scw, (ri + 1) * sch)
                s_grid[d_i][f_i] = bm.downsample_rgba(s_im.crop(box_s), sw, sh, mode="shadow")
                if fs_grid is not None and fs_im is not None:
                    fs_grid[d_i][f_i] = bm.downsample_rgba(fs_im.crop(box_s), sw, sh, mode="shadow")
        return c_grid, s_grid, fs_grid, m_grid, l_grid

    for a_name, ameta in meta["anims"].items():
        _remove_anim_sheets(bm.GFX_DIR, tier, a_name)
        cw, ch, ct = ameta["cbox"]
        sw, sh, st = ameta["sbox"]
        nf = int(ameta["num_frames"])
        spd = float(ameta["speed"])
        prefix = f"t{tier}_{a_name}"

        if ameta["type"] in ("8dir", "1dir"):
            nd = 8 if ameta["type"] == "8dir" else 1
            c_grid, s_grid, _, m_grid, l_grid = _slice_group(ameta["data"], nd, False)
        else:
            need_fs = bool(ameta.get("need_flipped_shadow", False))
            c_grid = [[None] * nf for _ in range(18)]
            s_grid = [[None] * nf for _ in range(18)]
            fs_grid = [[None] * nf for _ in range(18)] if need_fs else None
            m_grid = [[None] * nf for _ in range(18)] if has_mask else None
            l_grid = [[None] * nf for _ in range(18)] if has_light else None
            for grp in ameta["groups"]:
                d_indices = grp["dir_indices"]
                gc, gs, gfs, gm, gl = _slice_group(grp["data"], len(d_indices), need_fs)
                for local_i, global_d in enumerate(d_indices):
                    c_grid[global_d] = gc[local_i]
                    s_grid[global_d] = gs[local_i]
                    if fs_grid is not None and gfs is not None:
                        fs_grid[global_d] = gfs[local_i]
                    if m_grid is not None and gm is not None:
                        m_grid[global_d] = gm[local_i]
                    if l_grid is not None and gl is not None:
                        l_grid[global_d] = gl[local_i]

        entry = {
            "color": bm.pack_animation(prefix, c_grid, ct, cw, ch, spd, kind="color"),
            "mask": bm.pack_animation(f"{prefix}_mask", m_grid, ct, cw, ch, spd, kind="mask") if m_grid is not None else None,
            "shadow": bm.pack_animation(f"{prefix}_shadow", s_grid, st, sw, sh, spd, kind="shadow"),
            "light": bm.pack_animation(f"{prefix}_light", l_grid, ct, cw, ch, spd, kind="light") if l_grid is not None else None,
        }
        if ameta["type"] == "18dir" and ameta.get("need_flipped_shadow"):
            entry["flipped_shadow"] = bm.pack_animation(f"{prefix}_shadow_flipped", fs_grid, st, sw, sh, spd, kind="shadow")
        td_out[a_name] = entry

    return td_out


def _load_specs_cache() -> dict:
    if os.path.isfile(SPECS_CACHE_PATH):
        with open(SPECS_CACHE_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)
        return {int(k): v for k, v in raw.items()}
    return {}


def _save_specs_cache(specs: dict) -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(SPECS_CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump({str(k): v for k, v in sorted(specs.items())}, f, indent=1)


def main():
    if TOOLS_DIR not in sys.path:
        sys.path.insert(0, TOOLS_DIR)
    import sprite_packer as bm

    parser = argparse.ArgumentParser(description="Build Holo Engineer sprite sheets in Blender EEVEE + Cloth")
    parser.add_argument("--tiers", default="1,2,3,4", help="Comma-separated armor tiers to build (e.g. 1,2,3,4)")
    parser.add_argument("--anims", default="all", help="Comma-separated animation names or 'all'")
    parser.add_argument("--samples", type=int, default=12, help="EEVEE TAA render samples per frame (SS=2)")
    parser.add_argument("--icons", action="store_true", help="Also build icons/thumbnail/reflection (on by default unless --skip-icons)")
    parser.add_argument("--skip-icons", action="store_true")
    parser.add_argument("--icons-only", action="store_true")
    args = parser.parse_args()

    t0 = time.time()
    tiers = [int(t.strip()) for t in args.tiers.split(",") if t.strip()]
    req_anims = ALL_ANIMS if args.anims.strip().lower() == "all" else [a.strip() for a in args.anims.split(",") if a.strip()]

    os.makedirs(TMP_ROOT, exist_ok=True)
    os.makedirs(bm.GFX_DIR, exist_ok=True)

    try:
        # 1. Icons / Thumbnail / Reflection
        if not args.skip_icons or args.icons_only or args.icons:
            icon_tmp = os.path.join(TMP_ROOT, "icons")
            shutil.rmtree(icon_tmp, ignore_errors=True)
            os.makedirs(icon_tmp, exist_ok=True)
            print("=== Rendering icons, thumbnail, and water reflection in Blender EEVEE ===", flush=True)
            b_args = ["--tmp-dir", icon_tmp, "--samples", str(max(args.samples, 16))]
            subprocess.run([
                BLENDER_EXE, "-b", "--factory-startup", "--python-exit-code", "1", "--python-expr",
                f"import sys; sys.path.insert(0, r'{TOOLS_DIR}'); import build_mod_blender as m; sys.argv = ['blender', '--', {', '.join(repr(x) for x in b_args)}]; m._blender_icons_worker()",
            ], check=True)
            _process_icons(os.path.join(icon_tmp, "icons_meta.json"))
            shutil.rmtree(icon_tmp, ignore_errors=True)
            if args.icons_only:
                print(f"Icons finished in {time.time() - t0:.1f}s!", flush=True)
                return

        is_full_build = (sorted(tiers) == [1, 2, 3, 4] and args.anims.strip().lower() == "all")
        if is_full_build:
            for old_png in glob.glob(os.path.join(bm.GFX_DIR, "holo_*.png")):
                try:
                    os.remove(old_png)
                except OSError:
                    pass

        tiers_data = _load_specs_cache()

        for tier in tiers:
            valid_anims = [a for a in req_anims if a in ALL_GROUND_ANIMS or (tier >= 4 and a in ALL_T4_AIR_ANIMS)]
            if not valid_anims:
                continue
            tier_tmp = os.path.join(TMP_ROOT, f"t{tier}")
            shutil.rmtree(tier_tmp, ignore_errors=True)
            os.makedirs(tier_tmp, exist_ok=True)

            print(f"\n=== Rendering Tier {tier} in Blender EEVEE ({len(valid_anims)} anims) ===", flush=True)
            b_args = ["--tier", str(tier), "--anims", ",".join(valid_anims), "--tmp-dir", tier_tmp, "--samples", str(args.samples)]
            subprocess.run([
                BLENDER_EXE, "-b", "--factory-startup", "--python-exit-code", "1", "--python-expr",
                f"import sys; sys.path.insert(0, r'{TOOLS_DIR}'); import build_mod_blender as m; sys.argv = ['blender', '--', {', '.join(repr(x) for x in b_args)}]; m._blender_tier_worker()",
            ], check=True)

            td_new = _pack_tier_outputs(tier, os.path.join(tier_tmp, f"tier{tier}_meta.json"))
            tiers_data.setdefault(tier, {}).update(td_new)
            _save_specs_cache(tiers_data)
            shutil.rmtree(tier_tmp, ignore_errors=True)

        # Write holo-animations.lua whenever all 4 tiers are complete in cache
        required_t13 = set(ALL_GROUND_ANIMS)
        required_t4 = set(ALL_ANIMS)
        complete = (
            all(t in tiers_data and required_t13.issubset(tiers_data[t].keys()) for t in (1, 2, 3))
            and 4 in tiers_data and required_t4.issubset(tiers_data[4].keys())
        )
        if complete:
            bm.write_animations_lua(tiers_data)
        else:
            missing = [t for t in (1, 2, 3, 4) if t not in tiers_data]
            print(f"Skipping holo-animations.lua (incomplete tiers cached; missing={missing})", flush=True)

        print(f"\nBlender bake finished in {time.time() - t0:.1f}s!", flush=True)
    finally:
        shutil.rmtree(TMP_ROOT, ignore_errors=True)


if __name__ == "__main__":
    main()
