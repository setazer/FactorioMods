"""Procedural 3D armor & accessory meshes for Holo armor-tier concepts.

Each attachment is a tuple:
  (bone_key, mesh_parts_list)
where each mesh part is:
  (pos, norm, uv, idx, rgba_color, flags_dict)
flags_dict keys:
  - emissive: bool (renders bright + added to light glow pass)
  - tintable: bool (eligible for Factorio apply_runtime_tint mask)
"""
import math
from typing import Dict, List, Tuple
import numpy as np

from renderer import create_box_mesh, create_cylinder_mesh, _xform_mesh


Part = Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, Tuple[float, float, float, float], dict]
BoneAttachments = List[Tuple[str, List[Part]]]


def _p(mesh, col, emissive: bool = False, tintable: bool = False) -> Part:
    return (*mesh, col, {"emissive": emissive, "tintable": tintable})


def _create_cone_skirt(
    r_top: float,
    r_bot: float,
    height: float,
    segments: int = 18,
    center=(0.0, 0.0, 0.0),
    z_scale: float = 0.85,
    back_drop: float = 0.0,
    front_gap_rad: float = 0.0,
):
    """Open tapered mantle/capelet mesh around Y axis (+Y top to bottom).
    front_gap_rad > 0 leaves an opening in the +Z front so necklace/blouse stay visible!
    """
    cx, cy, cz = center
    pos, norm, uv, idx = [], [], [], []
    # Angle 0 is +Z (front), pi is -Z (back)
    start_a = front_gap_rad * 0.5
    end_a = 2.0 * math.pi - front_gap_rad * 0.5
    steps = segments
    for i in range(steps + 1):
        a = start_a + (end_a - start_a) * (i / steps)
        sa, ca = math.sin(a), math.cos(a)
        # Extra drape length toward the back (-Z where ca < 0)
        back_factor = max(0.0, -ca)
        h_local = height + back_drop * back_factor
        # Top ring
        x0 = cx + sa * r_top
        y0 = cy
        z0 = cz + ca * r_top * z_scale
        # Bottom ring
        x1 = cx + sa * r_bot
        y1 = cy - h_local
        z1 = cz + ca * r_bot * z_scale
        # Outward normal
        nx, ny, nz = sa, 0.25, ca / max(z_scale, 0.2)
        nl = math.sqrt(nx * nx + ny * ny + nz * nz)
        nx, ny, nz = nx / nl, ny / nl, nz / nl
        pos.append((x0, y0, z0))
        pos.append((x1, y1, z1))
        norm.append((nx, ny, nz))
        norm.append((nx, ny, nz))
        uv.append((0.0, 0.0))
        uv.append((0.0, 1.0))

    for i in range(steps):
        b = i * 2
        idx.extend([b, b + 1, b + 3, b, b + 3, b + 2])

    return (
        np.array(pos, dtype=np.float32),
        np.array(norm, dtype=np.float32),
        np.array(uv, dtype=np.float32),
        np.array(idx, dtype=np.uint32),
    )


def _create_torus_ring(
    major_r: float,
    minor_r: float,
    major_segs: int = 24,
    minor_segs: int = 8,
    center=(0.0, 0.0, 0.0),
    plane: str = "xy",
):
    """Torus ring for halos, rune rings, or collars."""
    cx, cy, cz = center
    pos, norm, uv, idx = [], [], [], []
    for i in range(major_segs + 1):
        u = 2.0 * math.pi * i / major_segs
        cu, su = math.cos(u), math.sin(u)
        for j in range(minor_segs + 1):
            v = 2.0 * math.pi * j / minor_segs
            cv, sv = math.cos(v), math.sin(v)
            r = major_r + minor_r * cv
            if plane == "xy":
                px, py, pz = r * cu, r * su, minor_r * sv
                nx, ny, nz = cv * cu, cv * su, sv
            else:  # xz horizontal
                px, py, pz = r * cu, minor_r * sv, r * su
                nx, ny, nz = cv * cu, sv, cv * su
            pos.append((px + cx, py + cy, pz + cz))
            norm.append((nx, ny, nz))
            uv.append((0.0, 0.0))
    stride = minor_segs + 1
    for i in range(major_segs):
        for j in range(minor_segs):
            a = i * stride + j
            b = (i + 1) * stride + j
            idx.extend([a, b, b + 1, a, b + 1, a + 1])
    return (
        np.array(pos, dtype=np.float32),
        np.array(norm, dtype=np.float32),
        np.array(uv, dtype=np.float32),
        np.array(idx, dtype=np.uint32),
    )


# ---------------------------------------------------------------------------
# Reusable modular accessory builders (coordinates relative to attached bone!)
# ---------------------------------------------------------------------------

def _goggles_head(glow: bool = False, lens_col=(0.25, 0.72, 0.85, 1.0)) -> List[Part]:
    """Factorio engineer goggles resting clearly ON TOP of bangs/forehead between Holo's wolf ears."""
    # Bangs surface relative to head bone: at y=2.0..2.4, z_max=1.78..1.85, x_max=1.35..1.40
    brass = (0.76, 0.56, 0.22, 1.0)
    strap = (0.28, 0.16, 0.09, 1.0)
    dark = (0.16, 0.17, 0.20, 1.0)
    parts = [
        # Leather strap wrapping cleanly outside hair around crown
        _p(_xform_mesh(_create_torus_ring(1.48, 0.15, major_segs=24, minor_segs=6, plane="xz"), rx_deg=-10.0, offset=(0.0, 2.00, 0.18)), strap),
        # Left & right brass goggle housings sitting proud on forehead bangs
        _p(_xform_mesh(create_cylinder_mesh(0.50, 0.52, 0.46, axis="z"), rx_deg=-24.0, ry_deg=22.0, offset=(0.60, 2.18, 1.72)), brass),
        _p(_xform_mesh(create_cylinder_mesh(0.50, 0.52, 0.46, axis="z"), rx_deg=-24.0, ry_deg=-22.0, offset=(-0.60, 2.18, 1.72)), brass),
        # Dark outer bezel rings for strong contrast against orange hair
        _p(_xform_mesh(create_cylinder_mesh(0.54, 0.54, 0.12, axis="z"), rx_deg=-24.0, ry_deg=22.0, offset=(0.64, 2.23, 1.86)), dark),
        _p(_xform_mesh(create_cylinder_mesh(0.54, 0.54, 0.12, axis="z"), rx_deg=-24.0, ry_deg=-22.0, offset=(-0.64, 2.23, 1.86)), dark),
        # Center bridge
        _p(_xform_mesh(create_box_mesh((0.52, 0.20, 0.24)), rx_deg=-24.0, offset=(0.0, 2.22, 1.88)), dark),
        # Lenses protruding slightly in front of bezel
        _p(_xform_mesh(create_cylinder_mesh(0.39, 0.37, 0.14, axis="z"), rx_deg=-24.0, ry_deg=22.0, offset=(0.66, 2.26, 1.94)), lens_col, emissive=glow),
        _p(_xform_mesh(create_cylinder_mesh(0.39, 0.37, 0.14, axis="z"), rx_deg=-24.0, ry_deg=-22.0, offset=(-0.66, 2.26, 1.94)), lens_col, emissive=glow),
    ]
    return parts


def _pauldrons_pair(style: str = "steel") -> BoneAttachments:
    """Shoulder armor attached to arm_L and arm_R so it moves cleanly with arms."""
    if style == "steel":
        main = (0.40, 0.43, 0.48, 1.0)
        trim = (0.64, 0.48, 0.22, 1.0)
        sz = (1.35, 0.85, 1.45)
        tint = False
    elif style == "power":
        main = (0.34, 0.38, 0.44, 1.0)
        trim = (0.82, 0.56, 0.18, 1.0)
        sz = (1.75, 1.05, 1.75)
        tint = True
    else:  # mech
        main = (0.28, 0.33, 0.40, 1.0)
        trim = (0.90, 0.60, 0.18, 1.0)
        sz = (1.95, 1.15, 1.95)
        tint = True

    def side(sgn: float) -> List[Part]:
        # Positioned cleanly ABOVE & OUTSIDE the domed shoulder mantle so zero cloth slices through pauldrons!
        ox = sgn * (0.76 if style in ("power", "mech") else 0.56)
        oy = 0.44 if style in ("power", "mech") else 0.28
        tilt = -sgn * 30.0
        ps = [
            _p(_xform_mesh(create_box_mesh(sz), rz_deg=tilt, offset=(ox, oy, 0.0)), main, tintable=tint),
            _p(_xform_mesh(create_box_mesh((sz[0] * 1.04, 0.22, sz[2] * 1.04)), rz_deg=tilt, offset=(ox + sgn * 0.08, oy - 0.40, 0.0)), trim),
        ]
        if style in ("power", "mech"):
            ps.append(_p(_xform_mesh(create_box_mesh((0.35, 0.28, 0.85)), rz_deg=tilt, offset=(ox + sgn * 0.40, oy + 0.30, 0.0)), (0.30, 0.88, 1.0, 1.0), emissive=True))
        return ps

    return [("arm_L", side(1.0)), ("arm_R", side(-1.0))]


