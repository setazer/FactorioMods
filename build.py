"""Build script for FactorioMods.

Discovers all mods in the repository (including multi-version 1.1 / 2.0 / 2.1
targets and HoloEngi) and writes Factorio-ready zip archives into `out/`.

Usage:
  python build.py                           # clean out/ and build all mods & supported versions
  python build.py AutoCircuit WirePlotter   # build specific mods (all their supported versions)
  python build.py --target 2.1              # build only 2.1 packages
  python build.py --no-clean                # keep existing zips in out/
"""
import argparse
import fnmatch
import importlib.util
import json
import pathlib
import re
import shutil
import zipfile
from contextlib import nullcontext
from typing import Callable, Dict, List, Optional, Tuple

DEFAULT_IGNORE_NAMES = {"README.md", "tests", ".gitignore", ".env", "__pycache__"}
DEFAULT_IGNORE_GLOBS = ("*.pyc", "*.pyo")
TRIPLE_VERSION_MODS = {"b_light_poles-revived", "laborat-revived", "colorimetric-luts-revived", "WirePlotter"}


def _should_ignore(rel_path: pathlib.Path, extra_ignores: List[str]) -> bool:
    parts = rel_path.parts
    if any(part in DEFAULT_IGNORE_NAMES for part in parts):
        return True
    name = rel_path.name
    if any(fnmatch.fnmatch(name, pat) for pat in DEFAULT_IGNORE_GLOBS):
        return True
    rel_posix = rel_path.as_posix()
    for pattern in extra_ignores:
        pat = pattern.rstrip("/")
        if rel_posix == pat or pat in parts or fnmatch.fnmatch(rel_posix, pat) or fnmatch.fnmatch(name, pat):
            return True
    return False


def _make_forced_info(info: dict) -> dict:
    forced = dict(info)
    forced["dependencies"] = [dep.replace("? ", "") for dep in info.get("dependencies", [])]
    forced["name"] = f"{info['name']}-forced"
    forced["title"] = f"{info['title']} Force Full Install"
    return forced


def _transform_21_to_11_info(info: dict) -> dict:
    out = dict(info)
    parts = info["version"].split(".")
    major = parts[0] if len(parts) >= 1 else "1"
    patch = parts[2] if len(parts) >= 3 else "0"
    out["version"] = f"{major}.11.{patch}"
    out["factorio_version"] = "1.1"
    deps = []
    for dep in info.get("dependencies", []):
        if dep.strip() == "? space-age":
            continue
        deps.append(re.sub(r"^base\s*>=\s*2\.1(\.0)?$", "base >= 1.1", dep))
    out["dependencies"] = deps
    return out


def _transform_21_to_20_info(info: dict) -> dict:
    out = dict(info)
    parts = info["version"].split(".")
    major = parts[0] if len(parts) >= 1 else "1"
    patch = parts[2] if len(parts) >= 3 else "0"
    out["version"] = f"{major}.20.{patch}"
    out["factorio_version"] = "2.0"
    out["dependencies"] = [
        re.sub(r"^base\s*>=\s*2\.1(\.0)?$", "base >= 2.0", dep)
        for dep in info.get("dependencies", [])
    ]
    return out


def _transform_recipe_helper_21_info(info: dict) -> dict:
    out = dict(info)
    parts = info["version"].split(".")
    major = parts[0] if len(parts) >= 1 else "1"
    patch = parts[2] if len(parts) >= 3 else "0"
    out["version"] = f"{major}.2.{patch}"
    out["factorio_version"] = "2.1"
    return out


