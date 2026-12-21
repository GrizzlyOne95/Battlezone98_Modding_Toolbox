"""Port Battlezone II (1.0 / BZCC) vehicle models to Battlezone 98 Redux.

Input is a BZ2 unit: its exterior ``.msh`` (``geometryName``), its cockpit
``.msh`` (``cockpitName``) and the ``.pic`` textures they use. Output is a
Battlezone 1 model (``.vdf`` + ``.geo`` parts + 32-bit ``.map`` textures) that
the vendored BZRModelPorter then turns into the Redux ``.mesh``,
``_cockpit.mesh``, ``.skeleton``, ``.material`` and ``_D.dds`` files.

No Blender: the ``.msh`` is read by :mod:`battlezone.meshes.bz2msh`, the
GEO/VDF are written with the porter's own serializers.

Mapping (BZ2 node -> BZ1 GEO suffix, class id). BZ1 GEO names are
``PPP`` (unit prefix) + tier digit + ``1`` + 3-char part::

    root mesh / main_body          bda   60 body
    turret, turret_y               tur   65 turret (yaw)
    recoil, turret_x               bga   60 gun assembly, child of the turret
    cockpit, glass                 coc   60 canopy
    left_fin / right_fin           lfn/rfn 68 fin
    flame_N                        flN   75 flame emitter
    hp_eyepoint                    pov   40 eyepoint
    hp_light_N                     liN   38 headlight
    hp_cannon_N, hp_gun_N          gcN   71 cannon (BZ1 has no machine-gun class)
    hp_rocket_N                    grN   72 rocket
    hp_mortar_N                    gmN   73 mortar
    hp_special_N                   gsN   74 special
    other meshes                   pNN   60 static part
    hp_com/emit/tap/..., untextured light cones: dropped (children kept)
    parts moved by the forward/neutral/reverse animations -> 67 nacelle

Tiers: 1 = exterior, 2 = cockpit (Redux builds ``<unit>_cockpit.mesh`` from
it), 3 = unused by Redux. BZ2's distance LODs (``l1``/``l2``) have no BZ1 slot
and are not ported. The BZ2 cockpit ``.msh`` is rooted at its eyepoint, so it
is placed by putting that root on the exterior ``hp_eyepoint``; its turret
parts (``recoil*``/``turret*``) ride on the exterior turret slots, the rest on
the body.

GEO names must be unique across everything the game loads, so prefixes come
from a :class:`PrefixRegistry` file kept with the pack (see its docstring).
"""

from __future__ import annotations

import copy
import io
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple, Union

import numpy as np

from battlezone.meshes.bz2msh import MshError, MshNode, read_msh

# (pattern, suffix template, class id). {n} = the node's own number, {c} a
# running cannon counter, {p} a running static-part counter.
NODE_RULES: Sequence[Tuple[str, str, int]] = (
    (r"main_body(_?\d+)?|bda", "bda", 60),
    (r"turret(_y)?(_\d+)?", "tur", 65),
    (r"recoil(_?\d+)?|turret_x(_\d+)?", "bga", 60),
    (r"cockpit|glass", "coc", 60),
    (r"left_fin", "lfn", 68),
    (r"right_fin", "rfn", 68),
    (r"flame_?(\d+)", "fl{n}", 75),
    (r"hp_eyepoint|eyepoint", "pov", 40),
    (r"hp_light_?(\d+)", "li{n}", 38),
    (r"hp_cannon_?(\d+)", "gc{c}", 71),
    (r"hp_gun_?(\d+)", "gc{c}", 71),
    (r"hp_rocket_?(\d+)", "gr{n}", 72),
    (r"hp_mortar_?(\d+)", "gm{n}", 73),
    (r"hp_special_?(\d+)", "gs{n}", 74),
)
DROP_NODES = re.compile(r"hp_(com|emit|tap|powerup|vehicle|snap|link|center|dummyroot)(_?\d+)?|dummyroot|"
                        r"(jnt|chn|eff|null|cnspos|resplane)[\d_]*|collision|terrain")
LIGHT_CONE = re.compile(r"lights?\d*")
HARDPOINT_CLASSES = {40, 38, 71, 72, 73, 74}
RENDER_CLASSES = {60, 65, 66, 67, 68}

# Stock avtank physics; BZ2 has no equivalent numbers.
DEFAULT_VDF = dict(entity_class=1, vehicle_size=2, mass=1750.0, cdm=1.0, drag_coeff=0.0008,
                   lod_dist_list=[5.0, 3.40282e38, 3.40282e38, 3.40282e38, 3.40282e38])
# Stock inner collision box insets, fraction of the outer box per side (BZ axes).
INNER_INSET = {"x": (0.198, 0.197), "y": (0.303, 0.197), "z": (0.256, 0.245)}

STOCK_PREFIX_FILE = Path(__file__).with_name("bz1_stock_geo_prefixes.txt")


class PortError(ValueError):
    pass


# ---------------------------------------------------------------------------
# GEO name prefixes
# ---------------------------------------------------------------------------