def _bracers_pair(col=(0.40, 0.43, 0.48, 1.0), trim=(0.64, 0.48, 0.22, 1.0), glow: bool = False) -> BoneAttachments:
    """Armored forearm bracers on elbow_L / elbow_R."""
    def side(sgn: float) -> List[Part]:
        # Forearm runs from elbow toward wrist: approx (+1.73*sgn, -1.77, +0.57)
        ps = [
            _p(_xform_mesh(create_cylinder_mesh(0.46, 0.38, 1.45, axis="y"), rx_deg=14.0, rz_deg=sgn * 44.0, offset=(sgn * 1.05, -1.05, 0.30)), col),
            _p(_xform_mesh(create_cylinder_mesh(0.49, 0.49, 0.22, axis="y"), rx_deg=14.0, rz_deg=sgn * 44.0, offset=(sgn * 0.72, -0.72, 0.20)), trim),
        ]
        if glow:
            ps.append(_p(_xform_mesh(create_cylinder_mesh(0.44, 0.44, 0.18, axis="y"), rx_deg=14.0, rz_deg=sgn * 44.0, offset=(sgn * 1.28, -1.28, 0.36)), (0.30, 0.90, 1.0, 1.0), emissive=True))
        return ps
    return [("elbow_L", side(1.0)), ("elbow_R", side(-1.0))]


def _exo_greaves_pair(glow: bool = True) -> BoneAttachments:
    """Armored shin/boot stabilizers for Mech Armor on knee_LD / knee_RD."""
    steel = (0.28, 0.32, 0.38, 1.0)
    trim = (0.82, 0.56, 0.18, 1.0)
    cyan = (0.30, 0.90, 1.0, 1.0)

    def side(sgn: float) -> List[Part]:
        ps = [
            _p(create_box_mesh((0.92, 0.85, 0.72), (0.0, -0.15, 0.42)), steel, tintable=True),
            _p(create_box_mesh((0.96, 0.22, 0.76), (0.0, 0.18, 0.44)), trim),
            _p(_xform_mesh(create_box_mesh((0.34, 2.6, 0.95)), rx_deg=6.0, offset=(sgn * 0.55, -2.35, -0.15)), steel),
            _p(create_cylinder_mesh(0.24, 0.30, 0.55, axis="y", center=(sgn * 0.55, -3.75, -0.35)), (0.18, 0.20, 0.24, 1.0)),
        ]
        if glow:
            ps.append(_p(create_cylinder_mesh(0.20, 0.12, 0.55, axis="y", center=(sgn * 0.55, -4.15, -0.38)), cyan, emissive=True))
        return ps
    return [("knee_LD", side(1.0)), ("knee_RD", side(-1.0))]


# ---------------------------------------------------------------------------
# Protective footwear & lower-body armor variants for Concept 3 (T3 & T4)
# ---------------------------------------------------------------------------

def _protective_boot_foot(
    main_col,
    sole_col=(0.12, 0.12, 0.14, 1.0),
    toe_col=(0.30, 0.34, 0.40, 1.0),
    trim_col=(0.78, 0.56, 0.20, 1.0),
    glow_sole: bool = False,
    glow_col=(1.0, 0.74, 0.24, 1.0),
    chunky: float = 1.0,
) -> BoneAttachments:
    """Snug protective boot foot + armored toe cap + thick lugged sole on ankle_LD / ankle_RD."""
    def side(sgn: float) -> List[Part]:
        dx = sgn * 0.06
        w = 1.24 * chunky
        ps = [
            # Thick treaded rubber/steel sole
            _p(create_box_mesh((w * 1.05, 0.28, 2.60), (dx, -0.80, 0.62)), sole_col),
            # Main armored boot upper wrapping foot & heel
            _p(create_box_mesh((w, 0.78, 2.40), (dx, -0.34, 0.56)), main_col),
            # Sloped steel toe cap
            _p(_xform_mesh(create_box_mesh((w * 0.98, 0.62, 0.92)), rx_deg=14.0, offset=(dx, -0.44, 1.48)), toe_col),
            # Brass/gold heel & instep strap
            _p(create_box_mesh((w * 1.06, 0.20, 0.36), (dx, -0.10, 0.68)), trim_col),
            _p(create_box_mesh((w * 1.04, 0.48, 0.30), (dx, -0.46, -0.58)), toe_col),
        ]
        if glow_sole:
            ps.append(_p(create_box_mesh((w * 0.90, 0.16, 0.68), (dx, -0.82, -0.20)), glow_col, emissive=True))
            ps.append(_p(create_box_mesh((w * 0.90, 0.16, 0.68), (dx, -0.82, 1.25)), glow_col, emissive=True))
        return ps
    return [("ankle_LD", side(1.0)), ("ankle_RD", side(-1.0))]


def _lower_armor_variant_a(tier: int) -> BoneAttachments:
    """Variant A: Tall leather-and-steel adventurer boots + knee guards + hip holster/plates."""
    leather = (0.30, 0.17, 0.10, 1.0)
    dark_l = (0.20, 0.12, 0.08, 1.0)
    steel = (0.30, 0.34, 0.40, 1.0)
    trim = (0.82, 0.58, 0.20, 1.0)
    amber = (1.0, 0.74, 0.24, 1.0)

    is_t4 = tier >= 4
    atts: BoneAttachments = []
    # Foot armor
    atts += _protective_boot_foot(
        main_col=steel if is_t4 else leather,
        toe_col=steel,
        trim_col=trim,
        glow_sole=is_t4,
        glow_col=amber,
        chunky=1.08 if is_t4 else 1.0,
    )

    # Tall boot shaft + shin plates + kneepads on knee_LD/RD
    def shin(sgn: float) -> List[Part]:
        ps = [
            # Tall leather boot shaft hugging calf cleanly
            _p(_xform_mesh(create_cylinder_mesh(0.58, 0.76, 3.65, axis="y"), rx_deg=-4.0, rz_deg=sgn * 3.5, offset=(sgn * 0.16, -2.85, -0.18)), dark_l if is_t4 else leather),
            # Top cuff & brass buckle strap
            _p(_xform_mesh(create_cylinder_mesh(0.80, 0.82, 0.36, axis="y"), rx_deg=-4.0, rz_deg=sgn * 3.5, offset=(sgn * 0.10, -1.10, -0.06)), trim),
            _p(_xform_mesh(create_cylinder_mesh(0.70, 0.72, 0.22, axis="y"), rx_deg=-4.0, rz_deg=sgn * 3.5, offset=(sgn * 0.22, -3.20, -0.22)), trim),
            # Steel knee guard
            _p(create_box_mesh((1.05, 0.95, 0.78), (sgn * 0.04, -0.15, 0.52)), steel, tintable=True),
            _p(create_box_mesh((1.10, 0.20, 0.82), (sgn * 0.04, 0.22, 0.54)), trim),
        ]
        if is_t4:
            # Front armored greave plate + side thruster fin
            ps.append(_p(_xform_mesh(create_box_mesh((0.96, 2.85, 0.42)), rx_deg=-4.0, rz_deg=sgn * 3.5, offset=(sgn * 0.18, -2.65, 0.46)), steel, tintable=True))
            ps.append(_p(_xform_mesh(create_box_mesh((0.36, 2.40, 0.85)), rx_deg=4.0, offset=(sgn * 0.84, -2.55, -0.22)), steel))
            ps.append(_p(create_cylinder_mesh(0.24, 0.30, 0.52, axis="y", center=(sgn * 0.86, -3.85, -0.38)), (0.16, 0.18, 0.22, 1.0)))
            ps.append(_p(create_cylinder_mesh(0.20, 0.10, 0.55, axis="y", center=(sgn * 0.86, -4.28, -0.40)), amber, emissive=True))
        return ps

    atts += [("knee_LD", shin(1.0)), ("knee_RD", shin(-1.0))]

    # Thigh strap / holster on T3, armored thigh guard plates on T4
    def thigh(sgn: float) -> List[Part]:
        ps = [
            _p(create_cylinder_mesh(0.95, 0.92, 0.28, axis="y", center=(sgn * 0.08, -2.05, -0.10)), dark_l),
        ]
        if is_t4:
            ps.append(_p(_xform_mesh(create_box_mesh((0.34, 2.35, 1.45)), rz_deg=-sgn * 6.0, offset=(sgn * 1.05, -2.15, -0.05)), steel, tintable=True))
            ps.append(_p(_xform_mesh(create_box_mesh((0.38, 0.24, 1.50)), rz_deg=-sgn * 6.0, offset=(sgn * 1.08, -1.05, -0.05)), trim))
        else:
            if sgn < 0:  # right thigh utility holster pouch
                ps.append(_p(create_box_mesh((0.55, 1.35, 1.05), (-1.08, -2.15, 0.02)), leather))
                ps.append(_p(create_box_mesh((0.58, 0.22, 1.08), (-1.10, -1.62, 0.02)), trim))
        return ps

    atts += [("leg_LD", thigh(1.0)), ("leg_RD", thigh(-1.0))]
    return atts


