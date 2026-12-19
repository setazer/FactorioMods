"""Minimal, complete PMX 2.0/2.1 binary loader with Linear Blend Skinning support."""
import os
import struct
from dataclasses import dataclass, field
from typing import List, Tuple, Optional
import numpy as np


@dataclass
class PMXMaterial:
    name_jp: str
    name_en: str
    diffuse: Tuple[float, float, float, float]
    specular: Tuple[float, float, float]
    specular_power: float
    ambient: Tuple[float, float, float]
    draw_flags: int
    edge_color: Tuple[float, float, float, float]
    edge_size: float
    texture_index: int
    sphere_index: int
    sphere_mode: int
    face_start: int
    face_count: int

    @property
    def double_sided(self) -> bool:
        return bool(self.draw_flags & 0x01)


@dataclass
class PMXBone:
    index: int
    name_jp: str
    name_en: str
    position: np.ndarray  # (3,) float32
    parent: int
    flags: int
    inherit_parent: int = -1
    inherit_rate: float = 0.0
    inherit_rot: bool = False
    inherit_trans: bool = False


@dataclass
class PMXModel:
    base_dir: str
    name: str
    positions: np.ndarray      # (V, 3) float32
    normals: np.ndarray        # (V, 3) float32
    uvs: np.ndarray            # (V, 2) float32
    bone_indices: np.ndarray   # (V, 4) int32
    bone_weights: np.ndarray   # (V, 4) float32
    indices: np.ndarray        # (F,) uint32
    textures: List[str]
    materials: List[PMXMaterial]
    bones: List[PMXBone]
    bone_by_name: dict = field(default_factory=dict)
    morphs: dict = field(default_factory=dict)  # name -> (v_indices int32, v_offsets float32 (N,3))


