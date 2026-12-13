"""Hardware-accelerated ModernGL renderer for PMX models + procedural props."""
import os
import math
from typing import Dict, List, Optional, Tuple
import numpy as np
from PIL import Image
import moderngl

from pmx_loader import PMXModel


VERT_SHADER = """
#version 330 core
in vec3 in_pos;
in vec3 in_norm;
in vec2 in_uv;

uniform mat4 u_mvp;
uniform mat4 u_model;

out vec3 v_norm;
out vec2 v_uv;
out vec3 v_world_pos;

void main() {
    vec4 wp = u_model * vec4(in_pos, 1.0);
    v_world_pos = wp.xyz;
    v_norm = normalize(mat3(u_model) * in_norm);
    v_uv = in_uv;
    gl_Position = u_mvp * vec4(in_pos, 1.0);
}
"""

FRAG_SHADER = """
#version 330 core
in vec3 v_norm;
in vec2 v_uv;
in vec3 v_world_pos;

uniform sampler2D u_tex;
uniform int u_has_tex;
uniform vec4 u_diffuse;
uniform vec3 u_ambient;
uniform vec3 u_light_dir;
uniform int u_mode; // 0 = color, 1 = shadow, 2 = mask, 3 = light/emissive
uniform float u_mask_strength;

out vec4 f_color;

void main() {
    vec4 tex_col = vec4(1.0);
    if (u_has_tex == 1) {
        tex_col = texture(u_tex, v_uv);
    }
    float alpha = tex_col.a * u_diffuse.a;
    if (alpha < 0.15) discard;

    if (u_mode == 1) {
        // Pure shadow silhouette (Factorio applies shadow opacity via draw_as_shadow)
        f_color = vec4(0.0, 0.0, 0.0, 1.0);
        return;
    }

    if (u_mode == 4) {
        // Depth-only occluder pass for light layer (writes transparent black with blend off)
        f_color = vec4(0.0, 0.0, 0.0, 0.0);
        return;
    }

    if (u_mode == 3) {
        // Unlit bright emissive / light-layer color
        f_color = vec4(clamp(u_diffuse.rgb * 1.15, 0.0, 1.0), alpha);
        return;
    }

    if (u_mode == 2) {
        if (u_mask_strength <= 0.001) discard;
        // Factorio apply_runtime_tint mask: shaded grayscale RGB with full alpha (Factorio applies player alpha)
        vec3 n = normalize(v_norm);
        if (!gl_FrontFacing) n = -n;
        float ndl = dot(n, normalize(u_light_dir));
        float key = smoothstep(-0.25, 0.65, ndl);
        float hemi = 0.5 + 0.5 * n.y;
        float shade = mix(0.52, 1.0, key) * mix(0.88, 1.04, hemi);
        f_color = vec4(vec3(clamp(shade, 0.0, 1.0)), u_mask_strength * alpha);
        return;
    }

    vec3 base_col = tex_col.rgb;
    if (u_has_tex == 1) {
        // PMX diffuse is often 0.75 with ambient 0.375; blend gently so anime colors stay vibrant
        vec3 mat_tint = mix(vec3(1.0), clamp(u_diffuse.rgb + u_ambient * 0.65, 0.0, 1.0), 0.75);
        if (length(u_diffuse.rgb) < 0.05) {
            base_col = vec3(0.04, 0.03, 0.03);
        } else {
            base_col *= mat_tint;
        }
    } else {
        // Untextured procedural props & armor use exact rich material diffuse color
        base_col = u_diffuse.rgb;
    }

    vec3 n = normalize(v_norm);
    // Double-sided normal correction
    if (!gl_FrontFacing) n = -n;

    vec3 ldir = normalize(u_light_dir);
    float ndl = dot(n, ldir);
    // Soft anime-meets-Factorio lighting: warm key sun + cool hemisphere fill + subtle rim
    float key = smoothstep(-0.25, 0.65, ndl);
    float hemi = 0.5 + 0.5 * n.y;
    vec3 key_col = vec3(1.04, 1.00, 0.94);
    vec3 fill_col = vec3(0.58, 0.62, 0.70);
    vec3 lighting = mix(fill_col, key_col, key) * mix(0.86, 1.06, hemi);

    // Subtle ground bounce AO
    float ao = mix(0.84, 1.0, clamp(v_world_pos.y / 6.0, 0.0, 1.0));
    vec3 col = base_col * lighting * ao;

    // Gentle contrast boost so tiny Factorio sprites read crisply at 1x zoom
    col = pow(clamp(col, 0.0, 1.0), vec3(0.95));
    f_color = vec4(col, alpha);
}
"""