def _lower_armor_variant_b(tier: int) -> BoneAttachments:
    """Variant B: Heavy armored exo-boots + crimson/steel segmented hip tassets (battle skirt plates)."""
    steel = (0.28, 0.32, 0.38, 1.0)
    dark_s = (0.18, 0.21, 0.26, 1.0)
    crimson = (0.54, 0.14, 0.16, 1.0)
    trim = (0.86, 0.62, 0.20, 1.0)
    amber = (1.0, 0.74, 0.24, 1.0)

    is_t4 = tier >= 4
    atts: BoneAttachments = []
    atts += _protective_boot_foot(
        main_col=steel,
        toe_col=dark_s,
        trim_col=trim,
        glow_sole=is_t4,
        glow_col=amber,
        chunky=1.14 if is_t4 else 1.06,
    )

    # Armored greave boots on knee_LD/RD
    def shin(sgn: float) -> List[Part]:
        ps = [
            _p(_xform_mesh(create_cylinder_mesh(0.64, 0.84, 3.85, axis="y"), rx_deg=-4.0, rz_deg=sgn * 3.5, offset=(sgn * 0.16, -2.75, -0.18)), steel, tintable=True),
            _p(_xform_mesh(create_box_mesh((1.12, 1.05, 0.86)), offset=(sgn * 0.04, -0.10, 0.54)), dark_s),
            _p(_xform_mesh(create_box_mesh((1.16, 0.24, 0.90)), offset=(sgn * 0.04, 0.30, 0.56)), trim),
            # Front shin ridge
            _p(_xform_mesh(create_box_mesh((0.52, 2.75, 0.48)), rx_deg=-4.0, rz_deg=sgn * 3.5, offset=(sgn * 0.16, -2.45, 0.54)), dark_s),
        ]
        if is_t4:
            # External pneumatic piston + ankle hover jet
            ps.append(_p(_xform_mesh(create_cylinder_mesh(0.16, 0.16, 3.20, axis="y"), rx_deg=-4.0, rz_deg=sgn * 3.5, offset=(sgn * 0.90, -2.30, -0.10)), trim))
            ps.append(_p(create_cylinder_mesh(0.28, 0.34, 0.60, axis="y", center=(sgn * 0.86, -3.95, -0.30)), dark_s))
            ps.append(_p(create_cylinder_mesh(0.22, 0.10, 0.62, axis="y", center=(sgn * 0.86, -4.42, -0.32)), amber, emissive=True))
        return ps

    atts += [("knee_LD", shin(1.0)), ("knee_RD", shin(-1.0))]

    # Segmented armored hip tassets attached to legs (move with stride, open at front & back for tail!)
    def tasset(sgn: float) -> List[Part]:
        ps = [
            # Upper crimson+gold plate
            _p(_xform_mesh(create_box_mesh((0.32, 2.65, 2.05)), rz_deg=-sgn * 14.0, offset=(sgn * 1.18, -1.45, -0.05)), crimson, tintable=True),
            _p(_xform_mesh(create_box_mesh((0.36, 0.26, 2.10)), rz_deg=-sgn * 14.0, offset=(sgn * 1.36, -2.72, -0.05)), trim),
            # Steel reinforcement crest on outer face
            _p(_xform_mesh(create_box_mesh((0.20, 1.55, 1.15)), rz_deg=-sgn * 14.0, offset=(sgn * 1.34, -1.25, -0.05)), steel),
        ]
        if is_t4:
            ps.append(_p(_xform_mesh(create_box_mesh((0.22, 0.85, 0.22)), rz_deg=-sgn * 14.0, offset=(sgn * 1.44, -1.45, -0.05)), amber, emissive=True))
        return ps

    atts += [("leg_LD", tasset(1.0)), ("leg_RD", tasset(-1.0))]

    # Armored belt buckle on lower body
    atts.append(("lower", [
        _p(create_cylinder_mesh(1.58, 1.62, 0.52, axis="y", center=(0.0, -0.25, -0.05)), dark_s),
        _p(create_box_mesh((0.75, 0.60, 0.34), (0.0, -0.25, 1.48)), trim),
    ]))
    return atts


def _lower_armor_variant_c(tier: int) -> BoneAttachments:
    """Variant C: Tactical armored boots + sleek external Factorio exoskeleton leg struts (keeps pants visible!)."""
    leather = (0.22, 0.16, 0.13, 1.0)
    steel = (0.32, 0.36, 0.42, 1.0)
    dark_s = (0.16, 0.18, 0.22, 1.0)
    trim = (0.84, 0.58, 0.18, 1.0)
    amber = (1.0, 0.74, 0.24, 1.0)

    is_t4 = tier >= 4
    atts: BoneAttachments = []
    atts += _protective_boot_foot(
        main_col=dark_s if is_t4 else leather,
        toe_col=steel,
        trim_col=trim,
        glow_sole=is_t4,
        glow_col=amber,
        chunky=1.06 if is_t4 else 1.0,
    )

    # Mid-calf combat boots + external exo-strut along shin
    def shin(sgn: float) -> List[Part]:
        ps = [
            # Mid-calf rugged combat boot shaft
            _p(_xform_mesh(create_cylinder_mesh(0.58, 0.68, 2.75, axis="y"), rx_deg=-4.0, rz_deg=sgn * 3.5, offset=(sgn * 0.20, -3.25, -0.24)), dark_s if is_t4 else leather),
            _p(_xform_mesh(create_cylinder_mesh(0.71, 0.72, 0.26, axis="y"), rx_deg=-4.0, rz_deg=sgn * 3.5, offset=(sgn * 0.14, -1.95, -0.14)), trim),
            # Compact rounded knee hinge cap
            _p(create_cylinder_mesh(0.42, 0.42, 0.36, axis="x", center=(sgn * 0.78, -0.05, -0.05)), trim),
            _p(create_box_mesh((0.88, 0.72, 0.52), (sgn * 0.04, -0.08, 0.46)), steel),
        ]
        if is_t4:
            # Sleek external Factorio exoskeleton strut connecting knee hinge to ankle!
            ps.append(_p(_xform_mesh(create_box_mesh((0.26, 3.95, 0.34)), rx_deg=-4.0, rz_deg=sgn * 3.5, offset=(sgn * 0.88, -2.05, -0.12)), steel))
            ps.append(_p(create_cylinder_mesh(0.32, 0.32, 0.36, axis="x", center=(sgn * 0.84, -4.00, -0.24)), trim))
            ps.append(_p(create_box_mesh((0.22, 1.45, 0.22), (sgn * 0.94, -2.05, -0.12)), amber, emissive=True))
        return ps

    atts += [("knee_LD", shin(1.0)), ("knee_RD", shin(-1.0))]

    # External thigh exo-strut (T4) + utility belt pouches (T3/T4)
    def thigh(sgn: float) -> List[Part]:
        ps = [
            _p(create_cylinder_mesh(0.92, 0.90, 0.24, axis="y", center=(sgn * 0.08, -2.20, -0.10)), dark_s),
        ]
        if is_t4:
            ps.append(_p(create_box_mesh((0.28, 4.10, 0.38), (sgn * 1.02, -2.25, -0.05)), steel))
            ps.append(_p(create_cylinder_mesh(0.38, 0.38, 0.34, axis="x", center=(sgn * 1.05, -0.30, -0.05)), trim))
            ps.append(_p(create_box_mesh((0.22, 1.60, 0.22), (sgn * 1.08, -2.25, -0.05)), amber, emissive=True))
        return ps

    atts += [("leg_LD", thigh(1.0)), ("leg_RD", thigh(-1.0))]

    # Utility belt with brass pouches on lower body
    atts.append(("lower", [
        _p(create_cylinder_mesh(1.56, 1.60, 0.44, axis="y", center=(0.0, -0.22, -0.05)), leather),
        _p(create_box_mesh((0.62, 0.78, 0.56), (1.42, -0.30, 0.35)), leather),
        _p(create_box_mesh((0.62, 0.78, 0.56), (-1.42, -0.30, 0.35)), leather),
        _p(create_box_mesh((0.55, 0.48, 0.28), (0.0, -0.22, 1.48)), trim),
    ]))
    return atts


