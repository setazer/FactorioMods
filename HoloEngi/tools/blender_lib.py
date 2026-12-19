"""Shared Blender 5.3 utilities for modeling, referencing, and glTF export.

Coordinate system conventions:
  - Engine / OpenGL space : +X left, +Y up, +Z forward (1 unit = 1 MMD unit)
  - Blender space         : +X left, -Y forward, +Z up
  - Mapping GL -> Blender : (x, y, z) -> (x, -z, y)
  - Mapping Blender -> GL : (x, y, z) -> (x, z, -y) (handled automatically by glTF export_yup=True)

Material contract (matches tools/asset_io.py):
  - Ordinary material: no '_tint'/'_emissive' in name, extras={'emissive': False, 'tintable': False}
  - Tintable material: '_tint' suffix, extras={'emissive': False, 'tintable': True}
  - Emissive material: '_emissive' suffix, extras={'emissive': True, 'tintable': False}, Emission Strength=1.0
"""
import json
import math
import os
from typing import Iterable, List, Optional, Sequence, Tuple

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(TOOLS_DIR)
ART_DIR = os.path.join(REPO_ROOT, "art")
BLEND_DIR = os.path.join(ART_DIR, "blend")
REF_DIR = os.path.join(ART_DIR, "reference")
ASSETS_DIR = os.path.join(REPO_ROOT, "assets")

_GL_TO_BL_MAT3 = Matrix(((1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0)))


def gl_to_bl(pt: Sequence[float]) -> Vector:
    return Vector((float(pt[0]), -float(pt[2]), float(pt[1])))


def bl_to_gl(pt: Sequence[float]) -> Vector:
    return Vector((float(pt[0]), float(pt[2]), -float(pt[1])))


def gl_rot_to_bl_matrix(rx_deg: float = 0.0, ry_deg: float = 0.0, rz_deg: float = 0.0) -> Matrix:
    """Converts GL YXZ Euler rotation (Ry @ Rx @ Rz, matching renderer._xform_mesh) to Blender 3x3 matrix."""
    m_gl = (
        Matrix.Rotation(math.radians(ry_deg), 3, "Y")
        @ Matrix.Rotation(math.radians(rx_deg), 3, "X")
        @ Matrix.Rotation(math.radians(rz_deg), 3, "Z")
    )
    return _GL_TO_BL_MAT3 @ m_gl @ _GL_TO_BL_MAT3.inverted()


def gl_rot_to_bl_euler(rx_deg: float = 0.0, ry_deg: float = 0.0, rz_deg: float = 0.0) -> Euler:
    return gl_rot_to_bl_matrix(rx_deg, ry_deg, rz_deg).to_euler("XYZ")


def ensure_collection(name: str, parent: Optional[bpy.types.Collection] = None) -> bpy.types.Collection:
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        if parent is None:
            bpy.context.scene.collection.children.link(col)
        else:
            parent.children.link(col)
    return col


def reset_scene() -> Tuple[bpy.types.Collection, bpy.types.Collection]:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    export_col = ensure_collection("Export")
    ref_col = ensure_collection("Reference")
    ref_col.hide_render = True
    return export_col, ref_col


