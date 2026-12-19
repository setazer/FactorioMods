"""Exports all Blender source files in art/blend/*.blend -> assets/*.glb + manifest.json.

Usage:
  python tools/blender_export.py                # export all existing .blend sources & compose previews
  python tools/blender_export.py --only pauldron reactor  # export matching subset + recompose
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from typing import Dict, List, Optional, Tuple

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(TOOLS_DIR)
sys.path.insert(0, TOOLS_DIR)

import asset_loader  # noqa: E402
from asset_io import export_attachments_glb, export_parts_glb, load_parts  # noqa: E402

BLENDER_EXE = os.environ.get("BLENDER_EXE", r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe")
BLEND_DIR = os.path.join(REPO_ROOT, "art", "blend")
BONES_JSON = os.path.join(REPO_ROOT, "art", "reference", "bones.json")
ASSETS_DIR = os.path.join(REPO_ROOT, "assets")
WORKER_PY = os.path.join(TOOLS_DIR, "blender_export_worker.py")

# Mapping: blend_filename -> list of (rel_glb_path, mirror_x)
ASSET_SPECS: Dict[str, List[Tuple[str, bool]]] = {
    "rifle.blend": [("props/rifle.glb", False)],
    "pickaxe.blend": [("props/pickaxe.glb", False)],
    "goggles_t3.blend": [("armor/goggles_t3.glb", False)],
    "goggles_t4.blend": [("armor/goggles_t4.glb", False)],
    "capelet_t2.blend": [("armor/capelet_t2.glb", False)],
    "capelet_t3.blend": [("armor/capelet_t3.glb", False)],
    "capelet_t4.blend": [("armor/capelet_t4.glb", False)],
    "satchel_t2.blend": [("armor/satchel_t2.glb", False)],
    "pauldron_power.blend": [("armor/pauldron_power_L.glb", False), ("armor/pauldron_power_R.glb", True)],
    "pauldron_mech.blend": [("armor/pauldron_mech_L.glb", False), ("armor/pauldron_mech_R.glb", True)],
    "bracer_t2.blend": [("armor/bracer_t2_L.glb", False), ("armor/bracer_t2_R.glb", True)],
    "bracer_t3.blend": [("armor/bracer_t3_L.glb", False), ("armor/bracer_t3_R.glb", True)],
    "bracer_t4.blend": [("armor/bracer_t4_L.glb", False), ("armor/bracer_t4_R.glb", True)],
    "reactor_pack_t3.blend": [("armor/reactor_pack_t3.glb", False)],
    "jetpack_core.blend": [("armor/jetpack_core.glb", False)],
    "jetpack_wing.blend": [("armor/jetpack_wing_L.glb", False), ("armor/jetpack_wing_R.glb", True)],
    "jetpack_thruster.blend": [("armor/jetpack_thruster_L.glb", False), ("armor/jetpack_thruster_R.glb", True)],
    "boot_foot_t3.blend": [("armor/boot_foot_t3_L.glb", False), ("armor/boot_foot_t3_R.glb", True)],
    "boot_foot_t4.blend": [("armor/boot_foot_t4_L.glb", False), ("armor/boot_foot_t4_R.glb", True)],
    "boot_shaft_t3.blend": [("armor/boot_shaft_t3_L.glb", False), ("armor/boot_shaft_t3_R.glb", True)],
    "boot_shaft_t4.blend": [("armor/boot_shaft_t4_L.glb", False), ("armor/boot_shaft_t4_R.glb", True)],
}


SOCKET_OVERRIDES_JSON = os.path.join(ASSETS_DIR, "socket_overrides.json")
DEFAULT_WING_HINGE = [1.15, 0.50, -2.02]


def load_socket_overrides(out_dir: str = ASSETS_DIR) -> dict:
    path = os.path.join(out_dir, "socket_overrides.json")
    if os.path.isfile(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def build_manifest_dict(overrides: Optional[dict] = None, extracted_sockets: Optional[dict] = None) -> dict:
    overrides = overrides or {}
    extracted_sockets = extracted_sockets or {}
    tier_ov = overrides.get("tiers", {})

    def entry(tier_key: str, bone: str, rel_file: str) -> dict:
        ov = tier_ov.get(tier_key, {}).get(rel_file, {})
        return {
            "bone": bone,
            "file": rel_file,
            "offset": ov.get("offset", [0.0, 0.0, 0.0]),
            "rot_deg": ov.get("rot_deg", [0.0, 0.0, 0.0]),
            "scale": ov.get("scale", 1.0),
        }

    wing_hinge = (
        extracted_sockets.get("socket_wing_hinge")
        or overrides.get("sockets", {}).get("socket_wing_hinge")
        or DEFAULT_WING_HINGE
    )

    return {
        "format": "holo_engi_assets_v1",
        "coordinate_system": "OpenGL right-handed (+X left, +Y up, +Z forward; 1 unit = 1 MMD unit)",
        "material_conventions": {
            "tintable": "material extras.tintable=true or material/mesh name contains '_tint'",
            "emissive": "material extras.emissive=true, emissiveFactor > 0.05, or name contains '_emissive'",
        },
        "props": {
            "rifle": {"file": "props/rifle.glb", "offset": [0.0, 0.0, 0.0], "rot_deg": [0.0, 0.0, 0.0], "scale": 1.0},
            "pickaxe": {"file": "props/pickaxe.glb", "offset": [0.0, 0.0, 0.0], "rot_deg": [0.0, 0.0, 0.0], "scale": 1.0},
        },
        "jetpack_t4_modular": {
            "bone": "upper3",
            "core": "armor/jetpack_core.glb",
            "wing_L": "armor/jetpack_wing_L.glb",
            "wing_R": "armor/jetpack_wing_R.glb",
            "thruster_L": "armor/jetpack_thruster_L.glb",
            "thruster_R": "armor/jetpack_thruster_R.glb",
            "wing_hinge_offset": wing_hinge,
        },
        "tiers": {
            "1": [],
            "2": [
                entry("2", "upper3", "armor/capelet_t2.glb"),
                entry("2", "lower", "armor/satchel_t2.glb"),
                entry("2", "elbow_L", "armor/bracer_t2_L.glb"),
                entry("2", "elbow_R", "armor/bracer_t2_R.glb"),
            ],
            "3": [
                entry("3", "head", "armor/goggles_t3.glb"),
                entry("3", "upper3", "armor/capelet_t3.glb"),
                entry("3", "upper3", "armor/reactor_pack_t3.glb"),
                entry("3", "arm_L", "armor/pauldron_power_L.glb"),
                entry("3", "arm_R", "armor/pauldron_power_R.glb"),
                entry("3", "elbow_L", "armor/bracer_t3_L.glb"),
                entry("3", "elbow_R", "armor/bracer_t3_R.glb"),
                entry("3", "ankle_LD", "armor/boot_foot_t3_L.glb"),
                entry("3", "ankle_RD", "armor/boot_foot_t3_R.glb"),
                entry("3", "knee_LD", "armor/boot_shaft_t3_L.glb"),
                entry("3", "knee_RD", "armor/boot_shaft_t3_R.glb"),
            ],
            "4": [
                entry("4", "head", "armor/goggles_t4.glb"),
                entry("4", "upper3", "armor/capelet_t4.glb"),
                entry("4", "upper3", "armor/jetpack_t4_folded.glb"),
                entry("4", "arm_L", "armor/pauldron_mech_L.glb"),
                entry("4", "arm_R", "armor/pauldron_mech_R.glb"),
                entry("4", "elbow_L", "armor/bracer_t4_L.glb"),
                entry("4", "elbow_R", "armor/bracer_t4_R.glb"),
                entry("4", "ankle_LD", "armor/boot_foot_t4_L.glb"),
                entry("4", "ankle_RD", "armor/boot_foot_t4_R.glb"),
                entry("4", "knee_LD", "armor/boot_shaft_t4_L.glb"),
                entry("4", "knee_RD", "armor/boot_shaft_t4_R.glb"),
            ],
            "4_flying": [
                entry("4_flying", "head", "armor/goggles_t4.glb"),
                entry("4_flying", "upper3", "armor/capelet_t4.glb"),
                entry("4_flying", "upper3", "armor/jetpack_t4_flying.glb"),
                entry("4_flying", "arm_L", "armor/pauldron_mech_L.glb"),
                entry("4_flying", "arm_R", "armor/pauldron_mech_R.glb"),
                entry("4_flying", "elbow_L", "armor/bracer_t4_L.glb"),
                entry("4_flying", "elbow_R", "armor/bracer_t4_R.glb"),
                entry("4_flying", "ankle_LD", "armor/boot_foot_t4_L.glb"),
                entry("4_flying", "ankle_RD", "armor/boot_foot_t4_R.glb"),
                entry("4_flying", "knee_LD", "armor/boot_shaft_t4_L.glb"),
                entry("4_flying", "knee_RD", "armor/boot_shaft_t4_R.glb"),
            ],
        },
    }


def export_blends(out_dir: str, only_filters: Optional[List[str]] = None) -> Tuple[int, dict]:
    jobs = []
    for blend_name, outputs in ASSET_SPECS.items():
        if only_filters and not any(tok in blend_name for tok in only_filters):
            continue
        blend_path = os.path.join(BLEND_DIR, blend_name)
        if not os.path.isfile(blend_path):
            continue
        jobs.append({
            "blend": blend_path,
            "outputs": [
                {"glb": os.path.join(out_dir, rel_glb), "mirror_x": mir}
                for rel_glb, mir in outputs
            ],
        })

    if not jobs:
        print("No matching .blend files found to export.")
        return 0, {}

    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump(jobs, tf, indent=1)
        jobs_path = tf.name
    sockets_path = jobs_path + ".sockets.json"

    extracted_sockets: dict = {}
    try:
        cmd = [BLENDER_EXE, "-b", "--factory-startup", "--python", WORKER_PY, "--", jobs_path, sockets_path]
        res = subprocess.run(cmd, capture_output=True, text=True)
        for line in res.stdout.splitlines():
            if line.startswith("EXPORTED ") or "Error" in line or "Traceback" in line:
                print(line)
        if res.returncode != 0:
            print(res.stdout)
            print(res.stderr)
            raise RuntimeError(f"Blender export worker failed with exit code {res.returncode}")
        if os.path.isfile(sockets_path):
            with open(sockets_path, "r", encoding="utf-8") as f:
                extracted_sockets = json.load(f)
    finally:
        for p in (jobs_path, sockets_path):
            if os.path.isfile(p):
                os.remove(p)
    return len(jobs), extracted_sockets


def compose_derived_assets(out_dir: str, extracted_sockets: Optional[dict] = None) -> None:
    asset_loader.clear_cache()
    overrides = load_socket_overrides(out_dir)
    manifest = build_manifest_dict(overrides=overrides, extracted_sockets=extracted_sockets)
    manifest_path = os.path.join(out_dir, "manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
        f.write("\n")

    mod_cfg = manifest["jetpack_t4_modular"]
    req_jet = [mod_cfg["core"], mod_cfg["wing_L"], mod_cfg["wing_R"], mod_cfg["thruster_L"], mod_cfg["thruster_R"]]
    if all(os.path.isfile(os.path.join(out_dir, r)) for r in req_jet):
        folded = asset_loader.compose_jetpack_t4_parts(out_dir, mod_cfg, wing_open=0.0, flame=0.0)
        flying = asset_loader.compose_jetpack_t4_parts(out_dir, mod_cfg, wing_open=1.0, flame=0.95)
        export_parts_glb(folded, os.path.join(out_dir, "armor", "jetpack_t4_folded.glb"), name="jetpack_t4_folded")
        export_parts_glb(flying, os.path.join(out_dir, "armor", "jetpack_t4_flying.glb"), name="jetpack_t4_flying")
        print("COMPOSED armor/jetpack_t4_folded.glb & armor/jetpack_t4_flying.glb")

    bone_rest: Optional[Dict[str, Tuple[float, float, float]]] = None
    if os.path.isfile(BONES_JSON):
        with open(BONES_JSON, "r", encoding="utf-8") as f:
            raw_b = json.load(f)
        bone_rest = {k: (float(v[0]), float(v[1]), float(v[2])) for k, v in raw_b.items()}

    asm_dir = os.path.join(out_dir, "assembled")
    os.makedirs(asm_dir, exist_ok=True)
    for tier_key, fname in (
        ("2", "tier2_armor.glb"),
        ("3", "tier3_armor.glb"),
        ("4", "tier4_armor_folded.glb"),
        ("4_flying", "tier4_armor_flying.glb"),
    ):
        atts = []
        for entry in manifest["tiers"][tier_key]:
            fpath = os.path.join(out_dir, entry["file"])
            if os.path.isfile(fpath):
                atts.append((
                    entry["bone"],
                    load_parts(
                        fpath,
                        offset=tuple(entry.get("offset", (0.0, 0.0, 0.0))),
                        rot_deg=tuple(entry.get("rot_deg", (0.0, 0.0, 0.0))),
                        scale=float(entry.get("scale", 1.0)),
                    ),
                ))
        if atts:
            export_attachments_glb(atts, os.path.join(asm_dir, fname), bone_rest_pos=bone_rest)
            print(f"COMPOSED assembled/{fname}")


def main():
    parser = argparse.ArgumentParser(description="Export art/blend/*.blend to assets/*.glb + manifest.json")
    parser.add_argument("--out", default=ASSETS_DIR, help="Output assets directory")
    parser.add_argument("--only", nargs="*", default=None, help="Filter .blend filenames containing any token")
    args = parser.parse_args()

    n, extracted_sockets = export_blends(args.out, only_filters=args.only)
    compose_derived_assets(args.out, extracted_sockets=extracted_sockets)
    print(f"Done: exported {n} .blend file(s) -> {args.out}")


if __name__ == "__main__":
    main()