def _loft_rings_mesh(rings: np.ndarray, cap_start: bool = False, cap_end: bool = False):
    """Creates a smooth-shaded triangle mesh by lofting a stack of (M, N, 3) closed rings.
    Computes area-weighted smooth vertex normals so organic curved leather looks like a Blender sculpt!
    """
    m, n, _ = rings.shape
    verts = rings.reshape(-1, 3).astype(np.float32)
    tris = []
    for i in range(m - 1):
        r0 = i * n
        r1 = (i + 1) * n
        for j in range(n):
            jn = (j + 1) % n
            a, b, c, d = r0 + j, r0 + jn, r1 + jn, r1 + j
            tris.append((a, b, c))
            tris.append((a, c, d))

    # Optional smooth end caps
    extra_v = []
    if cap_start:
        c_idx = len(verts) + len(extra_v)
        extra_v.append(rings[0].mean(axis=0))
        for j in range(n):
            jn = (j + 1) % n
            tris.append((c_idx, jn, j))
    if cap_end:
        c_idx = len(verts) + len(extra_v)
        extra_v.append(rings[-1].mean(axis=0))
        base = (m - 1) * n
        for j in range(n):
            jn = (j + 1) % n
            tris.append((c_idx, base + j, base + jn))

    if extra_v:
        verts = np.vstack([verts, np.array(extra_v, dtype=np.float32)])

    idx = np.array(tris, dtype=np.uint32).reshape(-1)
    # Compute smooth area-weighted vertex normals
    v0 = verts[idx[0::3]]
    v1 = verts[idx[1::3]]
    v2 = verts[idx[2::3]]
    fn = np.cross(v1 - v0, v2 - v0)
    norms = np.zeros_like(verts)
    np.add.at(norms, idx[0::3], fn)
    np.add.at(norms, idx[1::3], fn)
    np.add.at(norms, idx[2::3], fn)
    nlen = np.linalg.norm(norms, axis=1, keepdims=True)
    norms = norms / np.maximum(nlen, 1e-6)
    # Ensure normals point outward from local ring centroid
    uv = np.zeros((len(verts), 2), dtype=np.float32)
    return verts.astype(np.float32), norms.astype(np.float32), uv, idx


def _build_sculpted_boot_foot(
    sgn: float,
    leather_col,
    sole_col,
    toe_col,
    trim_col,
    is_t4: bool = False,
    n_seg: int = 24,
) -> List[Part]:
    """Anatomically sculpted anime boot foot lofted along Z from heel (-0.70) to almond toe (+1.98).
    Follows Holo's exact PMX foot contour with smooth arched instep, rounded toe, and contoured welt sole.
    """
    # Foot profile slices along Z: (z, cx_left, y_bot, y_top, rx, arch_power)
    # Measured directly from Holo's left foot vertices relative to ankle_LD!
    upper_slices = [
        (-0.68, -0.02, -0.82, -0.26, 0.24),
        (-0.52,  0.00, -0.85,  0.04, 0.36),
        (-0.26,  0.02, -0.86,  0.14, 0.42),
        ( 0.04,  0.04, -0.82,  0.16, 0.46),
        ( 0.34,  0.06, -0.82,  0.10, 0.50),
        ( 0.64,  0.07, -0.86, -0.10, 0.54),
        ( 0.96,  0.08, -0.88, -0.24, 0.58),
        ( 1.28,  0.07, -0.88, -0.32, 0.56),
        ( 1.56,  0.05, -0.87, -0.38, 0.47),
        ( 1.78,  0.04, -0.84, -0.46, 0.33),
        ( 1.94,  0.03, -0.80, -0.58, 0.16),
    ]

    angles = np.linspace(0.0, 2.0 * np.pi, n_seg, endpoint=False)
    rings = []
    for z, cx_l, y_bot, y_top, rx in upper_slices:
        cx = sgn * cx_l
        cy = 0.5 * (y_bot + y_top)
        ry = 0.5 * (y_top - y_bot)
        ring = np.zeros((n_seg, 3), dtype=np.float32)
        for j, a in enumerate(angles):
            ca, sa = math.cos(a), math.sin(a)
            # Flatter bottom near sole, rounder dome on top (superellipse)
            if sa < 0:
                y_off = -ry * (abs(sa) ** 0.70)
                x_off = rx * (abs(ca) ** 0.85) * (1.0 if ca >= 0 else -1.0)
            else:
                y_off = ry * (sa ** 0.92)
                x_off = rx * (abs(ca) ** 0.95) * (1.0 if ca >= 0 else -1.0)
            ring[j] = (cx + x_off, cy + y_off, z)
        rings.append(ring)
    rings_arr = np.stack(rings, axis=0)
    if sgn < 0:
        rings_arr = rings_arr[:, ::-1, :]  # keep outward winding when mirrored

    # Contoured sole + raised heel block with subtle mid-foot arch (clears original shoe completely)
    sole_slices = [
        (-0.72, -0.02, -1.03, -0.74, 0.34),
        (-0.50,  0.00, -1.05, -0.76, 0.48),
        (-0.18,  0.02, -1.05, -0.76, 0.54),
        ( 0.04,  0.04, -0.99, -0.74, 0.54),
        ( 0.36,  0.06, -1.00, -0.74, 0.58),
        ( 0.66,  0.07, -1.04, -0.76, 0.64),
        ( 1.02,  0.08, -1.05, -0.76, 0.68),
        ( 1.38,  0.07, -1.04, -0.76, 0.64),
        ( 1.68,  0.05, -1.01, -0.75, 0.54),
        ( 1.90,  0.03, -0.96, -0.74, 0.36),
        ( 2.02,  0.03, -0.89, -0.74, 0.18),
    ]
    s_rings = []
    for z, cx_l, y_bot, y_top, rx in sole_slices:
        cx = sgn * cx_l
        cy = 0.5 * (y_bot + y_top)
        ry = 0.5 * (y_top - y_bot)
        ring = np.zeros((n_seg, 3), dtype=np.float32)
        for j, a in enumerate(angles):
            ca, sa = math.cos(a), math.sin(a)
            y_off = ry * (abs(sa) ** 0.55) * (1.0 if sa >= 0 else -1.0)
            x_off = rx * (abs(ca) ** 0.78) * (1.0 if ca >= 0 else -1.0)
            ring[j] = (cx + x_off, cy + y_off, z)
        s_rings.append(ring)
    s_rings_arr = np.stack(s_rings, axis=0)
    if sgn < 0:
        s_rings_arr = s_rings_arr[:, ::-1, :]

    ps = [
        _p(_loft_rings_mesh(rings_arr, cap_start=True, cap_end=True), leather_col),
        _p(_loft_rings_mesh(s_rings_arr, cap_start=True, cap_end=True), sole_col),
    ]

    # Sculpted curved toe cap overlay on T4 (hugs the exact almond toe curve!)
    if is_t4:
        toe_rings = rings_arr[6:].copy()
        # Slightly expand outward along x and +y for clean layered steel toe cap
        for ri in range(len(toe_rings)):
            c = toe_rings[ri].mean(axis=0)
            d = toe_rings[ri] - c
            toe_rings[ri] = c + d * np.array([1.06, 1.07, 1.0], dtype=np.float32)
            toe_rings[ri, :, 2] += 0.03
        ps.append(_p(_loft_rings_mesh(toe_rings, cap_start=False, cap_end=True), toe_col))
        # Subtle heel counter cap
        heel_rings = rings_arr[:3].copy()
        for ri in range(len(heel_rings)):
            c = heel_rings[ri].mean(axis=0)
            d = heel_rings[ri] - c
            heel_rings[ri] = c + d * np.array([1.06, 1.04, 1.0], dtype=np.float32)
            heel_rings[ri, :, 2] -= 0.03
        ps.append(_p(_loft_rings_mesh(heel_rings, cap_start=True, cap_end=False), toe_col))

    # Sleek curved leather ankle strap + tiny brass buckle hugging the ankle contour
    strap_y = [(-0.08, 0.44, 0.50), (0.08, 0.42, 0.48)]
    st_rings = []
    for y, rx, rz in strap_y:
        ring = np.zeros((n_seg, 3), dtype=np.float32)
        for j, a in enumerate(angles):
            ring[j] = (sgn * 0.03 + rx * math.cos(a), y, -0.04 + rz * math.sin(a))
        st_rings.append(ring)
    st_arr = np.stack(st_rings, axis=0)
    if sgn < 0:
        st_arr = st_arr[:, ::-1, :]
    ps.append(_p(_loft_rings_mesh(st_arr, cap_start=False, cap_end=False), trim_col))
    return ps