def load_bones() -> dict:
    path = os.path.join(REF_DIR, "bones.json")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def add_body_reference(bone_key: Optional[str] = None, ref_col: Optional[bpy.types.Collection] = None) -> List[bpy.types.Object]:
    """Imports Holo rest-pose clay mesh into Reference collection, shifted so `bone_key` sits at (0,0,0)."""
    if ref_col is None:
        ref_col = ensure_collection("Reference")
        ref_col.hide_render = True
    ref_glb = os.path.join(REF_DIR, "holo_rest.glb")
    if not os.path.isfile(ref_glb):
        return []

    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=ref_glb)
    imported = [o for o in bpy.data.objects if o not in before]

    shift = Vector((0.0, 0.0, 0.0))
    if bone_key:
        bones = load_bones()
        if bone_key in bones:
            bx, by, bz = bones[bone_key]
            shift = Vector((-bx, bz, -by))

    # Create a uniform muted clay reference material so body never distracts from armor
    ref_mat = bpy.data.materials.get("HoloBody_REF")
    if ref_mat is None:
        ref_mat = bpy.data.materials.new("HoloBody_REF")
        ref_mat.use_nodes = True
        bsdf = ref_mat.node_tree.nodes.get("Principled BSDF")
        if bsdf:
            bsdf.inputs["Base Color"].default_value = (0.58, 0.54, 0.50, 1.0)
            bsdf.inputs["Roughness"].default_value = 0.85
            bsdf.inputs["Metallic"].default_value = 0.0
        ref_mat.diffuse_color = (0.58, 0.54, 0.50, 1.0)

    meshes: List[bpy.types.Object] = []
    for obj in imported:
        for col in list(obj.users_collection):
            col.objects.unlink(obj)
        ref_col.objects.link(obj)
        obj.hide_render = True
        if obj.parent is None:
            obj.location += shift
        if obj.type == "MESH":
            meshes.append(obj)
            obj.data.materials.clear()
            obj.data.materials.append(ref_mat)
            obj.display_type = "SOLID"
    return meshes


