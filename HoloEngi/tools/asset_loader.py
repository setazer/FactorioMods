"""Loads HoloEngi 3D armor & prop assets from assets/manifest.json with dynamic T4 jetpack animation."""
import json
import math
import os
from typing import Dict, List, Tuple

import numpy as np

from asset_io import BoneAttachments, Part, load_parts, transform_parts


def create_cylinder_mesh(
    radius_a: float,
    radius_b: float,
    length: float,
    axis: str = "z",
    center: Tuple[float, float, float] = (0, 0, 0),
    segments: int = 12,
):
    """Tapered cylinder with flat end caps along x, y, or z."""
    half = length * 0.5
    cx, cy, cz = center
    pos, norm, uv, idx = [], [], [], []

    def to_axis(u, v, w):
        if axis == "z":
            return (u + cx, v + cy, w + cz)
        if axis == "y":
            return (u + cx, w + cy, v + cz)
        return (w + cx, u + cy, v + cz)

    def n_to_axis(u, v, w):
        if axis == "z":
            return (u, v, w)
        if axis == "y":
            return (u, w, v)
        return (w, u, v)

    base = 0
    for i in range(segments):
        a0 = 2.0 * math.pi * i / segments
        a1 = 2.0 * math.pi * (i + 1) / segments
        c0, s0 = math.cos(a0), math.sin(a0)
        c1, s1 = math.cos(a1), math.sin(a1)
        pos.append(to_axis(c0 * radius_a, s0 * radius_a, -half))
        pos.append(to_axis(c1 * radius_a, s1 * radius_a, -half))
        pos.append(to_axis(c1 * radius_b, s1 * radius_b, half))
        pos.append(to_axis(c0 * radius_b, s0 * radius_b, half))
        norm.append(n_to_axis(c0, s0, 0.0))
        norm.append(n_to_axis(c1, s1, 0.0))
        norm.append(n_to_axis(c1, s1, 0.0))
        norm.append(n_to_axis(c0, s0, 0.0))
        uv.extend([(0.0, 0.0)] * 4)
        idx.extend([base, base + 1, base + 2, base, base + 2, base + 3])
        base += 4

    for w_end, rad, sgn in [(-half, radius_a, -1.0), (half, radius_b, 1.0)]:
        if rad <= 1e-5:
            continue
        c_idx = base
        pos.append(to_axis(0.0, 0.0, w_end))
        norm.append(n_to_axis(0.0, 0.0, sgn))
        uv.append((0.0, 0.0))
        base += 1
        for i in range(segments + 1):
            a = 2.0 * math.pi * i / segments
            pos.append(to_axis(math.cos(a) * rad, math.sin(a) * rad, w_end))
            norm.append(n_to_axis(0.0, 0.0, sgn))
            uv.append((0.0, 0.0))
        for i in range(segments):
            if sgn > 0:
                idx.extend([c_idx, base + i, base + i + 1])
            else:
                idx.extend([c_idx, base + i + 1, base + i])
        base += segments + 1

    return (
        np.array(pos, dtype=np.float32),
        np.array(norm, dtype=np.float32),
        np.array(uv, dtype=np.float32),
        np.array(idx, dtype=np.uint32),
    )


_PARTS_CACHE: Dict[str, List[Part]] = {}


def clear_cache() -> None:
    _PARTS_CACHE.clear()


def _load_cached(path: str) -> List[Part]:
    ap = os.path.abspath(path)
    if ap not in _PARTS_CACHE:
        _PARTS_CACHE[ap] = load_parts(ap)
    return _PARTS_CACHE[ap]


def _dim_wing_emissive(parts: List[Part], dim_col=(0.42, 0.30, 0.16, 1.0)) -> List[Part]:
    out: List[Part] = []
    for pos, norm, uv, idx, col, flags in parts:
        fl = dict(flags)
        if fl.get("emissive"):
            fl["emissive"] = False
            out.append((pos, norm, uv, idx, dim_col, fl))
        else:
            out.append((pos, norm, uv, idx, col, fl))
    return out


def _strip_tint(parts: List[Part], override_col=(0.52, 0.16, 0.16, 1.0)) -> List[Part]:
    out: List[Part] = []
    for pos, norm, uv, idx, col, flags in parts:
        fl = dict(flags)
        if fl.get("tintable"):
            fl["tintable"] = False
            out.append((pos, norm, uv, idx, override_col, fl))
        else:
            out.append((pos, norm, uv, idx, col, fl))
    return out


