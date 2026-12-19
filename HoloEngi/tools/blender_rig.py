"""Production Blender 5.3.1 rig, collision proxy, Cloth solver, PBR/anime shader,
and EEVEE + AOV multi-pass sprite renderer for Holo Engineer.

Can be invoked standalone via Blender (`blender -b --python ...`) or imported inside
Blender Python workers (such as tools/build_mod_blender.py).
"""
import json
import math
import os
import sys
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Quaternion, Vector

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(TOOLS_DIR)
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

from animator import HoloAnimator  # noqa: E402
from pmx_loader import PMXModel, load_pmx  # noqa: E402

PMX_PATH = os.path.join(REPO_ROOT, "MMD Spice Wolf  VR Holo (Ske7ch)", "Holo PantsVer (MMD Size).pmx")
BLEND_DIR = os.path.join(REPO_ROOT, "art", "blend")
ASSETS_DIR = os.path.join(REPO_ROOT, "assets")
MANIFEST_PATH = os.path.join(ASSETS_DIR, "manifest.json")

KEY_LIGHT_GL = (-0.82, 0.58, 0.28)
SHADOW_LIGHT_GL = (-0.64, 0.76, -0.09)

# Exact GL (+X left, +Y up, +Z forward) <-> Blender (+X left, -Y forward, +Z up)
_GL_TO_BL_MAT4 = Matrix((
    (1.0,  0.0,  0.0, 0.0),
    (0.0,  0.0, -1.0, 0.0),
    (0.0,  1.0,  0.0, 0.0),
    (0.0,  0.0,  0.0, 1.0),
))
_BL_TO_GL_MAT4 = _GL_TO_BL_MAT4.inverted()


def gl_to_bl_vec(pt: Sequence[float]) -> Vector:
    return Vector((float(pt[0]), -float(pt[2]), float(pt[1])))


def gl_mat_to_bl(m_gl: np.ndarray) -> Matrix:
    """Converts a 4x4 homogeneous transform matrix from GL space to Blender space."""
    mg = Matrix((
        (float(m_gl[0, 0]), float(m_gl[0, 1]), float(m_gl[0, 2]), float(m_gl[0, 3])),
        (float(m_gl[1, 0]), float(m_gl[1, 1]), float(m_gl[1, 2]), float(m_gl[1, 3])),
        (float(m_gl[2, 0]), float(m_gl[2, 1]), float(m_gl[2, 2]), float(m_gl[2, 3])),
        (float(m_gl[3, 0]), float(m_gl[3, 1]), float(m_gl[3, 2]), float(m_gl[3, 3])),
    ))
    return _GL_TO_BL_MAT4 @ mg @ _BL_TO_GL_MAT4


def _srgb_to_linear_chan(c: float) -> float:
    c = max(0.0, min(1.0, float(c)))
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def srgb_to_linear(rgb: Sequence[float]) -> Tuple[float, float, float]:
    return tuple(_srgb_to_linear_chan(c) for c in rgb[:3])  # type: ignore[return-value]


def _ensure_collection(name: str, parent: Optional[bpy.types.Collection] = None) -> bpy.types.Collection:
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        if parent is None:
            bpy.context.scene.collection.children.link(col)
        else:
            parent.children.link(col)
    return col


def _set_bone_parent(obj: bpy.types.Object, arm_obj: bpy.types.Object, bone_name: str) -> None:
    """Parents an object to `bone_name` anchored at bone.head (compensating +1Y bone tail length)."""
    obj.parent = arm_obj
    obj.parent_type = "BONE"
    obj.parent_bone = bone_name
    obj.matrix_parent_inverse = Matrix.Translation(Vector((0.0, -1.0, 0.0)))


# ---------------------------------------------------------------------------
# 1. PMX Armature + Textured Anime Body
# ---------------------------------------------------------------------------

def _wire_zero_aovs(nt: bpy.types.NodeTree) -> None:
    for aov_name in ("tint_mask", "emissive_light"):
        n = nt.nodes.new("ShaderNodeOutputAOV")
        n.aov_name = aov_name
        n.inputs["Color"].default_value = (0.0, 0.0, 0.0, 0.0)
        n.inputs["Value"].default_value = 0.0
    for aov_name in ("tint_mask_a", "emissive_light_a"):
        n = nt.nodes.new("ShaderNodeOutputAOV")
        n.aov_name = aov_name
        n.inputs["Value"].default_value = 0.0


def _build_pmx_material(model: PMXModel, mi: int, pmat) -> bpy.types.Material:
    mat_name = f"PMX_{mi:02d}_{pmat.name_en or pmat.name_jp}"
    mat = bpy.data.materials.new(mat_name)
    mat.use_nodes = True
    mat.use_backface_culling = not pmat.double_sided
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    _wire_zero_aovs(nt)

    is_black = math.sqrt(sum(c * c for c in pmat.diffuse[:3])) < 0.05
    is_highlight = "highlight" in (pmat.name_en or "").lower()

    # Texture lookup if present
    tex_node = None
    if 0 <= pmat.texture_index < len(model.textures):
        rel = model.textures[pmat.texture_index].replace("\\", os.sep)
        full = os.path.join(model.base_dir, rel)
        if os.path.isfile(full):
            img = None
            ap = os.path.abspath(full)
            for existing in bpy.data.images:
                if existing.filepath and os.path.abspath(existing.filepath) == ap:
                    img = existing
                    break
            if img is None:
                img = bpy.data.images.load(ap)
                img.colorspace_settings.name = "sRGB"
                img.alpha_mode = "STRAIGHT"
            tex_node = nt.nodes.new("ShaderNodeTexImage")
            tex_node.image = img
            tex_node.extension = "REPEAT"

    # Base albedo in linear space (matching renderer.py mat_tint balance)
    if is_highlight:
        col_lin = (0.95, 0.95, 0.95)
    elif is_black:
        col_lin = srgb_to_linear((0.04, 0.03, 0.03))
    else:
        tint_srgb = [
            0.25 + 0.75 * min(1.0, max(0.0, pmat.diffuse[c] + pmat.ambient[c] * 0.65))
            for c in range(3)
        ]
        col_lin = srgb_to_linear(tint_srgb)

    if tex_node is not None and not is_black and not is_highlight:
        mul_tint = nt.nodes.new("ShaderNodeMix")
        mul_tint.data_type = "RGBA"
        mul_tint.blend_type = "MULTIPLY"
        mul_tint.inputs["Factor"].default_value = 1.0
        mul_tint.inputs[7].default_value = (*col_lin, 1.0)
        nt.links.new(tex_node.outputs["Color"], mul_tint.inputs[6])
        base_col_socket = mul_tint.outputs[2]
    else:
        rgb_n = nt.nodes.new("ShaderNodeRGB")
        rgb_n.outputs["Color"].default_value = (*col_lin, 1.0)
        base_col_socket = rgb_n.outputs["Color"]

    if is_highlight:
        em_hi = nt.nodes.new("ShaderNodeEmission")
        em_hi.inputs["Color"].default_value = (*col_lin, 1.0)
        em_hi.inputs["Strength"].default_value = 1.15
        body_shader = em_hi.outputs["Emission"]
    else:
        # Anime-balanced shading: receives real EEVEE shadows from armor & limbs,
        # while lifting deep cel shadows to avoid muddy black areas on tiny sprites.
        diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
        diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
        diff.inputs["Roughness"].default_value = 0.85

        s2r = nt.nodes.new("ShaderNodeShaderToRGB")
        nt.links.new(diff.outputs["BSDF"], s2r.inputs["Shader"])

        # Lift shadow brightness smoothly (floor 0.42..1.05 per channel preserves subtle sun warmth)
        ramp = nt.nodes.new("ShaderNodeMix")
        ramp.data_type = "RGBA"
        ramp.blend_type = "MIX"
        ramp.clamp_result = True
        # Map scalar luminance for clean anime cel+soft transition
        bw = nt.nodes.new("ShaderNodeRGBToBW")
        nt.links.new(s2r.outputs["Color"], bw.inputs["Color"])
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.clamp = True
        mr.inputs["From Min"].default_value = 0.0
        mr.inputs["From Max"].default_value = 1.0
        mr.inputs["To Min"].default_value = 0.40
        mr.inputs["To Max"].default_value = 1.06
        nt.links.new(bw.outputs["Val"], mr.inputs["Value"])

        lit_tint = nt.nodes.new("ShaderNodeMix")
        lit_tint.data_type = "RGBA"
        lit_tint.blend_type = "MULTIPLY"
        lit_tint.inputs["Factor"].default_value = 1.0
        nt.links.new(base_col_socket, lit_tint.inputs[6])
        nt.links.new(s2r.outputs["Color"], lit_tint.inputs[7])

        # Blend soft anime lift (bw->mr * base) with tinted direct/ambient light
        flat_lift = nt.nodes.new("ShaderNodeVectorMath")
        flat_lift.operation = "SCALE"
        nt.links.new(base_col_socket, flat_lift.inputs[0])
        nt.links.new(mr.outputs["Result"], flat_lift.inputs["Scale"])

        em = nt.nodes.new("ShaderNodeEmission")
        em.inputs["Strength"].default_value = 1.0
        nt.links.new(flat_lift.outputs["Vector"], em.inputs["Color"])
        body_shader = em.outputs["Emission"]

    # Alpha cutout (tex.alpha * diffuse.alpha > 0.15)
    if tex_node is not None:
        amul = nt.nodes.new("ShaderNodeMath")
        amul.operation = "MULTIPLY"
        amul.inputs[1].default_value = float(pmat.diffuse[3])
        nt.links.new(tex_node.outputs["Alpha"], amul.inputs[0])

        clip = nt.nodes.new("ShaderNodeMath")
        clip.operation = "GREATER_THAN"
        clip.inputs[1].default_value = 0.15
        nt.links.new(amul.outputs["Value"], clip.inputs[0])

        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        mix_sh = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(clip.outputs["Value"], mix_sh.inputs["Fac"])
        nt.links.new(tr.outputs["BSDF"], mix_sh.inputs[1])
        nt.links.new(body_shader, mix_sh.inputs[2])
        nt.links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])
    else:
        nt.links.new(body_shader, out.inputs["Surface"])

    return mat


