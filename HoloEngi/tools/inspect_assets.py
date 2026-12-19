#!/usr/bin/env python3
"""Compact diagnostic inspector for HoloEngi assets, manifest, and bone bindings.

Outputs a short JSON summary to stdout so issues can be diagnosed without
reading large scripts or writing long prose descriptions.
"""

import argparse
import json
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFEST_PATH = os.path.join(REPO_ROOT, "assets", "manifest.json")
BONES_PATH = os.path.join(REPO_ROOT, "art", "reference", "bones.json")
ASSETS_DIR = os.path.join(REPO_ROOT, "assets")
BLEND_DIR = os.path.join(REPO_ROOT, "art", "blend")


def inspect(tier_filter=None):
    errors = []
    warnings = []

    if not os.path.isfile(MANIFEST_PATH):
        return {"ok": False, "errors": [f"Missing manifest: {MANIFEST_PATH}"]}
    if not os.path.isfile(BONES_PATH):
        return {"ok": False, "errors": [f"Missing bones.json: {BONES_PATH}"]}

    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        manifest = json.load(f)
    with open(BONES_PATH, "r", encoding="utf-8") as f:
        bones = set(json.load(f).keys())

    def check_glb(rel_path, ctx):
        full = os.path.join(ASSETS_DIR, rel_path.replace("/", os.sep))
        if not os.path.isfile(full):
            errors.append(f"{ctx}: missing file {rel_path}")
            return None
        size = os.path.getsize(full)
        if size == 0:
            errors.append(f"{ctx}: empty file {rel_path}")
        return size

    # Props
    props_summary = {}
    for name, cfg in manifest.get("props", {}).items():
        sz = check_glb(cfg.get("file", ""), f"props.{name}")
        props_summary[name] = {"file": cfg.get("file"), "kb": round(sz / 1024, 1) if sz else 0}

    # Jetpack modular
    jp = manifest.get("jetpack_t4_modular", {})
    jp_bone = jp.get("bone")
    if jp_bone and jp_bone not in bones:
        errors.append(f"jetpack_t4_modular: unknown bone '{jp_bone}'")
    for key in ("core", "wing_L", "wing_R", "thruster_L", "thruster_R"):
        if key in jp:
            check_glb(jp[key], f"jetpack_t4_modular.{key}")

    # Tiers
    tiers_summary = {}
    tiers = manifest.get("tiers", {})
    for t_key, items in tiers.items():
        if tier_filter is not None and str(tier_filter) != str(t_key):
            continue
        entries = []
        for idx, item in enumerate(items):
            bone = item.get("bone")
            rel = item.get("file", "")
            ctx = f"tier.{t_key}[{idx}]"
            if bone not in bones:
                errors.append(f"{ctx}: unknown bone '{bone}'")
            sz = check_glb(rel, ctx)
            entries.append({
                "file": rel,
                "bone": bone,
                "kb": round(sz / 1024, 1) if sz else 0,
            })
        tiers_summary[t_key] = entries if tier_filter is not None else len(entries)

    # Blend source count
    blend_count = 0
    if os.path.isdir(BLEND_DIR):
        blend_count = sum(1 for n in os.listdir(BLEND_DIR) if n.endswith(".blend"))
    else:
        warnings.append("art/blend directory not found")

    result = {
        "ok": len(errors) == 0,
        "format": manifest.get("format"),
        "bones_count": len(bones),
        "blend_sources": blend_count,
        "props": props_summary,
        "tiers": tiers_summary,
        "errors": errors,
        "warnings": warnings,
    }
    return result


def main():
    parser = argparse.ArgumentParser(description="Inspect HoloEngi manifest & assets")
    parser.add_argument("--tier", type=str, default=None, help="Show detailed items for a single tier (1-4)")
    args = parser.parse_args()

    report = inspect(tier_filter=args.tier)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    sys.exit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()