class PrefixRegistry:
    """Assigns each unit a 3-character GEO prefix that nothing else uses.

    A GEO is found by name alone, so two models with a part called
    ``ivt11bda`` overwrite each other in game. The registry is a JSON file
    (``{"ivtank": "ivt", "ivtug": "iv0", ...}``) kept with the asset pack, so
    names stay stable across re-runs and later additions. A new unit gets the
    first free candidate of: its own first three letters, then its first two
    letters plus each later letter of its name, then plus ``0-9a-z``, then
    ``i0a``... Taken means: in the registry, a stock Redux GEO prefix, or a
    prefix passed in ``reserved`` (for example the GEOs already in a mod).
    """

    def __init__(self, path: Union[str, Path, None] = None, reserved: Iterable[str] = ()):
        self.path = Path(path) if path else None
        self.units: Dict[str, str] = {}
        if self.path and self.path.is_file():
            self.units = {k.lower(): v.lower() for k, v in json.loads(self.path.read_text()).items()}
        self.reserved = {r.lower()[:3] for r in reserved}
        if STOCK_PREFIX_FILE.is_file():
            self.reserved |= {line.strip().lower() for line in STOCK_PREFIX_FILE.read_text().split() if line.strip()}

    def reserve_folder(self, folder: Union[str, Path]) -> int:
        """Reserve the prefixes of every ``.geo`` under ``folder`` (a mod to stay clear of)."""
        found = {p.stem.lower()[:3] for p in Path(folder).rglob("*.geo") if len(p.stem) >= 3}
        self.reserved |= found
        return len(found)

    def assign(self, unit: str, prefix: str) -> str:
        """Pin ``unit`` to a user-chosen prefix (must be 3 letters/digits and not stock)."""
        prefix = prefix.lower()
        if not re.fullmatch(r"[a-z0-9]{3}", prefix):
            raise PortError(f"GEO prefix must be 3 letters or digits: {prefix!r}")
        others = {p for u, p in self.units.items() if u != unit.lower()}
        if prefix in self.reserved or prefix in others:
            raise PortError(f"GEO prefix {prefix} is already used by stock or another unit")
        self.units[unit.lower()] = prefix
        return prefix

    def taken(self) -> set:
        return self.reserved | set(self.units.values())

    def prefix_for(self, unit: str) -> str:
        unit = unit.lower()
        if unit in self.units:
            return self.units[unit]
        taken = self.taken()
        stem = re.sub(r"[^a-z0-9]", "", unit) or "x"
        stem = (stem + "xx")[:max(2, len(stem))]
        candidates = [stem[:3]] + [stem[:2] + ch for ch in stem[2:]] + [stem[:2] + ch for ch in "0123456789abcdefghijklmnopqrstuvwxyz"]
        candidates += [stem[0] + a + b for a in "0123456789" for b in "0123456789abcdefghijklmnopqrstuvwxyz"]
        for cand in candidates:
            if len(cand) == 3 and cand not in taken:
                self.units[unit] = cand
                return cand
        raise PortError(f"no free GEO prefix for {unit}")

    def save(self) -> None:
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(dict(sorted(self.units.items())), indent=1) + "\n")


# ---------------------------------------------------------------------------
# Matrices (BZ row-vector convention: world = local @ parent_world)
# ---------------------------------------------------------------------------

def _mat(m) -> np.ndarray:
    out = np.eye(4)
    for row in range(4):
        out[row, :3] = m[row]
    return out


def _world(node: MshNode) -> np.ndarray:
    chain = []
    while node is not None:
        chain.append(_mat(node.matrix))
        node = node.parent
    out = np.eye(4)
    for m in chain:
        out = out @ m
    return out


def _apply(points: np.ndarray, m: np.ndarray) -> np.ndarray:
    return points @ m[:3, :3] + m[3, :3]


# ---------------------------------------------------------------------------
# Parts
# ---------------------------------------------------------------------------

@dataclass
class Part:
    suffix: str
    class_id: int
    world: np.ndarray                     # 4x4, vehicle space
    parent: Optional["Part"] = None
    source: str = ""
    positions: np.ndarray = field(default_factory=lambda: np.zeros((0, 3)))
    normals: np.ndarray = field(default_factory=lambda: np.zeros((0, 3)))
    uvs: np.ndarray = field(default_factory=lambda: np.zeros((0, 2)))
    triangles: List[Tuple[int, int, int, str]] = field(default_factory=list)   # (a, b, c, texture)
    cockpit: Optional["Part"] = None      # tier-2 geometry on the same slot

    def local(self) -> np.ndarray:
        return self.world if self.parent is None else self.world @ np.linalg.inv(self.parent.world)

    def add_mesh(self, node: MshNode, node_world: np.ndarray) -> None:
        """Append ``node``'s triangles, expressed in this part's frame."""
        if node.is_empty:
            return
        to_local = node_world @ np.linalg.inv(self.world)
        base = len(self.positions)
        pos = _apply(np.asarray(node.positions, dtype=float), to_local)
        nrm = np.asarray(node.normals, dtype=float) @ to_local[:3, :3]
        lengths = np.linalg.norm(nrm, axis=1, keepdims=True)
        nrm = np.divide(nrm, lengths, out=np.zeros_like(nrm), where=lengths > 1e-9)
        self.positions = np.vstack([self.positions, pos])
        self.normals = np.vstack([self.normals, nrm])
        self.uvs = np.vstack([self.uvs, np.asarray(node.uvs, dtype=float).reshape(-1, 2)])
        for group in node.groups:
            tex = Path(group.texture.replace("\\", "/")).stem.lower() if group.texture else ""
            for a, b, c in group.triangles:
                self.triangles.append((base + a, base + b, base + c, tex))