def build_holo_rig(
    pmx_path: str = PMX_PATH,
    target_col: Optional[bpy.types.Collection] = None,
    morphs: Optional[Dict[str, float]] = None,
    hide_eye_highlights: bool = False,
) -> Tuple[PMXModel, HoloAnimator, bpy.types.Object, bpy.types.Object, List[str]]:
    """Builds HoloArmature (144 bones) + HoloBody mesh + materials inside `target_col`."""
    if target_col is None:
        target_col = bpy.context.scene.collection

    model = load_pmx(pmx_path)
    anim = HoloAnimator(model)
    num_bones = len(model.bones)

    bone_names = [f"b_{i:03d}_{b.name_en or b.name_jp or 'bone'}" for i, b in enumerate(model.bones)]

    # 1. Armature (all bones point along +Y with roll=0 -> exact Identity 3x3 rest rotation)
    arm_data = bpy.data.armatures.new("HoloArmature")
    arm_obj = bpy.data.objects.new("HoloArmature", arm_data)
    target_col.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        ebones = []
        for i in range(num_bones):
            eb = arm_data.edit_bones.new(bone_names[i])
            head = gl_to_bl_vec(anim.rest_pos[i])
            eb.head = head
            eb.tail = head + Vector((0.0, 1.0, 0.0))
            eb.roll = 0.0
            ebones.append(eb)
        for i, b in enumerate(model.bones):
            if 0 <= b.parent < num_bones:
                ebones[i].parent = ebones[b.parent]
                ebones[i].use_connect = False
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")

    # 2. Body Mesh (visible materials only, Blender coords (x, +z_pmx, y_pmx), GL winding [0, 2, 1])
    pos_pmx = model.positions.copy()
    if morphs:
        for m_name, m_w in morphs.items():
            if abs(float(m_w)) <= 1e-6:
                continue
            entry = model.morphs.get(m_name)
            if entry is not None:
                v_idx, v_off = entry
                pos_pmx[v_idx] += v_off * float(m_w)

    verts_bl = np.empty_like(pos_pmx)
    verts_bl[:, 0] = pos_pmx[:, 0]
    verts_bl[:, 1] = pos_pmx[:, 2]
    verts_bl[:, 2] = pos_pmx[:, 1]

    me = bpy.data.meshes.new("HoloBody")
    bm = bmesh.new()
    bm_verts = [bm.verts.new((float(p[0]), float(p[1]), float(p[2]))) for p in verts_bl]

    mat_slot_map: Dict[int, int] = {}
    uv_lay = bm.loops.layers.uv.new("UVMap")

    for mi, pmat in enumerate(model.materials):
        if pmat.diffuse[3] <= 0.01 or pmat.face_count <= 0:
            continue
        if hide_eye_highlights and "highlight" in (pmat.name_en or pmat.name_jp or "").lower():
            continue
        slot_idx = len(mat_slot_map)
        mat_slot_map[mi] = slot_idx
        tris = model.indices[pmat.face_start:pmat.face_start + pmat.face_count].reshape(-1, 3)
        for t0, t1, t2 in tris:
            i0, i1, i2 = int(t0), int(t2), int(t1)
            if i0 == i1 or i1 == i2 or i0 == i2:
                continue
            try:
                f = bm.faces.new((bm_verts[i0], bm_verts[i1], bm_verts[i2]))
            except ValueError:
                # Duplicate face on same 3 vertices
                continue
            f.material_index = slot_idx
            f.smooth = True
            for lp, vi in zip(f.loops, (i0, i1, i2)):
                u = float(model.uvs[vi, 0])
                v = 1.0 - float(model.uvs[vi, 1])  # PMX v=0 top -> Blender v=1 top
                lp[uv_lay].uv = (u, v)

    bm.to_mesh(me)
    bm.free()

    # Preserve crisp anime PMX normals on face/hair/clothing
    if len(me.polygons) > 0:
        nrms_bl = np.empty_like(model.normals)
        nrms_bl[:, 0] = model.normals[:, 0]
        nrms_bl[:, 1] = model.normals[:, 2]
        nrms_bl[:, 2] = model.normals[:, 1]
        nlen = np.linalg.norm(nrms_bl, axis=1, keepdims=True)
        nrms_bl = nrms_bl / np.maximum(nlen, 1e-6)
        me.normals_split_custom_set_from_vertices([Vector((float(n[0]), float(n[1]), float(n[2]))) for n in nrms_bl])

    for mi in sorted(mat_slot_map, key=lambda k: mat_slot_map[k]):
        me.materials.append(_build_pmx_material(model, mi, model.materials[mi]))

    body_obj = bpy.data.objects.new("HoloBody", me)
    target_col.objects.link(body_obj)

    # Vertex groups for skinning
    vgroups: Dict[int, bpy.types.VertexGroup] = {}
    for vi in range(len(model.positions)):
        for k in range(4):
            w = float(model.bone_weights[vi, k])
            if w <= 1e-5:
                continue
            bi = int(model.bone_indices[vi, k])
            if bi not in vgroups:
                vgroups[bi] = body_obj.vertex_groups.new(name=bone_names[bi])
            vgroups[bi].add([vi], w, "ADD")

    body_obj.parent = arm_obj
    arm_mod = body_obj.modifiers.new("Armature", "ARMATURE")
    arm_mod.object = arm_obj
    arm_mod.use_vertex_groups = True

    return model, anim, arm_obj, body_obj, bone_names


# ---------------------------------------------------------------------------
# 2. Collision Proxy Capsules (for smooth Cloth interaction)
# ---------------------------------------------------------------------------

def _make_capsule_obj(
    name: str,
    p0_bl: Vector,
    p1_bl: Vector,
    radius: float,
    col: bpy.types.Collection,
    segs: int = 16,
    rings: int = 6,
) -> bpy.types.Object:
    """Closed smooth pill capsule spanning p0_bl -> p1_bl."""
    axis = p1_bl - p0_bl
    length = axis.length
    z_dir = axis.normalized() if length > 1e-5 else Vector((0.0, 0.0, 1.0))
    ref = Vector((0.0, 1.0, 0.0)) if abs(z_dir.y) < 0.9 else Vector((1.0, 0.0, 0.0))
    x_dir = ref.cross(z_dir).normalized()
    y_dir = z_dir.cross(x_dir).normalized()

    bm = bmesh.new()
    prof = []
    # Bottom hemisphere around p0
    for i in range(rings):
        ang = -math.pi * 0.5 + (math.pi * 0.5) * i / float(rings)
        prof.append((p0_bl + z_dir * (radius * math.sin(ang)), radius * math.cos(ang)))
    # Top hemisphere around p1
    for i in range(rings + 1):
        ang = (math.pi * 0.5) * i / float(rings)
        prof.append((p1_bl + z_dir * (radius * math.sin(ang)), radius * math.cos(ang)))

    ring_verts = []
    for c_pt, r in prof:
        if r <= 1e-4:
            ring_verts.append([bm.verts.new(c_pt)])
        else:
            row = []
            for j in range(segs):
                a = 2.0 * math.pi * j / float(segs)
                pt = c_pt + (x_dir * math.cos(a) + y_dir * math.sin(a)) * r
                row.append(bm.verts.new(pt))
            ring_verts.append(row)

    for k in range(len(ring_verts) - 1):
        r0, r1 = ring_verts[k], ring_verts[k + 1]
        if len(r0) == 1 and len(r1) > 1:
            for j in range(segs):
                bm.faces.new((r0[0], r1[(j + 1) % segs], r1[j]))
        elif len(r1) == 1 and len(r0) > 1:
            for j in range(segs):
                bm.faces.new((r0[j], r0[(j + 1) % segs], r1[0]))
        elif len(r0) > 1 and len(r1) > 1:
            for j in range(segs):
                nj = (j + 1) % segs
                bm.faces.new((r0[j], r0[nj], r1[nj], r1[j]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))

    obj = bpy.data.objects.new(name, me)
    col.objects.link(obj)
    obj.hide_render = True
    obj.visible_camera = False
    obj.display_type = "WIRE"

    coll = obj.modifiers.new("Collision", "COLLISION")
    coll.settings.thickness_outer = 0.025
    coll.settings.thickness_inner = 0.02
    coll.settings.cloth_friction = 8.0
    return obj


def _make_ellipsoid_obj(
    name: str,
    center_bl: Vector,
    radii_bl: Sequence[float],
    col: bpy.types.Collection,
) -> bpy.types.Object:
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=20, v_segments=12, radius=1.0)
    bmesh.ops.scale(bm, vec=tuple(float(r) for r in radii_bl), verts=bm.verts)
    bmesh.ops.translate(bm, vec=center_bl, verts=bm.verts)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))

    obj = bpy.data.objects.new(name, me)
    col.objects.link(obj)
    obj.hide_render = True
    obj.visible_camera = False
    obj.display_type = "WIRE"

    coll = obj.modifiers.new("Collision", "COLLISION")
    coll.settings.thickness_outer = 0.025
    coll.settings.thickness_inner = 0.02
    coll.settings.cloth_friction = 8.0
    return obj


def _make_beveled_box_obj(
    name: str,
    center_bl: Vector,
    dims_bl: Sequence[float],
    bevel_w: float,
    col: bpy.types.Collection,
) -> bpy.types.Object:
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=tuple(float(d) for d in dims_bl), verts=bm.verts)
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=float(bevel_w), segments=3, affect="EDGES")
    bmesh.ops.translate(bm, vec=center_bl, verts=bm.verts)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))

    obj = bpy.data.objects.new(name, me)
    col.objects.link(obj)
    obj.hide_render = True
    obj.visible_camera = False
    obj.display_type = "WIRE"

    coll = obj.modifiers.new("Collision", "COLLISION")
    coll.settings.thickness_outer = 0.025
    coll.settings.thickness_inner = 0.02
    coll.settings.cloth_friction = 8.0
    return obj


def build_collision_proxies(
    arm_obj: bpy.types.Object,
    anim: HoloAnimator,
    bone_names: List[str],
    tier: int,
    col: bpy.types.Collection,
) -> List[bpy.types.Object]:
    """Builds smooth invisible bone-parented collision shells for Cloth simulation."""
    B = anim.B
    proxies: List[bpy.types.Object] = []

    def attach(obj: bpy.types.Object, bone_key: str) -> bpy.types.Object:
        _set_bone_parent(obj, arm_obj, bone_names[B[bone_key]])
        proxies.append(obj)
        return obj

    # Torso chest/back inner core in upper2 / upper3 space
    attach(_make_ellipsoid_obj("Col_TorsoMid", gl_to_bl_vec((0.0, 0.25, 0.05)), (1.05, 0.72, 1.22), col), "upper2")
    attach(_make_ellipsoid_obj("Col_TorsoTop", gl_to_bl_vec((0.0, 0.45, 0.05)), (1.10, 0.68, 0.72), col), "upper3")

    # Left & Right Upper Arms + Forearms (tighter elbow radius keeps forearm clear of the rear pack wall)
    for side in ("L", "R"):
        sh_k = f"arm_{side}"
        el_k = f"elbow_{side}"
        wr_k = f"wrist_{side}"

        v_upper = gl_to_bl_vec(anim.rest_pos[B[el_k]] - anim.rest_pos[B[sh_k]])
        attach(_make_capsule_obj(f"Col_UpperArm_{side}", v_upper * 0.35, v_upper * 0.95, 0.36, col), sh_k)

        v_fore = gl_to_bl_vec(anim.rest_pos[B[wr_k]] - anim.rest_pos[B[el_k]])
        p_elbow_cap = -v_fore.normalized() * 0.14
        attach(_make_capsule_obj(f"Col_Forearm_{side}", p_elbow_cap, v_fore * 0.48, 0.40, col), el_k)

    if tier >= 3:
        # Smooth non-overlapping rear shield sitting behind rest capelet (rest max Y <= 1.45 above z=-1.58)
        # so swinging elbows never pull lower back cloth out through the bottom corners of the steel pack.
        attach(
            _make_beveled_box_obj("Col_PackRear", Vector((0.0, 2.01, -0.245)), (2.40, 0.74, 2.59), 0.14, col),
            "upper3",
        )

    return proxies


# ---------------------------------------------------------------------------
# 3. Blender Armor & Prop Assembly + AOV Material Setup
# ---------------------------------------------------------------------------