def _build_sculpted_boot_shaft(
    sgn: float,
    leather_col,
    cuff_col,
    trim_col,
    toe_col,
    is_t4: bool = False,
    n_seg: int = 24,
) -> List[Part]:
    """Anatomically contoured tall leather boot shaft lofted along Holo's exact PMX shin & calf curve!
    Slender ankle -> natural calf swell -> gentle curved cuff with subtle front riding-boot rise.
    """
    # (y, cx_left, cz, rx, rz, front_lift) measured directly from Holo's knee_LD vertices
    shaft_slices = [
        (-4.68, 0.30, -0.34, 0.40, 0.48, 0.00),  # joins smoothly into ankle foot top
        (-4.20, 0.25, -0.38, 0.36, 0.44, 0.00),  # slender ankle pinch!
        (-3.65, 0.24, -0.39, 0.39, 0.47, 0.00),  # lower shin
        (-3.05, 0.23, -0.40, 0.46, 0.54, 0.00),  # mid calf swell
        (-2.45, 0.23, -0.42, 0.52, 0.58, 0.00),  # upper calf
        (-1.95, 0.19, -0.34, 0.78, 0.78, 0.08),  # smoothly embraces pant hem flare
        (-1.45, 0.16, -0.26, 0.84, 0.82, 0.22),  # riding-boot collar rising slightly at front!
        (-1.28, 0.16, -0.25, 0.86, 0.84, 0.26),  # top rim
    ]

    angles = np.linspace(0.0, 2.0 * np.pi, n_seg, endpoint=False)
    rings = []
    for y, cx_l, cz, rx, rz, flift in shaft_slices:
        cx = sgn * cx_l
        ring = np.zeros((n_seg, 3), dtype=np.float32)
        for j, a in enumerate(angles):
            ca, sa = math.cos(a), math.sin(a)
            # sa = +1 is +Z (front), sa = -1 is -Z (back)
            # Subtle Achilles tendon curve at back and riding-boot front rise at top
            y_cur = y + flift * max(0.0, sa) - flift * 0.35 * max(0.0, -sa)
            # Slight anatomical tear-drop (narrower front shinbone, fuller back calf)
            rz_mod = rz * (1.06 if sa < 0 else 0.96)
            ring[j] = (cx + rx * ca, y_cur, cz + rz_mod * sa)
        rings.append(ring)
    rings_arr = np.stack(rings, axis=0)
    if sgn < 0:
        rings_arr = rings_arr[:, ::-1, :]

    # Folded turned-down leather cuff band around the upper rim (slightly thicker, darker leather)
    cuff_slices = [
        (-1.72, 0.18, -0.30, 0.84, 0.83, 0.16),
        (-1.50, 0.16, -0.26, 0.89, 0.87, 0.22),
        (-1.26, 0.16, -0.25, 0.90, 0.88, 0.26),
        (-1.22, 0.16, -0.25, 0.84, 0.82, 0.24),
    ]
    c_rings = []
    for y, cx_l, cz, rx, rz, flift in cuff_slices:
        cx = sgn * cx_l
        ring = np.zeros((n_seg, 3), dtype=np.float32)
        for j, a in enumerate(angles):
            ca, sa = math.cos(a), math.sin(a)
            y_cur = y + flift * max(0.0, sa) - flift * 0.35 * max(0.0, -sa)
            ring[j] = (cx + rx * ca, y_cur, cz + rz * sa)
        c_rings.append(ring)
    c_arr = np.stack(c_rings, axis=0)
    if sgn < 0:
        c_arr = c_arr[:, ::-1, :]

    # Thin curved brass piping / strap right beneath the cuff
    trim_slices = [
        (-1.78, 0.18, -0.31, 0.85, 0.84, 0.14),
        (-1.66, 0.18, -0.30, 0.86, 0.85, 0.16),
    ]
    t_rings = []
    for y, cx_l, cz, rx, rz, flift in trim_slices:
        cx = sgn * cx_l
        ring = np.zeros((n_seg, 3), dtype=np.float32)
        for j, a in enumerate(angles):
            ca, sa = math.cos(a), math.sin(a)
            y_cur = y + flift * max(0.0, sa) - flift * 0.35 * max(0.0, -sa)
            ring[j] = (cx + rx * ca, y_cur, cz + rz * sa)
        t_rings.append(ring)
    t_arr = np.stack(t_rings, axis=0)
    if sgn < 0:
        t_arr = t_arr[:, ::-1, :]

    ps = [
        _p(_loft_rings_mesh(rings_arr, cap_start=True, cap_end=False), leather_col),
        _p(_loft_rings_mesh(c_arr, cap_start=False, cap_end=False), cuff_col),
        _p(_loft_rings_mesh(t_arr, cap_start=False, cap_end=False), trim_col),
        # Small sleek brass side buckle
        _p(create_box_mesh((0.12, 0.24, 0.24), (sgn * 1.02, -1.66, -0.26)), trim_col),
    ]

    if is_t4:
        # Sculpted curved dark-steel shin guard contoured directly onto the front of the boot shaft!
        guard_rings = []
        front_angles = np.linspace(0.28 * np.pi, 0.72 * np.pi, 9)  # front arc around +Z (pi/2)
        for y, cx_l, cz, rx, rz, flift in shaft_slices[1:6]:
            cx = sgn * cx_l
            row = np.zeros((len(front_angles), 3), dtype=np.float32)
            for j, a in enumerate(front_angles):
                ca, sa = math.cos(a), math.sin(a)
                y_cur = y + flift * max(0.0, sa)
                row[j] = (cx + (rx + 0.06) * ca, y_cur, cz + (rz * 0.96 + 0.08) * sa)
            guard_rings.append(row)
        # Build open curved shell with smooth normals
        gr = np.stack(guard_rings, axis=0)
        m_g, n_g, _ = gr.shape
        g_verts = gr.reshape(-1, 3).astype(np.float32)
        g_tris = []
        for i in range(m_g - 1):
            for j in range(n_g - 1):
                a, b = i * n_g + j, i * n_g + j + 1
                c, d = (i + 1) * n_g + j + 1, (i + 1) * n_g + j
                if sgn > 0:
                    g_tris.extend([(a, b, c), (a, c, d)])
                else:
                    g_tris.extend([(a, c, b), (a, d, c)])
        g_idx = np.array(g_tris, dtype=np.uint32).reshape(-1)
        v0, v1, v2 = g_verts[g_idx[0::3]], g_verts[g_idx[1::3]], g_verts[g_idx[2::3]]
        fn = np.cross(v1 - v0, v2 - v0)
        gn = np.zeros_like(g_verts)
        np.add.at(gn, g_idx[0::3], fn)
        np.add.at(gn, g_idx[1::3], fn)
        np.add.at(gn, g_idx[2::3], fn)
        gn = gn / np.maximum(np.linalg.norm(gn, axis=1, keepdims=True), 1e-6)
        guv = np.zeros((len(g_verts), 2), dtype=np.float32)
        ps.append(_p((g_verts, gn, guv, g_idx), toe_col))

    return ps


def _tall_leather_boots_clean(tier: int) -> BoneAttachments:
    """Anatomically sculpted tall leather riding boots (no straps or attachments on pants).
    T3: rich warm-chestnut/dark-brown contoured leather boots with subtle brass trim & folded cuff.
    T4: deep espresso leather boots with contoured dark-steel toe, heel, and curved shin plate.
    """
    is_t4 = tier >= 4
    leather = (0.23, 0.13, 0.08, 1.0) if is_t4 else (0.33, 0.18, 0.10, 1.0)
    cuff_col = (0.17, 0.10, 0.06, 1.0) if is_t4 else (0.25, 0.13, 0.07, 1.0)
    sole_col = (0.10, 0.09, 0.09, 1.0)
    toe_col = (0.25, 0.28, 0.34, 1.0) if is_t4 else leather
    trim_col = (0.82, 0.58, 0.22, 1.0)

    return [
        ("ankle_LD", _build_sculpted_boot_foot(1.0, leather, sole_col, toe_col, trim_col, is_t4=is_t4)),
        ("ankle_RD", _build_sculpted_boot_foot(-1.0, leather, sole_col, toe_col, trim_col, is_t4=is_t4)),
        ("knee_LD", _build_sculpted_boot_shaft(1.0, leather, cuff_col, trim_col, toe_col, is_t4=is_t4)),
        ("knee_RD", _build_sculpted_boot_shaft(-1.0, leather, cuff_col, trim_col, toe_col, is_t4=is_t4)),
    ]