def ortho_matrix(left: float, right: float, bottom: float, top: float, near: float, far: float) -> np.ndarray:
    m = np.zeros((4, 4), dtype=np.float32)
    m[0, 0] = 2.0 / (right - left)
    m[1, 1] = 2.0 / (top - bottom)
    m[2, 2] = -2.0 / (far - near)
    m[0, 3] = -(right + left) / (right - left)
    m[1, 3] = -(top + bottom) / (top - bottom)
    m[2, 3] = -(far + near) / (far - near)
    m[3, 3] = 1.0
    return m


def look_at(eye: np.ndarray, target: np.ndarray, up: np.ndarray) -> np.ndarray:
    f = target - eye
    f = f / np.linalg.norm(f)
    s = np.cross(f, up)
    s = s / np.linalg.norm(s)
    u = np.cross(s, f)
    m = np.eye(4, dtype=np.float32)
    m[0, :3] = s
    m[1, :3] = u
    m[2, :3] = -f
    m[0, 3] = -np.dot(s, eye)
    m[1, 3] = -np.dot(u, eye)
    m[2, 3] = np.dot(f, eye)
    return m


def planar_shadow_matrix(light_dir: np.ndarray, ground_y: float = 0.01) -> np.ndarray:
    """Projects vertices along -light_dir onto horizontal plane y = ground_y."""
    lx, ly, lz = light_dir / np.linalg.norm(light_dir)
    if ly < 0.05:
        ly = 0.05
    m = np.eye(4, dtype=np.float32)
    # x' = x - (lx/ly)*(y - ground_y)
    # y' = ground_y
    # z' = z - (lz/ly)*(y - ground_y)
    m[0, 1] = -lx / ly
    m[0, 3] = (lx / ly) * ground_y
    m[1, 1] = 0.0
    m[1, 3] = ground_y
    m[2, 1] = -lz / ly
    m[2, 3] = (lz / ly) * ground_y
    return m


def create_box_mesh(size: Tuple[float, float, float], center: Tuple[float, float, float] = (0, 0, 0)):
    sx, sy, sz = [s * 0.5 for s in size]
    cx, cy, cz = center
    faces = [
        # normal, 4 corners
        ((0, 0, 1),  [(-sx,-sy, sz), ( sx,-sy, sz), ( sx, sy, sz), (-sx, sy, sz)]),
        ((0, 0, -1), [( sx,-sy,-sz), (-sx,-sy,-sz), (-sx, sy,-sz), ( sx, sy,-sz)]),
        ((1, 0, 0),  [( sx,-sy, sz), ( sx,-sy,-sz), ( sx, sy,-sz), ( sx, sy, sz)]),
        ((-1, 0, 0), [(-sx,-sy,-sz), (-sx,-sy, sz), (-sx, sy, sz), (-sx, sy,-sz)]),
        ((0, 1, 0),  [(-sx, sy, sz), ( sx, sy, sz), ( sx, sy,-sz), (-sx, sy,-sz)]),
        ((0, -1, 0), [(-sx,-sy,-sz), ( sx,-sy,-sz), ( sx,-sy, sz), (-sx,-sy, sz)]),
    ]
    pos, norm, uv, idx = [], [], [], []
    base = 0
    for n, corners in faces:
        for c in corners:
            pos.append((c[0]+cx, c[1]+cy, c[2]+cz))
            norm.append(n)
            uv.append((0.0, 0.0))
        idx.extend([base, base+1, base+2, base, base+2, base+3])
        base += 4
    return (
        np.array(pos, dtype=np.float32),
        np.array(norm, dtype=np.float32),
        np.array(uv, dtype=np.float32),
        np.array(idx, dtype=np.uint32),
    )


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

    # End caps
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