def _classify(name: str, counters: Dict[str, int]) -> Optional[Tuple[str, int]]:
    low = name.lower()
    for pattern, template, class_id in NODE_RULES:
        m = re.fullmatch(pattern, low)
        if m:
            num = next((g.strip("_") for g in m.groups() if g and g.strip("_").isdigit()), "1")
            suffix = template
            if "{c}" in suffix:
                counters["c"] = counters.get("c", 0) + 1
                suffix = suffix.replace("{c}", str(counters["c"]))
            return suffix.replace("{n}", str(int(num))), class_id
    return None


def _rule_rank(name: str) -> Tuple[int, int]:
    """(rule index, node number) so hp_gun_1 is numbered before hp_gun_2."""
    low = name.lower()
    digits = re.findall(r"\d+", low)
    number = int(digits[-1]) if digits else 0
    for i, (pattern, _t, _c) in enumerate(NODE_RULES):
        if re.fullmatch(pattern, low):
            return i, number
    return len(NODE_RULES), number


def _fit_suffix(suffix: str, used: set) -> str:
    """3-character suffix not yet used by this unit (fl10 -> f10, clashes -> x01...)."""
    if len(suffix) > 3:
        suffix = suffix[0] + suffix[-2:]
    if suffix not in used:
        return suffix
    head = suffix[:1]
    for i in range(1, 100):
        cand = f"{head}{i:02d}"
        if cand not in used:
            return cand
    raise PortError(f"too many parts named like {suffix}")


def build_exterior(root: MshNode, report: dict) -> List[Part]:
    parts: List[Part] = []
    used: set = set()
    counters: Dict[str, int] = {}
    by_node: Dict[int, Part] = {}
    # cannons before guns so hp_cannon_1 is gc1 (BZ1 fires gc1 first)
    nodes = [n for n in root.walk()]
    order = sorted(range(len(nodes)), key=lambda i: (nodes[i] is not root, _rule_rank(nodes[i].name), i))
    for i in order:
        node = nodes[i]
        low = node.name.lower()
        parent_part = None
        p = node.parent
        while p is not None and parent_part is None:
            parent_part = by_node.get(id(p))
            p = p.parent
        if node is root:
            target = ("bda", 60)
        elif DROP_NODES.fullmatch(low) or (LIGHT_CONE.fullmatch(low) and not any(g.texture for g in node.groups)):
            report["dropped"].append(node.name)
            continue
        else:
            target = _classify(node.name, counters)
            if target is None:
                if node.is_empty:
                    report["dropped"].append(node.name)
                    continue
                counters["p"] = counters.get("p", 0) + 1
                target = (f"p{counters['p']:02d}", 60)
        suffix, class_id = target
        suffix = _fit_suffix(suffix, used)
        used.add(suffix)
        if class_id in (65, 60) and suffix in ("tur", "bga") and parent_part is None:
            parent_part = parts[0] if parts else None
        part = Part(suffix, class_id, _world(node), parent_part, node.name)
        if class_id not in HARDPOINT_CLASSES:
            part.add_mesh(node, part.world)
        parts.append(part)
        by_node[id(node)] = part
    # Parents must come before children in the VDF.
    ordered: List[Part] = []
    def visit(part: Part) -> None:
        ordered.append(part)
        for child in parts:
            if child.parent is part:
                visit(child)
    for part in parts:
        if part.parent is None:
            visit(part)
    return ordered


def attach_cockpit(parts: List[Part], cockpit_root: MshNode, report: dict) -> None:
    """Put the BZ2 cockpit on tier 2 of the matching exterior slots."""
    pov = next((p for p in parts if p.class_id == 40), None)
    if pov is None:
        report["cockpit"] = "skipped: the exterior has no hp_eyepoint"
        return
    body = parts[0]
    turret_slots = {p.suffix: p for p in parts if p.suffix in ("bga", "tur")}
    eye_world = pov.world
    placed = []
    for node in cockpit_root.walk():
        if node.is_empty:
            continue
        # cockpit node -> vehicle space: chain up to (not including) the cockpit root, then the eye
        rel = np.eye(4)
        n = node
        while n is not None and n is not cockpit_root:
            rel = rel @ _mat(n.matrix)
            n = n.parent
        world = rel @ eye_world
        on_turret = any(re.match(r"(recoil|turret)", a.name.lower()) for a in _ancestry(node))
        slot = turret_slots.get("bga") or turret_slots.get("tur") if on_turret else body
        slot = slot or body
        if slot.cockpit is None:
            slot.cockpit = Part(slot.suffix, slot.class_id, slot.world, None, "cockpit")
        slot.cockpit.add_mesh(node, world)
        placed.append(f"{node.name}->{slot.suffix}")
    report["cockpit"] = {"eyepoint": [round(float(v), 3) for v in eye_world[3, :3]], "parts": placed}