def get_hybrid_with_legs(
    leg_variant: str,
    tier: int,
    tint_cape: bool = True,
    wing_open: float = 0.0,
    flame: float = 0.0,
) -> BoneAttachments:
    """Concept 3 (Hybrid) with selectable T3/T4 lower-body variant: 'A', 'B', 'C', or 'clean_boots'.
    When tint_cape=True, ONLY the cape fabric on T2-T4 is neutral gray + tintable=True so
    Factorio's apply_runtime_tint cleanly colors the cape to the player's color!
    On Tier 4, wing_open (0..1) folds/unfolds the jetpack wings and flame (0..1.2) renders minimalist thruster fire.
    """
    if tier <= 1:
        return []

    def _strip_tint(atts: BoneAttachments) -> BoneAttachments:
        out = []
        for bk, parts in atts:
            new_p = []
            for p in parts:
                fl = dict(p[5])
                fl["tintable"] = False
                new_p.append((*p[:5], fl))
            out.append((bk, new_p))
        return out

    cape_gray = (0.48, 0.48, 0.48, 1.0)

    if tier == 2:
        cape_col = cape_gray if tint_cape else (0.38, 0.28, 0.20, 1.0)
        return [
            ("upper3", _traveler_capelet(main_col=cape_col, trim_col=(0.78, 0.60, 0.28, 1.0), with_hood=False, tintable=tint_cape)),
            ("lower", _merchant_satchel_hip()),
            *_strip_tint(_bracers_pair()),
        ]

    if tier == 3:
        cape_col = cape_gray if tint_cape else (0.52, 0.16, 0.16, 1.0)
        upper: BoneAttachments = [
            ("head", _goggles_head(glow=False)),
            ("upper3",
             _traveler_capelet(main_col=cape_col, trim_col=(0.84, 0.60, 0.22, 1.0), with_hood=False, tintable=tint_cape)
             + _strip_tint([("u", _power_reactor_pack(glow_col=(1.0, 0.72, 0.22, 1.0)))])[0][1]),
            *_strip_tint(_pauldrons_pair("power")),
            *_strip_tint(_bracers_pair(col=(0.30, 0.34, 0.40, 1.0), trim=(0.82, 0.58, 0.22, 1.0), glow=False)),
        ]
    else:
        cape_col = cape_gray if tint_cape else (0.56, 0.14, 0.16, 1.0)
        upper = [
            ("head", _goggles_head(glow=True, lens_col=(1.0, 0.78, 0.26, 1.0))),
            ("upper3",
             _traveler_capelet(main_col=cape_col, trim_col=(0.90, 0.64, 0.22, 1.0), with_hood=False, tintable=tint_cape)
             + _strip_tint([("u", _mech_jetpack_wings(glow_col=(1.0, 0.72, 0.24, 1.0), wing_open=wing_open, flame=flame))])[0][1]),
            *_strip_tint(_pauldrons_pair("mech")),
            *_strip_tint(_bracers_pair(col=(0.26, 0.30, 0.36, 1.0), trim=(0.90, 0.64, 0.22, 1.0), glow=True)),
        ]

    if leg_variant == "clean_boots":
        return upper + _strip_tint(_tall_leather_boots_clean(tier))
    if leg_variant == "A":
        return upper + _strip_tint(_lower_armor_variant_a(tier))
    if leg_variant == "B":
        return upper + _strip_tint(_lower_armor_variant_b(tier))
    return upper + _strip_tint(_lower_armor_variant_c(tier))


def _field_backpack(with_apple: bool = False) -> List[Part]:
    """Compact leather + brass backpack mounted high on upper3 (leaves tail totally free)."""
    leather = (0.44, 0.26, 0.13, 1.0)
    dark_l = (0.30, 0.17, 0.09, 1.0)
    brass = (0.68, 0.52, 0.22, 1.0)
    # upper3 is at [0.02, 13.66, -0.34]; back surface is at z ~ -1.0
    ps = [
        _p(create_box_mesh((2.2, 2.2, 1.25), (0.0, -0.35, -1.45)), leather),
        _p(create_box_mesh((2.3, 0.55, 1.32), (0.0, 0.55, -1.45)), dark_l),
        # Two brass buckles & bedroll on top
        _p(create_box_mesh((0.30, 0.36, 0.18), (-0.55, 0.25, -2.10)), brass),
        _p(create_box_mesh((0.30, 0.36, 0.18), (0.55, 0.25, -2.10)), brass),
        _p(create_cylinder_mesh(0.38, 0.38, 2.45, axis="x", center=(0.0, 0.98, -1.38)), (0.62, 0.54, 0.38, 1.0)),
    ]
    if with_apple:
        # Glossy red apple tucked in side pocket!
        ps.append(_p(create_cylinder_mesh(0.42, 0.42, 0.65, axis="y", center=(1.15, 0.55, -1.45)), (0.85, 0.12, 0.10, 1.0)))
        ps.append(_p(create_box_mesh((0.10, 0.35, 0.10), (1.15, 0.98, -1.45)), (0.28, 0.18, 0.08, 1.0)))
        ps.append(_p(_xform_mesh(create_box_mesh((0.36, 0.12, 0.18)), rz_deg=25, offset=(1.32, 0.98, -1.45)), (0.22, 0.62, 0.18, 1.0)))
    return ps


def _bandolier_chest() -> List[Part]:
    """Leather diagonal engineering strap & brass clasp on upper3."""
    leather = (0.34, 0.19, 0.10, 1.0)
    brass = (0.72, 0.55, 0.22, 1.0)
    return [
        _p(_xform_mesh(create_box_mesh((0.46, 3.6, 2.15)), rz_deg=34.0, offset=(0.0, -0.55, 0.0)), leather),
        _p(create_box_mesh((0.55, 0.45, 0.24), (0.45, 0.10, 1.12)), brass),
    ]


def _power_reactor_pack(glow_col=(0.25, 0.88, 1.0, 1.0)) -> List[Part]:
    """Sleek Factorio fusion power pack with glowing core mounted high on upper3."""
    steel = (0.26, 0.29, 0.34, 1.0)
    trim = (0.78, 0.54, 0.18, 1.0)
    ps = [
        _p(create_box_mesh((2.5, 2.6, 1.35), (0.0, -0.20, -1.48)), steel, tintable=True),
        _p(create_box_mesh((2.65, 0.38, 1.42), (0.0, 0.95, -1.48)), trim),
        # Twin upper exhaust vents
        _p(_xform_mesh(create_cylinder_mesh(0.28, 0.24, 1.15, axis="y"), rx_deg=-18, rz_deg=14, offset=(0.85, 1.35, -1.65)), steel),
        _p(_xform_mesh(create_cylinder_mesh(0.28, 0.24, 1.15, axis="y"), rx_deg=-18, rz_deg=-14, offset=(-0.85, 1.35, -1.65)), steel),
        # Glowing central fusion reactor core
        _p(create_cylinder_mesh(0.62, 0.62, 0.38, axis="z", center=(0.0, -0.15, -2.12)), trim),
        _p(create_cylinder_mesh(0.46, 0.46, 0.42, axis="z", center=(0.0, -0.15, -2.18)), glow_col, emissive=True),
        # Side light strips
        _p(create_box_mesh((0.20, 1.45, 0.22), (1.28, -0.20, -1.55)), glow_col, emissive=True),
        _p(create_box_mesh((0.20, 1.45, 0.22), (-1.28, -0.20, -1.55)), glow_col, emissive=True),
    ]
    return ps