def load_pmx(path: str) -> PMXModel:
    base_dir = os.path.dirname(os.path.abspath(path))
    with open(path, "rb") as f:
        sig = f.read(4)
        if sig != b"PMX ":
            raise ValueError(f"Not a PMX file: {sig!r}")
        _ver = struct.unpack("<f", f.read(4))[0]
        gcount = struct.unpack("<B", f.read(1))[0]
        g = list(struct.unpack(f"<{gcount}B", f.read(gcount)))
        enc = "utf-16-le" if g[0] == 0 else "utf-8"
        add_uv = g[1]
        vidx_sz = g[2]
        tex_idx_sz = g[3]
        _mat_idx_sz = g[4]
        bone_idx_sz = g[5]
        morph_idx_sz = g[6] if len(g) > 6 else 1

        def read_text() -> str:
            n = struct.unpack("<i", f.read(4))[0]
            return f.read(n).decode(enc, errors="replace")

        def read_idx(sz: int, signed: bool = True) -> int:
            fmt = {1: "<b" if signed else "<B", 2: "<h" if signed else "<H", 4: "<i"}[sz]
            return struct.unpack(fmt, f.read(sz))[0]

        name_jp = read_text()
        name_en = read_text()
        _comm_jp = read_text()
        _comm_en = read_text()

        # Vertices
        vcount = struct.unpack("<i", f.read(4))[0]
        positions = np.zeros((vcount, 3), dtype=np.float32)
        normals = np.zeros((vcount, 3), dtype=np.float32)
        uvs = np.zeros((vcount, 2), dtype=np.float32)
        bone_indices = np.zeros((vcount, 4), dtype=np.int32)
        bone_weights = np.zeros((vcount, 4), dtype=np.float32)

        for i in range(vcount):
            px, py, pz, nx, ny, nz, u, v = struct.unpack("<8f", f.read(32))
            positions[i] = (px, py, pz)
            normals[i] = (nx, ny, nz)
            uvs[i] = (u, v)
            if add_uv:
                f.read(add_uv * 16)
            wtype = struct.unpack("<B", f.read(1))[0]
            if wtype == 0:  # BDEF1
                b0 = read_idx(bone_idx_sz)
                bone_indices[i] = (max(b0, 0), 0, 0, 0)
                bone_weights[i] = (1.0, 0.0, 0.0, 0.0)
            elif wtype == 1:  # BDEF2
                b0 = read_idx(bone_idx_sz)
                b1 = read_idx(bone_idx_sz)
                w0 = struct.unpack("<f", f.read(4))[0]
                bone_indices[i] = (max(b0, 0), max(b1, 0), 0, 0)
                bone_weights[i] = (w0, 1.0 - w0, 0.0, 0.0)
            elif wtype == 2 or wtype == 4:  # BDEF4 / QDEF
                bs = [max(read_idx(bone_idx_sz), 0) for _ in range(4)]
                ws = list(struct.unpack("<4f", f.read(16)))
                s = sum(ws)
                if s > 1e-6:
                    ws = [w / s for w in ws]
                else:
                    ws = [1.0, 0.0, 0.0, 0.0]
                bone_indices[i] = bs
                bone_weights[i] = ws
            elif wtype == 3:  # SDEF (approximate as BDEF2)
                b0 = read_idx(bone_idx_sz)
                b1 = read_idx(bone_idx_sz)
                w0 = struct.unpack("<f", f.read(4))[0]
                f.read(36)
                bone_indices[i] = (max(b0, 0), max(b1, 0), 0, 0)
                bone_weights[i] = (w0, 1.0 - w0, 0.0, 0.0)
            else:
                raise ValueError(f"Unknown weight type {wtype}")
            f.read(4)  # edge scale

        # Faces
        fcount = struct.unpack("<i", f.read(4))[0]
        vidx_dtype = {1: np.uint8, 2: np.uint16, 4: np.int32}[vidx_sz]
        indices = np.frombuffer(f.read(fcount * vidx_sz), dtype=vidx_dtype).astype(np.uint32)

        # Textures
        tcount = struct.unpack("<i", f.read(4))[0]
        textures = [read_text() for _ in range(tcount)]

        # Materials
        mcount = struct.unpack("<i", f.read(4))[0]
        materials: List[PMXMaterial] = []
        face_offset = 0
        for _ in range(mcount):
            mn_jp = read_text()
            mn_en = read_text()
            diff = struct.unpack("<4f", f.read(16))
            spec = struct.unpack("<3f", f.read(12))
            spec_p = struct.unpack("<f", f.read(4))[0]
            amb = struct.unpack("<3f", f.read(12))
            draw_flags = struct.unpack("<B", f.read(1))[0]
            ec = struct.unpack("<4f", f.read(16))
            es = struct.unpack("<f", f.read(4))[0]
            ti = read_idx(tex_idx_sz)
            si = read_idx(tex_idx_sz)
            sm = struct.unpack("<B", f.read(1))[0]
            tf = struct.unpack("<B", f.read(1))[0]
            if tf == 1:
                f.read(1)
            else:
                read_idx(tex_idx_sz)
            _memo = read_text()
            fc = struct.unpack("<i", f.read(4))[0]
            materials.append(PMXMaterial(
                name_jp=mn_jp,
                name_en=mn_en,
                diffuse=diff,
                specular=spec,
                specular_power=spec_p,
                ambient=amb,
                draw_flags=draw_flags,
                edge_color=ec,
                edge_size=es,
                texture_index=ti,
                sphere_index=si,
                sphere_mode=sm,
                face_start=face_offset,
                face_count=fc,
            ))
            face_offset += fc

        # Bones
        bcount = struct.unpack("<i", f.read(4))[0]
        bones: List[PMXBone] = []
        bone_by_name = {}
        for idx in range(bcount):
            bn_jp = read_text()
            bn_en = read_text()
            pos = np.array(struct.unpack("<3f", f.read(12)), dtype=np.float32)
            parent = read_idx(bone_idx_sz)
            _layer = struct.unpack("<i", f.read(4))[0]
            bflag = struct.unpack("<H", f.read(2))[0]
            if bflag & 0x0001:
                read_idx(bone_idx_sz)
            else:
                f.read(12)
            inh_parent = -1
            inh_rate = 0.0
            inh_rot = bool(bflag & 0x0100)
            inh_trans = bool(bflag & 0x0200)
            if inh_rot or inh_trans:
                inh_parent = read_idx(bone_idx_sz)
                inh_rate = struct.unpack("<f", f.read(4))[0]
            if bflag & 0x0400:
                f.read(12)
            if bflag & 0x0800:
                f.read(24)
            if bflag & 0x2000:
                f.read(4)
            if bflag & 0x0020:
                read_idx(bone_idx_sz)
                f.read(8)
                lk = struct.unpack("<i", f.read(4))[0]
                for _ in range(lk):
                    read_idx(bone_idx_sz)
                    lim = struct.unpack("<B", f.read(1))[0]
                    if lim:
                        f.read(24)
            b = PMXBone(
                index=idx,
                name_jp=bn_jp,
                name_en=bn_en,
                position=pos,
                parent=parent,
                flags=bflag,
                inherit_parent=inh_parent,
                inherit_rate=inh_rate,
                inherit_rot=inh_rot,
                inherit_trans=inh_trans,
            )
            bones.append(b)
            if bn_en and bn_en not in bone_by_name:
                bone_by_name[bn_en] = idx
            if bn_jp and bn_jp not in bone_by_name:
                bone_by_name[bn_jp] = idx

        # Morphs (vertex + group morphs for facial expressions such as Blink)
        morphs_dict = {}
        hdr_m = f.read(4)
        if len(hdr_m) == 4:
            mcount_m = struct.unpack("<i", hdr_m)[0]
            raw_morphs = []
            for _ in range(mcount_m):
                mn_jp = read_text()
                mn_en = read_text()
                _panel, mtype = struct.unpack("<BB", f.read(2))
                ocount = struct.unpack("<i", f.read(4))[0]
                items = []
                if mtype == 0:
                    for _ in range(ocount):
                        items.append((read_idx(morph_idx_sz), struct.unpack("<f", f.read(4))[0]))
                elif mtype == 1:
                    for _ in range(ocount):
                        items.append((read_idx(vidx_sz, signed=False), struct.unpack("<3f", f.read(12))))
                elif mtype == 2:
                    for _ in range(ocount):
                        read_idx(bone_idx_sz); f.read(28)
                elif mtype in (3, 4, 5, 6, 7):
                    for _ in range(ocount):
                        read_idx(vidx_sz, signed=False); f.read(16)
                elif mtype == 8:
                    for _ in range(ocount):
                        read_idx(_mat_idx_sz); f.read(113)
                raw_morphs.append((mn_jp, mn_en, mtype, items))

            def _resolve_morph(mi: int, seen: set) -> dict:
                if mi in seen or not (0 <= mi < len(raw_morphs)):
                    return {}
                seen.add(mi)
                _jp, _en, mt, items = raw_morphs[mi]
                acc = {}
                if mt == 1:
                    for vi, dxyz in items:
                        acc[vi] = acc.get(vi, np.zeros(3, dtype=np.float32)) + np.array(dxyz, dtype=np.float32)
                elif mt == 0:
                    for sub_i, rate in items:
                        sub = _resolve_morph(sub_i, seen)
                        for vi, vec in sub.items():
                            acc[vi] = acc.get(vi, np.zeros(3, dtype=np.float32)) + vec * float(rate)
                return acc

            for mi, (mn_jp, mn_en, mt, _items) in enumerate(raw_morphs):
                if mt in (0, 1):
                    vmap = _resolve_morph(mi, set())
                    if vmap:
                        v_idx = np.array(sorted(vmap.keys()), dtype=np.int32)
                        v_off = np.array([vmap[k] for k in v_idx], dtype=np.float32)
                        if mn_en and mn_en not in morphs_dict:
                            morphs_dict[mn_en] = (v_idx, v_off)
                        if mn_jp and mn_jp not in morphs_dict:
                            morphs_dict[mn_jp] = (v_idx, v_off)

    return PMXModel(
        base_dir=base_dir,
        name=name_en or name_jp,
        positions=positions,
        normals=normals,
        uvs=uvs,
        bone_indices=bone_indices,
        bone_weights=bone_weights,
        indices=indices,
        textures=textures,
        materials=materials,
        bones=bones,
        bone_by_name=bone_by_name,
        morphs=morphs_dict,
    )