def _ancestry(node: MshNode) -> List[MshNode]:
    out = []
    while node is not None:
        out.append(node)
        node = node.parent
    return out


# ---------------------------------------------------------------------------
# Writing GEO / VDF / MAP
# ---------------------------------------------------------------------------

def _marker(part: Part) -> None:
    """Small pyramid pointing +Z, like stock hardpoint GEOs (they are never drawn)."""
    s = 0.15
    part.positions = np.array([(-s, -s, 0), (s, -s, 0), (0, s, 0), (0, 0, 2 * s)], dtype=float)
    part.normals = part.positions / np.linalg.norm(part.positions, axis=1, keepdims=True)
    part.uvs = np.zeros((4, 2))
    part.triangles = [(0, 1, 2, ""), (0, 3, 1, ""), (1, 3, 2, ""), (2, 3, 0, "")]


def write_geo(path: Path, name: str, part: Part, texture_names: Dict[str, str]) -> None:
    from battlezone.meshes.bzrmodelporter.bz.bzgeo import Geo
    from battlezone.meshes.bzrmodelporter.bz.bzgeo_serializer import GeoSerializer
    from battlezone.meshes.bzrmodelporter.spacial import UV, Vector3

    geo = Geo()
    geo.name = name
    geo.vert_count = len(part.positions)
    geo.vertex_pos_buffer = np.asarray(part.positions, dtype="<f4").reshape(-1, 3)
    geo.vertex_normal_buffer = np.asarray(part.normals, dtype="<f4").reshape(-1, 3)
    for index, (a, b, c, tex) in enumerate(part.triangles):
        face = geo.create_face(index)
        pa, pb, pc = part.positions[a], part.positions[b], part.positions[c]
        normal = np.cross(pc - pa, pb - pa)       # BZ1 winding is the reverse of BZ2's
        length = float(np.linalg.norm(normal))
        normal = normal / length if length > 1e-12 else np.array([0.0, 1.0, 0.0])
        face.plane.surface_normal = Vector3(*map(float, normal))
        face.plane.distance = float(-np.dot(normal, pa))
        face.poly_area = length * 0.5
        face.texture_name = texture_names.get(tex, "")
        face.texture_type = 0
        for v in (a, c, b):
            u, t = part.uvs[v]
            face.create_face_node(vertex_index=int(v), vertex_normal_index=int(v), uv=UV(float(u), float(t)))
    with open(path, "wb") as stream:
        GeoSerializer(stream).write(geo)


def _bounds(points: np.ndarray):
    if len(points) == 0:
        return np.zeros(3), np.zeros(3), 0.0
    lo, hi = points.min(axis=0), points.max(axis=0)
    center = (lo + hi) / 2
    return center, (hi - lo) / 2, float(np.linalg.norm(points - center, axis=1).max())


def write_vdf(path: Path, unit: str, prefix: str, parts: List[Part], variant: str = "1") -> None:
    from battlezone.meshes.bzrmodelporter.bz.bzbwd2 import VDF, CollisionPlanes
    from battlezone.meshes.bzrmodelporter.bz.bzbwd2_serializer import VDFSerializer
    from battlezone.meshes.bzrmodelporter.spacial import Transform, Vector3

    vdf = VDF()
    vdf.name = unit[:15]
    for key, value in DEFAULT_VDF.items():
        setattr(vdf, key, list(value) if isinstance(value, list) else value)
    vdf.spcs_data = (0, 0, 0)

    def geo_name(tier: int, part: Part) -> str:
        return f"{prefix}{tier}{variant}{part.suffix}"

    def fill(obj, tier: int, part: Part, geometry: Part) -> None:
        local = part.local()
        obj.transform = Transform.from_rufp_xyz(*[float(v) for v in local[:4, :3].reshape(-1)])
        obj.parent = geo_name(tier, part.parent) if part.parent else "WORLD"
        center, half, radius = _bounds(geometry.positions)
        obj.center_pos = Vector3(*map(float, center))
        obj.half_size = Vector3(*map(float, half))
        obj.radius = radius
        obj.class_id = part.class_id
        obj.object_flags = 0

    for index, part in enumerate(parts):
        vdf.create_geo_object(0, 0, index, geo_name(1, part), "WORLD")
        fill(vdf.get_object(0, 0, index, raw=True), 1, part, part)
        if part.cockpit is not None:
            vdf.create_geo_object(1, 0, index, geo_name(2, part), "WORLD")
            fill(vdf.get_object(1, 0, index, raw=True), 2, part, part.cockpit)

    # Collision boxes from the visible exterior, in vehicle space.
    pts = [_apply(p.positions, p.world) for p in parts if p.class_id in RENDER_CLASSES and len(p.positions)]
    allpts = np.vstack(pts) if pts else np.zeros((1, 3))
    lo, hi = allpts.min(axis=0), allpts.max(axis=0)
    size = hi - lo
    inner_lo = [lo[i] + size[i] * INNER_INSET[a][0] for i, a in enumerate("xyz")]
    inner_hi = [hi[i] - size[i] * INNER_INSET[a][1] for i, a in enumerate("xyz")]
    colp = CollisionPlanes()
    colp.right, colp.left, colp.top, colp.bottom, colp.front, colp.back = (
        float(hi[0]), float(lo[0]), float(hi[1]), float(lo[1]), float(hi[2]), float(lo[2]))
    colp.right_middle, colp.left_middle = float(inner_hi[0]), float(inner_lo[0])
    colp.top_middle, colp.bottom_middle = float(inner_hi[1]), float(inner_lo[1])
    colp.front_middle, colp.back_middle = float(inner_hi[2]), float(inner_lo[2])
    vdf.collision_planes = colp
    for obj in vdf.all_geo_objects(raw=True):      # empty slots, as stock writes them
        if obj.name.lower() == "null":
            obj.parent = "NULL"
            obj.transform = Transform.from_rufp_xyz(*[0.0] * 12)
            obj.center_pos, obj.half_size, obj.radius = Vector3(), Vector3(), 0.0
            obj.class_id, obj.object_flags = 60, 0
    with open(path, "wb") as stream:
        VDFSerializer(stream).write(vdf)


