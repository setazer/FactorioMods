"""Packages holo_engineer into Factorio mod zips for 1.1 (1.11.x), 2.0 (1.20.x), and 2.1 (1.21.x).

Usage:
  python tools/package_mod.py                 # builds default (2.1 -> 1.21.x)
  python tools/package_mod.py --all           # builds 1.11.x, 1.20.x, and 1.21.x
  python tools/package_mod.py --all --install # builds all 3 and installs 1.21.x to %APPDATA%/Factorio/mods
  python tools/package_mod.py --target 1.1    # builds a single target ("1.1", "2.0", or "2.1")
"""
import argparse
import json
import os
import pathlib
import re
import shutil
import zipfile
from typing import Dict, List

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
MOD_DIR = REPO_ROOT / "holo-character"
OUT_DIR = REPO_ROOT / "out"

TARGETS: Dict[str, dict] = {
    "1.1": {
        "minor_prefix": "11",
        "factorio_version": "1.1",
        "dependencies": ["base >= 1.1"],
        "description": "Replaces the Factorio engineer with Holo the Wise Wolf (Spice and Wolf), with 3 armor tiers, player-colored mantle, and multi-character mod support.",
    },
    "2.0": {
        "minor_prefix": "20",
        "factorio_version": "2.0",
        "dependencies": ["base >= 2.0", "? skins-factored >= 1.2.1", "? space-age"],
        "description": None,  # keep source description
    },
    "2.1": {
        "minor_prefix": "21",
        "factorio_version": "2.1",
        "dependencies": ["base >= 2.1", "? skins-factored >= 1.2.1", "? space-age"],
        "description": None,  # keep source description
    },
}


def _compute_version(source_version: str, target: str) -> str:
    """Maps source version 'M.21.P' -> 'M.11.P' / 'M.20.P' / 'M.21.P'."""
    parts = source_version.split(".")
    major = parts[0] if len(parts) >= 1 else "1"
    patch = parts[2] if len(parts) >= 3 else "0"
    return f"{major}.{TARGETS[target]['minor_prefix']}.{patch}"


def _transform_for_target(rel_posix: str, raw: bytes, target: str, version: str, base_info: dict) -> bytes:
    """Applies minimal per-Factorio-branch adaptations when building the zip."""
    if rel_posix == "info.json":
        info = dict(base_info)
        cfg = TARGETS[target]
        info["version"] = version
        info["factorio_version"] = cfg["factorio_version"]
        info["dependencies"] = list(cfg["dependencies"])
        if cfg["description"] is not None:
            info["description"] = cfg["description"]
        return (json.dumps(info, indent=2) + "\n").encode("utf-8")

    if rel_posix == "changelog.txt":
        txt = raw.decode("utf-8")
        txt = re.sub(r"^Version:\s*[^\r\n]+", f"Version: {version}", txt, count=1, flags=re.M)
        return txt.encode("utf-8")

    if target == "1.1":
        if rel_posix == "prototypes/holo-animations.lua":
            txt = raw.decode("utf-8")
            # Remove Factorio 2.0+ sprite usage field
            txt = re.sub(r'^[ \t]*usage\s*=\s*"player",\r?\n', "", txt, flags=re.M)
            # Strip Tier 4 (Space Age Mech Armor) definition & insertion (t4 PNGs are omitted for 1.1)
            txt = re.sub(r"\nlocal tier4 = \{.*?\nlocal armor_animations = \{", "\nlocal armor_animations = {", txt, flags=re.S)
            txt = re.sub(r'\nif mods and mods\["space-age"\] then.*?^end\r?\n', "\n", txt, flags=re.S | re.M)
            return txt.encode("utf-8")

        if rel_posix == "data.lua":
            txt = raw.decode("utf-8")
            # Ensure explicit icon_mipmaps = 4 for Factorio 1.1 (120x64 4-mipmap sheet)
            txt = txt.replace("char.icon_size = 64\n", "char.icon_size = 64\n  char.icon_mipmaps = 4\n")
            txt = txt.replace("corpse.icon_size = 64\n", "corpse.icon_size = 64\n  corpse.icon_mipmaps = 4\n")
            return txt.encode("utf-8")

        if rel_posix == "data-final-fixes.lua":
            txt = raw.decode("utf-8")
            txt = txt.replace("base_char.icon = chars[skin_name].icon\n", "base_char.icon = chars[skin_name].icon\n    base_char.icon_size = 64\n    base_char.icon_mipmaps = 4\n")
            txt = txt.replace("base_corpse.icon = corpses[corpse_name].icon\n", "base_corpse.icon = corpses[corpse_name].icon\n    base_corpse.icon_size = 64\n    base_corpse.icon_mipmaps = 4\n")
            return txt.encode("utf-8")

    return raw


def package_mod(target: str = "2.1", install: bool = False) -> pathlib.Path:
    with (MOD_DIR / "info.json").open("r", encoding="utf-8") as f:
        base_info = json.load(f)
    name = base_info["name"]
    version = _compute_version(base_info["version"], target)
    folder_name = f"{name}_{version}"

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    zip_path = OUT_DIR / f"{folder_name}.zip"
    if zip_path.exists():
        zip_path.unlink()

    file_count = 0
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for item in sorted(MOD_DIR.rglob("*")):
            if not item.is_file():
                continue
            rel_posix = item.relative_to(MOD_DIR).as_posix()
            # For Factorio 1.1, omit unused Space Age Tier 4 sprites (saves ~22 MB)
            if target == "1.1" and rel_posix.startswith("graphics/holo_t4_"):
                continue
            raw = item.read_bytes()
            data = _transform_for_target(rel_posix, raw, target, version, base_info)
            arcname = f"{folder_name}/{rel_posix}"
            zf.writestr(arcname, data)
            file_count += 1

    size_mb = zip_path.stat().st_size / (1024 * 1024)
    print(f"Packaged [{target}] {zip_path} ({size_mb:.2f} MB, {file_count} files)")

    if install:
        appdata = os.getenv("APPDATA")
        if appdata:
            mods_dir = pathlib.Path(appdata) / "Factorio" / "mods"
            if mods_dir.is_dir():
                for old in mods_dir.glob(f"{name}_*.zip"):
                    try:
                        old.unlink()
                    except PermissionError:
                        print(f"Warning: could not remove locked {old}")
                dst = mods_dir / zip_path.name
                shutil.copy2(zip_path, dst)
                print(f"Installed to {dst}")

    return zip_path


def main():
    parser = argparse.ArgumentParser(description="Package holo_engineer for Factorio 1.1 / 2.0 / 2.1")
    parser.add_argument("--all", action="store_true", help="Build packages for 1.1, 2.0, and 2.1")
    parser.add_argument("--target", choices=("1.1", "2.0", "2.1"), default="2.1", help="Single Factorio target")
    parser.add_argument("--install", action="store_true", help="Install the 2.1 (or selected) build to %APPDATA%/Factorio/mods")
    args = parser.parse_args()

    targets: List[str] = ["1.1", "2.0", "2.1"] if args.all else [args.target]
    for tgt in targets:
        do_install = args.install and (tgt == "2.1" or not args.all)
        package_mod(target=tgt, install=do_install)


if __name__ == "__main__":
    main()