def _configure_armor_material(
    mat: bpy.types.Material,
    tier: int,
    tint_cape: bool,
    allow_emissive: bool = True,
    dynamic_wing_driver: bool = False,
) -> Optional[bpy.types.Material]:
    """Wires PBR Principled BSDF materials + Factorio Shader AOVs (tint_mask, emissive_light).
    If `dynamic_wing_driver` is True on an emissive material, wires a `WingGlowFac` Value node
    and returns `mat` so callers can keyframe wing emissive glow per-frame."""
    if mat is None or not mat.use_nodes:
        return None
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    out = nt.nodes.get("Material Output")
    if bsdf is None or out is None:
        return None

    # Remove existing AOV / WingGlowFac nodes before rewiring
    for n in list(nt.nodes):
        if n.type == "OUTPUT_AOV" or n.name in ("WingGlowFac", "WingGlowMix", "WingGlowStr", "WingGlowAov"):
            nt.nodes.remove(n)

    is_tint = bool(mat.get("tintable", False)) or ("_tint" in mat.name.lower())
    is_em = bool(mat.get("emissive", False)) or ("_emissive" in mat.name.lower())

    aov_mask = nt.nodes.new("ShaderNodeOutputAOV")
    aov_mask.aov_name = "tint_mask"
    aov_mask_a = nt.nodes.new("ShaderNodeOutputAOV")
    aov_mask_a.aov_name = "tint_mask_a"
    aov_light = nt.nodes.new("ShaderNodeOutputAOV")
    aov_light.aov_name = "emissive_light"
    aov_light_a = nt.nodes.new("ShaderNodeOutputAOV")
    aov_light_a.aov_name = "emissive_light_a"

    if is_tint:
        if tint_cape:
            bsdf.inputs["Base Color"].default_value = (0.055, 0.055, 0.055, 1.0)
            # Clean shaded grayscale mask from real EEVEE self-shadowing (capelet folds + pauldrons!)
            diff_m = nt.nodes.new("ShaderNodeBsdfDiffuse")
            diff_m.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
            diff_m.inputs["Roughness"].default_value = 0.85
            s2r = nt.nodes.new("ShaderNodeShaderToRGB")
            nt.links.new(diff_m.outputs["BSDF"], s2r.inputs["Shader"])
            bw = nt.nodes.new("ShaderNodeRGBToBW")
            nt.links.new(s2r.outputs["Color"], bw.inputs["Color"])
            mr = nt.nodes.new("ShaderNodeMapRange")
            mr.clamp = True
            mr.inputs["From Min"].default_value = 0.16
            mr.inputs["From Max"].default_value = 0.96
            mr.inputs["To Min"].default_value = 0.025
            mr.inputs["To Max"].default_value = 0.46
            nt.links.new(bw.outputs["Val"], mr.inputs["Value"])
            comb = nt.nodes.new("ShaderNodeCombineColor")
            nt.links.new(mr.outputs["Result"], comb.inputs["Red"])
            nt.links.new(mr.outputs["Result"], comb.inputs["Green"])
            nt.links.new(mr.outputs["Result"], comb.inputs["Blue"])
            nt.links.new(comb.outputs["Color"], aov_mask.inputs["Color"])
            aov_mask.inputs["Value"].default_value = 1.0
            aov_mask_a.inputs["Value"].default_value = 1.0
        else:
            cape_col = (0.52, 0.14, 0.14, 1.0) if tier <= 3 else (0.56, 0.13, 0.15, 1.0)
            bsdf.inputs["Base Color"].default_value = cape_col
            aov_mask.inputs["Color"].default_value = (0.0, 0.0, 0.0, 0.0)
            aov_mask.inputs["Value"].default_value = 0.0
            aov_mask_a.inputs["Value"].default_value = 0.0
    else:
        aov_mask.inputs["Color"].default_value = (0.0, 0.0, 0.0, 0.0)
        aov_mask.inputs["Value"].default_value = 0.0
        aov_mask_a.inputs["Value"].default_value = 0.0

    if is_em and dynamic_wing_driver:
        c = tuple(bsdf.inputs["Base Color"].default_value)
        dim_lin = srgb_to_linear((0.42, 0.30, 0.16))
        val_n = nt.nodes.new("ShaderNodeValue")
        val_n.name = "WingGlowFac"
        val_n.outputs["Value"].default_value = 1.0 if allow_emissive else 0.0

        mix_c = nt.nodes.new("ShaderNodeMix")
        mix_c.name = "WingGlowMix"
        mix_c.data_type = "RGBA"
        mix_c.inputs[6].default_value = (*dim_lin, 1.0)
        mix_c.inputs[7].default_value = (c[0], c[1], c[2], 1.0)
        nt.links.new(val_n.outputs["Value"], mix_c.inputs["Factor"])
        nt.links.new(mix_c.outputs[2], bsdf.inputs["Base Color"])
        nt.links.new(mix_c.outputs[2], bsdf.inputs["Emission Color"])

        mul_s = nt.nodes.new("ShaderNodeMath")
        mul_s.name = "WingGlowStr"
        mul_s.operation = "MULTIPLY"
        mul_s.inputs[1].default_value = 1.6
        nt.links.new(val_n.outputs["Value"], mul_s.inputs[0])
        nt.links.new(mul_s.outputs["Value"], bsdf.inputs["Emission Strength"])

        vmul = nt.nodes.new("ShaderNodeVectorMath")
        vmul.name = "WingGlowAov"
        vmul.operation = "SCALE"
        vmul.inputs[0].default_value = (c[0], c[1], c[2])
        nt.links.new(val_n.outputs["Value"], vmul.inputs["Scale"])
        nt.links.new(vmul.outputs["Vector"], aov_light.inputs["Color"])
        nt.links.new(val_n.outputs["Value"], aov_light_a.inputs["Value"])
        return mat

    if is_em and allow_emissive:
        c = tuple(bsdf.inputs["Base Color"].default_value)
        bsdf.inputs["Emission Color"].default_value = c
        bsdf.inputs["Emission Strength"].default_value = 1.6
        aov_light.inputs["Color"].default_value = (c[0], c[1], c[2], 1.0)
        aov_light.inputs["Value"].default_value = 1.0
        aov_light_a.inputs["Value"].default_value = 1.0
    else:
        if is_em:
            dim_lin = srgb_to_linear((0.42, 0.30, 0.16))
            bsdf.inputs["Base Color"].default_value = (*dim_lin, 1.0)
            bsdf.inputs["Emission Strength"].default_value = 0.0
        aov_light.inputs["Color"].default_value = (0.0, 0.0, 0.0, 0.0)
        aov_light.inputs["Value"].default_value = 0.0
        aov_light_a.inputs["Value"].default_value = 0.0
    return None


def _make_emissive_flame_mat(name: str, srgb_col: Sequence[float], strength: float) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    col_lin = srgb_to_linear(srgb_col)
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (*col_lin, 1.0)
    em.inputs["Strength"].default_value = float(strength)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])

    aov_m = nt.nodes.new("ShaderNodeOutputAOV")
    aov_m.aov_name = "tint_mask"
    aov_m.inputs["Color"].default_value = (0.0, 0.0, 0.0, 0.0)
    aov_ma = nt.nodes.new("ShaderNodeOutputAOV")
    aov_ma.aov_name = "tint_mask_a"
    aov_ma.inputs["Value"].default_value = 0.0

    aov_l = nt.nodes.new("ShaderNodeOutputAOV")
    aov_l.aov_name = "emissive_light"
    aov_l.inputs["Color"].default_value = (*col_lin, 1.0)
    aov_l.inputs["Value"].default_value = 1.0
    aov_la = nt.nodes.new("ShaderNodeOutputAOV")
    aov_la.aov_name = "emissive_light_a"
    aov_la.inputs["Value"].default_value = 1.0
    return mat


def _build_thruster_flame_objs(flame: float, col: bpy.types.Collection, tag: str) -> List[bpy.types.Object]:
    """Dual-layer emissive thruster fire pivoted at nozzle exit (0, 0, -0.82) extending along -Z_bl."""
    if flame <= 0.02:
        return []
    fl = float(flame)
    c_len = 0.72 * fl
    c_rad_top = 0.38 * (0.78 + 0.22 * min(1.0, fl))
    c_rad_mid = 0.29 * (0.78 + 0.22 * min(1.0, fl))
    t_len = 2.05 * fl

    specs = (
        ("FlameThroat", (1.0, 0.96, 0.76), 2.6, c_rad_mid, c_rad_top, c_len, -c_len * 0.5),
        ("FlameTail",   (1.0, 0.50, 0.10), 2.2, 0.02, c_rad_mid * 1.02, t_len, -c_len - t_len * 0.5 + 0.05),
    )
    objs: List[bpy.types.Object] = []
    for part_name, scol, strength, r1, r2, depth, z_off in specs:
        bm = bmesh.new()
        bmesh.ops.create_cone(
            bm, cap_ends=True, cap_tris=False, segments=16,
            radius1=r1, radius2=r2, depth=depth,
        )
        bmesh.ops.translate(bm, vec=Vector((0.0, 0.0, z_off)), verts=bm.verts)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        me = bpy.data.meshes.new(f"{tag}_{part_name}")
        bm.to_mesh(me)
        bm.free()
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        me.materials.append(_make_emissive_flame_mat(f"{tag}_{part_name}_Mat", scol, strength))
        obj = bpy.data.objects.new(f"{tag}_{part_name}", me)
        obj.visible_shadow = False
        col.objects.link(obj)
        objs.append(obj)
    return objs


def _append_blend_export_objects(
    blend_path: str,
    target_col: bpy.types.Collection,
    name_prefix: str = "",
) -> List[bpy.types.Object]:
    """Appends a fresh isolated copy of all MESH objects in `blend_path`'s Export collection."""
    with bpy.data.libraries.load(blend_path, link=False) as (data_from, data_to):
        data_to.collections = [c for c in data_from.collections if c == "Export"]

    app_col = data_to.collections[0] if data_to.collections else None
    if app_col is None:
        raise RuntimeError(f"No 'Export' collection found in {blend_path}")

    def iter_meshes(col):
        for o in col.objects:
            if o.type == "MESH":
                yield o
        for sub in col.children:
            yield from iter_meshes(sub)

    objs = list(iter_meshes(app_col))
    for o in objs:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        target_col.objects.link(o)
        if name_prefix:
            o.name = f"{name_prefix}_{o.name}"

    bpy.data.collections.remove(app_col)
    return objs


def _make_mirrored_r_copy(src: bpy.types.Object, target_col: bpy.types.Collection) -> bpy.types.Object:
    """Bakes modifiers + transform of `_L` object, X-mirrors geometry, reverses winding & adds WeightedNormal."""
    deps = bpy.context.evaluated_depsgraph_get()
    had_wn = any(m.type == "WEIGHTED_NORMAL" for m in src.modifiers)
    removed_wn = []
    for m in list(src.modifiers):
        if m.type == "WEIGHTED_NORMAL":
            removed_wn.append((m.keep_sharp, m.weight))
            src.modifiers.remove(m)

    deps.update()
    eval_obj = src.evaluated_get(deps)
    baked_me = bpy.data.meshes.new_from_object(eval_obj, preserve_all_data_layers=True, depsgraph=deps)
    baked_me.transform(src.matrix_world)

    for ks, wt in removed_wn:
        wn = src.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
        wn.keep_sharp = ks
        wn.weight = wt

    bm = bmesh.new()
    bm.from_mesh(baked_me)
    for v in bm.verts:
        v.co.x = -v.co.x
    bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.to_mesh(baked_me)
    bm.free()

    obj_r = bpy.data.objects.new(src.name + "_R", baked_me)
    target_col.objects.link(obj_r)
    if had_wn:
        wn_r = obj_r.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
        wn_r.keep_sharp = removed_wn[0][0]
        wn_r.weight = removed_wn[0][1]
    return obj_r


def load_tier_armor(
    arm_obj: bpy.types.Object,
    anim: HoloAnimator,
    bone_names: List[str],
    tier: int,
    col: bpy.types.Collection,
    tint_cape: bool = True,
    wing_open: float = 0.0,
    flame: float = 0.0,
) -> Tuple[List[bpy.types.Object], Optional[bpy.types.Object]]:
    """Loads all Blender armor pieces for `tier` from art/blend/*.blend, bone-parented onto HoloArmature.
    Returns (all_armor_objects, cape_cloth_obj_or_None).
    """
    created, cape_sim_obj, _handles = load_tier_armor_with_handles(
        arm_obj, anim, bone_names, tier, col,
        tint_cape=tint_cape, wing_open=wing_open, flame=flame, dynamic_t4=False,
    )
    return created, cape_sim_obj


def _cinch_sleeves_for_bracers(arm_obj: bpy.types.Object, anim: HoloAnimator) -> None:
    """Tapers baggy Dress shirt cuffs along both forearms inside T2-T4 bracers so cuffs never clip."""
    rigged_meshes = [
        o for o in bpy.data.objects
        if o.type == "MESH" and any(m.type == "ARMATURE" and m.object == arm_obj for m in o.modifiers)
    ]
    for body_obj in rigged_meshes:
        me = body_obj.data
        dress_mats = {i for i, m in enumerate(me.materials) if m and "Dress" in m.name}
        if not dress_mats:
            continue
        dress_verts = set()
        for poly in me.polygons:
            if poly.material_index in dress_mats:
                dress_verts.update(poly.vertices)
        changed = False
        for side in ("L", "R"):
            p_el = gl_to_bl_vec(anim.rest_pos[anim.B[f"elbow_{side}"]])
            p_wr = gl_to_bl_vec(anim.rest_pos[anim.B[f"wrist_{side}"]])
            ax = p_wr - p_el
            alen = ax.length
            if alen < 1e-5:
                continue
            au = ax / alen
            arm_vgs = {
                vg.index for vg in body_obj.vertex_groups
                if any(
                    k in vg.name
                    for k in (
                        f"elbow_{side}", f"wrist_{side}", f"twist_{side}",
                        f"twist1_{side}", f"twist2_{side}", f"twist3_{side}", f"arm_{side}",
                    )
                )
            }
            for vi in dress_verts:
                v = me.vertices[vi]
                if not any(g.group in arm_vgs and g.weight > 0.1 for g in v.groups):
                    continue
                d = v.co - p_el
                t = d.dot(au)
                tn = t / alen
                if not (0.18 <= tn <= 0.95):
                    continue
                rad_v = d - au * t
                r = rad_v.length
                if r <= 1e-5 or r > 0.85:
                    continue
                u_ramp = min(1.0, max(0.0, (tn - 0.18) / 0.12))
                u_taper = min(1.0, max(0.0, (tn - 0.30) / 0.60))
                r_target = 0.41 - 0.07 * u_taper
                r_cap = r * (1.0 - u_ramp) + r_target * u_ramp
                if r > r_cap:
                    v.co = p_el + au * t + rad_v * (r_cap / r)
                    changed = True
        if changed:
            me.update()