def _xform_mesh(mesh, rx_deg: float = 0.0, ry_deg: float = 0.0, rz_deg: float = 0.0, offset=(0.0, 0.0, 0.0)):
    pos, norm, uv, idx = mesh
    ax, ay, az = math.radians(rx_deg), math.radians(ry_deg), math.radians(rz_deg)
    cx, sx = math.cos(ax), math.sin(ax)
    cy, sy = math.cos(ay), math.sin(ay)
    cz, sz = math.cos(az), math.sin(az)
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]], dtype=np.float32)
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float32)
    Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]], dtype=np.float32)
    R = Ry @ Rx @ Rz
    p2 = (pos @ R.T) + np.array(offset, dtype=np.float32)
    n2 = norm @ R.T
    return p2.astype(np.float32), n2.astype(np.float32), uv, idx


def build_rifle_parts() -> List[Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, Tuple[float, float, float, float]]]:
    """Detailed Factorio-style SMG/carbine (+Z = barrel forward, +Y = up, origin = right grip)."""
    parts = [
        # Walnut stock (angled buttstock + buttplate)
        (*_xform_mesh(create_box_mesh((0.52, 0.92, 2.3)), rx_deg=8.0, offset=(0.0, -0.25, -1.75)), (0.38, 0.21, 0.10, 1.0)),
        (*create_box_mesh((0.56, 1.05, 0.22), (0.0, -0.35, -2.90)), (0.14, 0.15, 0.17, 1.0)),
        # Dark gunmetal receiver + upper dust cover
        (*create_box_mesh((0.68, 0.96, 3.0), (0.0, 0.18, 0.80)), (0.20, 0.22, 0.26, 1.0)),
        (*create_cylinder_mesh(0.32, 0.32, 2.8, axis="z", center=(0.0, 0.62, 0.85)), (0.25, 0.27, 0.31, 1.0)),
        # Iron sights (rear + front post)
        (*create_box_mesh((0.36, 0.34, 0.45), (0.0, 0.92, -0.20)), (0.15, 0.16, 0.18, 1.0)),
        (*create_box_mesh((0.20, 0.44, 0.26), (0.0, 0.72, 4.95)), (0.15, 0.16, 0.18, 1.0)),
        # Angled pistol grip
        (*_xform_mesh(create_box_mesh((0.44, 1.30, 0.62)), rx_deg=-18.0, offset=(0.0, -0.72, -0.25)), (0.28, 0.16, 0.09, 1.0)),
        # Curved dark steel magazine
        (*_xform_mesh(create_box_mesh((0.40, 1.55, 0.70)), rx_deg=14.0, offset=(0.0, -0.92, 1.55)), (0.15, 0.16, 0.19, 1.0)),
        # Wooden handguard + brass barrel band
        (*create_box_mesh((0.64, 0.74, 2.0), (0.0, 0.12, 3.05)), (0.44, 0.25, 0.12, 1.0)),
        (*create_box_mesh((0.68, 0.80, 0.26), (0.0, 0.14, 3.95)), (0.66, 0.50, 0.20, 1.0)),
        # Cylindrical steel barrel + under-barrel gas tube + muzzle brake
        (*create_cylinder_mesh(0.18, 0.16, 2.9, axis="z", center=(0.0, 0.32, 4.85)), (0.17, 0.18, 0.21, 1.0)),
        (*create_cylinder_mesh(0.13, 0.13, 1.6, axis="z", center=(0.0, 0.58, 3.85)), (0.22, 0.24, 0.27, 1.0)),
        (*create_cylinder_mesh(0.24, 0.22, 0.58, axis="z", center=(0.0, 0.32, 6.25)), (0.64, 0.48, 0.20, 1.0)),
    ]
    return parts


