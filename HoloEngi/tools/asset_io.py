"""Zero-dependency glTF 2.0 Binary (.glb) exporter/loader and Wavefront (.obj/.mtl) loader
for HoloEngi modular 3D props and armor attachments.

Part format (shared with armor_props.py and renderer.py):
    (pos, norm, uv, idx, rgba_color, flags_dict)
where:
    pos        : (N, 3) float32
    norm       : (N, 3) float32
    uv         : (N, 2) float32
    idx        : (M,)   uint32
    rgba_color : (r, g, b, a) floats in 0..1
    flags_dict : {"emissive": bool, "tintable": bool}

Convention for Blender / external 3D editor round-trips:
    - Material `extras` stores {"emissive": bool, "tintable": bool}
    - Material name ALSO encodes flags via suffixes (`_emissive`, `_tint`) so flags
      survive even if an external editor strips glTF extras.
    - Non-zero glTF `emissiveFactor` (max > 0.05) is also treated as emissive=True.
"""
import json
import math
import os
import struct
from typing import Dict, List, Optional, Sequence, Tuple
import numpy as np


Part = Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, Tuple[float, float, float, float], dict]
BoneAttachments = List[Tuple[str, List[Part]]]

_GLB_MAGIC = 0x46546C67  # "glTF"
_GLB_VERSION = 2
_CHUNK_JSON = 0x4E4F534A  # "JSON"
_CHUNK_BIN = 0x004E4942   # "BIN\0"


def _euler_xyz_mat3(rx_deg: float = 0.0, ry_deg: float = 0.0, rz_deg: float = 0.0) -> np.ndarray:
    ax, ay, az = math.radians(rx_deg), math.radians(ry_deg), math.radians(rz_deg)
    cx, sx = math.cos(ax), math.sin(ax)
    cy, sy = math.cos(ay), math.sin(ay)
    cz, sz = math.cos(az), math.sin(az)
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]], dtype=np.float32)
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float32)
    Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]], dtype=np.float32)
    return (Ry @ Rx @ Rz).astype(np.float32)


def transform_parts(
    parts: Sequence[Part],
    offset: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    rot_deg: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    scale: float = 1.0,
) -> List[Part]:
    """Applies uniform scale, YXZ Euler rotation, and translation to a list of Parts."""
    if offset == (0.0, 0.0, 0.0) and rot_deg == (0.0, 0.0, 0.0) and abs(scale - 1.0) < 1e-6:
        return list(parts)
    R = _euler_xyz_mat3(*rot_deg)
    t = np.array(offset, dtype=np.float32)
    out: List[Part] = []
    for pos, norm, uv, idx, col, flags in parts:
        p2 = (pos.astype(np.float32) * float(scale)) @ R.T + t
        n2 = norm.astype(np.float32) @ R.T
        nlen = np.linalg.norm(n2, axis=1, keepdims=True)
        n2 = n2 / np.maximum(nlen, 1e-6)
        out.append((p2.astype(np.float32), n2.astype(np.float32), uv.astype(np.float32), idx.astype(np.uint32), col, dict(flags)))
    return out


def _pad4(data: bytearray, pad_byte: bytes = b"\x00") -> None:
    rem = len(data) % 4
    if rem:
        data.extend(pad_byte * (4 - rem))


def _mat_key(col: Tuple[float, float, float, float], flags: dict) -> tuple:
    r, g, b, a = (round(float(x), 4) for x in col)
    return (r, g, b, a, bool(flags.get("emissive", False)), bool(flags.get("tintable", False)))