def load_tier_armor_with_handles(
    arm_obj: bpy.types.Object,
    anim: HoloAnimator,
    bone_names: List[str],
    tier: int,
    col: bpy.types.Collection,
    tint_cape: bool = True,
    wing_open: float = 0.0,
    flame: float = 0.0,
    dynamic_t4: bool = False,
) -> Tuple[List[bpy.types.Object], Optional[bpy.types.Object], dict]:
    """Loads Blender armor pieces for `tier`, optionally creating animatable T4 wing/thruster/flame pivots."""
    handles: dict = {"wing_pivots": {}, "thr_pivots": {}, "flames": [], "wing_mats": {}, "pauldron_objs": {"L": [], "R": []}}
    if tier <= 1:
        return [], None, handles

    _cinch_sleeves_for_bracers(arm_obj, anim)

    B = anim.B
    created: List[bpy.types.Object] = []
    cape_sim_obj: Optional[bpy.types.Object] = None

    def attach_blend(blend_file: str, bone_key: str, mirror_to_bone: Optional[str] = None, tag: str = ""):
        nonlocal cape_sim_obj
        bpath = os.path.join(BLEND_DIR, blend_file)
        objs = _append_blend_export_objects(bpath, col, name_prefix=tag or f"T{tier}")
        for o in objs:
            for slot in o.material_slots:
                _configure_armor_material(slot.material, tier, tint_cape)
            if "CapeClothSim" in o.name:
                cape_sim_obj = o
                if tier >= 3:
                    vg = o.vertex_groups.get("ClothPin")
                    if vg is not None:
                        for v in o.data.vertices:
                            if v.co.y > 0.35:
                                ax = abs(v.co.x)
                                z = v.co.z
                                if ax < 1.52:
                                    fx = 1.0 if ax <= 1.26 else (1.52 - ax) / (1.52 - 1.26)
                                    if z >= -1.60:
                                        tz = 1.0
                                    else:
                                        frac_z = (-1.60 - z) / (-1.60 - (-2.30))
                                        tz = max(0.50, min(0.95, 0.95 - 0.45 * frac_z))
                                    try:
                                        cur = vg.weight(v.index)
                                    except RuntimeError:
                                        cur = 0.0
                                    target_w = cur + (tz - cur) * fx
                                    if target_w > cur:
                                        vg.add([v.index], min(1.0, target_w), "REPLACE")

        mirrored_objs: List[bpy.types.Object] = []
        if mirror_to_bone:
            for o in objs:
                mirrored_objs.append(_make_mirrored_r_copy(o, col))

        for o in objs:
            _set_bone_parent(o, arm_obj, bone_names[B[bone_key]])
            created.append(o)

        for o_r in mirrored_objs:
            _set_bone_parent(o_r, arm_obj, bone_names[B[mirror_to_bone]])
            created.append(o_r)

        if "Pauldron" in tag:
            handles["pauldron_objs"]["L"].extend(objs)
            handles["pauldron_objs"]["R"].extend(mirrored_objs)

    # Common tier 2+
    attach_blend(f"capelet_t{tier}.blend", "upper3", tag=f"T{tier}_Cape")
    if tier == 2:
        attach_blend("satchel_t2.blend", "lower", tag="T2_Satchel")
        attach_blend("bracer_t2.blend", "elbow_L", mirror_to_bone="elbow_R", tag="T2_Bracer")
    elif tier == 3:
        attach_blend("goggles_t3.blend", "head", tag="T3_Goggles")
        attach_blend("reactor_pack_t3.blend", "upper3", tag="T3_Pack")
        attach_blend("pauldron_power.blend", "arm_L", mirror_to_bone="arm_R", tag="T3_Pauldron")
        attach_blend("bracer_t3.blend", "elbow_L", mirror_to_bone="elbow_R", tag="T3_Bracer")
        attach_blend("boot_foot_t3.blend", "ankle_LD", mirror_to_bone="ankle_RD", tag="T3_BootF")
        attach_blend("boot_shaft_t3.blend", "knee_LD", mirror_to_bone="knee_RD", tag="T3_BootS")
    elif tier >= 4:
        attach_blend("goggles_t4.blend", "head", tag="T4_Goggles")
        attach_blend("jetpack_core.blend", "upper3", tag="T4_Core")
        attach_blend("pauldron_mech.blend", "arm_L", mirror_to_bone="arm_R", tag="T4_Pauldron")
        attach_blend("bracer_t4.blend", "elbow_L", mirror_to_bone="elbow_R", tag="T4_Bracer")
        attach_blend("boot_foot_t4.blend", "ankle_LD", mirror_to_bone="ankle_RD", tag="T4_BootF")
        attach_blend("boot_shaft_t4.blend", "knee_LD", mirror_to_bone="knee_RD", tag="T4_BootS")

        w = max(0.0, min(1.0, float(wing_open)))
        wing_emissive = (w > 0.35)
        hx, hy, hz = 1.15, 0.50, -2.02
        ry_mag = 56.0 - 34.0 * w
        rz_mag = -64.0 + 88.0 * w
        for side, sgn in (("L", 1.0), ("R", -1.0)):
            w_objs = _append_blend_export_objects(os.path.join(BLEND_DIR, "jetpack_wing.blend"), col, name_prefix=f"T4_Wing{side}")
            piv_w = None
            if dynamic_t4:
                piv_w = bpy.data.objects.new(f"T4_WingPivot_{side}", None)
                piv_w.rotation_mode = "QUATERNION"
                col.objects.link(piv_w)
                piv_w.location = gl_to_bl_vec((sgn * hx, hy, hz))
                piv_w.rotation_quaternion = gl_mat_to_bl(_euler_gl_4x4(0.0, sgn * ry_mag, sgn * rz_mag)).to_quaternion()
                _set_bone_parent(piv_w, arm_obj, bone_names[B["upper3"]])
                handles["wing_pivots"][side] = piv_w
                created.append(piv_w)

            rot_bl = gl_mat_to_bl(_euler_gl_4x4(0.0, sgn * ry_mag, sgn * rz_mag))
            off_bl = Matrix.Translation(gl_to_bl_vec((sgn * hx, hy, hz)))
            for o in w_objs:
                for slot in o.material_slots:
                    dyn_m = _configure_armor_material(
                        slot.material, tier, tint_cape,
                        allow_emissive=wing_emissive, dynamic_wing_driver=dynamic_t4,
                    )
                    if dyn_m is not None:
                        handles["wing_mats"][dyn_m.name] = dyn_m
                if side == "R":
                    o_m = _make_mirrored_r_copy(o, col)
                    bpy.data.objects.remove(o, do_unlink=True)
                    o = o_m
                if dynamic_t4 and piv_w is not None:
                    o.parent = piv_w
                else:
                    o.matrix_world = off_bl @ rot_bl @ o.matrix_world
                    _set_bone_parent(o, arm_obj, bone_names[B["upper3"]])
                created.append(o)

            pod_rx = 22.0 + 10.0 * w
            pod_rz_mag = 12.0 + 6.0 * w
            pod_x = 1.30 + 0.18 * w
            t_objs = _append_blend_export_objects(os.path.join(BLEND_DIR, "jetpack_thruster.blend"), col, name_prefix=f"T4_Thr{side}")
            piv_t = None
            if dynamic_t4:
                piv_t = bpy.data.objects.new(f"T4_ThrPivot_{side}", None)
                piv_t.rotation_mode = "QUATERNION"
                col.objects.link(piv_t)
                piv_t.location = gl_to_bl_vec((sgn * pod_x, -0.42, -2.18))
                piv_t.rotation_quaternion = gl_mat_to_bl(_euler_gl_4x4(pod_rx, 0.0, sgn * pod_rz_mag)).to_quaternion()
                _set_bone_parent(piv_t, arm_obj, bone_names[B["upper3"]])
                handles["thr_pivots"][side] = piv_t
                created.append(piv_t)

            rot_pod = gl_mat_to_bl(_euler_gl_4x4(pod_rx, 0.0, sgn * pod_rz_mag))
            off_pod = Matrix.Translation(gl_to_bl_vec((sgn * pod_x, -0.42, -2.18)))
            for o in t_objs:
                for slot in o.material_slots:
                    _configure_armor_material(slot.material, tier, tint_cape)
                if side == "R":
                    o_m = _make_mirrored_r_copy(o, col)
                    bpy.data.objects.remove(o, do_unlink=True)
                    o = o_m
                if dynamic_t4 and piv_t is not None:
                    o.parent = piv_t
                else:
                    o.matrix_world = off_pod @ rot_pod @ o.matrix_world
                    _set_bone_parent(o, arm_obj, bone_names[B["upper3"]])
                created.append(o)

            flame_init = 1.0 if dynamic_t4 else flame
            for fo_obj in _build_thruster_flame_objs(flame_init, col, f"T4_Flame{side}"):
                if dynamic_t4 and piv_t is not None:
                    fo_obj.parent = piv_t
                    fo_obj.location = Vector((0.0, 0.0, -0.82))
                    if flame <= 0.02:
                        fo_obj.scale = Vector((0.0001, 0.0001, 0.0001))
                        fo_obj.hide_render = True
                    handles["flames"].append(fo_obj)
                else:
                    fo_obj.matrix_world = off_pod @ rot_pod @ Matrix.Translation(Vector((0.0, 0.0, -0.82)))
                    _set_bone_parent(fo_obj, arm_obj, bone_names[B["upper3"]])
                created.append(fo_obj)

    return created, cape_sim_obj, handles


def animate_t4_jetpack(
    handles: dict,
    num_frames: int,
    wing_fn: Callable[[float], float],
    flame_fn: Callable[[float], float],
) -> None:
    """Keyframes dynamic Tier 4 jetpack wings, thruster pods, flame scale, and wing glow on frames 1..num_frames."""
    if not handles or not handles.get("wing_pivots"):
        return
    hx, hy, hz = 1.15, 0.50, -2.02
    for f in range(num_frames):
        t = f / float(num_frames)
        w = max(0.0, min(1.0, float(wing_fn(t))))
        fl = max(0.0, float(flame_fn(t)))
        ry_mag = 56.0 - 34.0 * w
        rz_mag = -64.0 + 88.0 * w
        pod_rx = 22.0 + 10.0 * w
        pod_rz_mag = 12.0 + 6.0 * w
        pod_x = 1.30 + 0.18 * w
        fno = f + 1

        for side, sgn in (("L", 1.0), ("R", -1.0)):
            pw = handles["wing_pivots"].get(side)
            if pw is not None:
                pw.location = gl_to_bl_vec((sgn * hx, hy, hz))
                pw.rotation_quaternion = gl_mat_to_bl(_euler_gl_4x4(0.0, sgn * ry_mag, sgn * rz_mag)).to_quaternion()
                pw.keyframe_insert(data_path="location", frame=fno)
                pw.keyframe_insert(data_path="rotation_quaternion", frame=fno)

            pt = handles["thr_pivots"].get(side)
            if pt is not None:
                pt.location = gl_to_bl_vec((sgn * pod_x, -0.42, -2.18))
                pt.rotation_quaternion = gl_mat_to_bl(_euler_gl_4x4(pod_rx, 0.0, sgn * pod_rz_mag)).to_quaternion()
                pt.keyframe_insert(data_path="location", frame=fno)
                pt.keyframe_insert(data_path="rotation_quaternion", frame=fno)

        for fo_obj in handles.get("flames", []):
            if fl <= 0.02:
                fo_obj.scale = Vector((0.0001, 0.0001, 0.0001))
                fo_obj.hide_render = True
            else:
                rad_s = 0.78 + 0.22 * min(1.0, fl)
                fo_obj.scale = Vector((rad_s, rad_s, fl))
                fo_obj.hide_render = False
            fo_obj.keyframe_insert(data_path="scale", frame=fno)
            fo_obj.keyframe_insert(data_path="hide_render", frame=fno)

        glow_v = 1.0 if w > 0.35 else 0.0
        for mat in handles.get("wing_mats", {}).values():
            vn = mat.node_tree.nodes.get("WingGlowFac")
            if vn is not None:
                vn.outputs["Value"].default_value = glow_v
                vn.outputs["Value"].keyframe_insert(data_path="default_value", frame=fno)