def build_pickaxe_parts() -> List[Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, Tuple[float, float, float, float]]]:
    """Detailed Factorio-style curved steel pickaxe (+Y = shaft up from hand grip, +Z = pick tips)."""
    parts = [
        # Turned wooden handle (tapered oval/cylinder + leather grip wrap)
        (*create_cylinder_mesh(0.22, 0.26, 8.2, axis="y", center=(0.0, 2.5, 0.0)), (0.46, 0.28, 0.13, 1.0)),
        (*create_cylinder_mesh(0.25, 0.25, 2.0, axis="y", center=(0.0, -0.3, 0.0)), (0.26, 0.15, 0.09, 1.0)),
        # Forged iron head socket
        (*create_box_mesh((0.72, 1.05, 1.05), (0.0, 6.15, 0.0)), (0.20, 0.22, 0.26, 1.0)),
        # Front curved tapered steel pick spike (2 angled segments + sharp tip)
        (*_xform_mesh(create_box_mesh((0.46, 0.68, 1.9)), rx_deg=12.0, offset=(0.0, 6.10, 1.30)), (0.40, 0.45, 0.52, 1.0)),
        (*_xform_mesh(create_box_mesh((0.32, 0.48, 1.5)), rx_deg=26.0, offset=(0.0, 5.65, 2.75)), (0.54, 0.60, 0.67, 1.0)),
        (*_xform_mesh(create_cylinder_mesh(0.20, 0.03, 1.0, axis="z"), rx_deg=34.0, offset=(0.0, 5.15, 3.70)), (0.68, 0.73, 0.80, 1.0)),
        # Back curved flat mattock/adze blade
        (*_xform_mesh(create_box_mesh((0.68, 0.60, 1.8)), rx_deg=-12.0, offset=(0.0, 6.08, -1.25)), (0.38, 0.42, 0.48, 1.0)),
        (*_xform_mesh(create_box_mesh((0.86, 0.34, 1.3)), rx_deg=-24.0, offset=(0.0, 5.65, -2.55)), (0.54, 0.59, 0.66, 1.0)),
    ]
    return parts