def write_map_from_image(src: Path, dst: Path) -> Tuple[int, int]:
    """BZ2 texture (.pic, or anything Pillow reads) -> lossless ARGB8888 BZ1 ``.map``."""
    import struct as _struct
    data = src.read_bytes()
    if src.suffix.lower() == ".pic":
        from battlezone.images.softpic import decode
        width, height, mode, pixels = decode(data)
        rgba = np.frombuffer(pixels, dtype=np.uint8).reshape(height, width, len(mode))
        if mode == "RGB":
            rgba = np.dstack([rgba, np.full((height, width), 255, np.uint8)])
    else:
        from PIL import Image
        img = Image.open(io.BytesIO(data)).convert("RGBA")
        width, height = img.size
        rgba = np.asarray(img)
    bgra = np.ascontiguousarray(rgba[..., [2, 1, 0, 3]])
    dst.write_bytes(_struct.pack("<4H", width * 4, 3, height, 0) + bgra.tobytes())
    return width, height


# ---------------------------------------------------------------------------
# Throttle poses -> nacelles (class 67)
# ---------------------------------------------------------------------------
#
# BZ2 hover craft carry "forward"/"neutral"/"reverse" animation lists in
# their model .msh (the ODF picks one by throttle). Each is a short loop of
# rotation keys about a single hinge per node; the separate *sf/sn/sr.msh
# files are only single frames of them. A pose here is the loop's average
# rotation, since BZ1 cannot loop. BZ1 has no clips but pitches class-67
# GEOs every frame by ``pitchThrotNacelle * throttle`` about the GEO's own
# local x axis (HoverCraft::UpdateGimbals), with the sign flipped for parts
# whose local posit_x is negative. So each moving node becomes a nacelle
# whose frame is turned until its local x is the BZ2 hinge, with the axis
# direction chosen so the shared gain turns it the BZ2 way.

THROTTLE_POSES = ("forward", "neutral", "reverse")
POSE_MIN_DEG = 0.5


def _quat_rows(w: float, x: float, y: float, z: float) -> np.ndarray:
    """Matrix rows (right, up, front) of a BZ2 key quaternion."""
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                     [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                     [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])


def _loop_mean(keys, rest: np.ndarray) -> Optional[np.ndarray]:
    """Average rotation rows of a key loop (the repeated closing key counted once).
    Kind-2 keys are absolute local rotations, kind-3 keys turn the rest matrix
    ``rest`` in its own frame (identity keys on still nodes)."""
    kinds = {k.kind for k in keys} & {2, 3}
    if len(kinds) != 1:
        return None
    kind = kinds.pop()
    quats = [np.array(k.values[:4], dtype=float) for k in keys if k.kind == kind]
    if len(quats) > 1 and np.allclose(np.abs(np.dot(quats[0], quats[-1])), 1.0, atol=1e-4):
        quats = quats[:-1]
    if not quats:
        return None
    total = np.zeros(4)
    for q in quats:
        total += q if np.dot(q, quats[0]) >= 0 else -q
    n = np.linalg.norm(total)
    if n < 1e-9:
        return None
    rows = _quat_rows(*(total / n))
    return rows if kind == 2 else rows @ rest


def throttle_poses(model: MshNode) -> Optional[Dict[str, MshNode]]:
    """Copies of ``model`` posed at the loop-average of its forward / neutral /
    reverse animation lists; None when it lacks any of them."""
    if not all(model.animations.get(name) for name in THROTTLE_POSES):
        return None
    poses = {}
    for name in THROTTLE_POSES:
        pose = copy.deepcopy(model)
        for node in pose.walk():
            rows = _loop_mean(model.animations[name].get(node.name, ()), _mat(node.matrix)[:3, :3])
            if rows is not None:
                node.matrix = tuple(tuple(float(v) for v in r) for r in rows) + (tuple(node.matrix[3]),)
        poses[name] = pose
    return poses