def bake_damped_pauldrons(
    scene: bpy.types.Scene,
    arm_obj: bpy.types.Object,
    anim: HoloAnimator,
    bone_names: List[str],
    handles: dict,
    col: bpy.types.Collection,
    num_frames: int,
    follow_fac: float = 0.35,
) -> None:
    """Reparents shoulder pauldrons to damped pivots blending idle torso orientation -> posed arm orientation
    so strongly twisted arms (e.g. corpse poses) never swing pauldrons up off the shoulder or into the poncho.
    """
    p_map = handles.get("pauldron_objs") if handles else None
    if not p_map or (not p_map.get("L") and not p_map.get("R")):
        return

    B = anim.B
    r_idle, t_idle = anim._capture_pose_dicts(lambda: anim.pose_idle(0.0))
    _, w_idle = anim.compute_skin_matrices(r_idle, t_idle)
    u3_bi = B["upper3"]

    for side in ("L", "R"):
        objs = p_map.get(side)
        if not objs:
            continue
        arm_bi = B[f"arm_{side}"]
        R_gl = w_idle[u3_bi][:3, :3].T @ w_idle[arm_bi][:3, :3]
        M_gl = np.eye(4)
        M_gl[:3, :3] = R_gl
        q_idle_rel = gl_mat_to_bl(M_gl).to_quaternion()

        piv = bpy.data.objects.new(f"PauldronPivot_{side}", None)
        piv.rotation_mode = "QUATERNION"
        col.objects.link(piv)

        for o in objs:
            # Convert bone-parented transform (at bone tail +Y=1.0) to pivot-parented transform (at bone head)
            m_rel = Matrix.Translation((0.0, 1.0, 0.0)) @ o.matrix_parent_inverse @ o.matrix_basis
            o.parent = piv
            o.parent_type = "OBJECT"
            o.parent_bone = ""
            o.matrix_parent_inverse = Matrix.Identity(4)
            o.matrix_basis = m_rel

        prev_q: Optional[Quaternion] = None
        for f in range(1, num_frames + 1):
            scene.frame_set(f)
            m_u3 = arm_obj.matrix_world @ arm_obj.pose.bones[bone_names[u3_bi]].matrix
            m_arm = arm_obj.matrix_world @ arm_obj.pose.bones[bone_names[arm_bi]].matrix
            m_arm_L = arm_obj.matrix_world @ arm_obj.pose.bones[bone_names[B["arm_L"]]].matrix
            m_arm_R = arm_obj.matrix_world @ arm_obj.pose.bones[bone_names[B["arm_R"]]].matrix
            q_idle_w = m_u3.to_quaternion() @ q_idle_rel
            q_arm_w = m_arm.to_quaternion()
            q_blend = q_idle_w.slerp(q_arm_w, follow_fac)
            if (
                side == "R"
                and m_arm_R.to_translation().z < 1.8
                and (m_arm_L.to_translation().z - m_arm_R.to_translation().z) > 1.2
            ):
                # Lift floor-side right pauldron cleanly out of ground onto upper side of poncho/arm
                q_blend = q_blend @ Euler((math.radians(-36.22), math.radians(9.77), math.radians(-51.33)), "XYZ").to_quaternion()
            if prev_q is not None and q_blend.dot(prev_q) < 0.0:
                q_blend = -q_blend
            prev_q = q_blend.copy()
            piv.location = m_arm.to_translation()
            piv.rotation_quaternion = q_blend
            piv.keyframe_insert(data_path="location", frame=f)
            piv.keyframe_insert(data_path="rotation_quaternion", frame=f)

    scene.frame_set(1)


def attach_animated_prop(
    prop_name: str,
    prop_mats: List[Optional[np.ndarray]],
    col: bpy.types.Collection,
    tier: int,
) -> List[bpy.types.Object]:
    """Appends `rifle.blend` or `pickaxe.blend` and keyframes per-frame GL world transforms onto PropRoot."""
    blend_map = {"rifle": "rifle.blend", "pickaxe": "pickaxe.blend"}
    if prop_name not in blend_map:
        raise ValueError(f"Unknown prop: {prop_name}")
    bpath = os.path.join(BLEND_DIR, blend_map[prop_name])
    objs = _append_blend_export_objects(bpath, col, name_prefix=f"Prop_{prop_name}")
    root = bpy.data.objects.new(f"PropRoot_{prop_name}", None)
    root.rotation_mode = "QUATERNION"
    col.objects.link(root)

    for o in objs:
        for slot in o.material_slots:
            _configure_armor_material(slot.material, tier, tint_cape=False)
        o.parent = root

    prev_q: Optional[Quaternion] = None
    for f, pm_gl in enumerate(prop_mats):
        if pm_gl is None:
            continue
        loc, rot_q, scl = gl_mat_to_bl(pm_gl).decompose()
        if prev_q is not None and rot_q.dot(prev_q) < 0.0:
            rot_q = -rot_q
        prev_q = rot_q.copy()
        root.location = loc
        root.rotation_quaternion = rot_q
        root.scale = scl
        root.keyframe_insert(data_path="location", frame=f + 1)
        root.keyframe_insert(data_path="rotation_quaternion", frame=f + 1)
        root.keyframe_insert(data_path="scale", frame=f + 1)

    return [root, *objs]


def _euler_gl_4x4(rx_deg: float, ry_deg: float, rz_deg: float) -> np.ndarray:
    from animator import euler_yxz
    return euler_yxz(rx=rx_deg, ry=ry_deg, rz=rz_deg)


# ---------------------------------------------------------------------------
# 4. Skeletal Pose Keyframing + Pre-Rolled Seamless Cloth Simulation Bake
# ---------------------------------------------------------------------------

def _pose_to_bl_rot_loc(anim: HoloAnimator, r_gl: Optional[np.ndarray], t_gl: Optional[Tuple[float, float, float]]) -> Tuple[Quaternion, Vector]:
    if r_gl is not None:
        R_bl = _GL_TO_BL_MAT4.to_3x3() @ Matrix((
            (float(r_gl[0, 0]), float(r_gl[0, 1]), float(r_gl[0, 2])),
            (float(r_gl[1, 0]), float(r_gl[1, 1]), float(r_gl[1, 2])),
            (float(r_gl[2, 0]), float(r_gl[2, 1]), float(r_gl[2, 2])),
        )) @ _BL_TO_GL_MAT4.to_3x3()
        quat = R_bl.to_quaternion()
    else:
        quat = Quaternion((1.0, 0.0, 0.0, 0.0))

    if t_gl is not None:
        loc = gl_to_bl_vec(t_gl)
    else:
        loc = Vector((0.0, 0.0, 0.0))
    return quat, loc


def _configure_cape_cloth_mod(
    cape_obj: bpy.types.Object,
    frame_end: int,
    quality: int = 10,
    collision_quality: int = 5,
    distance_min: float = 0.03,
) -> bpy.types.Modifier:
    """Adds a Cloth modifier at stack index 0 (before Solidify & WeightedNormal)."""
    cloth_mod = cape_obj.modifiers.new("Cloth", "CLOTH")
    with bpy.context.temp_override(object=cape_obj):
        bpy.ops.object.modifier_move_to_index(modifier=cloth_mod.name, index=0)

    cs = cloth_mod.settings
    cs.quality = quality
    cs.time_scale = 1.0
    cs.mass = 0.22
    cs.gravity = (0.0, 0.0, -0.25)  # gentle gravity keeps sculpted bell silhouette full while yielding to elbows
    cs.tension_stiffness = 32.0
    cs.compression_stiffness = 32.0
    cs.shear_stiffness = 18.0
    cs.bending_stiffness = 14.0
    cs.tension_damping = 10.0
    cs.compression_damping = 10.0
    cs.shear_damping = 8.0
    cs.bending_damping = 2.0
    cs.air_damping = 2.2
    cs.vertex_group_mass = "ClothPin"
    cs.pin_stiffness = 0.26

    ccs = cloth_mod.collision_settings
    ccs.use_collision = True
    ccs.distance_min = distance_min
    ccs.collision_quality = collision_quality
    ccs.use_self_collision = False

    cloth_mod.point_cache.frame_start = 1
    cloth_mod.point_cache.frame_end = frame_end
    return cloth_mod


def _clear_cape_arm_penetration(
    cape_obj: bpy.types.Object,
    arr: np.ndarray,
    p_a: Vector,
    p_e: Vector,
    p_w: Vector,
    r_up: float = 0.64,
    r_fo: float = 0.58,
    r_elbow: float = 0.74,
) -> np.ndarray:
    """Pushes any right-side cape vertices cleanly outside the raised-backward right arm & elbow capsules."""
    pts = arr.reshape(-1, 3).copy()
    adj: List[List[int]] = [[] for _ in range(len(pts))]
    for edge in cape_obj.data.edges:
        u, v = edge.vertices[0], edge.vertices[1]
        adj[u].append(v)
        adj[v].append(u)

    pa = np.array([p_a.x, p_a.y, p_a.z], dtype=np.float64)
    pe = np.array([p_e.x, p_e.y, p_e.z], dtype=np.float64)
    pw = np.array([p_w.x, p_w.y, p_w.z], dtype=np.float64)
    segs = (
        (pa, pe, r_up),
        (pe, pe + (pw - pe) * 0.35, r_fo),
        (pe, pe, r_elbow),
    )

    def push_out(p: np.ndarray) -> Tuple[np.ndarray, bool]:
        changed = False
        for a, b, rad in segs:
            ab = b - a
            l2 = float(np.dot(ab, ab))
            t = max(0.0, min(1.0, float(np.dot(p - a, ab)) / l2)) if l2 > 1e-8 else 0.0
            c = a + t * ab
            d = p - c
            dist = float(np.linalg.norm(d))
            if dist < rad:
                n = d / dist if dist > 1e-5 else np.array([0.0, 1.0, 0.0])
                if n[1] < 0.45:
                    n = np.array([n[0] * 0.35, 0.90, n[2] * 0.35])
                    n /= np.linalg.norm(n)
                p = c + n * (rad + 0.04)
                changed = True
        return p, changed

    touched = set()
    for _ in range(4):
        for i in range(len(pts)):
            if cape_obj.data.vertices[i].co.x > -0.8:
                continue
            p2, ch = push_out(pts[i].astype(np.float64))
            if ch:
                pts[i] = p2
                touched.add(i)

    ring = set(touched)
    for i in list(touched):
        ring.update(adj[i])
    for _ in range(4):
        new_pts = pts.copy()
        for i in ring:
            if not adj[i]:
                continue
            avg = np.mean(pts[adj[i]], axis=0)
            w = 0.30 if i in touched else 0.18
            cand = (pts[i] * (1.0 - w) + avg * w).astype(np.float64)
            cand, _ = push_out(cand)
            new_pts[i] = cand
        pts = new_pts

    return pts.reshape(-1).astype(np.float32)