def _mech_jetpack_wings(glow_col=(0.25, 0.90, 1.0, 1.0), wing_open: float = 1.0, flame: float = 0.0) -> List[Part]:
    """Compact Factorio Space Age Mech jetpack with animated folding wings (wing_open 0..1)
    and minimalist dual-layer thruster fire (flame 0..1.2; 0 on ground).
    """
    steel = (0.26, 0.30, 0.36, 1.0)
    accent = (0.86, 0.56, 0.16, 1.0)
    dark = (0.14, 0.16, 0.20, 1.0)
    dim_strip = (0.42, 0.30, 0.16, 1.0)
    ps = _power_reactor_pack(glow_col=glow_col)

    w = max(0.0, min(1.0, wing_open))
    for sgn in (1.0, -1.0):
        hx, hy, hz = sgn * 1.15, 0.50, -2.02
        rz_main = sgn * (-64.0 + 88.0 * w)
        ry_main = sgn * (56.0 - 34.0 * w)

        def place_wing(mesh, rx, ry, rz):
            return _xform_mesh(mesh, rx_deg=rx, ry_deg=ry, rz_deg=rz, offset=(hx, hy, hz))

        # Main swept armored winglet + gold edge + navigation glow strip
        ps.append(_p(place_wing(create_box_mesh((3.3, 1.10, 0.28), (sgn * 1.68, 0.12, 0.0)), 0.0, ry_main, rz_main), steel, tintable=True))
        ps.append(_p(place_wing(create_box_mesh((3.4, 0.24, 0.34), (sgn * 1.72, 0.64, 0.0)), 0.0, ry_main, rz_main), accent))
        strip_em = w > 0.35
        strip_col = glow_col if strip_em else dim_strip
        ps.append(_p(place_wing(create_box_mesh((1.55, 0.20, 0.22), (sgn * 2.25, -0.15, -0.10)), 0.0, ry_main, rz_main), strip_col, emissive=strip_em))

        # Secondary lower feather-vane fans out cleanly as wings unfold
        rz_sub = sgn * (-72.0 + 78.0 * w)
        ry_sub = sgn * (58.0 - 38.0 * w)
        ps.append(_p(place_wing(create_box_mesh((2.3, 0.60, 0.22), (sgn * 1.18, -0.52, -0.04)), 0.0, ry_sub, rz_sub), dark))

        # Twin flared bell thruster nozzles angled cleanly down-and-back (+rx_deg swings -Y toward -Z)
        pod_rx = 22.0 + 10.0 * w
        pod_rz = sgn * (12.0 + 6.0 * w)
        pod_off = (sgn * (1.30 + 0.18 * w), -0.42, -2.18)
        ps.append(_p(_xform_mesh(create_cylinder_mesh(0.48, 0.34, 1.45, axis="y"), rx_deg=pod_rx, rz_deg=pod_rz, offset=pod_off), dark))
        ps.append(_p(_xform_mesh(create_cylinder_mesh(0.52, 0.44, 0.24, axis="y", center=(0.0, -0.76, 0.0)), rx_deg=pod_rx, rz_deg=pod_rz, offset=pod_off), accent))

        # Minimalist tapered thruster flame (active only in flight / takeoff / landing)
        if flame > 0.02:
            c_len = 0.72 * flame
            c_rad_top = 0.38 * (0.78 + 0.22 * min(1.0, flame))
            c_rad_mid = 0.29 * (0.78 + 0.22 * min(1.0, flame))
            throat = create_cylinder_mesh(c_rad_mid, c_rad_top, c_len, axis="y", center=(0.0, -0.82 - c_len * 0.5, 0.0))
            ps.append(_p(_xform_mesh(throat, rx_deg=pod_rx, rz_deg=pod_rz, offset=pod_off), (1.0, 0.96, 0.76, 1.0), emissive=True))

            t_len = 2.05 * flame
            tail = create_cylinder_mesh(0.02, c_rad_mid * 1.02, t_len, axis="y", center=(0.0, -0.82 - c_len - t_len * 0.5 + 0.05, 0.0))
            ps.append(_p(_xform_mesh(tail, rx_deg=pod_rx, rz_deg=pod_rz, offset=pod_off), (1.0, 0.50, 0.10, 1.0), emissive=True))
    return ps


def _build_sculpted_capelet_mesh(
    slices: List[Tuple[float, float, float, float, float]],
    segments: int = 36,
    front_gap_rad: float = 0.70,
    center=(0.0, 0.0, 0.0),
):
    """Multi-ring lofted shoulder mantle with smooth domed shoulder arch, subtle cloth pleats,
    front V-opening, and area-weighted smooth vertex normals.
    Each slice: (y, rx, rz, back_drop, pleat_amp).
    """
    cx, cy, cz = center
    start_a = front_gap_rad * 0.5
    end_a = 2.0 * math.pi - front_gap_rad * 0.5
    m = len(slices)
    n = segments + 1  # open sheet from right front edge around back to left front edge

    verts = np.zeros((m, n, 3), dtype=np.float32)
    for i, (y, rx, rz, back_drop, pleat_amp) in enumerate(slices):
        for j in range(n):
            frac = j / float(segments)
            a = start_a + (end_a - start_a) * frac
            sa, ca = math.sin(a), math.cos(a)
            # Gentle vertical drape longer in back (-Z where ca < 0)
            back_f = max(0.0, -ca) ** 1.15
            # Soft cloth waves near the hem (tapered to 0 near front V-edges for crisp edges)
            edge_fade = math.sin(math.pi * frac) ** 0.7
            pleat = pleat_amp * edge_fade * math.cos(8.0 * a)
            x_cur = cx + sa * (rx + pleat)
            z_cur = cz + ca * (rz + pleat * 0.8)
            y_cur = cy + y - back_drop * back_f
            verts[i, j] = (x_cur, y_cur, z_cur)

    v_flat = verts.reshape(-1, 3)
    tris = []
    for i in range(m - 1):
        for j in range(n - 1):
            a = i * n + j
            b = (i + 1) * n + j
            c = (i + 1) * n + (j + 1)
            d = i * n + (j + 1)
            tris.append((a, b, c))
            tris.append((a, c, d))
    idx = np.array(tris, dtype=np.uint32).reshape(-1)

    v0, v1, v2 = v_flat[idx[0::3]], v_flat[idx[1::3]], v_flat[idx[2::3]]
    fn = np.cross(v1 - v0, v2 - v0)
    norms = np.zeros_like(v_flat)
    np.add.at(norms, idx[0::3], fn)
    np.add.at(norms, idx[1::3], fn)
    np.add.at(norms, idx[2::3], fn)
    norms = norms / np.maximum(np.linalg.norm(norms, axis=1, keepdims=True), 1e-6)
    uv = np.zeros((len(v_flat), 2), dtype=np.float32)
    return v_flat.astype(np.float32), norms.astype(np.float32), uv, idx


def _traveler_capelet(main_col=(0.56, 0.14, 0.16, 1.0), trim_col=(0.86, 0.70, 0.34, 1.0), with_hood: bool = False, tintable: bool = True) -> List[Part]:
    """Anatomically domed Spice & Wolf shoulder mantle sculpted to clear Holo's shoulders/sleeves
    while staying sleek in Z behind her back so her long hair drapes cleanly OVER the outside
    and T3/T4 pauldrons sit cleanly ON TOP with zero clipping!
    """
    # Body back z=-0.80, hair drapes at z=-1.35..-2.10; cape back hugs z=-0.92..-1.32!
    cloth_slices = [
        ( 1.24, 1.04, 0.88, 0.00, 0.00),  # neat standing collar top
        ( 1.12, 1.24, 0.94, 0.03, 0.00),  # collar base
        ( 1.04, 1.88, 1.04, 0.08, 0.01),  # shoulder top arch (clears shoulder_L/R!)
        ( 0.76, 2.30, 1.12, 0.22, 0.02),  # rounded outer shoulder cap (sits cleanly under pauldrons!)
        ( 0.22, 2.52, 1.18, 0.50, 0.04),  # upper drape
        (-0.38, 2.68, 1.26, 0.82, 0.07),  # mid drape with subtle cloth folds
        (-0.94, 2.82, 1.34, 1.10, 0.09),  # lower cloth edge (stays inside hair drape!)
    ]
    trim_slices = [
        (-0.90, 2.83, 1.35, 1.09, 0.09),
        (-1.14, 2.89, 1.39, 1.16, 0.10),
    ]
    collar_trim_slices = [
        ( 1.26, 1.06, 0.90, 0.00, 0.00),
        ( 1.15, 1.16, 0.94, 0.02, 0.00),
    ]

    ps = [
        _p(_build_sculpted_capelet_mesh(cloth_slices, segments=36, front_gap_rad=0.68, center=(0.0, 0.0, 0.06)), main_col, tintable=tintable),
        _p(_build_sculpted_capelet_mesh(trim_slices, segments=36, front_gap_rad=0.68, center=(0.0, 0.0, 0.06)), trim_col, tintable=False),
        _p(_build_sculpted_capelet_mesh(collar_trim_slices, segments=36, front_gap_rad=0.68, center=(0.0, 0.0, 0.06)), trim_col, tintable=False),
        # Sculpted round brass cloak clasp at collar throat
        _p(create_cylinder_mesh(0.30, 0.26, 0.16, axis="z", center=(0.0, 0.94, 1.02)), trim_col),
    ]
    return ps


def _merchant_satchel_hip() -> List[Part]:
    """Leather merchant pouch on lower body hip."""
    leather = (0.46, 0.26, 0.12, 1.0)
    brass = (0.76, 0.58, 0.22, 1.0)
    return [
        _p(_xform_mesh(create_box_mesh((0.75, 1.55, 1.55)), rz_deg=10.0, offset=(-1.62, -0.55, -0.15)), leather),
        _p(_xform_mesh(create_box_mesh((0.82, 0.45, 1.62)), rz_deg=10.0, offset=(-1.65, 0.05, -0.15)), (0.34, 0.18, 0.09, 1.0)),
        _p(create_box_mesh((0.18, 0.30, 0.30), (-2.04, -0.25, -0.15)), brass),
    ]