def _rot(m) -> np.ndarray:
    r = _mat(m)[:3, :3]
    u, _s, vt = np.linalg.svd(r)          # strip scale / shear
    return u @ vt


def _axis_angle(r: np.ndarray) -> Tuple[np.ndarray, float]:
    """Axis and angle (radians) of a row-vector rotation ``v @ r``."""
    angle = float(np.arccos(np.clip((np.trace(r) - 1.0) / 2.0, -1.0, 1.0)))
    axis = np.array([r[1, 2] - r[2, 1], r[2, 0] - r[0, 2], r[0, 1] - r[1, 0]])
    n = np.linalg.norm(axis)
    return (axis / n if n > 1e-9 else np.array([1.0, 0.0, 0.0])), angle


def _about(axis: np.ndarray, angle: float) -> np.ndarray:
    """Row-vector rotation by ``angle`` about ``axis`` (matches :func:`_axis_angle`)."""
    x, y, z = axis
    c, s = np.cos(angle), np.sin(angle)
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return (np.eye(3) + s * k + (1 - c) * (k @ k)).T


def _frame_with_x(x: np.ndarray, like: np.ndarray) -> np.ndarray:
    """Orthonormal rows (x, y, z) with the given x, y as close to ``like``'s up as possible."""
    x = x / np.linalg.norm(x)
    up = like[1] - np.dot(like[1], x) * x
    if np.linalg.norm(up) < 1e-6:
        up = like[2] - np.dot(like[2], x) * x
    y = up / np.linalg.norm(up)
    return np.array([x, y, np.cross(x, y)])


def _moving(poses: Dict[str, MshNode]) -> Dict[str, Dict[str, MshNode]]:
    """Nodes (by lower-case name) present in every pose whose rotation differs between poses."""
    nodes = {name: {n.name.lower(): n for n in root.walk()} for name, root in poses.items()}
    out = {}
    for key in set.intersection(*(set(v) for v in nodes.values())):
        rots = [_rot(nodes[p][key].matrix) for p in THROTTLE_POSES]
        if any(_axis_angle(r @ rots[1].T)[1] >= np.radians(POSE_MIN_DEG) for r in rots):
            out[key] = {p: nodes[p][key] for p in THROTTLE_POSES}
    return out


def rest_at_neutral(model: MshNode, poses: Dict[str, MshNode]) -> None:
    """Give the model's moving nodes their neutral-pose rotation (BZ1 nacelles
    rest at zero throttle); geometry and offsets stay."""
    moving = _moving(poses)
    for node in model.walk():
        pose = moving.get(node.name.lower())
        if pose is not None:
            node.matrix = tuple(tuple(r) for r in pose["neutral"].matrix[:3]) + (tuple(node.matrix[3]),)


def rig_nacelles(parts: List[Part], poses: Dict[str, MshNode], report: dict) -> Optional[float]:
    """Turn every part that moves between the throttle poses into a class-67
    nacelle; return the shared ``pitchThrotNacelle`` gain (radians), or None.

    ``parts`` must be built after :func:`rest_at_neutral`, parents first.
    """
    moving = _moving(poses)
    hinges = []
    for part in parts:
        if part.class_id in HARDPOINT_CLASSES or part.parent is None or part.source.lower() not in moving:
            continue
        nodes = moving[part.source.lower()]
        base = _rot(nodes["neutral"].matrix)
        found = {p: _axis_angle(_rot(nodes[p].matrix) @ base.T) for p in ("forward", "reverse")}
        axis = max(found.values(), key=lambda f: f[1])[0]           # node frame
        signed = {p: a * (1.0 if np.dot(ax, axis) >= 0 else -1.0) for p, (ax, a) in found.items()}
        off_axis = max(abs(abs(np.dot(ax, axis)) - 1.0) for ax, a in found.values() if a > np.radians(POSE_MIN_DEG))
        gain = (signed["forward"] - signed["reverse"]) / 2.0        # per unit throttle
        if abs(gain) < np.radians(POSE_MIN_DEG):
            report["warnings"].append(f"{part.source}: same average pose at both throttle ends; left static")
            continue
        hinges.append((part, axis, gain, signed, off_axis))
    if not hinges:
        return None

    shared = float(np.median([abs(h[2]) for h in hinges]))
    has_flames = any(p.class_id == 75 for p in parts)
    rigged = []
    for part, axis, gain, signed, off_axis in hinges:
        old = part.world[:3, :3].copy()
        axis_world = axis @ old
        for flip in (1.0, -1.0):
            frame = _frame_with_x(flip * axis_world, old)
            world = part.world.copy()
            world[:3, :3] = frame
            local = world if part.parent is None else world @ np.linalg.inv(part.parent.world)
            side = 1.0 if local[3, 0] >= 0 else -1.0
            # BZ2 motion for +1 throttle, re-expressed in the new frame; it is a pitch about x.
            to_new = old @ frame.T
            q = to_new.T @ _about(axis, gain) @ to_new
            pitch = float(np.arctan2(q[1, 2], q[1, 1]))
            if pitch * side >= 0:
                break
        # geometry follows the new frame
        if len(part.positions):
            part.positions = part.positions @ to_new
            part.normals = part.normals @ to_new
        part.world = world
        part.class_id = 67
        rigged.append({"part": part.suffix, "from": part.source,
                       "forward_deg": round(float(np.degrees(signed["forward"])), 1),
                       "reverse_deg": round(float(np.degrees(signed["reverse"])), 1),
                       "ported_deg": round(float(np.degrees(np.sign(gain) * shared)), 1),
                       "hinge_vehicle": [round(float(v), 3) for v in axis_world],
                       "off_axis": round(float(off_axis), 3)})
        if off_axis > 0.05:
            report["warnings"].append(f"{part.source}: forward and reverse turn about different axes; "
                                      "ported about the larger one")
    report["nacelles"] = {"pitchThrotNacelle": round(shared, 4), "pitchSteerNacelle": 0.0, "parts": rigged}
    spread = [abs(h[2]) for h in hinges]
    if max(spread) > 1.5 * min(spread):
        report["warnings"].append(
            f"BZ1 has one nacelle gain per unit; parts swing {np.degrees(min(spread)):.0f}-"
            f"{np.degrees(max(spread)):.0f} deg per full throttle in BZ2, ported at {np.degrees(shared):.0f}")
    if not has_flames:
        report["warnings"].append("no flame GEOs: BZ1 then puts engine flames under every nacelle")
    return shared