def _zip_mod(
    mod_dir: pathlib.Path,
    out_path: pathlib.Path,
    info_override: Optional[dict] = None,
) -> Tuple[str, str, str, pathlib.Path]:
    with (mod_dir / "info.json").open("r", encoding="utf-8") as f:
        base_info = json.load(f)

    info = info_override if info_override is not None else base_info
    mod_name = info["name"]
    version = info["version"]
    factorio_version = info["factorio_version"]
    extra_ignores = list(base_info.get("package", {}).get("ignore", []))

    root_folder = f"{mod_name}_{version}"
    zip_path = out_path / f"{root_folder}.zip"
    if zip_path.exists():
        zip_path.unlink()

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zipf:
        for item in sorted(mod_dir.rglob("*")):
            if not item.is_file():
                continue
            rel_path = item.relative_to(mod_dir)
            if _should_ignore(rel_path, extra_ignores):
                continue
            arcname = f"{root_folder}/{rel_path.as_posix()}"
            if rel_path.as_posix() == "info.json":
                payload = (json.dumps(info, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
                zipf.writestr(arcname, payload)
            else:
                zipf.writestr(arcname, item.read_bytes())

    return (mod_name, factorio_version, version, zip_path)


def _resolve_targets(info: dict) -> List[Tuple[str, Callable[[dict], Optional[dict]]]]:
    """Return list of (factorio_target, info_transform_fn) pairs for a mod."""
    fv = info.get("factorio_version", "1.1")
    ver_parts = info["version"].split(".")
    minor = ver_parts[1] if len(ver_parts) >= 2 else ""

    if fv == "2.1" and minor == "21":
        targets: List[Tuple[str, Callable[[dict], Optional[dict]]]] = []
        if info.get("name") in TRIPLE_VERSION_MODS:
            targets.append(("1.1", _transform_21_to_11_info))
        targets.extend([
            ("2.0", _transform_21_to_20_info),
            ("2.1", lambda i: None),
        ])
        return targets

    if info.get("name") == "RecipeHelper" and fv == "2.0" and minor == "1":
        return [
            ("2.0", lambda i: None),
            ("2.1", _transform_recipe_helper_21_info),
        ]

    return [(fv, lambda i: None)]


def _build_holo_engi(
    repo_root: pathlib.Path,
    out_path: pathlib.Path,
    target_filter: str,
) -> List[Tuple[str, str, str, pathlib.Path]]:
    pkg_script = repo_root / "HoloEngi" / "tools" / "package_mod.py"
    spec = importlib.util.spec_from_file_location("holo_package_mod", pkg_script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    results: List[Tuple[str, str, str, pathlib.Path]] = []
    targets = ["1.1", "2.0", "2.1"] if target_filter == "all" else [target_filter]
    orig_out = module.OUT_DIR
    module.OUT_DIR = out_path
    try:
        with (module.MOD_DIR / "info.json").open("r", encoding="utf-8") as f:
            base_info = json.load(f)
        for tgt in targets:
            zip_path = module.package_mod(target=tgt, install=False)
            ver = module._compute_version(base_info["version"], tgt)
            results.append((base_info["name"], tgt, ver, zip_path))
    finally:
        module.OUT_DIR = orig_out
    return results


def _discover_standard_mods(repo_root: pathlib.Path) -> List[pathlib.Path]:
    mods = []
    for entry in sorted(repo_root.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_dir():
            continue
        if entry.name in ("out", "media") or entry.name.startswith((".", "__")):
            continue
        if (entry / "info.json").is_file():
            mods.append(entry)
    return mods


def main() -> None:
    parser = argparse.ArgumentParser(description="Build FactorioMods packages into out/")
    parser.add_argument("mods", nargs="*", help="Optional mod folder or info.json names to build (default: all)")
    parser.add_argument("--target", choices=("all", "1.1", "2.0", "2.1"), default="all", help="Filter by Factorio version")
    parser.add_argument("--out", default="out", help="Output directory (default: out)")
    parser.add_argument("--no-clean", action="store_true", help="Do not wipe output directory before building")
    parser.add_argument("--update-2ish", action="store_true", help="Bump factorio-2ish version/changelog via utils.update_2ish")
    args = parser.parse_args()

    repo_root = pathlib.Path.cwd()
    out_path = pathlib.Path(args.out)

    if not args.no_clean:
        shutil.rmtree(out_path, ignore_errors=True)
    out_path.mkdir(parents=True, exist_ok=True)

    wanted = {m.lower() for m in args.mods}
    built: List[Tuple[str, str, str, pathlib.Path]] = []

    for mod_path in _discover_standard_mods(repo_root):
        with (mod_path / "info.json").open("r", encoding="utf-8") as f:
            info = json.load(f)
        if wanted and mod_path.name.lower() not in wanted and info["name"].lower() not in wanted:
            continue

        if mod_path.name == "factorio-2ish":
            if args.target not in ("all", "1.1"):
                continue
            if args.update_2ish:
                from utils import update_2ish
                ctx = update_2ish(mod_path)
            else:
                ctx = nullcontext()
            with ctx:
                with (mod_path / "info.json").open("r", encoding="utf-8") as f:
                    cur_info = json.load(f)
                built.append(_zip_mod(mod_path, out_path, info_override=None))
                built.append(_zip_mod(mod_path, out_path, info_override=_make_forced_info(cur_info)))
            continue

        for tgt, transform in _resolve_targets(info):
            if args.target != "all" and tgt != args.target:
                continue
            built.append(_zip_mod(mod_path, out_path, info_override=transform(info)))

    holo_dir = repo_root / "HoloEngi" / "holo-character"
    if (holo_dir / "info.json").is_file():
        with (holo_dir / "info.json").open("r", encoding="utf-8") as f:
            holo_info = json.load(f)
        if not wanted or "holoengi" in wanted or holo_info["name"].lower() in wanted:
            built.extend(_build_holo_engi(repo_root, out_path, args.target))

    print("\nBuild summary:")
    for mod_name, fv, ver, zpath in built:
        size_kb = zpath.stat().st_size / 1024
        print(f"  [{fv}] {mod_name} {ver} -> {zpath} ({size_kb:.1f} KB)")
    print(f"Total built: {len(built)} package(s)")


if __name__ == "__main__":
    main()
