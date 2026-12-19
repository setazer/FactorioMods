"""Forward-kinematics skeletal animator for Holo PMX model."""
import math
from typing import Dict, List, Optional, Tuple
import numpy as np

from pmx_loader import PMXModel


def rot_x(deg: float) -> np.ndarray:
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    m = np.eye(4, dtype=np.float32)
    m[1, 1] = c; m[1, 2] = -s
    m[2, 1] = s; m[2, 2] = c
    return m


def rot_y(deg: float) -> np.ndarray:
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    m = np.eye(4, dtype=np.float32)
    m[0, 0] = c; m[0, 2] = s
    m[2, 0] = -s; m[2, 2] = c
    return m


def rot_z(deg: float) -> np.ndarray:
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    m = np.eye(4, dtype=np.float32)
    m[0, 0] = c; m[0, 1] = -s
    m[1, 0] = s; m[1, 1] = c
    return m


def rot_axis(axis: np.ndarray, deg: float) -> np.ndarray:
    """Rodrigues rotation around an arbitrary 3D bone-aligned axis."""
    a = np.asarray(axis, dtype=np.float64)
    a = a / max(float(np.linalg.norm(a)), 1e-8)
    rad = math.radians(deg)
    c, s = math.cos(rad), math.sin(rad)
    ux, uy, uz = a
    K = np.array([[0.0, -uz, uy], [uz, 0.0, -ux], [-uy, ux, 0.0]], dtype=np.float64)
    R3 = np.eye(3) * c + s * K + (1.0 - c) * np.outer(a, a)
    m = np.eye(4, dtype=np.float32)
    m[:3, :3] = R3.astype(np.float32)
    return m


def trans(x: float, y: float, z: float) -> np.ndarray:
    m = np.eye(4, dtype=np.float32)
    m[0, 3] = x; m[1, 3] = y; m[2, 3] = z
    return m


def euler_yxz(rx: float = 0.0, ry: float = 0.0, rz: float = 0.0) -> np.ndarray:
    """Apply Z, then X, then Y rotation (standard character joint order)."""
    return rot_y(ry) @ rot_x(rx) @ rot_z(rz)


def _smoothstep(e0: float, e1: float, x: float) -> float:
    u = max(0.0, min(1.0, (x - e0) / max(e1 - e0, 1e-6)))
    return u * u * (3.0 - 2.0 * u)


def _mat4_to_quat(M: np.ndarray) -> np.ndarray:
    R = M[:3, :3].astype(np.float64)
    tr = R[0, 0] + R[1, 1] + R[2, 2]
    if tr > 0.0:
        s = math.sqrt(tr + 1.0) * 2.0
        w, x, y, z = 0.25 * s, (R[2, 1] - R[1, 2]) / s, (R[0, 2] - R[2, 0]) / s, (R[1, 0] - R[0, 1]) / s
    elif R[0, 0] > R[1, 1] and R[0, 0] > R[2, 2]:
        s = math.sqrt(1.0 + R[0, 0] - R[1, 1] - R[2, 2]) * 2.0
        w, x, y, z = (R[2, 1] - R[1, 2]) / s, 0.25 * s, (R[0, 1] + R[1, 0]) / s, (R[0, 2] + R[2, 0]) / s
    elif R[1, 1] > R[2, 2]:
        s = math.sqrt(1.0 + R[1, 1] - R[0, 0] - R[2, 2]) * 2.0
        w, x, y, z = (R[0, 2] - R[2, 0]) / s, (R[0, 1] + R[1, 0]) / s, 0.25 * s, (R[1, 2] + R[2, 1]) / s
    else:
        s = math.sqrt(1.0 + R[2, 2] - R[0, 0] - R[1, 1]) * 2.0
        w, x, y, z = (R[1, 0] - R[0, 1]) / s, (R[0, 2] + R[2, 0]) / s, (R[1, 2] + R[2, 1]) / s, 0.25 * s
    q = np.array([w, x, y, z], dtype=np.float64)
    return q / max(float(np.linalg.norm(q)), 1e-12)


def _quat_to_mat4(q: np.ndarray) -> np.ndarray:
    w, x, y, z = q
    m = np.eye(4, dtype=np.float32)
    m[0, 0] = 1.0 - 2.0 * (y * y + z * z); m[0, 1] = 2.0 * (x * y - z * w);       m[0, 2] = 2.0 * (x * z + y * w)
    m[1, 0] = 2.0 * (x * y + z * w);       m[1, 1] = 1.0 - 2.0 * (x * x + z * z); m[1, 2] = 2.0 * (y * z - x * w)
    m[2, 0] = 2.0 * (x * z - y * w);       m[2, 1] = 2.0 * (y * z + x * w);       m[2, 2] = 1.0 - 2.0 * (x * x + y * y)
    return m


def slerp_mat4(A: np.ndarray, B: np.ndarray, alpha: float) -> np.ndarray:
    """Shortest-arc quaternion SLERP between two 4x4 rotation matrices."""
    if alpha <= 0.0:
        return A
    if alpha >= 1.0:
        return B
    qa = _mat4_to_quat(A)
    qb = _mat4_to_quat(B)
    dot = float(np.dot(qa, qb))
    if dot < 0.0:
        qb = -qb
        dot = -dot
    if dot > 0.9995:
        q = qa * (1.0 - alpha) + qb * alpha
        q /= max(float(np.linalg.norm(q)), 1e-12)
    else:
        th = math.acos(max(-1.0, min(1.0, dot)))
        q = (math.sin((1.0 - alpha) * th) * qa + math.sin(alpha * th) * qb) / math.sin(th)
    return _quat_to_mat4(q)


def _cyclic_catmull_rom(keys: List[float], t: float) -> float:
    """Smooth C1 cyclic Catmull-Rom interpolation over evenly spaced keyframes for t in [0, 1)."""
    n = len(keys)
    u = (t % 1.0) * n
    i1 = int(math.floor(u)) % n
    f = u - math.floor(u)
    p0 = keys[(i1 - 1) % n]
    p1 = keys[i1]
    p2 = keys[(i1 + 1) % n]
    p3 = keys[(i1 + 2) % n]
    f2 = f * f
    f3 = f2 * f
    return 0.5 * (
        (2.0 * p1)
        + (-p0 + p2) * f
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * f2
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * f3
    )


def _eval_leg_cycle(phase: float) -> Tuple[float, float, float]:
    """8-keyframe graceful MMD-style anime running leg cycle (matched to [MMD] Running reference).
    Compact thigh sweep ([-34, +20] deg), crisp horizontal back-shin fold (~90 deg),
    light-footed ankle push-off, zero exaggerated split.
    Keyframes:
      0: Heel contact (front leg nearly straight -24/8, back shin horizontal +14/88)
      1: Absorb / Load (front knee cushions -10/28, back knee pulls under +2/92)
      2: Mid-stance passing (stance vertical +6/22, swing knee comes forward -18/72)
      3: Toe-off drive (stance pushes back +18/14 ankle +26, front knee peaks -34/52)
      4: Flight / Reach (back foot snaps up +20/56, front leg reaches forward -28/14)
      5: Back shin horizontal fold (+14/88) ... exact half-cycle symmetry via (t + 0.5)!
    """
    hip_keys   = [-24.0, -10.0,   6.0,  18.0,  20.0,  12.0, -18.0, -32.0]
    knee_keys  = [  8.0,  28.0,  22.0,  14.0,  62.0,  90.0,  72.0,  36.0]
    ankle_keys = [-12.0,  -2.0,   8.0,  28.0,  26.0,  18.0,   8.0,  -4.0]
    return (
        _cyclic_catmull_rom(hip_keys, phase),
        _cyclic_catmull_rom(knee_keys, phase),
        _cyclic_catmull_rom(ankle_keys, phase),
    )


def _eval_arm_cycle(phase: float) -> Tuple[float, float, float, float, float, float, float, float]:
    """8-keyframe expressive MMD anime jogging arm swing with clean lateral clearance:
    - Forward peak (phase ~0.0): fist swings up to chest height, neatly in front of torso.
    - Backswing peak (phase ~0.5): elbow & fist swing cleanly back BESIDE hip/cape (|X| ~ 1.3..2.3),
      counter-compensating torso twist so arms NEVER cross behind the spine or clip through back hair!
    Returns (shoulder_ry, arm_rx, arm_rz_mag, arm_ry_out, elbow_rx, elbow_ry_in, elbow_rz_in, wrist_rx).
    """
    sh_ry_keys  = [ -6.0,  -3.0,   1.0,   4.0,   5.0,   3.0,  -1.0,  -5.0]
    arm_rx_keys = [-22.0,  -8.0,  10.0,  22.0,  25.0,  15.0,  -5.0, -18.0]
    arm_rz_keys = [ 31.0,  30.0,  28.0,  26.0,  26.0,  27.0,  29.0,  30.0]
    arm_ry_keys = [ -2.0,  -1.0,   2.0,   5.0,   6.0,   3.0,   0.0,  -2.0]
    elbow_keys  = [-96.0, -86.0, -70.0, -60.0, -58.0, -68.0, -84.0, -94.0]
    elb_in_keys = [ 20.0,  16.0,   8.0,   4.0,   2.0,   6.0,  14.0,  18.0]
    elb_rz_keys = [ 10.0,  11.0,  13.0,  15.0,  15.0,  14.0,  12.0,  10.0]
    wrist_keys  = [  6.0,   3.0,  -2.0,  -6.0,  -6.0,  -3.0,   2.0,   5.0]
    return (
        _cyclic_catmull_rom(sh_ry_keys, phase),
        _cyclic_catmull_rom(arm_rx_keys, phase),
        _cyclic_catmull_rom(arm_rz_keys, phase),
        _cyclic_catmull_rom(arm_ry_keys, phase),
        _cyclic_catmull_rom(elbow_keys, phase),
        _cyclic_catmull_rom(elb_in_keys, phase),
        _cyclic_catmull_rom(elb_rz_keys, phase),
        _cyclic_catmull_rom(wrist_keys, phase),
    )