# ---------------------------------------------------------------------------
# Unit lookup and the whole port
# ---------------------------------------------------------------------------

def _odf_value(text: str, key: str) -> Optional[str]:
    m = re.search(rf"^\s*{key}\s*=\s*\"?([^\"\s;]+)", text, re.IGNORECASE | re.MULTILINE)
    return m.group(1) if m else None


def find_unit_files(data_dir: Path, unit: str) -> Tuple[Path, Optional[Path]]:
    """``(exterior.msh, cockpit.msh or None)`` for a unit, from its ODF when present."""
    files = {p.name.lower(): p for p in data_dir.iterdir() if p.is_file()}
    exterior = cockpit = None
    odf = files.get(f"{unit.lower()}.odf")
    if odf is not None:
        text = odf.read_text(errors="replace")
        geom, cock = _odf_value(text, "geometryName"), _odf_value(text, "cockpitName")
        if geom:
            exterior = files.get(Path(geom).stem.lower() + ".msh")
        if cock:
            cockpit = files.get(Path(cock).stem.lower() + ".msh")
    exterior = exterior or files.get(f"{unit.lower()}00.msh") or files.get(f"{unit.lower()}.msh")
    cockpit = cockpit or files.get(f"{unit.lower()}_cockpit.msh")
    if exterior is None:
        raise PortError(f"{unit}: no {unit}00.msh in {data_dir}")
    return exterior, cockpit


def _texture_file(data_dir: Path, stem: str) -> Optional[Path]:
    for ext in (".pic", ".tga", ".png", ".bmp"):
        p = data_dir / f"{stem}{ext}"
        if p.is_file():
            return p
    return None


