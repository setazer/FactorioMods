#!/usr/bin/env python3
"""Build & sync a full-tier Blender assembly scene with bone sockets (Empties).

Usage:
  # 1. Generate art/scenes/tier4_scene.blend (Holo + socket_<bone> Empties + all tier 4 armor)
  python tools/tier_scene.py --build --tier 4

  # 2. Open art/scenes/tier4_scene.blend in Blender, move/rotate/scale any 'piece_*'
  #    or 'socket_wing_hinge', save the file.

  # 3. Sync transforms back into assets/socket_overrides.json + assets/manifest.json
  python tools/tier_scene.py --sync --tier 4
"""
import argparse
import json
import math
import os
import subprocess
import sys

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(TOOLS_DIR)
ASSETS_DIR = os.path.join(REPO_ROOT, "assets")
SCENES_DIR = os.path.join(REPO_ROOT, "art", "scenes")
MANIFEST_PATH = os.path.join(ASSETS_DIR, "manifest.json")
OVERRIDES_PATH = os.path.join(ASSETS_DIR, "socket_overrides.json")
BLENDER_EXE = os.environ.get("BLENDER_EXE", r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe")


def scene_path_for(tier: str) -> str:
    return os.path.join(SCENES_DIR, f"tier{tier}_scene.blend")


# ---------------------------------------------------------------------------
# Blender-side worker (executed inside Blender when --_worker is passed)
# ---------------------------------------------------------------------------
def _run_worker(mode: str, tier: str, blend_path: str) -> None:
    import bpy
    from mathutils import Vector

    if TOOLS_DIR not in sys.path:
        sys.path.insert(0, TOOLS_DIR)
    import blender_lib as bl

    if mode == "build":
        with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
            manifest = json.load(f)
        entries = manifest.get("tiers", {}).get(tier)
        if entries is None:
            raise RuntimeError(f"Unknown tier '{tier}' in manifest.json")
        bones = bl.load_bones()

        bpy.ops.wm.read_factory_settings(use_empty=True)
        ref_col = bl.ensure_collection("Reference")
        ref_col.hide_render = True
        sock_col = bl.ensure_collection("Sockets")
        armor_col = bl.ensure_collection("Armor")

        # 1. Holo rest-pose body at world origin
        bl.add_body_reference(bone_key=None, ref_col=ref_col)

        # 2. Bone socket Empties
        bone_sockets = {}
        used_bones = sorted({e["bone"] for e in entries})
        for bone in used_bones:
            if bone not in bones:
                raise RuntimeError(f"Bone '{bone}' not found in bones.json")
            emp = bpy.data.objects.new(f"socket_{bone}", None)
            emp.empty_display_type = "PLAIN_AXES"
            emp.empty_display_size = 0.6
            emp.location = bl.gl_to_bl(bones[bone])
            emp.lock_location = (True, True, True)
            emp.lock_rotation = (True, True, True)
            emp.lock_scale = (True, True, True)
            sock_col.objects.link(emp)
            bone_sockets[bone] = emp

        # 3. Wing hinge socket for tier 4 / 4_flying
        if tier in ("4", "4_flying") and "upper3" in bone_sockets:
            hinge = manifest.get("jetpack_t4_modular", {}).get("wing_hinge_offset", [1.15, 0.50, -2.02])
            h_emp = bpy.data.objects.new("socket_wing_hinge", None)
            h_emp.empty_display_type = "ARROWS"
            h_emp.empty_display_size = 0.5
            h_emp.parent = bone_sockets["upper3"]
            h_emp.location = bl.gl_to_bl(hinge)
            sock_col.objects.link(h_emp)

        # 4. Import each armor piece parented to a movable piece_* Empty under its bone socket
        for idx, entry in enumerate(entries):
            rel_file = entry["file"]
            glb_path = os.path.join(ASSETS_DIR, rel_file.replace("/", os.sep))
            if not os.path.isfile(glb_path):
                print(f"WARN: missing {rel_file}", flush=True)
                continue

            stem = os.path.splitext(os.path.basename(rel_file))[0]
            piece_emp = bpy.data.objects.new(f"piece_{idx:02d}_{stem}", None)
            piece_emp.empty_display_type = "CUBE"
            piece_emp.empty_display_size = 0.25
            piece_emp.parent = bone_sockets[entry["bone"]]
            piece_emp.location = bl.gl_to_bl(entry.get("offset", [0.0, 0.0, 0.0]))
            piece_emp.rotation_euler = bl.gl_rot_to_bl_euler(*entry.get("rot_deg", [0.0, 0.0, 0.0]))
            sc = float(entry.get("scale", 1.0))
            piece_emp.scale = Vector((sc, sc, sc))
            piece_emp["holo_tier"] = tier
            piece_emp["holo_file"] = rel_file
            piece_emp["holo_bone"] = entry["bone"]
            armor_col.objects.link(piece_emp)

            before = set(bpy.data.objects)
            bpy.ops.import_scene.gltf(filepath=glb_path)
            imported = [o for o in bpy.data.objects if o not in before]
            for obj in imported:
                for c in list(obj.users_collection):
                    c.objects.unlink(obj)
                armor_col.objects.link(obj)
                if obj.parent is None:
                    obj.parent = piece_emp

        os.makedirs(os.path.dirname(blend_path), exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=blend_path)
        print(f"BUILT {os.path.relpath(blend_path, REPO_ROOT)}", flush=True)

    elif mode == "sync":
        if not os.path.isfile(blend_path):
            raise RuntimeError(f"Scene not found: {blend_path}")
        bpy.ops.wm.open_mainfile(filepath=blend_path)

        overrides = {}
        if os.path.isfile(OVERRIDES_PATH):
            with open(OVERRIDES_PATH, "r", encoding="utf-8") as f:
                overrides = json.load(f)
        overrides.setdefault("tiers", {})
        overrides.setdefault("sockets", {})
        tier_map = {}

        mat_gl_to_bl = bl._GL_TO_BL_MAT3
        mat_bl_to_gl = mat_gl_to_bl.inverted()

        for obj in bpy.data.objects:
            if obj.type != "EMPTY":
                continue
            if "holo_file" in obj:
                rel_file = str(obj["holo_file"])
                gl_off = bl.bl_to_gl(obj.location)
                offset = [round(float(gl_off.x), 4), round(float(gl_off.y), 4), round(float(gl_off.z), 4)]

                m_bl = obj.rotation_euler.to_matrix()
                m_gl = mat_bl_to_gl @ m_bl @ mat_gl_to_bl
                e_gl = m_gl.to_euler("ZXY")  # Ry @ Rx @ Rz
                rot_deg = [
                    round(math.degrees(e_gl.x), 2),
                    round(math.degrees(e_gl.y), 2),
                    round(math.degrees(e_gl.z), 2),
                ]
                sc = round(float((obj.scale.x + obj.scale.y + obj.scale.z) / 3.0), 4)

                is_default = (
                    all(abs(v) < 1e-4 for v in offset)
                    and all(abs(v) < 1e-2 for v in rot_deg)
                    and abs(sc - 1.0) < 1e-4
                )
                if not is_default:
                    tier_map[rel_file] = {"offset": offset, "rot_deg": rot_deg, "scale": sc}

            elif obj.name == "socket_wing_hinge":
                gl_h = bl.bl_to_gl(obj.location)
                overrides["sockets"]["socket_wing_hinge"] = [
                    round(float(gl_h.x), 4),
                    round(float(gl_h.y), 4),
                    round(float(gl_h.z), 4),
                ]

        overrides["tiers"][tier] = tier_map
        with open(OVERRIDES_PATH, "w", encoding="utf-8") as f:
            json.dump(overrides, f, indent=2)
            f.write("\n")
        print(f"SYNCED tier={tier} modified_pieces={len(tier_map)}", flush=True)


# ---------------------------------------------------------------------------
# Host CLI entrypoint
# ---------------------------------------------------------------------------
def main():
    if "--_worker" in sys.argv:
        idx = sys.argv.index("--_worker")
        _run_worker(sys.argv[idx + 1], sys.argv[idx + 2], sys.argv[idx + 3])
        return

    parser = argparse.ArgumentParser(description="Build or sync a Blender tier assembly scene with bone sockets")
    grp = parser.add_mutually_exclusive_group(required=True)
    grp.add_argument("--build", action="store_true", help="Generate art/scenes/tier<T>_scene.blend")
    grp.add_argument("--sync", action="store_true", help="Read piece/socket transforms back into manifest.json")
    parser.add_argument("--tier", required=True, choices=("2", "3", "4", "4_flying"), help="Armor tier")
    args = parser.parse_args()

    mode = "build" if args.build else "sync"
    blend_path = scene_path_for(args.tier)

    cmd = [
        BLENDER_EXE, "-b", "--factory-startup",
        "--python", os.path.abspath(__file__),
        "--", "--_worker", mode, args.tier, blend_path,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    for line in res.stdout.splitlines():
        if line.startswith(("BUILT ", "SYNCED ", "WARN:")) or "Error" in line or "Traceback" in line:
            print(line)
    if res.returncode != 0:
        print(res.stdout)
        print(res.stderr)
        sys.exit(res.returncode)

    if mode == "sync":
        sys.path.insert(0, TOOLS_DIR)
        import blender_export
        blender_export.compose_derived_assets(ASSETS_DIR)


if __name__ == "__main__":
    main()