class HoloAnimator:
    """Computes skinning matrices for the Holo PMX rig in GL right-handed space."""

    # Exact 18-direction (gun_yaw_deg, leg_yaw_deg) mapping verified against vanilla & Gear Girl.
    # Compass: N=180, NE=135, E=90, SE=45, S=0 (in GL yaw around +Y where +Z is South).
    RUNNING_GUN_18_DIRS: List[Tuple[float, float]] = [
        # Gun N (180): legs N, NE, E
        (180.0, 180.0),
        (180.0, 135.0),
        (180.0,  90.0),
        # Gun NE (135): legs SE (reversed=NW), N, NE, E
        (135.0,  45.0),
        (135.0, 180.0),
        (135.0, 135.0),
        (135.0,  90.0),
        # Gun E (90): legs N, NE, E, SE
        ( 90.0, 180.0),
        ( 90.0, 135.0),
        ( 90.0,  90.0),
        ( 90.0,  45.0),
        # Gun SE (45): legs NE, E, SE, S
        ( 45.0, 135.0),
        ( 45.0,  90.0),
        ( 45.0,  45.0),
        ( 45.0,   0.0),
        # Gun S (0): legs E, SE, S
        (  0.0,  90.0),
        (  0.0,  45.0),
        (  0.0,   0.0),
    ]

    def __init__(self, model: PMXModel):
        self.model = model
        self.num_bones = len(model.bones)

        # Rest positions in GL space (x, y, -z)
        self.rest_pos = np.array([b.position.copy() for b in model.bones], dtype=np.float32)
        self.rest_pos[:, 2] *= -1.0

        # Parent-relative rest offsets
        self.rel_pos = np.zeros_like(self.rest_pos)
        for i, b in enumerate(model.bones):
            if b.parent >= 0:
                self.rel_pos[i] = self.rest_pos[i] - self.rest_pos[b.parent]
            else:
                self.rel_pos[i] = self.rest_pos[i]

        # Resolve key bone indices once
        self.B = {
            "master": 0,
            "center": 1,
            "groove": 2,
            "lower": 3,
            "upper1": 4,
            "upper2": 5,
            "upper3": 6,
            "neck": 7,
            "head": 8,
            "sh_L": 9,
            "arm_L": 10,
            "elbow_L": 15,
            "wrist_L": 20,
            "sh_R": 41,
            "arm_R": 42,
            "elbow_R": 47,
            "wrist_R": 52,
            "leg_RD": 136,
            "knee_RD": 137,
            "ankle_RD": 138,
            "toe_R": 139,
            "leg_LD": 140,
            "knee_LD": 141,
            "ankle_LD": 142,
            "toe_L": 143,
            "tail1": 87,
            "tail2": 88,
            "tail3": 89,
            "tail4": 90,
            "tail5": 91,
            "ear_R": 119,
            "ear_L": 120,
            "neckle0": 121,
            "neckle1": 122,
            "hair_back": [92, 94, 96, 98, 100, 102, 104, 106, 108, 110],
            "hair_back2": [93, 95, 97, 99, 101, 103, 105, 107, 109, 111],
            "hair_side": [115, 117],
            "hair_side2": [116, 118],
            "thumb_L": (21, 22, 23),
            "thumb_L_tip": 24,
            "fingers_L": [(25, 26, 27), (29, 30, 31), (33, 34, 35), (37, 38, 39)],
            "thumb_R": (53, 54, 55),
            "thumb_R_tip": 56,
            "fingers_R": [(57, 58, 59), (61, 62, 63), (65, 66, 67), (69, 70, 71)],
        }

        # Precompute exact bone-aligned anatomical thumb curl axes from rest skeleton geometry
        # (eliminates PMX world-aligned Euler axis coupling on diagonal thumb bones!)
        self.thumb_curl_axis: Dict[str, np.ndarray] = {}
        for side, t_key, tip_key, f_key, sgn in (
            ("L", "thumb_L", "thumb_L_tip", "fingers_L", -1.0),
            ("R", "thumb_R", "thumb_R_tip", "fingers_R",  1.0),
        ):
            t0 = self.B[t_key][0]
            ttip = self.B[tip_key]
            mid1, mid2, _ = self.B[f_key][1]
            t_dir = self.rest_pos[ttip] - self.rest_pos[t0]
            t_dir = t_dir / max(float(np.linalg.norm(t_dir)), 1e-6)
            target = (self.rest_pos[mid1] + self.rest_pos[mid2]) * 0.5 + np.array(
                [-sgn * 0.25, -0.55, -0.15], dtype=np.float32
            )
            to_palm = target - self.rest_pos[t0]
            to_palm = to_palm / max(float(np.linalg.norm(to_palm)), 1e-6)
            ax = np.cross(t_dir, to_palm)
            self.thumb_curl_axis[side] = ax / max(float(np.linalg.norm(ax)), 1e-6)

        # Topological order (parents before children)
        self.order = self._topo_order()
        self.has_backpack: bool = False

    def _topo_order(self) -> List[int]:
        visited = [False] * self.num_bones
        order = []

        def visit(i: int):
            if visited[i]:
                return
            p = self.model.bones[i].parent
            if p >= 0:
                visit(p)
            visited[i] = True
            order.append(i)

        for i in range(self.num_bones):
            visit(i)
        return order

    def compute_skin_matrices(
        self,
        local_rots: Dict[int, np.ndarray],
        local_trans: Optional[Dict[int, Tuple[float, float, float]]] = None,
    ) -> Tuple[np.ndarray, np.ndarray]:
        """Returns (skin_mats, world_mats), each (B, 4, 4) float32."""
        if local_trans is None:
            local_trans = {}

        world = np.zeros((self.num_bones, 4, 4), dtype=np.float32)
        for i in self.order:
            b = self.model.bones[i]
            rx, ry, rz = self.rel_pos[i]
            t = local_trans.get(i, (0.0, 0.0, 0.0))
            T = trans(rx + t[0], ry + t[1], rz + t[2])
            R = local_rots.get(i, np.eye(4, dtype=np.float32))
            local_m = T @ R
            if b.parent >= 0:
                world[i] = world[b.parent] @ local_m
            else:
                world[i] = local_m

        # Skin matrix: world[i] @ inverse_bind[i]
        # Bind pose has zero rotation, translation = rest_pos[i]
        skin = np.zeros_like(world)
        for i in range(self.num_bones):
            inv_bind = trans(-self.rest_pos[i, 0], -self.rest_pos[i, 1], -self.rest_pos[i, 2])
            skin[i] = world[i] @ inv_bind
        return skin, world

    def _curl_fingers(self, rots: Dict[int, np.ndarray], side: str, amount: float):
        """Curl fingers and thumb tightly into an anatomical closed fist (amount 0..1)
        using bone-aligned thumb curl axis computed from rest skeleton geometry.
        """
        if side == "L":
            finger_sets = self.B["fingers_L"]
            t_bones = self.B["thumb_L"]
            sign = -1.0
        else:
            finger_sets = self.B["fingers_R"]
            t_bones = self.B["thumb_R"]
            sign = 1.0
        for f1, f2, f3 in finger_sets:
            rots[f1] = rot_z(sign * 82.0 * amount)
            rots[f2] = rot_z(sign * 92.0 * amount)
            rots[f3] = rot_z(sign * 68.0 * amount)
        ax = self.thumb_curl_axis[side]
        rots[t_bones[0]] = rot_axis(ax, 52.0 * amount)
        rots[t_bones[1]] = rot_axis(ax, 42.0 * amount)
        rots[t_bones[2]] = rot_axis(ax, 38.0 * amount)

    def _set_tail(
        self,
        rots: Dict[int, np.ndarray],
        lift: float,
        wag: float,
        phase: float,
        amp: float = 14.0,
        lag: float = 0.95,
        bounce_amp: float = 0.0,
        bounce_phase: float = 0.0,
        wave_lift: float = 3.0,
        wag_follow: float = 0.45,
    ):
        """Fluid S-wave wolf tail motion across all 4 weighted tail bones (tail1..tail4).
        Aligns lateral swing perpendicular to each segment's effective pitch
        (rz * cos(theta), -ry * sin(theta)) so lower hanging segments bend smoothly
        side-to-side instead of twisting around Y, with progressive phase-delayed curl
        and figure-8 vertical float.
        """
        B = self.B
        rest_pitch = (46.0, 16.0, -8.0, -8.0)
        lift_frac = (1.00, 0.42, 0.12, -0.10)
        amp_mult = (0.68, 1.15, 1.70, 2.15)
        wag_mult = (0.85, 0.55 * wag_follow, 0.35 * wag_follow, 0.25 * wag_follow)
        bounce_mult = (0.65, 1.00, 1.25, 1.35)

        cum_lift = 0.0
        for idx, bname in enumerate(("tail1", "tail2", "tail3", "tail4")):
            seg_phase = phase - idx * lag
            fig8_rx = wave_lift * (0.45 + 0.35 * idx) * (-math.cos(2.0 * seg_phase))
            b_rx = bounce_amp * bounce_mult[idx] * math.sin(bounce_phase - idx * 0.85)
            seg_rx = lift * lift_frac[idx] + fig8_rx + b_rx

            cum_lift += seg_rx
            eff_pitch = max(-25.0, min(85.0, rest_pitch[idx] + cum_lift * 0.75))
            pr = math.radians(eff_pitch)

            swing_deg = wag * wag_mult[idx] + amp * amp_mult[idx] * math.sin(seg_phase)
            seg_rz = swing_deg * math.cos(pr)
            seg_ry = -swing_deg * math.sin(pr)
            rots[B[bname]] = euler_yxz(rx=seg_rx, ry=seg_ry, rz=seg_rz)

    @staticmethod
    def _eval_mining_swing(tt: float) -> float:
        """Crisp weighty pickaxe chop curve (-1 = high overhead windup, +1 = low ground impact)."""
        tt = tt % 1.0
        if tt < 0.42:
            u = tt / 0.42
            return -math.sin(u * math.pi * 0.5)
        if tt < 0.64:
            u = (tt - 0.42) / 0.22
            s = u * u * (2.5 - 1.5 * u)
            return -1.0 + 2.0 * min(1.0, s)
        if tt < 0.78:
            u = (tt - 0.64) / 0.14
            return 1.0 - 0.06 * math.sin(u * math.pi * 0.5)
        u = (tt - 0.78) / 0.22
        return 0.94 * math.cos(u * math.pi * 0.5)

    def _set_tail_mining(self, rots: Dict[int, np.ndarray], t: float):
        """Fluid inertial counterbalance tail wave for pickaxe mining with delayed tip follow-through."""
        B = self.B
        ang = 2.0 * math.pi * t
        rest_pitch = (46.0, 16.0, -8.0, -8.0)
        lift_frac = (1.00, 0.42, 0.12, -0.10)
        s0 = self._eval_mining_swing(t)
        base_lift = 19.0 + 9.0 * max(0.0, s0)
        cum_lift = 0.0
        for idx, (bname, dt_lag, amp_m) in enumerate(
            (("tail1", 0.04, 6.5), ("tail2", 0.13, 12.0), ("tail3", 0.22, 17.5), ("tail4", 0.31, 22.0))
        ):
            s_lag = self._eval_mining_swing(t - dt_lag)
            seg_rx = base_lift * lift_frac[idx] + 4.0 * max(0.0, s_lag) * (0.5 + 0.3 * idx)
            cum_lift += seg_rx
            eff_pitch = max(-25.0, min(85.0, rest_pitch[idx] + cum_lift * 0.75))
            pr = math.radians(eff_pitch)
            sw = amp_m * s_lag + 3.0 * math.sin(ang - idx * 0.95)
            rots[B[bname]] = euler_yxz(rx=seg_rx, ry=-sw * math.sin(pr), rz=sw * math.cos(pr))

    def _head_rel_pitch_deg(self, rots: Dict[int, np.ndarray]) -> float:
        """Net X pitch (deg) accumulated from upper3 through neck and head."""
        eye = np.eye(4, dtype=np.float32)
        M = rots.get(self.B["neck"], eye) @ rots.get(self.B["head"], eye)
        return math.degrees(math.atan2(-float(M[1, 2]), float(M[2, 2])))

    def _set_hair_sway(self, rots: Dict[int, np.ndarray], back_pitch: float, sway: float):
        """Subtle hair flow streaming behind her (+rx swings hanging hair back toward -Z)."""
        B = self.B
        if self.has_backpack and back_pitch >= 0.0:
            hrx = self._head_rel_pitch_deg(rots)
            dyn = max(0.0, back_pitch - 13.0)
            rx1 = -5.0 - hrx + dyn * 0.15
            rx2 = -1.0 + dyn * 0.12
            for bi in B["hair_back"]:
                rots[bi] = euler_yxz(rx=rx1, rz=sway * 0.65)
            for bi in B["hair_back2"]:
                rots[bi] = euler_yxz(rx=rx2, rz=sway * 0.55)
            for bi in B["hair_side"]:
                rots[bi] = euler_yxz(rx=back_pitch * 0.4, rz=sway * 0.5)
            return
        for bi in B["hair_back"]:
            rots[bi] = euler_yxz(rx=back_pitch, rz=sway)
        for bi in B["hair_back2"]:
            rots[bi] = euler_yxz(rx=back_pitch * 0.6, rz=sway * 0.8)
        for bi in B["hair_side"]:
            rots[bi] = euler_yxz(rx=back_pitch * 0.4, rz=sway * 0.5)

    def _set_ears(self, rots: Dict[int, np.ndarray], twitch_l: float = 0.0, twitch_r: float = 0.0, tilt_back: float = 0.0):
        B = self.B
        rots[B["ear_L"]] = euler_yxz(rx=-tilt_back, rz=twitch_l)
        rots[B["ear_R"]] = euler_yxz(rx=-tilt_back, rz=-twitch_r)

    # ------------------------------------------------------------------
    # Pose generators (t in [0, 1) is normalized animation phase)
    # ------------------------------------------------------------------

    def pose_idle(self, t: float) -> Tuple[np.ndarray, np.ndarray, Optional[np.ndarray]]:
        """Graceful standing idle with rock-solid planted feet, breathing, wolf tail wag, subtle ear twitch."""
        B = self.B
        ang = 2.0 * math.pi * t
        breath = math.sin(ang)
        rots: Dict[int, np.ndarray] = {}
        tr: Dict[int, Tuple[float, float, float]] = {}

        # Keep center & lower body STATIC so both feet stay 100% locked to the ground (zero foot sliding!)
        tr[B["center"]] = (0.0, 0.0, 0.0)
        rots[B["lower"]] = euler_yxz(rx=-2.0, ry=0.0, rz=0.0)

        # Gentle natural breathing & subtle weight-shift feel strictly in upper spine/shoulders/head
        rots[B["upper1"]] = euler_yxz(rx=1.5 + 1.4 * breath, ry=-1.8 * math.sin(ang), rz=1.2 * math.sin(ang))
        rots[B["upper2"]] = euler_yxz(rx=1.0 + 1.0 * breath, ry=1.0 * math.sin(ang))
        rots[B["upper3"]] = euler_yxz(rx=0.6 * breath)
        rots[B["head"]] = euler_yxz(rx=3.0 - 1.8 * breath, ry=6.5 * math.sin(ang - 0.5), rz=2.0 * math.sin(ang))

        # Relaxed arms down naturally by her sides, subtle breathing sway
        rots[B["sh_L"]] = euler_yxz(rx=0.0, ry=0.0, rz=-3.0 + 1.2 * breath)
        rots[B["arm_L"]] = euler_yxz(rx=2.0 + 1.5 * breath, ry=0.0, rz=-34.0 - 1.5 * breath)
        rots[B["elbow_L"]] = euler_yxz(rx=-10.0 - 2.0 * breath, ry=-4.0, rz=4.0)
        rots[B["wrist_L"]] = rot_z(6.0)

        rots[B["sh_R"]] = euler_yxz(rx=0.0, ry=0.0, rz=3.0 - 1.2 * breath)
        rots[B["arm_R"]] = euler_yxz(rx=2.0 + 1.5 * breath, ry=0.0, rz=34.0 + 1.5 * breath)
        rots[B["elbow_R"]] = euler_yxz(rx=-10.0 - 2.0 * breath, ry=4.0, rz=-4.0)
        rots[B["wrist_R"]] = rot_z(-6.0)

        self._curl_fingers(rots, "L", 0.25)
        self._curl_fingers(rots, "R", 0.25)

        # Planted natural stance (zero time-varying motion on legs!)
        rots[B["leg_LD"]] = euler_yxz(rx=-2.0, ry=4.0, rz=2.5)
        rots[B["knee_LD"]] = rot_x(4.0)
        rots[B["ankle_LD"]] = rot_x(-2.0)

        rots[B["leg_RD"]] = euler_yxz(rx=2.0, ry=-4.0, rz=-2.5)
        rots[B["knee_RD"]] = rot_x(4.0)
        rots[B["ankle_RD"]] = rot_x(-6.0)

        # Cute ear twitch around t = 0.60..0.80
        ear_t = max(0.0, math.sin((t - 0.6) * math.pi * 5.0)) if 0.6 <= t <= 0.8 else 0.0
        self._set_ears(rots, twitch_l=14.0 * ear_t, twitch_r=4.0 * ear_t, tilt_back=2.0 * breath)

        # Lively wolf tail lifted naturally out behind her + hair draped cleanly over back/cape!
        self._set_tail(rots, lift=13.5 + 2.5 * breath, wag=0.0, phase=ang, amp=14.5, lag=0.95, wave_lift=3.0)
        self._set_hair_sway(rots, back_pitch=13.0, sway=1.5 * math.sin(ang))

        skin, world = self.compute_skin_matrices(rots, tr)
        return skin, world, None

    def _solve_2bone_arm_ik(
        self,
        p_sh: np.ndarray,
        p_tgt: np.ndarray,
        pole_dir: np.ndarray,
        v_up_rest: np.ndarray,
        v_fo_rest: np.ndarray,
        R_parent: np.ndarray,
    ) -> Tuple[np.ndarray, np.ndarray]:
        """Analytic 2-bone arm IK returning local 4x4 (M_arm, M_elbow) in GL space."""
        l1 = float(np.linalg.norm(v_up_rest))
        l2 = float(np.linalg.norm(v_fo_rest))
        d_vec = p_tgt - p_sh
        d = float(np.linalg.norm(d_vec))
        d_clamped = max(abs(l1 - l2) + 0.15, min(l1 + l2 - 0.08, d))
        u_dir = d_vec / max(d, 1e-6)
        p_orth = pole_dir - u_dir * float(np.dot(pole_dir, u_dir))
        p_orth = p_orth / max(float(np.linalg.norm(p_orth)), 1e-6)
        cos_a = max(-1.0, min(1.0, (l1 * l1 + d_clamped * d_clamped - l2 * l2) / (2.0 * l1 * d_clamped)))
        sin_a = math.sqrt(max(0.0, 1.0 - cos_a * cos_a))
        p_elb = p_sh + (u_dir * cos_a + p_orth * sin_a) * l1

        u1_w = (p_elb - p_sh) / l1
        u2_w = (p_tgt - p_elb) / max(float(np.linalg.norm(p_tgt - p_elb)), 1e-6)
        n_plane = np.cross(u1_w, u2_w)
        if np.linalg.norm(n_plane) < 1e-4:
            n_plane = np.cross(u1_w, p_orth)
        n_plane = n_plane / max(float(np.linalg.norm(n_plane)), 1e-6)
        b1_w = np.cross(n_plane, u1_w)

        u1_r = v_up_rest / l1
        u2_r = v_fo_rest / l2
        z_fwd = np.array([0.0, 0.0, 1.0], dtype=np.float32)
        n_r = np.cross(u1_r, z_fwd)
        n_r = n_r / max(float(np.linalg.norm(n_r)), 1e-6)
        b1_r = np.cross(n_r, u1_r)

        F_r = np.column_stack([u1_r, b1_r, n_r])
        F_w = np.column_stack([u1_w, b1_w, n_plane])
        R_arm_w = F_w @ F_r.T

        b2_w = np.cross(n_plane, u2_w)
        b2_r = np.cross(n_r, u2_r)
        F2_r = np.column_stack([u2_r, b2_r, n_r])
        F2_w = np.column_stack([u2_w, b2_w, n_plane])
        R_elb_w = F2_w @ F2_r.T

        M_arm = np.eye(4, dtype=np.float32)
        M_arm[:3, :3] = R_parent.T @ R_arm_w
        M_elb = np.eye(4, dtype=np.float32)
        M_elb[:3, :3] = R_arm_w.T @ R_elb_w
        return M_arm, M_elb

    def _solve_shouldered_gun(
        self,
        rots: Dict[int, np.ndarray],
        tr: Dict[int, Tuple[float, float, float]],
        upper_yaw_deg: float = 0.0,
        recoil_bob: float = 0.0,
        rifle_scale: float = 0.86,
    ) -> np.ndarray:
        """Seats rifle buttplate in front-right shoulder pocket, aims strictly along upper_yaw_deg,
        and solves exact 2-bone IK for right fist (pistol grip) and left palm (walnut handguard)."""
        B = self.B
        rots[B["sh_R"]] = euler_yxz(rx=2.0, ry=4.0, rz=4.0)
        rots[B["sh_L"]] = euler_yxz(rx=4.0, ry=-20.0, rz=-4.0)
        _, w_pre = self.compute_skin_matrices(rots, tr)
        p_armR = w_pre[B["arm_R"], :3, 3]
        p_armL = w_pre[B["arm_L"], :3, 3]

        R_aim = rot_y(upper_yaw_deg)[:3, :3]
        p_butt = p_armR + R_aim @ np.array([0.24, -0.82 + 0.04 * recoil_bob, 0.90], dtype=np.float32)
        rifle_m = np.eye(4, dtype=np.float32)
        rifle_m[:3, :3] = R_aim * rifle_scale
        butt_loc = np.array([0.0, -0.36, -2.92], dtype=np.float32) * rifle_scale
        rifle_m[:3, 3] = p_butt - (R_aim @ butt_loc)

        p_grip = (rifle_m @ np.array([0.0, -0.72, -0.25, 1.0], dtype=np.float32))[:3]
        p_hg = (rifle_m @ np.array([0.0, -0.24, 2.35, 1.0], dtype=np.float32))[:3]
        p_wr_R = p_grip + R_aim @ np.array([-0.18, -0.14, -0.36], dtype=np.float32)
        p_wr_L = p_hg + R_aim @ np.array([0.24, -0.22, -0.36], dtype=np.float32)

        v_up_R = self.rest_pos[B["elbow_R"]] - self.rest_pos[B["arm_R"]]
        v_fo_R = self.rest_pos[B["wrist_R"]] - self.rest_pos[B["elbow_R"]]
        v_up_L = self.rest_pos[B["elbow_L"]] - self.rest_pos[B["arm_L"]]
        v_fo_L = self.rest_pos[B["wrist_L"]] - self.rest_pos[B["elbow_L"]]

        pole_R = R_aim @ np.array([-0.55, -0.82, -0.15], dtype=np.float32)
        pole_L = R_aim @ np.array([0.30, -0.94, -0.10], dtype=np.float32)

        M_aR, M_eR = self._solve_2bone_arm_ik(p_armR, p_wr_R, pole_R, v_up_R, v_fo_R, w_pre[B["sh_R"], :3, :3])
        M_aL, M_eL = self._solve_2bone_arm_ik(p_armL, p_wr_L, pole_L, v_up_L, v_fo_L, w_pre[B["sh_L"], :3, :3])

        rots[B["arm_R"]] = M_aR
        rots[B["elbow_R"]] = M_eR
        rots[B["wrist_R"]] = euler_yxz(rx=6.0, ry=4.0, rz=-10.0)
        rots[B["arm_L"]] = M_aL
        rots[B["elbow_L"]] = M_eL
        rots[B["wrist_L"]] = euler_yxz(rx=-16.0, ry=16.0, rz=26.0)
        self._curl_fingers(rots, "R", 0.92)
        self._curl_fingers(rots, "L", 0.72)
        return rifle_m

    def pose_idle_gun(self, t: float) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        B = self.B
        ang = 2.0 * math.pi * t
        breath = math.sin(ang)
        rots: Dict[int, np.ndarray] = {}
        tr: Dict[int, Tuple[float, float, float]] = {}

        # Static center & lower body so braced combat boots stay 100% locked to the ground!
        upper_yaw = -26.0
        tr[B["center"]] = (0.0, -0.45, 0.0)
        rots[B["lower"]] = euler_yxz(rx=4.0, ry=-16.0)
        rots[B["upper1"]] = euler_yxz(rx=5.0 + 1.0 * breath, ry=upper_yaw * 0.45)
        rots[B["upper2"]] = euler_yxz(rx=3.0 + 0.8 * breath, ry=upper_yaw * 0.35)
        rots[B["upper3"]] = euler_yxz(rx=1.0, ry=upper_yaw * 0.20)
        rots[B["neck"]] = euler_yxz(rx=-1.0, ry=-upper_yaw * 0.35, rz=3.0)
        rots[B["head"]] = euler_yxz(rx=-3.0 - 1.0 * breath, ry=-upper_yaw * 0.65, rz=5.0)

        # Braced legs
        rots[B["leg_LD"]] = euler_yxz(rx=-14.0, ry=8.0, rz=4.0)
        rots[B["knee_LD"]] = rot_x(22.0)
        rots[B["ankle_LD"]] = rot_x(-8.0)

        rots[B["leg_RD"]] = euler_yxz(rx=10.0, ry=-10.0, rz=-4.0)
        rots[B["knee_RD"]] = rot_x(18.0)
        rots[B["ankle_RD"]] = rot_x(-16.0)

        rifle_m = self._solve_shouldered_gun(rots, tr, upper_yaw_deg=0.0, recoil_bob=breath)
        self._set_ears(rots, tilt_back=4.0)
        self._set_tail(rots, lift=15.0 + 2.0 * breath, wag=0.0, phase=ang, amp=12.5, lag=0.95, wave_lift=2.5)
        self._set_hair_sway(rots, back_pitch=14.0, sway=1.0 * math.sin(ang))

        skin, world = self.compute_skin_matrices(rots, tr)
        return skin, world, rifle_m

    def _apply_run_legs(
        self,
        rots: Dict[int, np.ndarray],
        tr: Dict[int, Tuple[float, float, float]],
        t: float,
        lower_rx_base: float = 3.0,
    ):
        """Graceful MMD-style anime running stride in the true sagittal plane with straight foot tracking."""
        B = self.B
        # Pelvis vertical bounce (2 cycles per stride): low on Absorb (t=0.125), high on Flight (t=0.375)
        bounce_keys = [-0.25, -0.85, -0.35, 0.30]
        bounce = _cyclic_catmull_rom(bounce_keys, 2.0 * t)
        sway_x = 0.08 * math.sin(2.0 * math.pi * t + 0.3)
        tr[B["center"]] = (sway_x, bounce, 0.0)

        hip_l, knee_l, ankle_l = _eval_leg_cycle(t)
        hip_r, knee_r, ankle_r = _eval_leg_cycle((t + 0.5) % 1.0)

        # Cancel lower's yaw/roll/pitch so thighs swing cleanly along +Z/-Z without crossing behind or flaring wide,
        # and compensate PMX rest A-stance splay so knees and ankles track straight ahead.
        lower_rot = rots.get(B["lower"], np.eye(4, dtype=np.float32))
        lower_inv = np.eye(4, dtype=np.float32)
        lower_inv[:3, :3] = lower_rot[:3, :3].T

        rots[B["leg_LD"]] = lower_inv @ euler_yxz(rx=hip_l + lower_rx_base, ry=0.0, rz=-2.2)
        rots[B["knee_LD"]] = euler_yxz(rx=knee_l, ry=0.0, rz=-3.4)
        rots[B["ankle_LD"]] = euler_yxz(rx=ankle_l, ry=0.0, rz=2.8)

        rots[B["leg_RD"]] = lower_inv @ euler_yxz(rx=hip_r + lower_rx_base, ry=0.0, rz=2.2)
        rots[B["knee_RD"]] = euler_yxz(rx=knee_r, ry=0.0, rz=3.4)
        rots[B["ankle_RD"]] = euler_yxz(rx=ankle_r, ry=0.0, rz=-2.8)

    def pose_running(self, t: float) -> Tuple[np.ndarray, np.ndarray, Optional[np.ndarray]]:
        B = self.B
        ang = 2.0 * math.pi * t
        c = math.cos(ang)
        bounce2 = math.sin(2.0 * ang - 0.5)
        rots: Dict[int, np.ndarray] = {}
        tr: Dict[int, Tuple[float, float, float]] = {}

        # Upright, light anime running posture (~7 deg gentle lean, smooth counter-twist)
        rots[B["lower"]] = euler_yxz(rx=3.0 + 1.5 * bounce2, ry=-7.5 * c, rz=3.0 * c)
        self._apply_run_legs(rots, tr, t, lower_rx_base=3.0)
        rots[B["upper1"]] = euler_yxz(rx=3.5 + 1.2 * bounce2, ry=6.0 * c, rz=-2.0 * c)
        rots[B["upper2"]] = euler_yxz(rx=2.5, ry=4.0 * c, rz=-1.5 * c)
        rots[B["upper3"]] = euler_yxz(rx=1.5, ry=2.0 * c)
        rots[B["neck"]] = euler_yxz(rx=-4.0 - 1.2 * bounce2, ry=-2.0 * c)
        rots[B["head"]] = euler_yxz(rx=-5.0 - 2.0 * math.sin(2.0 * ang - 1.0), ry=-3.5 * c, rz=1.5 * c)

        # Expressive anime jogging arms with lateral clearance so backswing stays beside hip/cape (never behind spine/hair!)
        sh_l, arx_l, arz_l, ary_l, elb_l, ein_l, erz_l, wr_l = _eval_arm_cycle((t + 0.5) % 1.0)
        sh_r, arx_r, arz_r, ary_r, elb_r, ein_r, erz_r, wr_r = _eval_arm_cycle(t)

        rots[B["sh_L"]] = euler_yxz(rx=2.0, ry=sh_l, rz=-4.0)
        rots[B["arm_L"]] = euler_yxz(rx=arx_l, ry=ary_l, rz=-arz_l)
        rots[B["elbow_L"]] = euler_yxz(rx=elb_l, ry=-ein_l, rz=-erz_l)
        rots[B["wrist_L"]] = euler_yxz(rx=wr_l, ry=-8.0, rz=10.0)

        rots[B["sh_R"]] = euler_yxz(rx=2.0, ry=-sh_r, rz=4.0)
        rots[B["arm_R"]] = euler_yxz(rx=arx_r, ry=-ary_r, rz=arz_r)
        rots[B["elbow_R"]] = euler_yxz(rx=elb_r, ry=ein_r, rz=erz_r)
        rots[B["wrist_R"]] = euler_yxz(rx=wr_r, ry=8.0, rz=-10.0)

        # Cute soft running fists
        self._curl_fingers(rots, "L", 0.85)
        self._curl_fingers(rots, "R", 0.85)

        # Lively wolf ears, bouncy streaming tail, and flowing hair!
        self._set_ears(rots, twitch_l=4.0 * bounce2, twitch_r=4.0 * bounce2, tilt_back=10.0 + 4.0 * bounce2)
        self._set_tail(
            rots,
            lift=28.0,
            wag=0.0,
            phase=ang + 0.9,
            amp=17.5,
            lag=0.95,
            bounce_amp=7.5,
            bounce_phase=2.0 * ang - 0.7,
            wave_lift=2.5,
        )
        self._set_hair_sway(rots, back_pitch=22.0 + 8.0 * math.sin(2.0 * ang - 1.1), sway=5.0 * c)

        skin, world = self.compute_skin_matrices(rots, tr)
        return skin, world, None

    def pose_running_gun(self, t: float, twist_deg: float) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Runs in local +Z direction with MMD-style compact legs while upper body + rifle twist by twist_deg."""
        B = self.B
        ang = 2.0 * math.pi * t
        c = math.cos(ang)
        bounce2 = math.sin(2.0 * ang - 0.5)
        rots: Dict[int, np.ndarray] = {}
        tr: Dict[int, Tuple[float, float, float]] = {}

        tw = ((twist_deg + 180.0) % 360.0) - 180.0
        blade = -26.0
        tw_b = tw + blade
        rots[B["lower"]] = euler_yxz(rx=5.0 + 1.5 * bounce2, ry=-8.0 * c, rz=3.0 * c)
        self._apply_run_legs(rots, tr, t, lower_rx_base=5.0)
        rots[B["upper1"]] = euler_yxz(rx=5.0 + 1.2 * bounce2, ry=tw_b * 0.42 + 3.0 * c, rz=-2.0 * c)
        rots[B["upper2"]] = euler_yxz(rx=3.0, ry=tw_b * 0.35 + 1.5 * c)
        rots[B["upper3"]] = euler_yxz(rx=1.5, ry=tw_b * 0.23)
        rots[B["neck"]] = euler_yxz(rx=-2.0, ry=-blade * 0.35 - 1.5 * c, rz=2.5)
        rots[B["head"]] = euler_yxz(rx=-5.0 - 1.5 * bounce2, ry=-blade * 0.65 - 3.0 * c, rz=4.0)

        rifle_m = self._solve_shouldered_gun(rots, tr, upper_yaw_deg=tw, recoil_bob=0.8 * math.sin(2.0 * ang - 0.9))
        self._set_ears(rots, twitch_l=3.0 * bounce2, twitch_r=3.0 * bounce2, tilt_back=10.0 + 3.5 * bounce2)
        self._set_tail(
            rots,
            lift=26.0,
            wag=0.0,
            phase=ang + 0.9,
            amp=15.5,
            lag=0.95,
            bounce_amp=6.5,
            bounce_phase=2.0 * ang - 0.7,
            wave_lift=2.0,
        )
        self._set_hair_sway(rots, back_pitch=18.0 + 6.0 * math.sin(2.0 * ang - 1.1), sway=4.0 * c)

        skin, world = self.compute_skin_matrices(rots, tr)
        return skin, world, rifle_m

    @staticmethod
    def _build_bone_frame(seg_vec: np.ndarray, plane_x: np.ndarray) -> np.ndarray:
        """Build a right-handed 3x3 basis [X, Y, Z] where -Y follows seg_vec and X aligns with plane_x."""
        y_axis = -np.asarray(seg_vec, dtype=np.float64)
        y_axis /= max(float(np.linalg.norm(y_axis)), 1e-8)
        x_axis = np.asarray(plane_x, dtype=np.float64)
        x_axis = x_axis - float(np.dot(x_axis, y_axis)) * y_axis
        x_norm = float(np.linalg.norm(x_axis))
        if x_norm < 1e-6:
            fallback = np.array([1.0, 0.0, 0.0], dtype=np.float64)
            x_axis = fallback - float(np.dot(fallback, y_axis)) * y_axis
            x_norm = max(float(np.linalg.norm(x_axis)), 1e-8)
        x_axis /= x_norm
        z_axis = np.cross(x_axis, y_axis)
        z_axis /= max(float(np.linalg.norm(z_axis)), 1e-8)
        return np.column_stack((x_axis, y_axis, z_axis))

    def _solve_2bone_leg_ik(
        self,
        hip_world: np.ndarray,
        target_ankle: np.ndarray,
        u_rest: np.ndarray,
        l_rest: np.ndarray,
        lower_world_rot: np.ndarray,
        foot_yaw_world: float = 0.0,
        foot_pitch_world: float = 0.0,
        foot_roll_world: float = 0.0,
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Exact world-space 2-bone leg IK using actual PMX rest leg vectors.
        Returns local (hip_rot_mat, knee_rot_mat, ankle_rot_mat) 4x4 matrices so the ankle
        locks to target_ankle and the foot maintains exact world-space orientation
        (independent of lower-body pitch/yaw/roll and shin swing).
        """
        hip_w = np.asarray(hip_world, dtype=np.float64)
        tgt_w = np.asarray(target_ankle, dtype=np.float64)
        u0 = np.asarray(u_rest, dtype=np.float64)
        l0 = np.asarray(l_rest, dtype=np.float64)
        R_lower_w = np.asarray(lower_world_rot, dtype=np.float64)

        upper_len = float(np.linalg.norm(u0))
        lower_len = float(np.linalg.norm(l0))

        d_vec = tgt_w - hip_w
        raw_dist = float(np.linalg.norm(d_vec))
        d_hat = d_vec / max(raw_dist, 1e-8)
        max_d = upper_len + lower_len - 0.06
        min_d = abs(upper_len - lower_len) + 0.10
        dist = max(min_d, min(max_d, raw_dist))

        # Knee pole direction in world XZ aligned with the foot's forward yaw
        yaw_rad = math.radians(foot_yaw_world)
        pole_w = np.array([math.sin(yaw_rad), 0.0, math.cos(yaw_rad)], dtype=np.float64)
        bend_dir = pole_w - float(np.dot(pole_w, d_hat)) * d_hat
        b_norm = float(np.linalg.norm(bend_dir))
        if b_norm < 1e-6:
            bend_dir = np.array([0.0, 0.0, 1.0], dtype=np.float64)
            bend_dir = bend_dir - float(np.dot(bend_dir, d_hat)) * d_hat
            b_norm = max(float(np.linalg.norm(bend_dir)), 1e-8)
        bend_dir /= b_norm

        # Solve knee world position in the sagittal plane span(d_hat, bend_dir)
        cos_a = (upper_len * upper_len + dist * dist - lower_len * lower_len) / (2.0 * upper_len * dist)
        cos_a = max(-1.0, min(1.0, cos_a))
        sin_a = math.sqrt(max(0.0, 1.0 - cos_a * cos_a))

        u1 = upper_len * (cos_a * d_hat + sin_a * bend_dir)
        l1 = d_hat * dist - u1

        # Orthonormal rest & target frames sharing plane_x for pure sagittal knee hinge (zero knee twist)
        plane_x_rest = np.array([1.0, 0.0, 0.0], dtype=np.float64)
        plane_x_tgt = np.cross(-d_hat, bend_dir)
        plane_x_tgt /= max(float(np.linalg.norm(plane_x_tgt)), 1e-8)

        F0_up = self._build_bone_frame(u0, plane_x_rest)
        F1_up = self._build_bone_frame(u1, plane_x_tgt)
        F0_lo = self._build_bone_frame(l0, plane_x_rest)
        F1_lo = self._build_bone_frame(l1, plane_x_tgt)

        R_hip_w = F1_up @ F0_up.T
        R_knee_w = F1_lo @ F0_lo.T
        R_foot_w = euler_yxz(rx=foot_pitch_world, ry=foot_yaw_world, rz=foot_roll_world)[:3, :3].astype(np.float64)

        R_hip_loc = R_lower_w.T @ R_hip_w
        R_knee_loc = R_hip_w.T @ R_knee_w
        R_ankle_loc = R_knee_w.T @ R_foot_w

        m_hip = np.eye(4, dtype=np.float32); m_hip[:3, :3] = R_hip_loc.astype(np.float32)
        m_knee = np.eye(4, dtype=np.float32); m_knee[:3, :3] = R_knee_loc.astype(np.float32)
        m_ankle = np.eye(4, dtype=np.float32); m_ankle[:3, :3] = R_ankle_loc.astype(np.float32)
        return m_hip, m_knee, m_ankle

    def pose_mining(self, t: float) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Expressive one-handed overhead-to-ground pickaxe chop with dynamic pelvis lunge,
        exact world-space 2-bone IK foot-locking (zero sliding, flat planted feet),
        zero-twist vertical blade alignment, and fluid S-wave tail.
        """
        B = self.B
        swing = self._eval_mining_swing(t)
        u = 0.5 * (swing + 1.0)  # 0.0 at high windup, 1.0 at ground impact

        rots: Dict[int, np.ndarray] = {}
        tr: Dict[int, Tuple[float, float, float]] = {}

        # Dynamic pelvis weight shift & drop: coils back-up on windup (-1), lunges low-forward on strike (+1)
        pelvis_z = 0.05 + 0.95 * swing
        pelvis_y = -0.65 - 1.00 * max(0.0, swing) + 0.20 * max(0.0, -swing)
        pelvis_x = -0.10 * swing
        tr[B["center"]] = (pelvis_x, pelvis_y, pelvis_z)
        lower_rot = euler_yxz(rx=5.0 + 11.0 * swing, ry=-10.0 + 10.0 * swing, rz=-2.0 * swing)
        rots[B["lower"]] = lower_rot

        # First compute pelvis/hip world positions to solve exact world-space 2-bone IK for both legs
        _, world_pre = self.compute_skin_matrices(rots, tr)
        hip_l_w = world_pre[B["leg_LD"], :3, 3]
        hip_r_w = world_pre[B["leg_RD"], :3, 3]
        lower_world_rot = world_pre[B["lower"], :3, :3]

        u_rest_l = self.rest_pos[B["knee_LD"]] - self.rest_pos[B["leg_LD"]]
        l_rest_l = self.rest_pos[B["ankle_LD"]] - self.rest_pos[B["knee_LD"]]
        u_rest_r = self.rest_pos[B["knee_RD"]] - self.rest_pos[B["leg_RD"]]
        l_rest_r = self.rest_pos[B["ankle_RD"]] - self.rest_pos[B["knee_RD"]]

        ankle_l_y = float(self.rest_pos[B["ankle_LD"]][1])
        ankle_r_y = float(self.rest_pos[B["ankle_RD"]][1])
        foot_l_yaw = 10.0
        foot_r_yaw = -14.0
        foot_l_target = np.array([1.55, ankle_l_y, 2.05], dtype=np.float32)

        # Rear (right) foot rolls naturally onto the ball of the foot during forward lunge,
        # pivoting strictly around the ground-contact ball point so the toe never slides or sinks.
        rear_pitch = 18.0 * _smoothstep(-0.15, 1.0, swing)
        toe_off_r = (self.rest_pos[B["toe_R"]] - self.rest_pos[B["ankle_RD"]]).astype(np.float64)
        sole_ball_off_r = np.array([toe_off_r[0], -ankle_r_y, toe_off_r[2]], dtype=np.float64)
        foot_r_flat = np.array([-1.55, ankle_r_y, -2.05], dtype=np.float64)
        R_r_flat = rot_y(foot_r_yaw)[:3, :3].astype(np.float64)
        R_r_tilt = euler_yxz(rx=rear_pitch, ry=foot_r_yaw, rz=0.0)[:3, :3].astype(np.float64)
        sole_ball_w = foot_r_flat + R_r_flat @ sole_ball_off_r
        foot_r_target = (sole_ball_w - R_r_tilt @ sole_ball_off_r).astype(np.float32)

        h_l, k_l, a_l = self._solve_2bone_leg_ik(
            hip_l_w, foot_l_target, u_rest_l, l_rest_l, lower_world_rot,
            foot_yaw_world=foot_l_yaw, foot_pitch_world=0.0,
        )
        h_r, k_r, a_r = self._solve_2bone_leg_ik(
            hip_r_w, foot_r_target, u_rest_r, l_rest_r, lower_world_rot,
            foot_yaw_world=foot_r_yaw, foot_pitch_world=rear_pitch,
        )

        rots[B["leg_LD"]] = h_l
        rots[B["knee_LD"]] = k_l
        rots[B["ankle_LD"]] = a_l
        rots[B["leg_RD"]] = h_r
        rots[B["knee_RD"]] = k_r
        rots[B["ankle_RD"]] = a_r
        if rear_pitch > 0.0:
            rots[B["toe_R"]] = rot_x(-rear_pitch * 0.70)

        # Athletic torso coil: slight arch back on windup, crisp forward bow into ground impact
        rots[B["upper1"]] = euler_yxz(rx=5.0 + 12.0 * swing, ry=-4.0 + 8.0 * swing, rz=-2.5 * swing)
        rots[B["upper2"]] = euler_yxz(rx=3.0 + 8.0 * swing, ry=-2.0 + 4.0 * swing)
        rots[B["upper3"]] = euler_yxz(rx=2.0 + 4.0 * swing, ry=-1.0 + 2.0 * swing)
        rots[B["neck"]] = euler_yxz(rx=-4.0 - 7.0 * swing, ry=-3.0 * swing)
        rots[B["head"]] = euler_yxz(rx=-6.0 - 10.0 * swing, ry=-6.0 * swing)

        # RIGHT ARM: Pure vertical overhead-to-ground chop cleanly along her right side (-X)
        rots[B["sh_R"]] = euler_yxz(rx=-4.0 + 12.0 * u, ry=-10.0 + 6.0 * u, rz=-12.0 + 14.0 * u)
        rots[B["arm_R"]] = euler_yxz(rx=-138.0 + 76.0 * u, ry=-12.0 - 2.0 * u, rz=32.0 + 5.0 * u)
        rots[B["elbow_R"]] = euler_yxz(rx=-36.0 + 28.0 * u, ry=0.0, rz=0.0)
        rots[B["wrist_R"]] = euler_yxz(rx=-18.0 + 66.0 * (u ** 1.7), ry=0.0, rz=-4.0)
        self._curl_fingers(rots, "R", 0.95)

        # LEFT ARM: natural counterbalance with neatly closed fist
        rots[B["sh_L"]] = euler_yxz(rx=4.0, ry=-8.0 + 16.0 * swing, rz=-4.0)
        rots[B["arm_L"]] = euler_yxz(rx=-4.0 + 34.0 * swing, ry=-10.0 + 14.0 * swing, rz=-28.0)
        rots[B["elbow_L"]] = euler_yxz(rx=-42.0 - 28.0 * max(0.0, swing), ry=-14.0, rz=-4.0)
        rots[B["wrist_L"]] = euler_yxz(rx=0.0, ry=0.0, rz=8.0)
        self._curl_fingers(rots, "L", 0.78)

        self._set_ears(rots, tilt_back=8.0 + 6.0 * max(0.0, swing))
        self._set_tail_mining(rots, t)
        self._set_hair_sway(rots, back_pitch=12.0 + 10.0 * max(0.0, swing), sway=-4.0 * swing)

        skin, world = self.compute_skin_matrices(rots, tr)

        # Lock handle grip rigidly in closed right fist & project pickaxe blade strictly into the vertical
        # Y-Z chop plane (zero roll/twist around the shaft so the steel spike always bites straight down!)
        raw_grip = world[B["wrist_R"]] @ trans(-0.42, -0.52, 0.24) @ rot_z(-38.0) @ rot_x(130.0)
        grip_pos = raw_grip[:3, 3]
        y_pick = raw_grip[:3, 1].copy()
        y_pick = y_pick / max(float(np.linalg.norm(y_pick)), 1e-6)

        plane_n = np.array([1.0, 0.0, 0.0], dtype=np.float32)
        z_pick = np.cross(plane_n, y_pick)
        z_pick = z_pick / max(float(np.linalg.norm(z_pick)), 1e-6)
        x_pick = np.cross(y_pick, z_pick)
        x_pick = x_pick / max(float(np.linalg.norm(x_pick)), 1e-6)

        scale = 0.84
        pick_m = np.eye(4, dtype=np.float32)
        pick_m[:3, 0] = x_pick * scale
        pick_m[:3, 1] = y_pick * scale
        pick_m[:3, 2] = z_pick * scale
        pick_m[:3, 3] = grip_pos + y_pick * (0.45 * scale)
        return skin, world, pick_m

    def pose_flying(self, t: float, with_gun: bool = False, height_offset: float = 4.2, twist_deg: float = 0.0) -> Tuple[np.ndarray, np.ndarray, Optional[np.ndarray]]:
        """Graceful hovering / Space Age Mech Armor flight pose."""
        B = self.B
        ang = 2.0 * math.pi * t
        hover = math.sin(ang)
        rots: Dict[int, np.ndarray] = {}
        tr: Dict[int, Tuple[float, float, float]] = {}

        tr[B["center"]] = (0.0, height_offset + 0.45 * hover, 0.0)
        tw = ((twist_deg + 180.0) % 360.0) - 180.0
        blade = -26.0 if with_gun else 0.0
        tw_b = tw + blade
        rots[B["lower"]] = euler_yxz(rx=14.0, ry=0.0)
        rots[B["upper1"]] = euler_yxz(rx=6.0, ry=tw_b * 0.45)
        rots[B["upper2"]] = euler_yxz(rx=2.0, ry=tw_b * 0.35)
        rots[B["upper3"]] = euler_yxz(rx=0.0, ry=tw_b * 0.20)
        if with_gun:
            rots[B["neck"]] = euler_yxz(rx=-4.0, ry=-blade * 0.35, rz=2.5)
            rots[B["head"]] = euler_yxz(rx=-10.0 - 2.0 * hover, ry=-blade * 0.65, rz=4.0)
        else:
            rots[B["head"]] = euler_yxz(rx=-16.0 - 2.0 * hover, ry=0.0)

        # Legs gently bent/dangling in mid-air (compensating PMX rest A-stance so legs hang straight & graceful)
        rots[B["leg_LD"]] = euler_yxz(rx=-14.0 + 4.0 * hover, rz=-2.0)
        rots[B["knee_LD"]] = euler_yxz(rx=34.0 + 6.0 * hover, rz=-3.4)
        rots[B["ankle_LD"]] = euler_yxz(rx=22.0, rz=2.8)

        rots[B["leg_RD"]] = euler_yxz(rx=10.0 - 4.0 * hover, rz=2.0)
        rots[B["knee_RD"]] = euler_yxz(rx=20.0 - 5.0 * hover, rz=3.4)
        rots[B["ankle_RD"]] = euler_yxz(rx=26.0, rz=-2.8)

        rifle_m: Optional[np.ndarray] = None
        if with_gun:
            rifle_m = self._solve_shouldered_gun(rots, tr, upper_yaw_deg=tw, recoil_bob=hover)
        else:
            rots[B["arm_L"]] = euler_yxz(rx=12.0, ry=-8.0, rz=-20.0 + 4.0 * hover)
            rots[B["elbow_L"]] = euler_yxz(rx=-10.0, ry=-16.0)
            rots[B["arm_R"]] = euler_yxz(rx=12.0, ry=8.0, rz=20.0 - 4.0 * hover)
            rots[B["elbow_R"]] = euler_yxz(rx=-10.0, ry=16.0)
            self._curl_fingers(rots, "L", 0.2)
            self._curl_fingers(rots, "R", 0.2)

        self._set_ears(rots, tilt_back=8.0 + 3.0 * hover)
        self._set_tail(
            rots,
            lift=26.0,
            wag=0.0,
            phase=ang,
            amp=15.5,
            lag=0.95,
            bounce_amp=4.5,
            bounce_phase=ang - 0.5,
            wave_lift=2.5,
        )
        self._set_hair_sway(rots, back_pitch=18.0 + 5.0 * hover, sway=3.0 * math.cos(ang))

        skin, world = self.compute_skin_matrices(rots, tr)
        return skin, world, rifle_m

    def _capture_pose_dicts(self, fn):
        cap = {}
        orig = self.compute_skin_matrices

        def _spy(rots, tr=None):
            cap["rots"] = dict(rots)
            cap["tr"] = dict(tr or {})
            return orig(rots, tr)

        self.compute_skin_matrices = _spy
        try:
            fn()
        finally:
            self.compute_skin_matrices = orig
        return cap["rots"], cap["tr"]

    def _blend_pose_dicts(
        self,
        ra: Dict[int, np.ndarray],
        ta: Dict[int, Tuple[float, float, float]],
        rb: Dict[int, np.ndarray],
        tb: Dict[int, Tuple[float, float, float]],
        alpha: float,
        h_alpha: Optional[float] = None,
        extra_cy: float = 0.0,
    ) -> Tuple[Dict[int, np.ndarray], Dict[int, Tuple[float, float, float]]]:
        if h_alpha is None:
            h_alpha = alpha
        eye = np.eye(4, dtype=np.float32)
        rots = {bi: slerp_mat4(ra.get(bi, eye), rb.get(bi, eye), alpha) for bi in (set(ra) | set(rb))}
        tr: Dict[int, Tuple[float, float, float]] = {}
        c_idx = self.B["center"]
        for bi in set(ta) | set(tb):
            va = ta.get(bi, (0.0, 0.0, 0.0))
            vb = tb.get(bi, (0.0, 0.0, 0.0))
            cy_a = h_alpha if bi == c_idx else alpha
            tr[bi] = (
                va[0] * (1.0 - alpha) + vb[0] * alpha,
                va[1] * (1.0 - cy_a) + vb[1] * cy_a + (extra_cy if bi == c_idx else 0.0),
                va[2] * (1.0 - alpha) + vb[2] * alpha,
            )
        return rots, tr

    def _ground_hybrid_dicts(self, t_run: float, run_weight: float = 0.48):
        """Balanced 50/50 hybrid between standing idle and running stride for seamless takeoff/landing."""
        ri, ti = self._capture_pose_dicts(lambda: self.pose_idle(0.0))
        rr, tr = self._capture_pose_dicts(lambda: self.pose_running(t_run))
        return self._blend_pose_dicts(ri, ti, rr, tr, run_weight)

    def pose_take_off(self, t: float) -> Tuple[np.ndarray, np.ndarray, Optional[np.ndarray]]:
        """Quaternion-SLERP morph from hybrid idle/run ground stance with knee-spring push-off into flight."""
        t_run = (0.20 + 0.30 * t) % 1.0
        rg, tg = self._ground_hybrid_dicts(t_run, run_weight=0.48)
        rf, tf = self._capture_pose_dicts(lambda: self.pose_flying(t, with_gun=False, height_offset=4.4))
        alpha = _smoothstep(0.04, 0.86, t)
        h_alpha = _smoothstep(0.10, 0.92, t)
        spring_dip = -0.35 * math.sin(math.pi * _smoothstep(0.0, 0.30, t))
        rots, tr = self._blend_pose_dicts(rg, tg, rf, tf, alpha, h_alpha=h_alpha, extra_cy=spring_dip)
        skin, world = self.compute_skin_matrices(rots, tr)
        return skin, world, None

    def pose_landing(self, t: float) -> Tuple[np.ndarray, np.ndarray, Optional[np.ndarray]]:
        """Quaternion-SLERP morph from flight into hybrid idle/run ground stance with soft knee absorption."""
        t_run = (0.05 + 0.30 * t) % 1.0
        rf, tf = self._capture_pose_dicts(lambda: self.pose_flying(t, with_gun=False, height_offset=4.4))
        rg, tg = self._ground_hybrid_dicts(t_run, run_weight=0.48)
        alpha = _smoothstep(0.08, 0.90, t)
        h_alpha = _smoothstep(0.04, 0.82, t)
        cushion = -0.38 * math.sin(math.pi * _smoothstep(0.58, 1.0, t))
        rots, tr = self._blend_pose_dicts(rf, tf, rg, tg, alpha, h_alpha=h_alpha, extra_cy=cushion)
        skin, world = self.compute_skin_matrices(rots, tr)
        return skin, world, None

    def pose_dead(self, variation: int = 0) -> Tuple[np.ndarray, np.ndarray, Optional[np.ndarray]]:
        """2 corpse variations: (0) peaceful NW-lying pose, (1) Family Guy meme death pose."""
        B = self.B
        rots: Dict[int, np.ndarray] = {}
        tr: Dict[int, Tuple[float, float, float]] = {}

        if variation == 0:
            # Original peaceful NW-facing lying-on-back pose (closed eyes Blink=1.0):
            # - Right elbow low near floor, right palm resting flat (palm-down) on stomach/belly
            # - Left arm resting flat on floor with palm facing UP
            tr[B["center"]] = (0.0, -8.3, 0.0)
            rots[B["center"]] = euler_yxz(rx=-88.0, ry=42.0, rz=12.0)
            rots[B["head"]] = euler_yxz(rx=10.0, ry=-20.0, rz=12.0)

            # LEFT arm: relaxed flat on floor (y ≈ 0.84..1.06), palm facing straight UP (nL ≈ [-0.06, +0.97, +0.22])
            rots[B["arm_L"]] = euler_yxz(rx=-24.0, ry=60.0, rz=-29.0)
            rots[B["elbow_L"]] = euler_yxz(rx=0.0, ry=15.0, rz=0.0)
            rots[B["wrist_L"]] = euler_yxz(rx=0.0, ry=0.0, rz=0.0)
            self._curl_fingers(rots, "L", 0.16)

            # RIGHT arm: elbow resting low near floor (y ≈ 0.82), right hand resting palm-DOWN on belly
            # (wrist_R y ≈ 2.74, fingertips y ≈ 2.84 over belly surf y ≈ 2.60, nR ≈ [+0.29, -0.95, +0.12])
            rots[B["arm_R"]] = euler_yxz(rx=4.0, ry=0.0, rz=18.0)
            rots[B["elbow_R"]] = euler_yxz(rx=-40.0, ry=80.0, rz=0.0)
            rots[B["wrist_R"]] = euler_yxz(rx=0.0, ry=30.0, rz=30.0)
            self._curl_fingers(rots, "R", 0.12)

            rots[B["leg_LD"]] = euler_yxz(rx=-10.0, rz=8.0)
            rots[B["knee_LD"]] = rot_x(24.0)
            rots[B["leg_RD"]] = euler_yxz(rx=-4.0, rz=-5.0)
            rots[B["knee_RD"]] = rot_x(12.0)
            self._set_tail(rots, lift=10.0, wag=30.0, phase=0.4, amp=10.0, wave_lift=0.0)
            self._set_ears(rots, tilt_back=18.0)
            self._set_hair_sway(rots, back_pitch=-10.0, sway=0.0)
        else:
            # Variation 1: iconic Family Guy death pose lying on RIGHT shoulder (roll=44°),
            # head turned completely away from camera (no face visible, dot_cam ≈ -0.94),
            # left arm folded behind back with open palm facing camera, right arm flat on floor palm-up,
            # right leg passing cleanly UNDERNEATH bent left leg, tail draped on floor clear of legs & arms.
            tr[B["center"]] = (0.0, -7.8, 0.0)
            rots[B["center"]] = rot_y(84.0) @ rot_x(88.0) @ rot_y(44.0)
            rots[B["lower"]] = euler_yxz(rx=6.0, ry=8.0, rz=4.0)
            rots[B["upper1"]] = euler_yxz(rx=4.0, ry=4.0, rz=-2.0)
            rots[B["upper2"]] = euler_yxz(rx=4.0, ry=4.0, rz=-2.0)
            rots[B["upper3"]] = euler_yxz(rx=2.0, ry=2.0, rz=-1.0)
            rots[B["head"]] = euler_yxz(rx=14.0, ry=0.0, rz=-4.0)

            # LEFT arm (top): exact pose edited by user via HoloControlRig IK
            # (elbow_L ≈ [2.56, 3.69, -1.21], wrist_L ≈ [1.64, 3.32, +1.13])
            rots[B["sh_L"]] = euler_yxz(rx=-6.0, ry=16.0, rz=8.0)
            rots[B["arm_L"]] = euler_yxz(rx=-13.11, ry=-18.34, rz=-27.53)
            rots[B["elbow_L"]] = euler_yxz(rx=-49.74, ry=-132.96, rz=-50.49)
            rots[B["wrist_L"]] = euler_yxz(rx=-41.27, ry=51.90, rz=-8.67)
            self._curl_fingers(rots, "L", 0.14)

            # RIGHT arm (floor shoulder y≈1.21): exact pose edited by user via HoloControlRig IK
            # (elbow_R ≈ [5.01, 1.27, 3.92], wrist_R ≈ [2.51, 0.97, 4.28], 3.37u clear of tail)
            rots[B["sh_R"]] = euler_yxz(rx=0.0, ry=-8.0, rz=-6.0)
            rots[B["arm_R"]] = euler_yxz(rx=33.17, ry=-43.64, rz=-38.24)
            rots[B["elbow_R"]] = euler_yxz(rx=-36.83, ry=57.62, rz=31.13)
            rots[B["wrist_R"]] = euler_yxz(rx=20.54, ry=-2.69, rz=-11.55)
            self._curl_fingers(rots, "R", 0.14)

            # LEFT leg (TOP): adapted via exact anatomical 2-bone IK to user's foot placement & orientation
            # (knee_LD ≈ [-2.68, 2.19, -3.68], ankle_LD ≈ [-4.76, 1.02, 0.38], pure single-axis knee hinge)
            rots[B["leg_LD"]] = euler_yxz(rx=-34.58, ry=67.45, rz=-28.29)
            rots[B["knee_LD"]] = euler_yxz(rx=102.43, ry=0.0, rz=0.0)
            rots[B["ankle_LD"]] = euler_yxz(rx=22.82, ry=10.91, rz=-2.59)

            # RIGHT leg (BOTTOM): extended flat on floor passing DIRECTLY UNDERNEATH left leg
            rots[B["leg_RD"]] = euler_yxz(rx=-28.0, ry=10.0, rz=0.0)
            rots[B["knee_RD"]] = euler_yxz(rx=16.0, ry=0.0, rz=4.0)
            rots[B["ankle_RD"]] = euler_yxz(rx=22.0, ry=-15.0, rz=0.0)

            # Tail draped naturally onto bottom-left floor (y ≈ 0.85..2.35), >2.5u clear of legs & >3.2u clear of R arm
            rots[B["tail1"]] = euler_yxz(rx=12.0, ry=24.0, rz=-14.0)
            rots[B["tail2"]] = euler_yxz(rx=4.0, ry=8.0, rz=-8.0)
            rots[B["tail3"]] = euler_yxz(rx=4.0, ry=6.0, rz=-6.0)
            rots[B["tail4"]] = euler_yxz(rx=0.0, ry=0.0, rz=0.0)
            self._set_ears(rots, tilt_back=22.0)
            # Positive back_pitch engages backpack tuck on T3/T4; negative sway drapes hair toward floor (-Y)
            self._set_hair_sway(rots, back_pitch=6.0, sway=-16.0)

        skin, world = self.compute_skin_matrices(rots, tr)
        return skin, world, None