def _settle_independent_cloth_frames(
    scene: bpy.types.Scene,
    arm_obj: bpy.types.Object,
    anim: HoloAnimator,
    bone_names: List[str],
    cape_obj: bpy.types.Object,
    cycle_dicts: list,
    idle_r: dict,
    idle_t: dict,
    active_bones: List[int],
) -> List[np.ndarray]:
    """Settles each static pose cleanly with root held upright (no drop slingshot over the head).
    Relaxes outer-arm ClothPin weights on a temporary copy so the poncho lifts smoothly OVER
    strongly posed shoulders/upper arms while staying pinned on collar & T3/T4 reactor back.
    """
    pbones = arm_obj.pose.bones
    center_bi = anim.B["center"]
    n_verts = len(cape_obj.data.vertices)
    cape_obj.shape_key_clear()
    loop_verts: List[np.ndarray] = []

    vg = cape_obj.vertex_groups.get("ClothPin")
    orig_pins = []
    if vg is not None:
        for v in cape_obj.data.vertices:
            try:
                w0 = vg.weight(v.index)
            except RuntimeError:
                w0 = 0.0
            orig_pins.append((v.index, w0))
    orig_gravity = scene.gravity.copy()
    target_col = arm_obj.users_collection[0] if arm_obj.users_collection else scene.collection

    def _slerp_keyframe(r0, t0, r1, t1, bi: int, alpha_s: float, frame_no: int) -> None:
        pb = pbones[bone_names[bi]]
        q0, l0 = _pose_to_bl_rot_loc(anim, r0.get(bi), t0.get(bi))
        q1, l1 = _pose_to_bl_rot_loc(anim, r1.get(bi), t1.get(bi))
        pb.rotation_quaternion = q0.slerp(q1, alpha_s)
        pb.location = l0.lerp(l1, alpha_s)
        pb.keyframe_insert(data_path="rotation_quaternion", frame=frame_no)
        pb.keyframe_insert(data_path="location", frame=frame_no)

    try:
        for f, (tgt_r, tgt_t) in enumerate(cycle_dicts):
            _, w_tgt = anim.compute_skin_matrices(tgt_r, tgt_t)
            m_u3_bl = gl_mat_to_bl(w_tgt[anim.B["upper3"]])
            d_armR_u3 = m_u3_bl.to_3x3().inverted() @ (
                gl_to_bl_vec(w_tgt[anim.B["elbow_R"]][:3, 3])
                - gl_to_bl_vec(w_tgt[anim.B["arm_R"]][:3, 3])
            )
            is_r_arm_back = (d_armR_u3.y > 1.2 and d_armR_u3.z > -0.8)

            # Reset ClothPin and configure per-frame shoulder/hem weights
            if vg is not None:
                for vi, w0 in orig_pins:
                    v = cape_obj.data.vertices[vi]
                    in_pack = (anim.has_backpack and v.co.y > 0.35 and abs(v.co.x) < 1.24)
                    if is_r_arm_back:
                        if v.co.y < -0.35 and v.co.x < -0.5:
                            vg.add([vi], max(w0, 0.75), "REPLACE")
                        elif (not in_pack) and abs(v.co.x) > 1.26 and v.co.z < 1.06 and w0 > 0.05:
                            t_x = min(1.0, (abs(v.co.x) - 1.26) / 0.35)
                            vg.add([vi], max(0.02, w0 * (1.0 - 0.96 * t_x)), "REPLACE")
                        else:
                            vg.add([vi], w0, "REPLACE")
                    else:
                        if (not in_pack) and abs(v.co.x) > 1.26 and v.co.z < 1.06 and w0 > 0.05:
                            t_x = min(1.0, (abs(v.co.x) - 1.26) / 0.35)
                            vg.add([vi], max(0.03, w0 * (1.0 - 0.94 * t_x)), "REPLACE")
                        else:
                            vg.add([vi], w0, "REPLACE")

            disabled_proxies = []
            arm_cols = []
            cloth_mod = None
            try:
                if is_r_arm_back:
                    for pname in ("Col_UpperArm_R", "Col_Forearm_R"):
                        p = bpy.data.objects.get(pname)
                        if p is not None and p.collision is not None:
                            disabled_proxies.append((p, p.collision.use))
                            p.collision.use = False

                for side in ("L", "R"):
                    sh_k, el_k, wr_k = f"arm_{side}", f"elbow_{side}", f"wrist_{side}"
                    v_up = gl_to_bl_vec(anim.rest_pos[anim.B[el_k]] - anim.rest_pos[anim.B[sh_k]])
                    if side == "R" and is_r_arm_back:
                        c_up = _make_capsule_obj("Col_DeadUpper_R", v_up * 0.10, v_up * 0.82, 0.58, target_col)
                        _set_bone_parent(c_up, arm_obj, bone_names[anim.B[sh_k]])
                        arm_cols.append(c_up)
                    else:
                        c_up = _make_capsule_obj(f"Col_DeadUpper_{side}", v_up * 0.10, v_up * 1.05, 0.54, target_col)
                        _set_bone_parent(c_up, arm_obj, bone_names[anim.B[sh_k]])
                        arm_cols.append(c_up)
                        v_fo = gl_to_bl_vec(anim.rest_pos[anim.B[wr_k]] - anim.rest_pos[anim.B[el_k]])
                        c_fo = _make_capsule_obj(f"Col_DeadFore_{side}", -v_fo.normalized() * 0.20, v_fo * 0.62, 0.50, target_col)
                        _set_bone_parent(c_fo, arm_obj, bone_names[anim.B[el_k]])
                        arm_cols.append(c_fo)

                if arm_obj.animation_data:
                    arm_obj.animation_data.action = None
                act_sim = bpy.data.actions.new(f"HoloDeadSim_{f}")
                arm_obj.animation_data_create()
                arm_obj.animation_data.action = act_sim

                # Frames 1..26: keep root upright at idle while smoothly bending limbs inside poncho bell
                # Frames 27..34: hold posed limbs to damp oscillations
                for sf in range(1, 35):
                    u = min(1.0, float(sf - 1) / 25.0)
                    a_s = u * u * (3.0 - 2.0 * u)
                    for bi in active_bones:
                        if bi == center_bi:
                            _slerp_keyframe(idle_r, idle_t, idle_r, idle_t, bi, 0.0, sf)
                        else:
                            _slerp_keyframe(idle_r, idle_t, tgt_r, tgt_t, bi, a_s, sf)

                scene.gravity = Vector((-5.0, 8.0, -2.0)) if is_r_arm_back else orig_gravity.copy()
                cloth_mod = _configure_cape_cloth_mod(
                    cape_obj, frame_end=34, quality=16, collision_quality=10, distance_min=0.045,
                )
                if is_r_arm_back:
                    cloth_mod.settings.tension_stiffness = 8.0
                    cloth_mod.settings.compression_stiffness = 8.0
                    cloth_mod.settings.shear_stiffness = 5.6
                    cloth_mod.settings.bending_stiffness = 4.0
                    cloth_mod.settings.pin_stiffness = 0.22
                else:
                    cloth_mod.settings.tension_stiffness = 14.0
                    cloth_mod.settings.compression_stiffness = 14.0
                    cloth_mod.settings.shear_stiffness = 10.0
                    cloth_mod.settings.bending_stiffness = 8.0
                    cloth_mod.settings.pin_stiffness = 0.22

                scene.frame_set(1)
                deps = bpy.context.evaluated_depsgraph_get()
                for sf in range(1, 35):
                    scene.frame_set(sf)
                    deps.update()
                ev = cape_obj.evaluated_get(deps)
                me_tmp = ev.to_mesh()
                arr = np.empty(n_verts * 3, dtype=np.float32)
                me_tmp.vertices.foreach_get("co", arr)
                ev.to_mesh_clear()

                if is_r_arm_back:
                    inv_c = cape_obj.matrix_world.inverted()
                    p_a = inv_c @ (arm_obj.matrix_world @ pbones[bone_names[anim.B["arm_R"]]].matrix).to_translation()
                    p_e = inv_c @ (arm_obj.matrix_world @ pbones[bone_names[anim.B["elbow_R"]]].matrix).to_translation()
                    p_w = inv_c @ (arm_obj.matrix_world @ pbones[bone_names[anim.B["wrist_R"]]].matrix).to_translation()
                    arr = _clear_cape_arm_penetration(cape_obj, arr, p_a, p_e, p_w)

                loop_verts.append(arr.copy())
            finally:
                if cloth_mod is not None:
                    cape_obj.modifiers.remove(cloth_mod)
                for o in arm_cols:
                    bpy.data.objects.remove(o, do_unlink=True)
                for p, prev_use in disabled_proxies:
                    p.collision.use = prev_use
    finally:
        scene.gravity = orig_gravity
        if vg is not None:
            for vi, w0 in orig_pins:
                vg.add([vi], w0, "REPLACE")
    return loop_verts


def prepare_mining_cape_cloth(
    cape_obj: bpy.types.Object,
    arm_obj: bpy.types.Object,
    anim: HoloAnimator,
    bone_names: List[str],
    proxies: List[bpy.types.Object],
    tier: int,
    col: bpy.types.Collection,
) -> bpy.types.Object:
    """Relaxes right-shoulder ClothPin weights and installs a full-length zero-friction upper-arm
    capsule so the overhead mining chop lifts the poncho cleanly over the right arm without
    clipping or crunching, while stabilizing Tier 2 center-back drape on the downward lunge.
    """
    def _sstep(e0: float, e1: float, x: float) -> float:
        t = max(0.0, min(1.0, (x - e0) / (e1 - e0)))
        return t * t * (3.0 - 2.0 * t)

    vg = cape_obj.vertex_groups.get("ClothPin")
    if vg is not None:
        if tier == 2:
            # T2 has no backpack pin; stabilize center-back drape against violent downward mining lunge
            for v in cape_obj.data.vertices:
                if v.co.y > 0.35:
                    ax = abs(v.co.x)
                    z = v.co.z
                    if ax < 1.52:
                        fx = 1.0 if ax <= 1.26 else (1.52 - ax) / 0.26
                        if z >= -1.60:
                            tz = 0.95
                        else:
                            frac_z = (-1.60 - z) / (-1.60 - (-2.30))
                            tz = max(0.50, min(0.95, 0.95 - 0.45 * frac_z)) * 0.95
                        try:
                            cur = vg.weight(v.index)
                        except RuntimeError:
                            cur = 0.0
                        target_w = cur + (tz - cur) * fx
                        if target_w > cur:
                            vg.add([v.index], min(1.0, target_w), "REPLACE")

        for v in cape_obj.data.vertices:
            in_back = (v.co.y > 0.35 and abs(v.co.x) < 1.32)
            if (not in_back) and v.co.x < -1.05:
                try:
                    w0 = vg.weight(v.index)
                except RuntimeError:
                    w0 = 0.0
                tx = _sstep(-1.05, -1.70, v.co.x)
                tz = 1.0 - _sstep(1.00, 1.22, v.co.z)
                fac = tx * tz
                vg.add([v.index], max(0.02, w0 * (1.0 - 0.95 * fac)), "REPLACE")

    for p in proxies:
        if p.name in ("Col_UpperArm_R", "Col_Forearm_R") and p.collision is not None:
            p.collision.use = False

    B = anim.B
    v_up = gl_to_bl_vec(anim.rest_pos[B["elbow_R"]] - anim.rest_pos[B["arm_R"]])
    c_up = _make_capsule_obj("Col_MineUpper_R", v_up * 0.02, v_up * 1.02, 0.44, col)
    c_up.collision.cloth_friction = 0.0
    c_up.collision.thickness_outer = 0.04
    _set_bone_parent(c_up, arm_obj, bone_names[B["arm_R"]])
    proxies.append(c_up)
    return c_up


