"""Read Battlezone II ``.msh`` models (static meshes, the common layout).

Written for the toolbox from the file layout; it shares no code with the
io_scene_bz2msh Blender add-on. Only what a BZ1/Redux port needs is kept:
the node tree (name, local matrix, vertices, triangles, texture per group)
and the named animation lists (``root.animations``). Skinned payloads are not
decoded; such files raise ``MshError``.

Layout (little endian)::

    header   "MSH\\0"-style 4 bytes, version u32, block count u32, 32 pad bytes
    block    key u32, size u32, name (u16 len + bytes incl. NUL),
             sphere (radius f32, matrix 16 f32, w/h/b f32),
             header (dummy f32, scale f32, 5 u32 flags),
             block tables (counted arrays, skipped here), ending with
             animation lists: name, 12 header bytes, n base keys,
             then per animated node: node index u32 (walk order), f32,
             n keys (time f32, kind u32, 7 f32; kind 2 = rotation w x y z,
             kind 3 = the same, relative to the node's rest matrix)
             root mesh, then CHILD / SIBLING / END markers, EOF
    mesh     name, state u32, single-geom u32, render flags u32,
             matrix 16 f32 (right, up, front, posit rows; local to the parent),
             colours (n, 4 bytes each), planes (n, 16 bytes),
             vertices (n, pos3 norm3 uv2 f32), groups (n, VertGroup),
             indices (n, u16; local to each group's vertex range)
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple, Union

MSH_END_OF_OPTIONALS = 0x9709513F
MSH_MATERIAL = 0x9709513E
MSH_TEXTURE = 0x7951FC0B
MSH_CHILD = 0xF74C51EE
MSH_SIBLING = 0xB8990880
MSH_END = 0xA93EB864
MSH_EOF = 0xE3BB47F1
MSH_SKINNED_SECTION = 0xF18F2BDE

Matrix = Tuple[Tuple[float, float, float], Tuple[float, float, float],
               Tuple[float, float, float], Tuple[float, float, float]]


class MshError(ValueError):
    pass


@dataclass
class MshGroup:
    texture: str            # texture file name as stored ("ivtank00.pic"), "" when untextured
    diffuse: Tuple[float, float, float, float]
    triangles: List[Tuple[int, int, int]]   # indices into MshNode.positions


@dataclass
class MshKey:
    time: float
    kind: int                               # 2 = rotation, 3 = rotation relative to rest; values[:4] = w, x, y, z
    values: Tuple[float, ...]               # 7 floats


@dataclass
class MshNode:
    name: str
    matrix: Matrix
    positions: List[Tuple[float, float, float]] = field(default_factory=list)
    normals: List[Tuple[float, float, float]] = field(default_factory=list)
    uvs: List[Tuple[float, float]] = field(default_factory=list)
    groups: List[MshGroup] = field(default_factory=list)
    children: List["MshNode"] = field(default_factory=list)
    parent: Optional["MshNode"] = None
    # root only: animation name -> node name -> keys
    animations: Dict[str, Dict[str, List[MshKey]]] = field(default_factory=dict)

    def walk(self) -> Iterator["MshNode"]:
        yield self
        for child in self.children:
            yield from child.walk()

    @property
    def is_empty(self) -> bool:
        return not any(g.triangles for g in self.groups)


class _Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def take(self, fmt: str):
        size = struct.calcsize(fmt)
        if self.pos + size > len(self.data):
            raise MshError(f"truncated at byte {self.pos}")
        values = struct.unpack_from(fmt, self.data, self.pos)
        self.pos += size
        return values

    def u32(self) -> int:
        return self.take("<I")[0]

    def peek_u32(self) -> int:
        if self.pos + 4 > len(self.data):
            raise MshError(f"truncated at byte {self.pos}")
        return struct.unpack_from("<I", self.data, self.pos)[0]

    def skip(self, n: int) -> None:
        if self.pos + n > len(self.data):
            raise MshError(f"truncated at byte {self.pos}")
        self.pos += n

    def name(self) -> str:
        (length,) = self.take("<H")
        raw = self.data[self.pos:self.pos + length]
        self.skip(length)
        return raw.split(b"\0", 1)[0].decode("ascii", "replace")

    def matrix(self) -> Matrix:
        m = self.take("<16f")
        return (m[0:3], m[4:7], m[8:11], m[12:15])

    def optionals(self) -> Tuple[str, Tuple[float, float, float, float]]:
        texture, diffuse = "", (1.0, 1.0, 1.0, 1.0)
        if self.peek_u32() == MSH_MATERIAL:
            self.skip(4)
            self.name()
            diffuse = self.take("<4f")
            self.skip(16 + 4 + 16 + 16)   # specular, power, emissive, ambient
        if self.peek_u32() == MSH_TEXTURE:
            self.skip(4)
            texture = self.name()
            self.skip(8)                  # texture type, mip count
        if self.peek_u32() == MSH_END_OF_OPTIONALS:
            self.skip(4)
        return texture, diffuse


def _read_mesh(r: _Reader) -> MshNode:
    name = r.name()
    if not name:
        raise MshError(f"empty mesh name at byte {r.pos}")
    r.skip(12)                            # state index, single geometry, render flags
    node = MshNode(name, r.matrix())
    r.skip(4 * r.u32())                   # vertex colours
    r.skip(16 * r.u32())                  # planes
    count = r.u32()
    verts = r.take(f"<{8 * count}f") if count else ()
    for i in range(count):
        v = verts[8 * i:8 * i + 8]
        node.positions.append(v[0:3])
        node.normals.append(v[3:6])
        node.uvs.append(v[6:8])
    groups = []
    for _ in range(r.u32()):
        _state, vert_count, index_count, _plane = r.take("<4I")
        texture, diffuse = r.optionals()
        groups.append((vert_count, index_count, texture, diffuse))
    count = r.u32()
    indices = r.take(f"<{count}H") if count else ()
    vstart = istart = 0
    for vert_count, index_count, texture, diffuse in groups:
        tris = []
        for i in range(istart, min(istart + index_count, len(indices)) - 2, 3):
            tri = (vstart + indices[i], vstart + indices[i + 1], vstart + indices[i + 2])
            if max(tri) < len(node.positions):
                tris.append(tri)
        node.groups.append(MshGroup(texture, diffuse, tris))
        vstart += vert_count
        istart += index_count
    return node


def _skip_block_tables(r: _Reader) -> List[Tuple[str, Dict[int, List[MshKey]]]]:
    r.skip(4 + 64 + 12)                   # sphere
    r.skip(8 + 20)                        # msh header
    r.skip(12 * r.u32())                  # vertices
    r.skip(12 * r.u32())                  # vertex normals
    r.skip(8 * r.u32())                   # uvs
    r.skip(4 * r.u32())                   # colours
    r.skip(20 * r.u32())                  # faces
    for _ in range(r.u32()):              # bucky descriptions
        r.skip(12)
        r.optionals()
    for _ in range(r.u32()):              # vertex -> state weights
        r.skip(6 * r.u32())
    for _ in range(r.u32()):              # vertex groups
        r.skip(16)
        r.optionals()
    r.skip(2 * r.u32())                   # indices
    r.skip(16 * r.u32())                  # planes
    r.skip(64 * r.u32())                  # state matrices
    r.skip(36 * r.u32())                  # anim keys
    lists = []
    for _ in range(r.u32()):              # animation lists
        name = r.name()
        r.skip(12)
        r.skip(36 * r.u32())              # base key per node
        states: Dict[int, List[MshKey]] = {}
        for _a in range(r.u32()):
            index, _length = r.take("<If")
            keys = []
            for _k in range(r.u32()):
                time, kind = r.take("<fI")
                keys.append(MshKey(time, kind, r.take("<7f")))
            states[index] = keys
        lists.append((name, states))
    return lists


def read_msh(source: Union[str, Path, bytes]) -> MshNode:
    """Return the root node of the first block of a BZ2 ``.msh``."""
    data = source if isinstance(source, (bytes, bytearray)) else Path(source).read_bytes()
    r = _Reader(bytes(data))
    r.skip(4)                             # file type
    _version, block_count = r.take("<II")
    r.skip(32)
    if block_count < 1:
        raise MshError("no blocks")
    _key, size = r.take("<II")
    block_end = min(len(r.data), r.pos - 8 + size) if size else len(r.data)
    r.name()
    lists = _skip_block_tables(r)
    if r.peek_u32() == MSH_SKINNED_SECTION:
        raise MshError("skinned meshes are not supported")
    root = _read_mesh(r)
    stack, just_opened = [root], True
    while r.pos + 4 <= block_end:
        word = r.u32()
        if word == 0:
            continue
        if word in (MSH_CHILD, MSH_SIBLING):
            if word == MSH_SIBLING and just_opened and len(stack) > 1:
                stack.pop()
            parent = stack[-1]
            node = _read_mesh(r)
            node.parent = parent
            parent.children.append(node)
            stack.append(node)
            just_opened = True
        elif word == MSH_END:
            if len(stack) > 1:
                stack.pop()
            just_opened = False
        elif word == MSH_EOF:
            break
        else:
            raise MshError(f"unknown block 0x{word:08X} at byte {r.pos - 4}")
    nodes = list(root.walk())
    for name, states in lists:
        root.animations[name.lower()] = {nodes[i].name: keys for i, keys in states.items() if i < len(nodes)}
    return root