def port_unit(data_dir: Union[str, Path], unit: str, out_dir: Union[str, Path], *,
              registry: Optional[PrefixRegistry] = None, redux: bool = True,
              extra_search: Sequence[Union[str, Path]] = (), prefix: Optional[str] = None,
              variant: str = "1", animate: bool = True) -> dict:
    """Port one BZ2 unit into ``out_dir``; return a report dict.

    ``registry`` defaults to ``out_dir/bz2_geo_prefixes.json``. ``prefix``
    pins the unit's 3-character GEO prefix (else one is generated);
    ``variant`` is the 5th GEO name character (stock uses ``1``), a second way
    to keep a pack's names apart from another pack's. With ``redux`` the BZ1
    model is also run through BZRModelPorter for the Redux files. With
    ``animate`` the throttle animation lists become nacelles (:func:`rig_nacelles`);
    the gain to put in the ODF is in ``report["nacelles"]``.
    """
    data_dir, out_dir = Path(data_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    registry = registry or PrefixRegistry(out_dir / "bz2_geo_prefixes.json")
    unit = unit.lower()
    variant = (variant or "1").lower()
    if not re.fullmatch(r"[a-z0-9]", variant):
        raise PortError(f"GEO variant must be one letter or digit: {variant!r}")
    prefix = registry.assign(unit, prefix) if prefix else registry.prefix_for(unit)
    report: dict = {"unit": unit, "prefix": prefix, "dropped": [], "warnings": []}

    exterior_path, cockpit_path = find_unit_files(data_dir, unit)
    report["sources"] = [exterior_path.name] + ([cockpit_path.name] if cockpit_path else [])
    exterior = read_msh(exterior_path)
    poses = None
    if animate:
        poses = throttle_poses(exterior)
        if poses:
            rest_at_neutral(exterior, poses)
    parts = build_exterior(exterior, report)
    if poses:
        rig_nacelles(parts, poses, report)
    if cockpit_path is not None:
        try:
            attach_cockpit(parts, read_msh(cockpit_path), report)
        except MshError as exc:
            report["warnings"].append(f"cockpit {cockpit_path.name}: {exc}")
    else:
        report["warnings"].append("no cockpit .msh; Redux will build a default cockpit")

    # Textures: BZ1 face texture names are 12 characters at most.
    textures: Dict[str, str] = {}
    for part in parts + [p.cockpit for p in parts if p.cockpit]:
        for *_abc, tex in part.triangles:
            if tex and tex not in textures:
                textures[tex] = tex if len(tex) <= 12 else f"{prefix}t{len(textures):02d}"
    for stem, name in textures.items():
        src = _texture_file(data_dir, stem)
        if src is None:
            report["warnings"].append(f"texture {stem} not found; faces use flat colour")
            continue
        write_map_from_image(src, out_dir / f"{name}.map")

    names = []
    for part in parts:
        if part.class_id in HARDPOINT_CLASSES:
            _marker(part)
        write_geo(out_dir / f"{prefix}1{variant}{part.suffix}.geo", f"{prefix}1{variant}{part.suffix}", part, textures)
        names.append({"geo": f"{prefix}1{variant}{part.suffix}", "class": part.class_id, "from": part.source,
                      "parent": f"{prefix}1{variant}{part.parent.suffix}" if part.parent else None})
        if part.cockpit is not None:
            write_geo(out_dir / f"{prefix}2{variant}{part.suffix}.geo", f"{prefix}2{variant}{part.suffix}", part.cockpit, textures)
            names.append({"geo": f"{prefix}2{variant}{part.suffix}", "class": part.class_id, "from": "cockpit"})
    vdf_path = out_dir / f"{unit}.vdf"
    write_vdf(vdf_path, unit, prefix, parts, variant)
    report["parts"] = names
    report["hardpoints"] = {p.source.upper(): f"{prefix}1{variant}{p.suffix}" for p in parts
                            if p.source.lower().startswith("hp_")}
    registry.save()

    if redux:
        from battlezone.meshes.legacy_port import PortSettings, port_file
        # person=False: the porter otherwise guesses "pilot" from a second letter "s" (isdf scouts...)
        run = port_file(vdf_path, out_dir, PortSettings(person=False), search=[out_dir, *extra_search])
        report["redux_ok"] = run.ok
        report["redux_written"] = [p.name for p in run.written]
        report["warnings"] += list(run.warnings)
        if not run.ok:
            report["redux_log"] = run.log[-2000:]
    (out_dir / f"{unit}_port_report.json").write_text(json.dumps(report, indent=1) + "\n")
    return report


def main(argv: Optional[Sequence[str]] = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="bztoolbox meshes port-bz2",
                                 description="Port Battlezone II .msh vehicles to Battlezone 98 Redux (VDF/GEO/MAP + .mesh).")
    ap.add_argument("data_dir", help="BZ2 data folder with the .odf, .msh and .pic files")
    ap.add_argument("units", nargs="+", help="unit names (ODF base names), e.g. ivtank")
    ap.add_argument("--out", required=True, help="output folder (one sub-folder per unit)")
    ap.add_argument("--registry", help="GEO prefix registry JSON (default: <out>/bz2_geo_prefixes.json)")
    ap.add_argument("--reserve", nargs="*", default=(), help="extra 3-letter prefixes to avoid (e.g. a mod's GEOs)")
    ap.add_argument("--prefix", help="fixed 3-character GEO prefix (one unit only; default: generated)")
    ap.add_argument("--variant", default="1", help="5th GEO name character, e.g. 'b' to keep this pack apart (default 1)")
    ap.add_argument("--reserve-dir", action="append", default=[], help="avoid the prefixes of every .geo in this folder")
    ap.add_argument("--no-anim", action="store_true", help="ignore the forward/neutral/reverse throttle animations")
    ap.add_argument("--no-redux", action="store_true", help="only write the BZ1 VDF/GEO/MAP files")
    args = ap.parse_args(argv)
    if args.prefix and len(args.units) > 1:
        ap.error("--prefix applies to a single unit")
    out = Path(args.out)
    registry = PrefixRegistry(args.registry or out / "bz2_geo_prefixes.json", args.reserve)
    for folder in args.reserve_dir:
        registry.reserve_folder(folder)
    failed = 0
    for unit in args.units:
        try:
            r = port_unit(args.data_dir, unit, out / unit.lower(), registry=registry, redux=not args.no_redux,
                          prefix=args.prefix, variant=args.variant, animate=not args.no_anim)
        except (PortError, MshError, OSError) as exc:
            print(f"{unit}: FAILED {exc}")
            failed += 1
            continue
        state = "ok" if r.get("redux_ok", True) else "Redux port FAILED"
        print(f"{unit}: {state}, prefix {r['prefix']}, {len(r['parts'])} GEOs, dropped {len(r['dropped'])}"
              + (f", {len(r['nacelles']['parts'])} nacelles, pitchThrotNacelle = {r['nacelles']['pitchThrotNacelle']}"
                 if r.get("nacelles") else "")
              + "".join(f"\n  warning: {w}" for w in r["warnings"]))
        registry.save()
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