def bake_animation_with_cloth(
    scene: bpy.types.Scene,
    arm_obj: bpy.types.Object,
    anim: HoloAnimator,
    bone_names: List[str],
    pose_fn: Callable[[float], Tuple[np.ndarray, np.ndarray, Optional[np.ndarray]]],
    num_frames: int,
    cape_obj: Optional[bpy.types.Object],
    is_loop: bool = True,
    use_cloth: bool = True,
    independent_frames: bool = False,
    cloth_quality: int = 10,
    cloth_collision_quality: int = 5,
) -> List[Optional[np.ndarray]]:
    """Keyframes `arm_obj` across `num_frames` (plus Cloth warm-up & drift-free loop bake for `cape_obj`).
    Returns per-frame GL prop matrices (`prop_mats[0..num_frames-1]`).
    """
    sim_cloth = (cape_obj is not None and use_cloth)
    if sim_cloth:
        n_warmup_idle = 15 if is_loop else 12
        n_cycles = 2 if is_loop else 1
        total_sim_frames = n_warmup_idle + num_frames * n_cycles + (1 if is_loop else 0)
    else:
        n_warmup_idle = 0
        n_cycles = 1
        total_sim_frames = num_frames

    # Clear previous action
    if arm_obj.animation_data:
        arm_obj.animation_data.action = None
    act = bpy.data.actions.new("HoloAction")
    arm_obj.animation_data_create()
    arm_obj.animation_data.action = act

    pbones = arm_obj.pose.bones
    for pb in pbones:
        pb.rotation_mode = "QUATERNION"

    # Gather pose dicts + prop matrices for one canonical cycle
    cycle_dicts = []
    prop_mats: List[Optional[np.ndarray]] = []
    for f in range(num_frames):
        t = f / float(num_frames)
        cap_out = {}
        r_d, t_d = anim._capture_pose_dicts(lambda: _cap_ret(pose_fn, t, cap_out))
        cycle_dicts.append((r_d, t_d))
        prop_mats.append(cap_out.get("pm"))

    idle_r, idle_t = anim._capture_pose_dicts(lambda: anim.pose_idle(0.0))
    active_bones = sorted(
        set(idle_r.keys()) | set(idle_t.keys())
        | set().union(*(set(r.keys()) | set(tr.keys()) for r, tr in cycle_dicts))
    )

    # Frames 1..n_warmup_idle: smooth SLERP from relaxed standing idle (arms cleanly inside capelet bell)
    # into target animation frame 0 so colliders never spawn intersecting the cloth mesh!
    start_r, start_t = cycle_dicts[0]
    for w_i in range(n_warmup_idle):
        frame_no = w_i + 1
        alpha = float(w_i) / float(max(n_warmup_idle - 1, 1))
        alpha_s = alpha * alpha * (3.0 - 2.0 * alpha)
        for bi in active_bones:
            pb = pbones[bone_names[bi]]
            q0, l0 = _pose_to_bl_rot_loc(anim, idle_r.get(bi), idle_t.get(bi))
            q1, l1 = _pose_to_bl_rot_loc(anim, start_r.get(bi), start_t.get(bi))
            pb.rotation_quaternion = q0.slerp(q1, alpha_s)
            pb.location = l0.lerp(l1, alpha_s)
            pb.keyframe_insert(data_path="rotation_quaternion", frame=frame_no)
            pb.keyframe_insert(data_path="location", frame=frame_no)

    sim_loop_len = total_sim_frames - n_warmup_idle
    for sf in range(sim_loop_len):
        frame_no = n_warmup_idle + sf + 1
        r_d, t_d = cycle_dicts[sf % num_frames]
        for bi in active_bones:
            pb = pbones[bone_names[bi]]
            quat, loc = _pose_to_bl_rot_loc(anim, r_d.get(bi), t_d.get(bi))
            pb.rotation_quaternion = quat
            pb.location = loc
            pb.keyframe_insert(data_path="rotation_quaternion", frame=frame_no)
            pb.keyframe_insert(data_path="location", frame=frame_no)

    scene.frame_start = 1
    scene.frame_end = num_frames

    if not sim_cloth:
        scene.frame_set(1)
        return prop_mats

    # Configure Cloth modifier BEFORE Solidify & WeightedNormal
    sol_mod = cape_obj.modifiers.get("Solidify")
    wn_mod = cape_obj.modifiers.get("WeightedNormal")
    if sol_mod:
        sol_mod.show_viewport = False

    if independent_frames:
        loop_verts = _settle_independent_cloth_frames(
            scene, arm_obj, anim, bone_names, cape_obj,
            cycle_dicts, idle_r, idle_t, active_bones,
        )
    else:
        cloth_mod = _configure_cape_cloth_mod(
            cape_obj, frame_end=total_sim_frames,
            quality=cloth_quality, collision_quality=cloth_collision_quality, distance_min=0.03,
        )

        # Step simulation frame-by-frame to avoid stale cache
        scene.frame_set(1)
        deps = bpy.context.evaluated_depsgraph_get()
        n_verts = len(cape_obj.data.vertices)
        sampled = []
        start_sample_sf = n_warmup_idle + (n_cycles - 1) * num_frames
        for sf in range(total_sim_frames):
            scene.frame_set(sf + 1)
            deps.update()
            if sf >= start_sample_sf:
                ev = cape_obj.evaluated_get(deps)
                me_tmp = ev.to_mesh()
                arr = np.empty(n_verts * 3, dtype=np.float32)
                me_tmp.vertices.foreach_get("co", arr)
                ev.to_mesh_clear()
                sampled.append(arr.copy())

        # Remove Cloth modifier & convert sampled cycle into periodic drift-corrected Shape Keys
        cape_obj.modifiers.remove(cloth_mod)
        if is_loop and len(sampled) == num_frames + 1:
            drift = sampled[-1] - sampled[0]
            loop_verts = [
                sampled[k] - (float(k) / float(num_frames)) * drift
                for k in range(num_frames)
            ]
        else:
            loop_verts = sampled[:num_frames]

    if sol_mod:
        sol_mod.show_viewport = True
        sol_mod.show_render = True
    if wn_mod:
        wn_mod.show_viewport = True
        wn_mod.show_render = True

    # Overwrite Armature keyframes cleanly on frames 1..num_frames (eliminating warmup frames)
    arm_obj.animation_data.action = None
    act_clean = bpy.data.actions.new("HoloActionClean")
    arm_obj.animation_data.action = act_clean
    for f in range(num_frames):
        r_d, t_d = cycle_dicts[f]
        for bi in active_bones:
            pb = pbones[bone_names[bi]]
            quat, loc = _pose_to_bl_rot_loc(anim, r_d.get(bi), t_d.get(bi))
            pb.rotation_quaternion = quat
            pb.location = loc
            pb.keyframe_insert(data_path="rotation_quaternion", frame=f + 1)
            pb.keyframe_insert(data_path="location", frame=f + 1)

    # Bake per-frame Shape Keys with exact linear tent weight (0 at k, 1 at k+1, 0 at k+2)
    cape_obj.shape_key_clear()
    kb_basis = cape_obj.shape_key_add(name="Basis", from_mix=False)
    for k, v_arr in enumerate(loop_verts):
        kb = cape_obj.shape_key_add(name=f"cloth_{k:03d}", from_mix=False)
        kb.data.foreach_set("co", v_arr)
        kb.value = 0.0
        kb.keyframe_insert(data_path="value", frame=k)
        kb.value = 1.0
        kb.keyframe_insert(data_path="value", frame=k + 1)
        kb.value = 0.0
        kb.keyframe_insert(data_path="value", frame=k + 2)

    if cape_obj.data.shape_keys and cape_obj.data.shape_keys.animation_data and cape_obj.data.shape_keys.animation_data.action:
        act_sk = cape_obj.data.shape_keys.animation_data.action
        for layer in act_sk.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for fc in bag.fcurves:
                        for kp in fc.keyframe_points:
                            kp.interpolation = "LINEAR"

    scene.frame_set(1)
    return prop_mats


def _cap_ret(pose_fn, t, out_dict):
    skin, world, pm = pose_fn(t)
    out_dict["pm"] = pm
    return skin, world, pm


# ---------------------------------------------------------------------------
# 5. EEVEE Scene, Lighting, AOV Compositor & Multi-Direction Renderers
# ---------------------------------------------------------------------------

def _look_rotation_from_gl_dir(dir_gl: Sequence[float]) -> Euler:
    """Returns Blender rotation Euler for a Sun light shining FROM `dir_gl` toward origin."""
    # dir_gl points TOWARD the light source, so light travel direction is -dir_bl
    v_to_light = gl_to_bl_vec(dir_gl).normalized()
    # Default Blender Sun emits along -Z_local (so +Z_local points TO the light)
    return v_to_light.to_track_quat("Z", "Y").to_euler("XYZ")


def setup_eevee_scene(
    scene: bpy.types.Scene,
    samples: int = 16,
    aov_out_dir: Optional[str] = None,
) -> dict:
    """Configures Blender 5.3 EEVEE Standard Color Management, lights, world fill, and AOV File Output."""
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.film_transparent = True
    scene.eevee.taa_render_samples = int(samples)
    scene.eevee.use_shadows = True
    scene.eevee.use_raytracing = False
    scene.eevee.use_fast_gi = False

    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0

    vl = bpy.context.view_layer
    for nm, tp in (("tint_mask", "COLOR"), ("tint_mask_a", "VALUE"), ("emissive_light", "COLOR"), ("emissive_light_a", "VALUE")):
        if nm not in [a.name for a in vl.aovs]:
            a = vl.aovs.add()
            a.name = nm
            a.type = tp

    # World hemisphere fill (Factorio warm sky / cool ground bounce balance)
    world = scene.world or bpy.data.worlds.new("HoloWorld")
    scene.world = world
    world.use_nodes = True
    wnt = world.node_tree
    wnt.nodes.clear()
    texcoord = wnt.nodes.new("ShaderNodeNewGeometry")
    sep = wnt.nodes.new("ShaderNodeSeparateXYZ")
    wnt.links.new(texcoord.outputs["Normal"], sep.inputs["Vector"])
    mr = wnt.nodes.new("ShaderNodeMapRange")
    mr.clamp = True
    mr.inputs["From Min"].default_value = -1.0
    mr.inputs["From Max"].default_value = 1.0
    mr.inputs["To Min"].default_value = 0.0
    mr.inputs["To Max"].default_value = 1.0
    wnt.links.new(sep.outputs["Z"], mr.inputs["Value"])
    mix_sky = wnt.nodes.new("ShaderNodeMix")
    mix_sky.data_type = "RGBA"
    mix_sky.inputs[6].default_value = (*srgb_to_linear((0.52, 0.52, 0.58)), 1.0)
    mix_sky.inputs[7].default_value = (*srgb_to_linear((0.68, 0.72, 0.80)), 1.0)
    wnt.links.new(mr.outputs["Result"], mix_sky.inputs["Factor"])
    bg = wnt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 0.78
    wnt.links.new(mix_sky.outputs[2], bg.inputs["Color"])
    wout = wnt.nodes.new("ShaderNodeOutputWorld")
    wnt.links.new(bg.outputs["Background"], wout.inputs["Surface"])

    # Key Sun (warm Factorio sun from GL (-0.82, 0.58, 0.28))
    sun_key_d = bpy.data.lights.new("KeySun", "SUN")
    sun_key_d.energy = 2.2
    sun_key_d.color = srgb_to_linear((1.0, 0.96, 0.90))
    sun_key_d.angle = math.radians(6.0)
    sun_key_d.use_shadow = True
    sun_key_d.shadow_maximum_resolution = 0.03
    sun_key_o = bpy.data.objects.new("KeySun", sun_key_d)
    scene.collection.objects.link(sun_key_o)
    sun_key_o.rotation_euler = _look_rotation_from_gl_dir(KEY_LIGHT_GL)

    # Subtle cool backlight / rim fill so back silhouettes read crisply
    sun_rim_d = bpy.data.lights.new("RimSun", "SUN")
    sun_rim_d.energy = 0.55
    sun_rim_d.color = srgb_to_linear((0.86, 0.92, 1.0))
    sun_rim_d.use_shadow = False
    sun_rim_o = bpy.data.objects.new("RimSun", sun_rim_d)
    scene.collection.objects.link(sun_rim_o)
    sun_rim_o.rotation_euler = _look_rotation_from_gl_dir((0.65, 0.45, -0.60))

    # Dedicated crisp Shadow-Pass Sun (GL (-0.64, 0.76, -0.09), 0-deg crisp shadows)
    sun_sh_d = bpy.data.lights.new("ShadowSun", "SUN")
    sun_sh_d.energy = 3.2
    sun_sh_d.color = (1.0, 1.0, 1.0)
    sun_sh_d.angle = 0.0
    sun_sh_d.use_shadow = True
    sun_sh_d.use_shadow_jitter = False
    sun_sh_d.shadow_maximum_resolution = 0.02
    sun_sh_o = bpy.data.objects.new("ShadowSun", sun_sh_d)
    scene.collection.objects.link(sun_sh_o)
    sun_sh_o.rotation_euler = _look_rotation_from_gl_dir(SHADOW_LIGHT_GL)
    sun_sh_o.hide_render = True

    # Orthographic Camera (looking from -Y_bl / +Z_bl down at 45 deg pitch)
    cam_d = bpy.data.cameras.new("HoloCam")
    cam_d.type = "ORTHO"
    cam_d.sensor_fit = "HORIZONTAL"
    cam_d.clip_start = 0.1
    cam_d.clip_end = 5000.0
    cam_o = bpy.data.objects.new("HoloCam", cam_d)
    scene.collection.objects.link(cam_o)
    cam_o.rotation_euler = Euler((math.radians(45.0), 0.0, 0.0), "XYZ")
    scene.camera = cam_o

    # Ground Shadow Catcher Plane: MUST be pure opaque Diffuse so EEVEE renders crisp sun shadows!
    # Compositor shadow_fo converts lit white ground -> alpha=0 and shadow -> (0, 0, 0, alpha=1).
    bm_g = bmesh.new()
    bmesh.ops.create_grid(bm_g, x_segments=1, y_segments=1, size=500.0)
    me_g = bpy.data.meshes.new("ShadowPlane")
    bm_g.to_mesh(me_g)
    bm_g.free()
    gm = bpy.data.materials.new("ShadowPlaneMat")
    gm.use_nodes = True
    gnt = gm.node_tree
    gnt.nodes.clear()
    g_diff = gnt.nodes.new("ShaderNodeBsdfDiffuse")
    g_diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    g_diff.inputs["Roughness"].default_value = 1.0
    g_out = gnt.nodes.new("ShaderNodeOutputMaterial")
    gnt.links.new(g_diff.outputs["BSDF"], g_out.inputs["Surface"])
    me_g.materials.append(gm)

    g_obj = bpy.data.objects.new("ShadowPlane", me_g)
    scene.collection.objects.link(g_obj)
    g_obj.location = Vector((0.0, 0.0, 0.01))
    g_obj.hide_render = True
    g_obj.visible_shadow = False

    # Compositor OutputFiles:
    # - `fo`: Color + alpha-masked tint_mask + alpha-masked emissive_light (single pass!)
    # - `shadow_fo`: converts opaque white ShadowPlane render -> transparent black Factorio shadow PNG
    fo = None
    shadow_fo = None
    if aov_out_dir:
        os.makedirs(aov_out_dir, exist_ok=True)
        ng = bpy.data.node_groups.new("HoloComp", "CompositorNodeTree")
        scene.compositing_node_group = ng
        rl = ng.nodes.new("CompositorNodeRLayers")

        def _attach_aov_alpha(src_sock, alpha_sock):
            sa = ng.nodes.new("CompositorNodeSetAlpha")
            sa.inputs["Type"].default_value = "Replace Alpha"
            ng.links.new(src_sock, sa.inputs["Image"])
            ng.links.new(alpha_sock, sa.inputs["Alpha"])
            return sa.outputs["Image"]

        fo = ng.nodes.new("CompositorNodeOutputFile")
        fo.format.media_type = "IMAGE"
        fo.format.file_format = "PNG"
        fo.format.color_mode = "RGBA"
        fo.format.compression = 0
        fo.directory = aov_out_dir
        fo.file_name = ""
        fo.file_output_items.clear()
        fo.file_output_items.new("RGBA", "color")
        fo.file_output_items.new("RGBA", "mask")
        fo.file_output_items.new("RGBA", "light")
        ng.links.new(rl.outputs["Image"], fo.inputs[0])
        ng.links.new(_attach_aov_alpha(rl.outputs["tint_mask"], rl.outputs["tint_mask_a"]), fo.inputs[1])
        ng.links.new(_attach_aov_alpha(rl.outputs["emissive_light"], rl.outputs["emissive_light_a"]), fo.inputs[2])

        # Shadow converter: dark shadow -> alpha=1, bright sunlit ground -> alpha=0, RGB=black
        sh_bw = ng.nodes.new("CompositorNodeRGBToBW")
        ng.links.new(rl.outputs["Image"], sh_bw.inputs["Image"])
        sh_mr = ng.nodes.new("ShaderNodeMapRange")
        sh_mr.clamp = True
        sh_mr.inputs["From Min"].default_value = 0.08
        sh_mr.inputs["From Max"].default_value = 0.65
        sh_mr.inputs["To Min"].default_value = 1.0
        sh_mr.inputs["To Max"].default_value = 0.0
        ng.links.new(sh_bw.outputs["Val"], sh_mr.inputs["Value"])
        sh_comb = ng.nodes.new("CompositorNodeCombineColor")
        sh_comb.inputs["Red"].default_value = 0.0
        sh_comb.inputs["Green"].default_value = 0.0
        sh_comb.inputs["Blue"].default_value = 0.0
        ng.links.new(sh_mr.outputs["Result"], sh_comb.inputs["Alpha"])

        shadow_fo = ng.nodes.new("CompositorNodeOutputFile")
        shadow_fo.format.media_type = "IMAGE"
        shadow_fo.format.file_format = "PNG"
        shadow_fo.format.color_mode = "RGBA"
        shadow_fo.format.compression = 0
        shadow_fo.directory = aov_out_dir
        shadow_fo.file_name = ""
        shadow_fo.file_output_items.clear()
        shadow_fo.file_output_items.new("RGBA", "shadow")
        shadow_fo.mute = True
        ng.links.new(sh_comb.outputs["Image"], shadow_fo.inputs[0])

    return {
        "cam": cam_o,
        "key_sun": sun_key_o,
        "rim_sun": sun_rim_o,
        "shadow_sun": sun_sh_o,
        "shadow_plane": g_obj,
        "world_bg": bg,
        "file_output": fo,
        "shadow_file_output": shadow_fo,
    }