class PMXRenderer:
    def __init__(self, model: PMXModel, msaa: int = 8):
        self.model = model
        self.ctx = moderngl.create_standalone_context()
        self.ctx.enable(moderngl.DEPTH_TEST | moderngl.BLEND)
        self.ctx.blend_func = (moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA)
        self.msaa = msaa

        self.prog = self.ctx.program(vertex_shader=VERT_SHADER, fragment_shader=FRAG_SHADER)

        # Convert PMX left-handed (x, y, z) -> OpenGL right-handed (x, y, -z)
        self.rest_pos = model.positions.copy()
        self.rest_pos[:, 2] *= -1.0
        self.rest_norm = model.normals.copy()
        self.rest_norm[:, 2] *= -1.0
        self.uvs = model.uvs.copy()

        # Flip triangle winding for handedness change
        self.indices = model.indices.reshape(-1, 3)[:, [0, 2, 1]].reshape(-1).astype(np.uint32)

        # Precompute rest bone positions in GL space
        self.rest_bone_pos = np.array([b.position.copy() for b in model.bones], dtype=np.float32)
        self.rest_bone_pos[:, 2] *= -1.0

        # Allocate dynamic vertex buffer for skinned mesh: (pos3, norm3, uv2) = 8 floats
        vcount = len(self.rest_pos)
        self._vdata = np.zeros((vcount, 8), dtype=np.float32)
        self._vdata[:, 0:3] = self.rest_pos
        self._vdata[:, 3:6] = self.rest_norm
        self._vdata[:, 6:8] = self.uvs

        self.vbo = self.ctx.buffer(self._vdata.tobytes(), dynamic=True)
        self.ibo = self.ctx.buffer(self.indices.tobytes())
        self.vao = self.ctx.vertex_array(
            self.prog,
            [(self.vbo, "3f 3f 2f", "in_pos", "in_norm", "in_uv")],
            self.ibo,
        )

        # Load textures
        self.gl_textures: Dict[int, moderngl.Texture] = {}
        for ti, rel in enumerate(model.textures):
            full = os.path.join(model.base_dir, rel.replace("\\", os.sep))
            if os.path.exists(full):
                im = Image.open(full).convert("RGBA")
                tex = self.ctx.texture(im.size, 4, im.tobytes())
                tex.build_mipmaps()
                tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
                tex.repeat_x = True
                tex.repeat_y = True
                self.gl_textures[ti] = tex

        # Prebuild static prop VAOs
        self.rifle_vaos = self._make_prop_vaos(build_rifle_parts())
        self.pickaxe_vaos = self._make_prop_vaos(build_pickaxe_parts())

        # Cache FBOs by (width, height)
        self._fbos: Dict[Tuple[int, int], Tuple[moderngl.Framebuffer, moderngl.Framebuffer]] = {}

    def _make_prop_vaos(self, parts):
        vaos = []
        for pos, norm, uv, idx, col in parts:
            vdata = np.hstack([pos, norm, uv]).astype(np.float32)
            vbo = self.ctx.buffer(vdata.tobytes())
            ibo = self.ctx.buffer(idx.tobytes())
            vao = self.ctx.vertex_array(
                self.prog,
                [(vbo, "3f 3f 2f", "in_pos", "in_norm", "in_uv")],
                ibo,
            )
            vaos.append((vao, col))
        return vaos

    def _get_fbo(self, w: int, h: int):
        key = (w, h)
        if key not in self._fbos:
            c_ms = self.ctx.renderbuffer((w, h), 4, samples=self.msaa)
            d_ms = self.ctx.depth_renderbuffer((w, h), samples=self.msaa)
            fbo_ms = self.ctx.framebuffer(color_attachments=[c_ms], depth_attachment=d_ms)

            c_res = self.ctx.texture((w, h), 4)
            fbo_res = self.ctx.framebuffer(color_attachments=[c_res])
            self._fbos[key] = (fbo_ms, fbo_res)
        return self._fbos[key]

    def update_skinning(self, skin_mats: np.ndarray):
        """Apply Linear Blend Skinning on CPU with vectorized NumPy and upload to VBO.
        skin_mats: (B, 4, 4) float32 bone skinning matrices in GL space.
        """
        bi = self.model.bone_indices  # (V, 4)
        bw = self.model.bone_weights  # (V, 4)

        # Compute blended 3x4 affine matrices per vertex (very fast in NumPy for 13k verts)
        M = (
            skin_mats[bi[:, 0]] * bw[:, 0:1, None]
            + skin_mats[bi[:, 1]] * bw[:, 1:2, None]
            + skin_mats[bi[:, 2]] * bw[:, 2:3, None]
            + skin_mats[bi[:, 3]] * bw[:, 3:4, None]
        )  # (V, 4, 4)

        # Transform positions: (V, 3)
        p = np.einsum("vij,vj->vi", M[:, :3, :3], self.rest_pos) + M[:, :3, 3]
        n = np.einsum("vij,vj->vi", M[:, :3, :3], self.rest_norm)
        nlen = np.linalg.norm(n, axis=1, keepdims=True)
        n = n / np.maximum(nlen, 1e-6)

        self._vdata[:, 0:3] = p
        self._vdata[:, 3:6] = n
        self.vbo.write(self._vdata.tobytes())

    def compile_attachments(self, attachments):
        """Compiles armor_props BoneAttachments into reusable GPU VAOs."""
        compiled = []
        for bone_key, parts in attachments:
            c_parts = []
            for pos, norm, uv, idx, col, flags in parts:
                vdata = np.hstack([pos, norm, uv]).astype(np.float32)
                vbo = self.ctx.buffer(vdata.tobytes())
                ibo = self.ctx.buffer(idx.tobytes())
                vao = self.ctx.vertex_array(
                    self.prog,
                    [(vbo, "3f 3f 2f", "in_pos", "in_norm", "in_uv")],
                    ibo,
                )
                c_parts.append((vao, col, flags))
            compiled.append((bone_key, c_parts))
        return compiled

    def release_attachments(self, compiled):
        """Releases VAOs created by compile_attachments."""
        if not compiled:
            return
        for _bk, c_parts in compiled:
            for vao, _col, _fl in c_parts:
                vao.release()

    def render(
        self,
        width: int,
        height: int,
        ortho_height: float,
        cam_target: Tuple[float, float, float],
        cam_pitch_deg: float = 45.0,
        model_mat: Optional[np.ndarray] = None,
        light_dir: Tuple[float, float, float] = (-0.85, 0.55, 0.25),
        shadow_light_dir: Tuple[float, float, float] = (-0.92, 0.58, -0.14),
        mode: int = 0,  # 0=color, 1=shadow, 2=mask, 3=light-only
        prop: Optional[str] = None,  # "rifle" or "pickaxe"
        prop_mat: Optional[np.ndarray] = None,
        compiled_attachments: Optional[list] = None,
        bone_world_mats: Optional[np.ndarray] = None,
        bone_map: Optional[dict] = None,
        mask_materials: Optional[set] = None,
        bg_color: Tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0),
    ) -> Image.Image:
        fbo_ms, fbo_res = self._get_fbo(width, height)
        fbo_ms.use()
        self.ctx.viewport = (0, 0, width, height)
        self.ctx.clear(*bg_color)

        aspect = width / float(height)
        half_h = ortho_height * 0.5
        half_w = half_h * aspect
        proj = ortho_matrix(-half_w, half_w, -half_h, half_h, -200.0, 200.0)

        pitch = math.radians(cam_pitch_deg)
        dist = 80.0
        target = np.array(cam_target, dtype=np.float32)
        eye = target + np.array([0.0, dist * math.sin(pitch), dist * math.cos(pitch)], dtype=np.float32)
        view = look_at(eye, target, np.array([0.0, 1.0, 0.0], dtype=np.float32))

        if model_mat is None:
            model_mat = np.eye(4, dtype=np.float32)

        if mode == 1:
            smat = planar_shadow_matrix(np.array(shadow_light_dir, dtype=np.float32), ground_y=0.01)
            eff_model = smat @ model_mat
        else:
            eff_model = model_mat

        mvp = proj @ view @ eff_model

        self.prog["u_mvp"].write(mvp.T.astype(np.float32).tobytes())
        self.prog["u_model"].write(eff_model.T.astype(np.float32).tobytes())
        self.prog["u_light_dir"].value = tuple(float(x) for x in light_dir)
        self.prog["u_mode"].value = mode

        if mask_materials is None:
            mask_materials = set()

        # Draw PMX materials (in mode 2 mask & mode 3 light passes, render transparent occluder so hair/body occlude mask/lights!)
        if mode in (2, 3):
            self.ctx.disable(moderngl.BLEND)
            self.prog["u_mode"].value = 4
        for mi, mat in enumerate(self.model.materials):
            if mat.diffuse[3] <= 0.01:
                continue
            self.prog["u_mask_strength"].value = 0.0

            if mat.double_sided or mode == 1:
                self.ctx.disable(moderngl.CULL_FACE)
            else:
                self.ctx.enable(moderngl.CULL_FACE)

            if mat.texture_index in self.gl_textures:
                self.gl_textures[mat.texture_index].use(location=0)
                self.prog["u_tex"].value = 0
                self.prog["u_has_tex"].value = 1
            else:
                self.prog["u_has_tex"].value = 0

            self.prog["u_diffuse"].value = mat.diffuse
            self.prog["u_ambient"].value = mat.ambient
            self.vao.render(moderngl.TRIANGLES, vertices=mat.face_count, first=mat.face_start)

        if mode in (2, 3):
            self.ctx.enable(moderngl.BLEND)

        # Draw bone-attached 3D armor / accessories
        if compiled_attachments and bone_world_mats is not None and bone_map is not None:
            self.prog["u_has_tex"].value = 0
            self.prog["u_ambient"].value = (0.35, 0.35, 0.35)
            self.ctx.disable(moderngl.CULL_FACE)
            # In mode 2 / 3, draw all non-target occluders FIRST so depth buffer blocks mask/light bleed!
            passes = [False, True] if mode in (2, 3) else [None]
            for draw_target in passes:
                for bone_key, c_parts in compiled_attachments:
                    b_idx = bone_map[bone_key]
                    b_world = model_mat @ bone_world_mats[b_idx]
                    if mode == 1:
                        smat = planar_shadow_matrix(np.array(shadow_light_dir, dtype=np.float32), ground_y=0.01)
                        b_eff = smat @ b_world
                    else:
                        b_eff = b_world
                    b_mvp = proj @ view @ b_eff
                    self.prog["u_mvp"].write(b_mvp.T.astype(np.float32).tobytes())
                    self.prog["u_model"].write(b_eff.T.astype(np.float32).tobytes())

                    for vao, col, flags in c_parts:
                        is_em = bool(flags.get("emissive"))
                        is_tint = bool(flags.get("tintable"))
                        if mode == 1 and is_em:
                            continue
                        if mode == 2:
                            if is_tint != draw_target:
                                continue
                            if not draw_target:
                                self.ctx.disable(moderngl.BLEND)
                                self.prog["u_mode"].value = 4
                                self.prog["u_diffuse"].value = col
                                vao.render(moderngl.TRIANGLES)
                                self.ctx.enable(moderngl.BLEND)
                                continue
                            self.prog["u_mode"].value = 2
                            self.prog["u_mask_strength"].value = 1.0
                        elif mode == 3:
                            if is_em != draw_target:
                                continue
                            if not draw_target:
                                self.ctx.disable(moderngl.BLEND)
                                self.prog["u_mode"].value = 4
                                self.prog["u_diffuse"].value = col
                                vao.render(moderngl.TRIANGLES)
                                self.ctx.enable(moderngl.BLEND)
                                continue
                            self.prog["u_mode"].value = 3
                        elif mode == 0:
                            self.prog["u_mode"].value = 3 if is_em else 0
                        else:
                            self.prog["u_mode"].value = mode

                        self.prog["u_diffuse"].value = col
                        vao.render(moderngl.TRIANGLES)

        # Draw attached 3D prop (rifle / pickaxe) — also occludes mask/light in modes 2 & 3!
        if prop and prop_mat is not None:
            prop_vaos = self.rifle_vaos if prop == "rifle" else self.pickaxe_vaos
            p_world = model_mat @ prop_mat
            if mode == 1:
                smat = planar_shadow_matrix(np.array(shadow_light_dir, dtype=np.float32), ground_y=0.01)
                p_eff = smat @ p_world
            else:
                p_eff = p_world
            p_mvp = proj @ view @ p_eff
            self.prog["u_mvp"].write(p_mvp.T.astype(np.float32).tobytes())
            self.prog["u_model"].write(p_eff.T.astype(np.float32).tobytes())
            self.prog["u_has_tex"].value = 0
            self.prog["u_ambient"].value = (0.35, 0.35, 0.35)
            self.ctx.disable(moderngl.CULL_FACE)
            if mode in (2, 3):
                self.ctx.disable(moderngl.BLEND)
                self.prog["u_mode"].value = 4
                for vao, col in prop_vaos:
                    self.prog["u_diffuse"].value = col
                    vao.render(moderngl.TRIANGLES)
                self.ctx.enable(moderngl.BLEND)
            else:
                self.prog["u_mode"].value = mode
                for vao, col in prop_vaos:
                    self.prog["u_diffuse"].value = col
                    vao.render(moderngl.TRIANGLES)

        self.ctx.copy_framebuffer(fbo_res, fbo_ms)
        raw = fbo_res.read(components=4, alignment=1)
        arr = np.frombuffer(raw, dtype=np.uint8).reshape((height, width, 4)).copy()
        arr = arr[::-1]  # flip vertically
        if bg_color[3] == 0.0 and mode != 1:
            # Un-premultiply MSAA resolve so PNG edges have zero dark fringe in Factorio
            a = arr[:, :, 3:4].astype(np.float32) / 255.0
            mask = a > (1.0 / 255.0)
            rgb = arr[:, :, :3].astype(np.float32)
            rgb = np.where(mask, np.clip(rgb / np.maximum(a, 1e-4), 0.0, 255.0), 0.0)
            arr[:, :, :3] = rgb.astype(np.uint8)
        elif mode == 1:
            # Shadow pass: keep pure black RGB with clean alpha silhouette
            arr[:, :, :3] = 0
        return Image.fromarray(arr, mode="RGBA")
