"""Blender-side batch worker called by tools/blender_export.py.

Receives a JSON job list via `-- <jobs.json>`, opens each .blend file, exports its
'Export' collection to one or two .glb files (including exact X-mirroring for _R).
"""
import json
import os
import sys

import bpy

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import blender_lib as bl  # noqa: E402


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    jobs_path = argv[0]
    sockets_out_path = argv[1] if len(argv) > 1 else None
    with open(jobs_path, "r", encoding="utf-8") as f:
        jobs = json.load(f)

    sockets_found = {}
    for job in jobs:
        blend_path = job["blend"]
        bpy.ops.wm.open_mainfile(filepath=blend_path)
        exp_col = bpy.data.collections.get("Export")
        if exp_col is None:
            raise RuntimeError(f"Missing 'Export' collection in {blend_path}")

        for obj in bpy.data.objects:
            if obj.type == "EMPTY" and obj.name.startswith("socket_"):
                gl_pos = bl.bl_to_gl(obj.matrix_world.translation)
                sockets_found[obj.name] = [round(float(gl_pos.x), 4), round(float(gl_pos.y), 4), round(float(gl_pos.z), 4)]

        for out_spec in job["outputs"]:
            out_path = out_spec["glb"]
            mirror_x = bool(out_spec.get("mirror_x", False))
            bl.export_collection_glb(out_path, exp_col, mirror_x=mirror_x)
            print(f"EXPORTED {os.path.relpath(out_path, bl.REPO_ROOT)}", flush=True)

    if sockets_out_path:
        with open(sockets_out_path, "w", encoding="utf-8") as f:
            json.dump(sockets_found, f, indent=2)


if __name__ == "__main__":
    main()