def make_strip_instances(
    scene: bpy.types.Scene,
    src_col: bpy.types.Collection,
    slot_world_w: float,
    yaws_deg: Sequence[float],
    pitch_deg: float = 45.0,
) -> Tuple[List[bpy.types.Object], List[Vector], List[float]]:
    """Creates `k` Collection Instance empties for arbitrary `yaws_deg` arranged horizontally."""
    inst_col = _ensure_collection("StripInstances")
    for prev in list(inst_col.objects):
        bpy.data.objects.remove(prev, do_unlink=True)
    if src_col.name in scene.collection.children:
        scene.collection.children.unlink(src_col)

    pr = math.radians(pitch_deg)
    to_cam_unit = Vector((0.0, -math.cos(pr), math.sin(pr)))
    k = len(yaws_deg)

    instances: List[bpy.types.Object] = []
    color_locs: List[Vector] = []

    for idx, yaw_deg in enumerate(yaws_deg):
        emp = bpy.data.objects.new(f"Dir_{idx}", None)
        emp.instance_type = "COLLECTION"
        emp.instance_collection = src_col
        emp.rotation_euler = Euler((0.0, 0.0, math.radians(yaw_deg)), "XYZ")

        cx_world = (idx - 0.5 * (k - 1)) * slot_world_w
        c_loc = Vector((cx_world, 0.0, 0.0)) - to_cam_unit * (idx * 90.0)
        emp.location = c_loc
        inst_col.objects.link(emp)
        instances.append(emp)
        color_locs.append(c_loc)

    return instances, color_locs, list(yaws_deg)


def make_8dir_strip_instances(
    scene: bpy.types.Scene,
    src_col: bpy.types.Collection,
    slot_world_w: float,
    pitch_deg: float = 45.0,
) -> Tuple[List[bpy.types.Object], List[Vector], List[Vector]]:
    """Creates 8 Collection Instance empties (N..NW) arranged horizontally for 1-pass 8-dir rendering."""
    yaws = [180.0 - d * 45.0 for d in range(8)]
    instances, color_locs, _ = make_strip_instances(scene, src_col, slot_world_w, yaws, pitch_deg=pitch_deg)
    shadow_locs = [Vector(((d - 3.5) * slot_world_w, 0.0, 0.0)) for d in range(8)]
    return instances, color_locs, shadow_locs


def render_strip_frame_pair(
    scene: bpy.types.Scene,
    setup: dict,
    src_col: bpy.types.Collection,
    instances: List[bpy.types.Object],
    color_locs: List[Vector],
    yaws_deg: Sequence[float],
    slot_w_px: int,
    color_h_px: int,
    color_target_gl: Tuple[float, float, float],
    ppu: float,
    out_dir: str,
    stem: str,
    shadow_w_px: int,
    shadow_h_px: int,
    shadow_target_gl: Tuple[float, float, float],
    need_flipped_shadow: bool = False,
) -> Dict[str, str]:
    """Renders 1 frame's k-direction Color+Mask+Light strip AND grid-isolated Shadow (+ optional Flipped Shadow)."""
    cam: bpy.types.Object = setup["cam"]
    cam_d: bpy.types.Camera = cam.data
    fo = setup["file_output"]
    g_obj: bpy.types.Object = setup["shadow_plane"]

    k = len(instances)
    os.makedirs(out_dir, exist_ok=True)
    slot_w_world = slot_w_px / ppu
    cam_d.sensor_fit = "HORIZONTAL"

    # ---- Pass 1: Color + TintMask + EmissiveLight ----
    for emp, loc, yaw in zip(instances, color_locs, yaws_deg):
        emp.location = loc
        emp.rotation_euler = Euler((0.0, 0.0, math.radians(yaw)), "XYZ")
        emp.scale = Vector((1.0, 1.0, 1.0))

    for o in src_col.objects:
        if not o.hide_render:
            o.visible_camera = True

    setup["key_sun"].hide_render = False
    setup["rim_sun"].hide_render = False
    setup["shadow_sun"].hide_render = True
    setup["world_bg"].inputs["Strength"].default_value = 0.78
    g_obj.hide_render = True

    cam_d.ortho_scale = max(1, k) * slot_w_world
    ct_bl = gl_to_bl_vec(color_target_gl)
    pr = math.radians(45.0)
    cam.location = ct_bl + Vector((0.0, -400.0 * math.cos(pr), 400.0 * math.sin(pr)))
    cam.rotation_euler = Euler((pr, 0.0, 0.0), "XYZ")
    scene.render.resolution_x = max(1, k) * slot_w_px
    scene.render.resolution_y = color_h_px

    if fo is not None:
        fo.mute = False
        fo.directory = out_dir
        fo.file_name = f"{stem}_"
    sfo = setup.get("shadow_file_output")
    if sfo is not None:
        sfo.mute = True
    bpy.ops.render.render(write_still=False)

    c_path = os.path.join(out_dir, f"{stem}_color.png")
    m_path = os.path.join(out_dir, f"{stem}_mask.png")
    l_path = os.path.join(out_dir, f"{stem}_light.png")

    # ---- Pass 2: Ground Shadow (up to 4x2 grid so every shadow fits cleanly) ----
    if fo is not None:
        fo.mute = True
    if sfo is not None:
        sfo.mute = False
        sfo.directory = out_dir
        sfo.file_name = f"{stem}_"

    grid_cols = min(max(1, k), 4)
    grid_rows = max(1, (k + 3) // 4)
    scw = int(shadow_w_px)
    sch = int(shadow_h_px)
    col_step_w = scw / ppu
    row_step_screen_h = sch / ppu
    row_step_y_bl = row_step_screen_h / math.sin(pr)

    for idx, emp in enumerate(instances):
        col_i = idx % 4
        row_i = idx // 4
        gx = (col_i - 0.5 * (grid_cols - 1)) * col_step_w
        gy = (0.5 * (grid_rows - 1) - row_i) * row_step_y_bl
        emp.location = Vector((gx, gy, 0.0))

    for o in src_col.objects:
        if not o.hide_render:
            o.visible_camera = False

    setup["key_sun"].hide_render = True
    setup["rim_sun"].hide_render = True
    setup["shadow_sun"].hide_render = False
    setup["world_bg"].inputs["Strength"].default_value = 0.0
    g_obj.hide_render = False

    cam_d.ortho_scale = grid_cols * col_step_w
    st_bl = gl_to_bl_vec(shadow_target_gl)
    cam.location = st_bl + Vector((0.0, -400.0 * math.cos(pr), 400.0 * math.sin(pr)))
    scene.render.resolution_x = grid_cols * scw
    scene.render.resolution_y = grid_rows * sch

    s_path = os.path.join(out_dir, f"{stem}_shadow.png")
    bpy.ops.render.render(write_still=False)

    # ---- Optional Pass 3: Flipped Shadow (mirrors legs/pose across X for Factorio running_with_gun) ----
    fs_path = None
    if need_flipped_shadow:
        if sfo is not None:
            sfo.directory = out_dir
            sfo.file_name = f"{stem}_flipped_"
        for emp, yaw in zip(instances, yaws_deg):
            emp.rotation_euler = Euler((0.0, 0.0, -math.radians(yaw)), "XYZ")
            emp.scale = Vector((-1.0, 1.0, 1.0))
        bpy.ops.render.render(write_still=False)
        fs_path = os.path.join(out_dir, f"{stem}_flipped_shadow.png")
        for emp, yaw in zip(instances, yaws_deg):
            emp.rotation_euler = Euler((0.0, 0.0, math.radians(yaw)), "XYZ")
            emp.scale = Vector((1.0, 1.0, 1.0))

    if sfo is not None:
        sfo.mute = True
    if fo is not None:
        fo.mute = False
    for o in src_col.objects:
        if not o.hide_render:
            o.visible_camera = True
    g_obj.hide_render = True
    setup["world_bg"].inputs["Strength"].default_value = 0.78

    return {
        "color": c_path,
        "mask": m_path,
        "light": l_path,
        "shadow": s_path,
        "flipped_shadow": fs_path,
        "shadow_cell_w": scw,
        "shadow_cell_h": sch,
        "grid_cols": grid_cols,
        "grid_rows": grid_rows,
        "count": k,
    }


def render_8dir_frame_pair(
    scene: bpy.types.Scene,
    setup: dict,
    src_col: bpy.types.Collection,
    instances: List[bpy.types.Object],
    color_locs: List[Vector],
    slot_w_px: int,
    color_h_px: int,
    color_target_gl: Tuple[float, float, float],
    ppu: float,
    out_dir: str,
    stem: str,
    shadow_h_px: int,
    shadow_target_gl: Tuple[float, float, float],
) -> Dict[str, str]:
    """Backwards-compatible wrapper for 8-direction preview strips."""
    yaws = [180.0 - d * 45.0 for d in range(8)]
    slot_w_world = slot_w_px / ppu
    shadow_h_world = shadow_h_px / ppu
    scw = int(round(max(slot_w_world, 36.0) * ppu))
    sch = int(round(max(shadow_h_world, 24.0) * ppu))
    return render_strip_frame_pair(
        scene, setup, src_col, instances, color_locs, yaws,
        slot_w_px, color_h_px, color_target_gl, ppu, out_dir, stem,
        scw, sch, shadow_target_gl, need_flipped_shadow=False,
    )