def _divine_golden_halo(with_wings: bool = False) -> List[Part]:
    """Wise Wolf golden harvest halo & optional radiant spirit wings (emissive light!)."""
    gold = (1.0, 0.78, 0.26, 1.0)
    amber = (1.0, 0.56, 0.15, 1.0)
    cream_glow = (1.0, 0.92, 0.62, 1.0)
    ps = [
        # Floating golden halo ring behind upper back/shoulders
        _p(_create_torus_ring(2.75, 0.14, major_segs=32, minor_segs=8, center=(0.0, 1.45, -2.05), plane="xy"), gold, emissive=True),
        _p(_create_torus_ring(2.15, 0.09, major_segs=28, minor_segs=6, center=(0.0, 1.45, -2.10), plane="xy"), cream_glow, emissive=True),
    ]
    # 8 golden wheat/sunburst spikes radiating around the halo
    for k in range(8):
        ang = k * 45.0
        rad = math.radians(ang)
        sx = math.cos(rad) * 3.15
        sy = 1.45 + math.sin(rad) * 3.15
        ps.append(_p(_xform_mesh(create_cylinder_mesh(0.18, 0.03, 0.95, axis="y"), rz_deg=ang - 90.0, offset=(sx, sy, -2.05)), amber, emissive=True))

    if with_wings:
        # Sweeping golden-amber ethereal spirit wings (3 layered light feathers per side)
        for sgn in (1.0, -1.0):
            ps.append(_p(_xform_mesh(create_box_mesh((4.8, 0.85, 0.18)), ry_deg=-sgn * 20.0, rz_deg=sgn * 28.0, offset=(sgn * 3.4, 2.05, -2.35)), gold, emissive=True))
            ps.append(_p(_xform_mesh(create_box_mesh((4.0, 0.68, 0.16)), ry_deg=-sgn * 16.0, rz_deg=sgn * 10.0, offset=(sgn * 3.1, 0.85, -2.25)), amber, emissive=True))
            ps.append(_p(_xform_mesh(create_box_mesh((3.0, 0.52, 0.14)), ry_deg=-sgn * 12.0, rz_deg=-sgn * 8.0, offset=(sgn * 2.5, -0.15, -2.15)), cream_glow, emissive=True))
    return ps


def _flowing_scarf(col=(0.82, 0.22, 0.22, 1.0)) -> List[Part]:
    """Cute player-colorable scarf around neck with twin fluttering tails behind her."""
    ps = [
        _p(_create_torus_ring(1.05, 0.30, major_segs=20, minor_segs=8, center=(0.0, 1.05, 0.05), plane="xz"), col, tintable=True),
        # Twin fluttering scarf tails sweeping back
        _p(_xform_mesh(create_box_mesh((0.72, 3.4, 0.18)), rx_deg=36.0, ry_deg=12.0, rz_deg=14.0, offset=(0.55, -0.25, -1.85)), col, tintable=True),
        _p(_xform_mesh(create_box_mesh((0.60, 2.8, 0.16)), rx_deg=44.0, ry_deg=-10.0, rz_deg=-12.0, offset=(-0.38, -0.05, -1.75)), col, tintable=True),
    ]
    return ps


def _minimal_holo_wings() -> List[Part]:
    """Sleek minimalist energy mini-wings + micro-thruster pack for Concept 4 T4."""
    steel = (0.28, 0.32, 0.38, 1.0)
    glow = (1.0, 0.72, 0.24, 1.0)
    cyan = (0.35, 0.90, 1.0, 1.0)
    ps = [
        _p(create_box_mesh((1.5, 1.5, 0.75), (0.0, 0.15, -1.30)), steel),
        _p(create_cylinder_mesh(0.32, 0.32, 0.28, axis="z", center=(0.0, 0.15, -1.68)), cyan, emissive=True),
    ]
    for sgn in (1.0, -1.0):
        ps.append(_p(_xform_mesh(create_box_mesh((3.8, 0.42, 0.12)), ry_deg=-sgn * 22.0, rz_deg=sgn * 26.0, offset=(sgn * 2.55, 1.05, -1.85)), glow, emissive=True))
        ps.append(_p(_xform_mesh(create_box_mesh((3.0, 0.32, 0.10)), ry_deg=-sgn * 18.0, rz_deg=sgn * 12.0, offset=(sgn * 2.20, 0.25, -1.80)), cyan, emissive=True))
    return ps


# ---------------------------------------------------------------------------
# Concept registry: concept_id (1..4) x tier (1..4) -> BoneAttachments
# ---------------------------------------------------------------------------

def get_armor_attachments(concept: int, tier: int) -> BoneAttachments:
    """Returns bone-attached 3D meshes for (concept 1..4, tier 1..4)."""
    if tier <= 1:
        return []

    if concept == 1:
        # 1. «Инженерная Хоро» (Factorio x Spice & Wolf)
        if tier == 2:
            return [
                ("upper3", _bandolier_chest() + _field_backpack(with_apple=False)),
                *_pauldrons_pair("steel"),
                *_bracers_pair(),
            ]
        if tier == 3:
            return [
                ("head", _goggles_head(glow=False)),
                ("upper3", _bandolier_chest() + _power_reactor_pack()),
                *_pauldrons_pair("power"),
                *_bracers_pair(col=(0.30, 0.34, 0.40, 1.0), trim=(0.82, 0.56, 0.18, 1.0), glow=True),
            ]
        if tier == 4:
            return [
                ("head", _goggles_head(glow=True, lens_col=(0.30, 0.92, 1.0, 1.0))),
                ("upper3", _bandolier_chest() + _mech_jetpack_wings()),
                *_pauldrons_pair("mech"),
                *_bracers_pair(col=(0.26, 0.30, 0.36, 1.0), trim=(0.88, 0.58, 0.18, 1.0), glow=True),
                *_exo_greaves_pair(glow=True),
            ]

    if concept == 2:
        # 2. «Путь Мудрой Волчицы» (Lore Spice & Wolf)
        if tier == 2:
            return [
                ("upper3", _traveler_capelet(main_col=(0.54, 0.16, 0.16, 1.0), trim_col=(0.84, 0.72, 0.44, 1.0), with_hood=True)),
                ("lower", _merchant_satchel_hip()),
            ]
        if tier == 3:
            return [
                ("upper3", _traveler_capelet(main_col=(0.64, 0.12, 0.14, 1.0), trim_col=(0.94, 0.76, 0.28, 1.0), with_hood=False) + _divine_golden_halo(with_wings=False)),
                ("lower", _merchant_satchel_hip()),
            ]
        if tier == 4:
            return [
                ("upper3", _traveler_capelet(main_col=(0.68, 0.12, 0.14, 1.0), trim_col=(0.98, 0.82, 0.30, 1.0), with_hood=False) + _divine_golden_halo(with_wings=True)),
            ]

    if concept == 3:
        # 3. Гибрид «Плащ + Экзоскелет»
        if tier == 2:
            return [
                ("upper3", _traveler_capelet(main_col=(0.38, 0.28, 0.20, 1.0), trim_col=(0.76, 0.58, 0.28, 1.0), with_hood=True)),
                ("lower", _merchant_satchel_hip()),
                *_bracers_pair(),
            ]
        if tier == 3:
            return [
                ("head", _goggles_head(glow=False)),
                ("upper3", _traveler_capelet(main_col=(0.52, 0.16, 0.16, 1.0), trim_col=(0.82, 0.58, 0.22, 1.0), with_hood=False) + _power_reactor_pack(glow_col=(1.0, 0.72, 0.22, 1.0))),
                *_pauldrons_pair("power"),
            ]
        if tier == 4:
            return [
                ("head", _goggles_head(glow=True, lens_col=(1.0, 0.78, 0.26, 1.0))),
                ("upper3", _traveler_capelet(main_col=(0.56, 0.14, 0.16, 1.0), trim_col=(0.90, 0.64, 0.22, 1.0), with_hood=False) + _mech_jetpack_wings(glow_col=(1.0, 0.72, 0.24, 1.0))),
                *_pauldrons_pair("mech"),
                *_exo_greaves_pair(glow=True),
            ]

    if concept == 4:
        # 4. Минималистичный «Аксессуары и свет»
        if tier == 2:
            return [
                ("head", _goggles_head(glow=False)),
                ("upper3", _field_backpack(with_apple=True)),
            ]
        if tier == 3:
            return [
                ("head", _goggles_head(glow=True, lens_col=(0.30, 0.88, 1.0, 1.0))),
                ("upper3", _flowing_scarf(col=(0.80, 0.22, 0.20, 1.0)) + _power_reactor_pack(glow_col=(0.30, 0.88, 1.0, 1.0))),
            ]
        if tier == 4:
            return [
                ("head", _goggles_head(glow=True, lens_col=(1.0, 0.78, 0.26, 1.0))),
                ("upper3", _flowing_scarf(col=(0.86, 0.22, 0.18, 1.0)) + _minimal_holo_wings()),
            ]

    return []