def _build_glb_from_nodes(nodes_spec: List[Tuple[str, List[Part], Tuple[float, float, float]]]) -> bytes:
    """Packs one or more named mesh nodes into a valid glTF 2.0 binary (.glb) payload."""
    bin_buf = bytearray()
    buffer_views: List[dict] = []
    accessors: List[dict] = []
    materials: List[dict] = []
    mat_index_map: Dict[tuple, int] = {}
    meshes: List[dict] = []
    nodes: List[dict] = []

    def add_view(raw_bytes: bytes, target: Optional[int] = None) -> int:
        _pad4(bin_buf, b"\x00")
        offset = len(bin_buf)
        bin_buf.extend(raw_bytes)
        bv = {"buffer": 0, "byteOffset": offset, "byteLength": len(raw_bytes)}
        if target is not None:
            bv["target"] = target
        buffer_views.append(bv)
        return len(buffer_views) - 1

    def get_material_idx(col: Tuple[float, float, float, float], flags: dict) -> int:
        key = _mat_key(col, flags)
        if key in mat_index_map:
            return mat_index_map[key]
        r, g, b, a, is_em, is_tint = key
        idx = len(materials)
        suffix = ""
        if is_tint:
            suffix += "_tint"
        if is_em:
            suffix += "_emissive"
        mat: dict = {
            "name": f"mat_{idx:02d}{suffix}",
            "doubleSided": True,
            "pbrMetallicRoughness": {
                "baseColorFactor": [r, g, b, a],
                "metallicFactor": 0.15 if not is_tint else 0.0,
                "roughnessFactor": 0.65 if not is_em else 0.35,
            },
            "extras": {
                "emissive": is_em,
                "tintable": is_tint,
            },
        }
        if is_em:
            mat["emissiveFactor"] = [r, g, b]
        if a < 0.999:
            mat["alphaMode"] = "BLEND"
        materials.append(mat)
        mat_index_map[key] = idx
        return idx

    for node_name, parts, translation in nodes_spec:
        if not parts:
            continue
        primitives: List[dict] = []
        for pos, norm, uv, idx, col, flags in parts:
            p = np.ascontiguousarray(pos, dtype=np.float32)
            n = np.ascontiguousarray(norm, dtype=np.float32)
            u = np.ascontiguousarray(uv, dtype=np.float32)
            i = np.ascontiguousarray(idx, dtype=np.uint32)
            if len(p) == 0 or len(i) == 0:
                continue

            # Ensure normals are unit-length
            nlen = np.linalg.norm(n, axis=1, keepdims=True)
            n = (n / np.maximum(nlen, 1e-6)).astype(np.float32)

            bv_pos = add_view(p.tobytes(), target=34962)
            acc_pos = len(accessors)
            accessors.append({
                "bufferView": bv_pos,
                "componentType": 5126,  # FLOAT
                "count": int(len(p)),
                "type": "VEC3",
                "min": [float(x) for x in p.min(axis=0)],
                "max": [float(x) for x in p.max(axis=0)],
            })

            bv_norm = add_view(n.tobytes(), target=34962)
            acc_norm = len(accessors)
            accessors.append({
                "bufferView": bv_norm,
                "componentType": 5126,
                "count": int(len(n)),
                "type": "VEC3",
            })

            bv_uv = add_view(u.tobytes(), target=34962)
            acc_uv = len(accessors)
            accessors.append({
                "bufferView": bv_uv,
                "componentType": 5126,
                "count": int(len(u)),
                "type": "VEC2",
            })

            bv_idx = add_view(i.tobytes(), target=34963)
            acc_idx = len(accessors)
            accessors.append({
                "bufferView": bv_idx,
                "componentType": 5125,  # UNSIGNED_INT
                "count": int(len(i)),
                "type": "SCALAR",
                "min": [int(i.min())],
                "max": [int(i.max())],
            })

            mat_i = get_material_idx(col, flags)
            primitives.append({
                "attributes": {
                    "POSITION": acc_pos,
                    "NORMAL": acc_norm,
                    "TEXCOORD_0": acc_uv,
                },
                "indices": acc_idx,
                "material": mat_i,
            })

        if not primitives:
            continue
        mesh_idx = len(meshes)
        meshes.append({"name": node_name, "primitives": primitives})
        node: dict = {"name": node_name, "mesh": mesh_idx}
        if translation != (0.0, 0.0, 0.0):
            node["translation"] = [float(x) for x in translation]
        nodes.append(node)

    _pad4(bin_buf, b"\x00")
    gltf = {
        "asset": {
            "version": "2.0",
            "generator": "HoloEngi asset_io.py",
        },
        "scene": 0,
        "scenes": [{"name": "Scene", "nodes": list(range(len(nodes)))}],
        "nodes": nodes,
        "meshes": meshes,
        "materials": materials,
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(bin_buf)}],
    }
    json_bytes = bytearray(json.dumps(gltf, separators=(",", ":")).encode("utf-8"))
    _pad4(json_bytes, b" ")

    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_buf)
    header = struct.pack("<III", _GLB_MAGIC, _GLB_VERSION, total_len)
    json_hdr = struct.pack("<II", len(json_bytes), _CHUNK_JSON)
    bin_hdr = struct.pack("<II", len(bin_buf), _CHUNK_BIN)
    return header + json_hdr + bytes(json_bytes) + bin_hdr + bytes(bin_buf)