def build_thruster_flame_parts(flame: float) -> List[Part]:
    """Dual-layer tapered thruster fire in pod-local space (nozzle exit at y ~ -0.82)."""
    if flame <= 0.02:
        return []
    ps: List[Part] = []
    c_len = 0.72 * flame
    c_rad_top = 0.38 * (0.78 + 0.22 * min(1.0, flame))
    c_rad_mid = 0.29 * (0.78 + 0.22 * min(1.0, flame))
    throat = create_cylinder_mesh(
        c_rad_mid, c_rad_top, c_len, axis="y",
        center=(0.0, -0.82 - c_len * 0.5, 0.0), segments=16,
    )
    ps.append((*throat, (1.0, 0.96, 0.76, 1.0), {"emissive": True, "tintable": False}))

    t_len = 2.05 * flame
    tail = create_cylinder_mesh(
        0.02, c_rad_mid * 1.02, t_len, axis="y",
        center=(0.0, -0.82 - c_len - t_len * 0.5 + 0.05, 0.0), segments=16,
    )
    ps.append((*tail, (1.0, 0.50, 0.10, 1.0), {"emissive": True, "tintable": False}))
    return ps


def compose_jetpack_t4_parts(
    base_dir: str,
    modular_cfg: dict,
    wing_open: float = 0.0,
    flame: float = 0.0,
) -> List[Part]:
    """Composes the T4 Space Age mech jetpack in upper3-local space for any wing_open (0..1) and flame."""
    w = max(0.0, min(1.0, float(wing_open)))
    parts: List[Part] = []

    core_path = os.path.join(base_dir, modular_cfg["core"])
    parts.extend(_load_cached(core_path))

    hx, hy, hz = modular_cfg.get("wing_hinge_offset", [1.15, 0.50, -2.02])
    ry_mag = 56.0 - 34.0 * w
    rz_mag = -64.0 + 88.0 * w
    wing_emissive = w > 0.35

    for key, sgn in (("wing_L", 1.0), ("wing_R", -1.0)):
        w_parts = _load_cached(os.path.join(base_dir, modular_cfg[key]))
        if not wing_emissive:
            w_parts = _dim_wing_emissive(w_parts)
        parts.extend(transform_parts(
            w_parts,
            offset=(sgn * float(hx), float(hy), float(hz)),
            rot_deg=(0.0, sgn * ry_mag, sgn * rz_mag),
        ))

    pod_rx = 22.0 + 10.0 * w
    pod_rz_mag = 12.0 + 6.0 * w
    pod_x = 1.30 + 0.18 * w
    pod_y = -0.42
    pod_z = -2.18
    flame_local = build_thruster_flame_parts(flame)

    for key, sgn in (("thruster_L", 1.0), ("thruster_R", -1.0)):
        thr_path = os.path.join(base_dir, modular_cfg[key])
        thr_parts = list(_load_cached(thr_path))
        if flame_local:
            thr_parts.extend(flame_local)
        parts.extend(transform_parts(
            thr_parts,
            offset=(sgn * pod_x, pod_y, pod_z),
            rot_deg=(pod_rx, 0.0, sgn * pod_rz_mag),
        ))

    return parts


def load_tier_attachments_from_manifest(
    manifest_path: str,
    tier: int,
    tint_cape: bool = True,
    wing_open: float = 0.0,
    flame: float = 0.0,
) -> BoneAttachments:
    """Loads BoneAttachments for tier 1..4 from manifest.json, with animated T4 modular jetpack."""
    if tier <= 1:
        return []
    manifest_abs = os.path.abspath(manifest_path)
    base_dir = os.path.dirname(manifest_abs)
    with open(manifest_abs, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    tier_key = str(tier)
    entries = manifest.get("tiers", {}).get(tier_key, [])
    modular_cfg = manifest.get("jetpack_t4_modular")

    attachments: BoneAttachments = []
    for entry in entries:
        bone = entry["bone"]
        rel_file = entry["file"]
        if tier >= 4 and modular_cfg and "jetpack_t4_" in rel_file:
            parts = compose_jetpack_t4_parts(base_dir, modular_cfg, wing_open=wing_open, flame=flame)
        else:
            file_path = os.path.join(base_dir, rel_file)
            off = tuple(entry.get("offset", (0.0, 0.0, 0.0)))
            rot = tuple(entry.get("rot_deg", (0.0, 0.0, 0.0)))
            scl = float(entry.get("scale", 1.0))
            if off == (0.0, 0.0, 0.0) and rot == (0.0, 0.0, 0.0) and abs(scl - 1.0) < 1e-6:
                parts = list(_load_cached(file_path))
            else:
                parts = load_parts(file_path, offset=off, rot_deg=rot, scale=scl)

        if not tint_cape:
            cape_col = (0.52, 0.16, 0.16, 1.0) if tier == 3 else (0.56, 0.14, 0.16, 1.0)
            parts = _strip_tint(parts, override_col=cape_col)
        attachments.append((bone, parts))
    return attachments