def make_mat(
    name: str,
    rgba: Sequence[float],
    metallic: float = 0.15,
    roughness: float = 0.62,
    emissive: bool = False,
    tintable: bool = False,
) -> bpy.types.Material:
    """Creates or updates a Principled BSDF material obeying the HoloEngi glTF contract."""
    clean_name = name.replace("_emissive", "").replace("_tint", "").replace(".emissive", "").replace(".tint", "")
    if tintable:
        full_name = f"{clean_name}_tint"
    elif emissive:
        full_name = f"{clean_name}_emissive"
    else:
        full_name = clean_name

    mat = bpy.data.materials.get(full_name)
    if mat is None:
        mat = bpy.data.materials.new(full_name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf is None:
        mat.node_tree.nodes.clear()
        out = mat.node_tree.nodes.new("ShaderNodeOutputMaterial")
        bsdf = mat.node_tree.nodes.new("ShaderNodeBsdfPrincipled")
        mat.node_tree.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    a = float(rgba[3]) if len(rgba) > 3 else 1.0
    col4 = (float(rgba[0]), float(rgba[1]), float(rgba[2]), a)
    bsdf.inputs["Base Color"].default_value = col4
    bsdf.inputs["Metallic"].default_value = 0.0 if tintable else float(metallic)
    bsdf.inputs["Roughness"].default_value = 0.35 if emissive else float(roughness)
    if emissive:
        bsdf.inputs["Emission Color"].default_value = col4
        bsdf.inputs["Emission Strength"].default_value = 1.0
    else:
        bsdf.inputs["Emission Color"].default_value = (0.0, 0.0, 0.0, 1.0)
        bsdf.inputs["Emission Strength"].default_value = 0.0

    mat.diffuse_color = col4
    mat["emissive"] = bool(emissive)
    mat["tintable"] = bool(tintable)
    return mat


def ensure_uv(me: bpy.types.Mesh) -> None:
    if not me.uv_layers:
        me.uv_layers.new(name="UVMap")


def set_smooth(obj: bpy.types.Object, smooth: bool = True) -> None:
    me = obj.data
    if len(me.polygons) > 0:
        me.polygons.foreach_set("use_smooth", [smooth] * len(me.polygons))


def mark_sharp_by_angle(me: bpy.types.Mesh, angle_deg: float = 35.0) -> None:
    bm = bmesh.new()
    bm.from_mesh(me)
    thresh = math.radians(angle_deg)
    for e in bm.edges:
        if len(e.link_faces) == 2:
            e.smooth = e.calc_face_angle(0.0) <= thresh
        else:
            e.smooth = False
    bm.to_mesh(me)
    bm.free()


def create_obj(
    name: str,
    bm: bmesh.types.BMesh,
    mat: Optional[bpy.types.Material],
    col: bpy.types.Collection,
    loc_bl: Sequence[float] = (0.0, 0.0, 0.0),
    rot_bl: Sequence[float] = (0.0, 0.0, 0.0),
    recalc_normals: bool = True,
    smooth: bool = True,
) -> bpy.types.Object:
    if recalc_normals and len(bm.faces) > 0:
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ensure_uv(me)
    if mat is not None:
        me.materials.append(mat)
    obj = bpy.data.objects.new(name, me)
    col.objects.link(obj)
    obj.location = Vector(loc_bl)
    obj.rotation_euler = Euler(rot_bl, "XYZ")
    set_smooth(obj, smooth=smooth)
    return obj


def add_bevel_wn(
    obj: bpy.types.Object,
    width: float = 0.025,
    segments: int = 2,
    angle_deg: float = 35.0,
    clamp_overlap: bool = True,
) -> bpy.types.Object:
    set_smooth(obj, True)
    if width > 0.0:
        bev = obj.modifiers.new("Bevel", "BEVEL")
        bev.width = float(width)
        bev.segments = int(segments)
        bev.limit_method = "ANGLE"
        bev.angle_limit = math.radians(angle_deg)
        bev.use_clamp_overlap = bool(clamp_overlap)
        bev.harden_normals = False
    wn = obj.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
    wn.keep_sharp = True
    wn.weight = 50
    return obj


def add_solidify_bevel_wn(
    obj: bpy.types.Object,
    thickness: float,
    offset: float = 0.0,
    bevel_width: float = 0.015,
    bevel_segments: int = 2,
    angle_deg: float = 35.0,
) -> bpy.types.Object:
    sol = obj.modifiers.new("Solidify", "SOLIDIFY")
    sol.thickness = float(thickness)
    sol.offset = float(offset)
    sol.use_rim = True
    sol.use_rim_only = False
    return add_bevel_wn(obj, width=bevel_width, segments=bevel_segments, angle_deg=angle_deg)


# ---------------------------------------------------------------------------
# BMesh geometry builders (all coordinates in Blender space)
# ---------------------------------------------------------------------------

def make_box_bm(size_bl: Sequence[float], center_bl: Sequence[float] = (0.0, 0.0, 0.0)) -> bmesh.types.BMesh:
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    sx, sy, sz = float(size_bl[0]), float(size_bl[1]), float(size_bl[2])
    cx, cy, cz = float(center_bl[0]), float(center_bl[1]), float(center_bl[2])
    bmesh.ops.scale(bm, vec=(sx, sy, sz), verts=bm.verts)
    bmesh.ops.translate(bm, vec=(cx, cy, cz), verts=bm.verts)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def make_cyl_bm(
    r_bot: float,
    r_top: float,
    height: float,
    segs: int = 24,
    axis: str = "Z",
    center_bl: Sequence[float] = (0.0, 0.0, 0.0),
    cap_ends: bool = True,
) -> bmesh.types.BMesh:
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=cap_ends,
        cap_tris=False,
        segments=segs,
        radius1=max(float(r_bot), 1e-4),
        radius2=max(float(r_top), 1e-4),
        depth=float(height),
    )
    if axis.upper() == "X":
        bmesh.ops.rotate(bm, verts=bm.verts, matrix=Matrix.Rotation(math.pi * 0.5, 3, "Y"))
    elif axis.upper() == "Y":
        bmesh.ops.rotate(bm, verts=bm.verts, matrix=Matrix.Rotation(-math.pi * 0.5, 3, "X"))
    bmesh.ops.translate(bm, vec=tuple(float(c) for c in center_bl), verts=bm.verts)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def make_lathe_bm(
    profile_rz: Sequence[Tuple[float, float]],
    segs: int = 24,
    axis: str = "Z",
    center_bl: Sequence[float] = (0.0, 0.0, 0.0),
    closed_profile: bool = False,
) -> bmesh.types.BMesh:
    """Revolves a 2D (radius, height) profile around the chosen axis."""
    bm = bmesh.new()
    rings = []
    for r, z in profile_rz:
        if r <= 1e-5:
            # Pole vertex
            v = bm.verts.new((0.0, 0.0, float(z)))
            rings.append([v])
        else:
            ring = []
            for i in range(segs):
                a = 2.0 * math.pi * i / segs
                ring.append(bm.verts.new((r * math.cos(a), r * math.sin(a), float(z))))
            rings.append(ring)

    n_prof = len(rings)
    limit = n_prof if closed_profile else n_prof - 1
    for k in range(limit):
        r0 = rings[k]
        r1 = rings[(k + 1) % n_prof]
        if len(r0) == 1 and len(r1) == 1:
            continue
        if len(r0) == 1:
            for i in range(segs):
                bm.faces.new((r0[0], r1[i], r1[(i + 1) % segs]))
        elif len(r1) == 1:
            for i in range(segs):
                bm.faces.new((r0[i], r1[0], r0[(i + 1) % segs]))
        else:
            for i in range(segs):
                ni = (i + 1) % segs
                bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))

    if axis.upper() == "X":
        bmesh.ops.rotate(bm, verts=bm.verts, matrix=Matrix.Rotation(math.pi * 0.5, 3, "Y"))
    elif axis.upper() == "Y":
        bmesh.ops.rotate(bm, verts=bm.verts, matrix=Matrix.Rotation(-math.pi * 0.5, 3, "X"))
    bmesh.ops.translate(bm, vec=tuple(float(c) for c in center_bl), verts=bm.verts)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def make_loft_bm(
    rings: Sequence[Sequence[Sequence[float]]],
    closed_u: bool = True,
    cap_start: bool = False,
    cap_end: bool = False,
    recalc_normals: bool = True,
) -> bmesh.types.BMesh:
    """Lofts M rings (each N points) in Blender space into a clean quad mesh."""
    bm = bmesh.new()
    bm_rings = [[bm.verts.new(tuple(float(c) for c in p)) for p in ring] for ring in rings]
    m = len(bm_rings)
    n = len(bm_rings[0])
    u_steps = n if closed_u else n - 1
    for i in range(m - 1):
        r0, r1 = bm_rings[i], bm_rings[i + 1]
        for j in range(u_steps):
            nj = (j + 1) % n
            bm.faces.new((r0[j], r0[nj], r1[nj], r1[j]))
    if cap_start and closed_u:
        bm.faces.new(list(reversed(bm_rings[0])))
    if cap_end and closed_u:
        bm.faces.new(bm_rings[-1])
    if recalc_normals and len(bm.faces) > 0:
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def make_torus_bm(
    major_r: float,
    minor_r: float,
    major_segs: int = 32,
    minor_segs: int = 12,
    axis: str = "Z",
    center_bl: Sequence[float] = (0.0, 0.0, 0.0),
) -> bmesh.types.BMesh:
    rings = []
    for i in range(major_segs):
        u = 2.0 * math.pi * i / major_segs
        cu, su = math.cos(u), math.sin(u)
        ring = []
        for j in range(minor_segs):
            v = 2.0 * math.pi * j / minor_segs
            r = major_r + minor_r * math.cos(v)
            ring.append((r * cu, r * su, minor_r * math.sin(v)))
        rings.append(ring)
    bm = bmesh.new()
    bm_rings = [[bm.verts.new(p) for p in ring] for ring in rings]
    for i in range(major_segs):
        ni = (i + 1) % major_segs
        for j in range(minor_segs):
            nj = (j + 1) % minor_segs
            bm.faces.new((bm_rings[i][j], bm_rings[ni][j], bm_rings[ni][nj], bm_rings[i][nj]))
    if axis.upper() == "X":
        bmesh.ops.rotate(bm, verts=bm.verts, matrix=Matrix.Rotation(math.pi * 0.5, 3, "Y"))
    elif axis.upper() == "Y":
        bmesh.ops.rotate(bm, verts=bm.verts, matrix=Matrix.Rotation(-math.pi * 0.5, 3, "X"))
    bmesh.ops.translate(bm, vec=tuple(float(c) for c in center_bl), verts=bm.verts)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