def export_parts_glb(parts: Sequence[Part], path: str, name: str = "asset") -> str:
    """Exports a list of Parts (in local bone/prop coordinates) to a .glb file."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    glb = _build_glb_from_nodes([(name, list(parts), (0.0, 0.0, 0.0))])
    with open(path, "wb") as f:
        f.write(glb)
    return path


def export_attachments_glb(
    attachments: BoneAttachments,
    path: str,
    bone_rest_pos: Optional[Dict[str, Tuple[float, float, float]]] = None,
) -> str:
    """Exports multi-bone BoneAttachments into a single .glb with one named node per bone.
    If bone_rest_pos is provided, each node receives its rest-pose world translation so the
    entire armor tier opens assembled in Blender / 3D Viewer.
    """
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    nodes_spec = []
    for bone_key, parts in attachments:
        tr = tuple(float(x) for x in bone_rest_pos[bone_key]) if (bone_rest_pos and bone_key in bone_rest_pos) else (0.0, 0.0, 0.0)
        nodes_spec.append((bone_key, list(parts), tr))
    glb = _build_glb_from_nodes(nodes_spec)
    with open(path, "wb") as f:
        f.write(glb)
    return path


# ---------------------------------------------------------------------------
# glTF 2.0 Binary (.glb) & JSON (.gltf) Loader
# ---------------------------------------------------------------------------

_COMP_DTYPE = {
    5120: np.int8,
    5121: np.uint8,
    5122: np.int16,
    5123: np.uint16,
    5125: np.uint32,
    5126: np.float32,
}
_TYPE_COUNT = {
    "SCALAR": 1,
    "VEC2": 2,
    "VEC3": 3,
    "VEC4": 4,
    "MAT4": 16,
}


def _read_accessor(gltf: dict, bin_data: bytes, acc_idx: int) -> np.ndarray:
    acc = gltf["accessors"][acc_idx]
    bv = gltf["bufferViews"][acc["bufferView"]]
    dtype = _COMP_DTYPE[acc["componentType"]]
    num_comp = _TYPE_COUNT[acc["type"]]
    count = int(acc["count"])
    offset = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
    stride = bv.get("byteStride")
    elem_bytes = np.dtype(dtype).itemsize * num_comp

    if stride is None or stride == elem_bytes:
        arr = np.frombuffer(bin_data, dtype=dtype, count=count * num_comp, offset=offset)
        arr = arr.reshape((count, num_comp)) if num_comp > 1 else arr
        return arr.copy()

    # Strided interleaved buffer view (common in Blender exports!)
    out = np.empty((count, num_comp) if num_comp > 1 else (count,), dtype=dtype)
    for k in range(count):
        pos_b = offset + k * stride
        vals = np.frombuffer(bin_data, dtype=dtype, count=num_comp, offset=pos_b)
        out[k] = vals if num_comp > 1 else vals[0]
    return out


def _node_local_matrix(node: dict) -> np.ndarray:
    if "matrix" in node:
        # glTF matrices are column-major
        return np.array(node["matrix"], dtype=np.float32).reshape((4, 4), order="F")
    T = np.eye(4, dtype=np.float32)
    if "translation" in node:
        T[:3, 3] = node["translation"]
    R = np.eye(4, dtype=np.float32)
    if "rotation" in node:
        x, y, z, w = node["rotation"]
        R[0, 0] = 1 - 2 * (y * y + z * z); R[0, 1] = 2 * (x * y - z * w);     R[0, 2] = 2 * (x * z + y * w)
        R[1, 0] = 2 * (x * y + z * w);     R[1, 1] = 1 - 2 * (x * x + z * z); R[1, 2] = 2 * (y * z - x * w)
        R[2, 0] = 2 * (x * z - y * w);     R[2, 1] = 2 * (y * z + x * w);     R[2, 2] = 1 - 2 * (x * x + y * y)
    S = np.eye(4, dtype=np.float32)
    if "scale" in node:
        sx, sy, sz = node["scale"]
        S[0, 0], S[1, 1], S[2, 2] = sx, sy, sz
    return (T @ R @ S).astype(np.float32)


def _compute_flat_normals(pos: np.ndarray, idx: np.ndarray) -> np.ndarray:
    norms = np.zeros_like(pos, dtype=np.float32)
    v0, v1, v2 = pos[idx[0::3]], pos[idx[1::3]], pos[idx[2::3]]
    fn = np.cross(v1 - v0, v2 - v0)
    np.add.at(norms, idx[0::3], fn)
    np.add.at(norms, idx[1::3], fn)
    np.add.at(norms, idx[2::3], fn)
    nlen = np.linalg.norm(norms, axis=1, keepdims=True)
    return (norms / np.maximum(nlen, 1e-6)).astype(np.float32)


def _parse_material(gltf: dict, mat_idx: Optional[int], mesh_name: str = "") -> Tuple[Tuple[float, float, float, float], dict]:
    col = (0.75, 0.75, 0.75, 1.0)
    is_em = False
    is_tint = False
    mat_name = ""
    if mat_idx is not None and "materials" in gltf and 0 <= mat_idx < len(gltf["materials"]):
        mat = gltf["materials"][mat_idx]
        mat_name = str(mat.get("name", ""))
        pbr = mat.get("pbrMetallicRoughness", {})
        bcf = pbr.get("baseColorFactor")
        if bcf and len(bcf) == 4:
            col = tuple(float(x) for x in bcf)
        ef = mat.get("emissiveFactor")
        if ef and max(float(x) for x in ef) > 0.05:
            is_em = True
            # If baseColor is black/default white on an emissive-only Blender material, use emissiveFactor as color
            if max(col[:3]) < 0.05:
                col = (float(ef[0]), float(ef[1]), float(ef[2]), col[3])
        extras = mat.get("extras") or {}
        if isinstance(extras, dict):
            if "emissive" in extras:
                is_em = bool(extras["emissive"])
            if "tintable" in extras:
                is_tint = bool(extras["tintable"])

    # Name-suffix conventions survive Blender re-export cleanly
    combined_name = f"{mat_name} {mesh_name}".lower()
    if "_emissive" in combined_name or ".emissive" in combined_name:
        is_em = True
    if "_tint" in combined_name or ".tint" in combined_name:
        is_tint = True
    return col, {"emissive": is_em, "tintable": is_tint}


def load_parts_glb(
    path: str,
    offset: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    rot_deg: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    scale: float = 1.0,
) -> List[Part]:
    """Loads a glTF 2.0 binary (.glb) file into a list of Parts compatible with PMXRenderer."""
    with open(path, "rb") as f:
        raw = f.read()
    magic, version, _total = struct.unpack_from("<III", raw, 0)
    if magic != _GLB_MAGIC or version != 2:
        raise ValueError(f"Unsupported GLB header in {path}")

    pos_off = 12
    gltf = None
    bin_data = b""
    while pos_off + 8 <= len(raw):
        chunk_len, chunk_type = struct.unpack_from("<II", raw, pos_off)
        chunk_data = raw[pos_off + 8 : pos_off + 8 + chunk_len]
        pos_off += 8 + chunk_len
        if chunk_type == _CHUNK_JSON:
            gltf = json.loads(chunk_data.decode("utf-8"))
        elif chunk_type == _CHUNK_BIN:
            bin_data = chunk_data
    if gltf is None:
        raise ValueError(f"Missing JSON chunk in {path}")

    nodes = gltf.get("nodes", [])
    meshes = gltf.get("meshes", [])
    scenes = gltf.get("scenes", [])
    root_nodes = scenes[gltf.get("scene", 0)].get("nodes", []) if scenes else list(range(len(nodes)))

    parts: List[Part] = []

    def visit(node_idx: int, parent_m: np.ndarray):
        node = nodes[node_idx]
        world_m = parent_m @ _node_local_matrix(node)
        if "mesh" in node:
            mesh = meshes[node["mesh"]]
            mesh_name = str(mesh.get("name", node.get("name", "")))
            rot_m = world_m[:3, :3]
            # Inverse-transpose for normals under non-uniform scale
            try:
                norm_m = np.linalg.inv(rot_m).T.astype(np.float32)
            except np.linalg.LinAlgError:
                norm_m = rot_m.astype(np.float32)
            for prim in mesh.get("primitives", []):
                attrs = prim.get("attributes", {})
                if "POSITION" not in attrs:
                    continue
                p = _read_accessor(gltf, bin_data, attrs["POSITION"]).astype(np.float32)
                if "indices" in prim:
                    idx = _read_accessor(gltf, bin_data, prim["indices"]).astype(np.uint32).reshape(-1)
                else:
                    idx = np.arange(len(p), dtype=np.uint32)
                if "NORMAL" in attrs:
                    n = _read_accessor(gltf, bin_data, attrs["NORMAL"]).astype(np.float32)
                else:
                    n = _compute_flat_normals(p, idx)
                if "TEXCOORD_0" in attrs:
                    u = _read_accessor(gltf, bin_data, attrs["TEXCOORD_0"]).astype(np.float32)
                else:
                    u = np.zeros((len(p), 2), dtype=np.float32)

                # Bake node world transform into part vertices
                p_w = (p @ rot_m.T + world_m[:3, 3]).astype(np.float32)
                n_w = (n @ norm_m.T).astype(np.float32)
                n_w = (n_w / np.maximum(np.linalg.norm(n_w, axis=1, keepdims=True), 1e-6)).astype(np.float32)

                col, flags = _parse_material(gltf, prim.get("material"), mesh_name=mesh_name)
                parts.append((p_w, n_w, u, idx, col, flags))

        for ch in node.get("children", []):
            visit(ch, world_m)

    eye = np.eye(4, dtype=np.float32)
    for rn in root_nodes:
        visit(rn, eye)

    return transform_parts(parts, offset=offset, rot_deg=rot_deg, scale=scale)


# ---------------------------------------------------------------------------
# Wavefront .obj + .mtl Loader (handy fallback for quick Blender exports)
# ---------------------------------------------------------------------------

def _parse_mtl(mtl_path: str) -> Dict[str, Tuple[Tuple[float, float, float, float], dict]]:
    mats: Dict[str, Tuple[Tuple[float, float, float, float], dict]] = {}
    if not os.path.isfile(mtl_path):
        return mats
    cur_name = None
    kd = [0.75, 0.75, 0.75]
    ke = [0.0, 0.0, 0.0]
    alpha = 1.0

    def flush():
        if cur_name is None:
            return
        low = cur_name.lower()
        is_em = max(ke) > 0.05 or "_emissive" in low
        is_tint = "_tint" in low
        col = (kd[0], kd[1], kd[2], alpha)
        if is_em and max(kd) < 0.05:
            col = (ke[0], ke[1], ke[2], alpha)
        mats[cur_name] = (col, {"emissive": is_em, "tintable": is_tint})

    with open(mtl_path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            toks = s.split()
            tag = toks[0].lower()
            if tag == "newmtl" and len(toks) >= 2:
                flush()
                cur_name = toks[1]
                kd, ke, alpha = [0.75, 0.75, 0.75], [0.0, 0.0, 0.0], 1.0
            elif tag == "kd" and len(toks) >= 4:
                kd = [float(toks[1]), float(toks[2]), float(toks[3])]
            elif tag == "ke" and len(toks) >= 4:
                ke = [float(toks[1]), float(toks[2]), float(toks[3])]
            elif tag == "d" and len(toks) >= 2:
                alpha = float(toks[1])
    flush()
    return mats


def load_parts_obj(
    path: str,
    offset: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    rot_deg: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    scale: float = 1.0,
) -> List[Part]:
    """Loads a Wavefront .obj (+ optional .mtl) file into a list of Parts."""
    vs, vns, vts = [], [], []
    mats: Dict[str, Tuple[Tuple[float, float, float, float], dict]] = {}
    groups: Dict[str, List[tuple]] = {}
    cur_mat = "default"
    base_dir = os.path.dirname(os.path.abspath(path))

    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            toks = s.split()
            tag = toks[0]
            if tag == "mtllib" and len(toks) >= 2:
                mats.update(_parse_mtl(os.path.join(base_dir, " ".join(toks[1:]))))
            elif tag == "usemtl" and len(toks) >= 2:
                cur_mat = toks[1]
            elif tag == "v" and len(toks) >= 4:
                vs.append((float(toks[1]), float(toks[2]), float(toks[3])))
            elif tag == "vn" and len(toks) >= 4:
                vns.append((float(toks[1]), float(toks[2]), float(toks[3])))
            elif tag == "vt" and len(toks) >= 3:
                vts.append((float(toks[1]), float(toks[2])))
            elif tag == "f" and len(toks) >= 4:
                face = []
                for tok in toks[1:]:
                    sp = tok.split("/")
                    vi = int(sp[0]) - 1 if sp[0] else -1
                    vti = int(sp[1]) - 1 if len(sp) > 1 and sp[1] else -1
                    vni = int(sp[2]) - 1 if len(sp) > 2 and sp[2] else -1
                    face.append((vi, vti, vni))
                # Fan-triangulate polygons
                for k in range(1, len(face) - 1):
                    groups.setdefault(cur_mat, []).append((face[0], face[k], face[k + 1]))

    parts: List[Part] = []
    for mname, tris in groups.items():
        if not tris:
            continue
        vmap: Dict[tuple, int] = {}
        pos_l, norm_l, uv_l, idx_l = [], [], [], []
        has_norm = True
        for tri in tris:
            for key in tri:
                if key not in vmap:
                    vi, vti, vni = key
                    vmap[key] = len(pos_l)
                    pos_l.append(vs[vi])
                    uv_l.append(vts[vti] if 0 <= vti < len(vts) else (0.0, 0.0))
                    if 0 <= vni < len(vns):
                        norm_l.append(vns[vni])
                    else:
                        has_norm = False
                        norm_l.append((0.0, 1.0, 0.0))
                idx_l.append(vmap[key])
        p = np.array(pos_l, dtype=np.float32)
        u = np.array(uv_l, dtype=np.float32)
        i = np.array(idx_l, dtype=np.uint32)
        n = np.array(norm_l, dtype=np.float32) if has_norm else _compute_flat_normals(p, i)
        col, flags = mats.get(mname, ((0.75, 0.75, 0.75, 1.0), {"emissive": "_emissive" in mname.lower(), "tintable": "_tint" in mname.lower()}))
        parts.append((p, n, u, i, col, flags))

    return transform_parts(parts, offset=offset, rot_deg=rot_deg, scale=scale)


def load_parts(
    path: str,
    offset: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    rot_deg: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    scale: float = 1.0,
) -> List[Part]:
    """Loads a 3D asset file (.glb or .obj) into a list of Parts."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".glb":
        return load_parts_glb(path, offset=offset, rot_deg=rot_deg, scale=scale)
    if ext == ".obj":
        return load_parts_obj(path, offset=offset, rot_deg=rot_deg, scale=scale)
    raise ValueError(f"Unsupported 3D asset format: {path} (expected .glb or .obj)")
