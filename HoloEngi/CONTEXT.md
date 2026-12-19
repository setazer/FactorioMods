# HoloEngi — Project Context (Quick Reference)

Factorio character mod (1.1 / 2.0 / 2.1) rendering Holo (MMD PMX rig) + modular 3D armor/props in Blender EEVEE.

## Directory Layout
- `art/blend/*.blend` — source Blender files for armor pieces & props
- `art/reference/bones.json` — canonical bone names & rest positions (OpenGL RH: +X left, +Y up, +Z forward, 1 unit = 1 MMD unit)
- `assets/manifest.json` — data-driven config mapping tiers (`1`–`4`), props, and `jetpack_t4_modular` to `.glb` files, bone names, offsets, rotations, and scales
- `assets/armor/*.glb`, `assets/props/*.glb` — exported 3D meshes consumed by the renderer
- `holo-character/` — Factorio mod root (`data.lua`, `prototypes/holo-animations.lua`, `graphics/*.png`)
- `tools/` — Python pipeline scripts
- `out/`, `preview/` — generated build/preview artifacts (ignored by git)

## Key Rig Bones (`art/reference/bones.json`)
- Torso/Head: `master`, `center`, `groove`, `lower`, `upper1`, `upper2`, `upper3`, `neck`, `head`, `ear_L`, `ear_R`, `neckle0`, `neckle1`
- Arms: `sh_L/R`, `arm_L/R`, `elbow_L/R`, `wrist_L/R`, `thumb_L/R_tip`
- Legs: `leg_LD/RD`, `knee_LD/RD`, `ankle_LD/RD`, `toe_L/R`
- Tail: `tail1`..`tail5`

## Material Conventions
- Tintable (player color mask): material `extras.tintable=true` or material/mesh name contains `_tint`
- Emissive (light layer): material `extras.emissive=true`, `emissiveFactor > 0.05`, or name contains `_emissive`

## Common Commands
```powershell
# 1. Inspect manifest, bones, and .glb assets (compact JSON diagnostics)
python tools/inspect_assets.py
python tools/inspect_assets.py --tier 4

# 2. Export art/blend/*.blend -> assets/*.glb + manifest.json
python tools/blender_export.py
python tools/blender_export.py --only capelet goggles

# 2b. Full-tier Blender assembly scene with bone sockets (Empties)
python tools/tier_scene.py --build --tier 4
python tools/tier_scene.py --sync --tier 4

# 3. Build Factorio sprite sheets & icons
python tools/build_mod_blender.py --tiers 1,2,3,4 --anims all --samples 12
python tools/build_mod_blender.py --tiers 4 --anims idle,running --skip-icons

# 4. Build showcase WebM previews & gallery stills
python tools/build_previews.py

# 5. Package mod zip (and optionally install to %APPDATA%/Factorio/mods)
python tools/package_mod.py --all
python tools/package_mod.py --target 2.1 --install
```