# ---------------------------------------------------------------------------
# Export helpers (supports clean X-mirroring for _L -> _R with outward winding)
# ---------------------------------------------------------------------------

def _iter_collection_meshes(col: bpy.types.Collection) -> Iterable[bpy.types.Object]:
    for obj in col.objects:
        if obj.type == "MESH":
            yield obj
    for sub in col.children:
        yield from _iter_collection_meshes(sub)


def export_collection_glb(
    filepath: str,
    export_col: Optional[bpy.types.Collection] = None,
    mirror_x: bool = False,
) -> str:
    """Exports all mesh objects in `Export` collection cleanly to a .glb file.

    When `mirror_x=True`, geometric modifiers and world transforms are baked first,
    vertex X coordinates are negated, faces are reversed to preserve outward winding,
    and WeightedNormal is cleanly re-evaluated so `renderer.py` never flips normals inward.
    """
    if export_col is None:
        export_col = bpy.data.collections.get("Export")
    if export_col is None:
        raise RuntimeError("Missing 'Export' collection in scene")

    src_objs = list(_iter_collection_meshes(export_col))
    if not src_objs:
        raise RuntimeError("No MESH objects in 'Export' collection")

    os.makedirs(os.path.dirname(os.path.abspath(filepath)), exist_ok=True)

    temp_col = bpy.data.collections.new("__TempExport")
    bpy.context.scene.collection.children.link(temp_col)
    temp_objs: List[bpy.types.Object] = []

    try:
        deps = bpy.context.evaluated_depsgraph_get()
        for src in src_objs:
            dup = src.copy()
            had_wn = any(m.type == "WEIGHTED_NORMAL" for m in dup.modifiers)
            wn_keep_sharp = True
            wn_weight = 50
            if mirror_x:
                # Strip WeightedNormal before baking geometric modifiers & reversing faces
                for m in list(dup.modifiers):
                    if m.type == "WEIGHTED_NORMAL":
                        wn_keep_sharp = m.keep_sharp
                        wn_weight = m.weight
                        dup.modifiers.remove(m)
            temp_col.objects.link(dup)
            deps.update()
            eval_obj = dup.evaluated_get(deps)
            baked_me = bpy.data.meshes.new_from_object(eval_obj, preserve_all_data_layers=True, depsgraph=deps)
            baked_me.transform(src.matrix_world)

            if mirror_x:
                bm = bmesh.new()
                bm.from_mesh(baked_me)
                for v in bm.verts:
                    v.co.x = -v.co.x
                bmesh.ops.reverse_faces(bm, faces=bm.faces)
                bm.to_mesh(baked_me)
                bm.free()

            ensure_uv(baked_me)
            baked_obj = bpy.data.objects.new(src.name + ("_R" if mirror_x else ""), baked_me)
            temp_col.objects.link(baked_obj)
            if mirror_x and had_wn:
                wn = baked_obj.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
                wn.keep_sharp = wn_keep_sharp
                wn.weight = wn_weight
            temp_objs.append(baked_obj)

            # Remove intermediate dup
            bpy.data.objects.remove(dup, do_unlink=True)

        bpy.ops.object.select_all(action="DESELECT")
        for o in temp_objs:
            o.select_set(True)
        bpy.context.view_layer.objects.active = temp_objs[0]

        bpy.ops.export_scene.gltf(
            filepath=filepath,
            export_format="GLB",
            use_selection=True,
            export_yup=True,
            export_apply=True,
            export_normals=True,
            export_texcoords=True,
            export_materials="EXPORT",
            export_extras=True,
            export_animations=False,
        )
    finally:
        for o in list(temp_col.objects):
            me = o.data
            bpy.data.objects.remove(o, do_unlink=True)
            if me and me.users == 0:
                bpy.data.meshes.remove(me)
        bpy.data.collections.remove(temp_col)

    return filepath


def save_blend(filename: str) -> str:
    os.makedirs(BLEND_DIR, exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0
    path = filename if os.path.isabs(filename) else os.path.join(BLEND_DIR, filename)
    bpy.ops.wm.save_as_mainfile(filepath=path)
    return path
