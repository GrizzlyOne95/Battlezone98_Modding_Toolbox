"""Make a Battlezone 1.5 VDF/SDF loadable by Redux, changing only what Redux rejects.

Redux aborts on parts that 1.5 accepted (``Can't find parent x for object y``). Three rules, each a
record-level edit of the part table (band 0 is the only band whose parents must resolve):

1. parent names match case-sensitively -> the parent field takes the part's exact case;
2. a parent must exist                 -> a dangling parent becomes ``WORLD``;
3. a parent must precede its children  -> the band's records are reordered (stable).

Everything else, ``ANIM`` included, refers to parts by name and is left untouched.
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Tuple, Union

from battlezone.meshes import legacy

_PARENT = 56                                   # after the 8-byte name and 12 floats
_ROOT = ("", "world", "null")


def _name(field: bytes) -> str:
    return field[:8].split(b"\0")[0].decode("latin-1").lower()


def fix_bytes(data: bytes, kind: str) -> Tuple[bytes, List[str]]:
    """``(fixed data, one line per change)`` for a ``"vdf"`` or ``"sdf"``."""
    vdf = kind == "vdf"
    model = (legacy.read_vdf if vdf else legacy.read_sdf)(data)
    size = (legacy._VDF_RECORD if vdf else legacy._SDF_RECORD).size
    bands = legacy.VDF_BANDS if vdf else legacy.SDF_BANDS
    count = model.geocount
    first = data.index(b"VGEO" if vdf else b"SGEO") + 12
    out, log = bytearray(data), []

    for band in range(bands):
        start = first + band * count * size
        records = [data[start + i * size:start + (i + 1) * size] for i in range(count)]
        names = {_name(r) for r in records if _name(r)}
        if band == 0:
            exact = {}
            for record in records:
                raw = record[:8].split(b"\0")[0]
                exact.setdefault(raw.lower(), raw)
            for i, record in enumerate(records):
                if not _name(record):
                    continue
                raw = record[_PARENT:_PARENT + 8].split(b"\0")[0]
                parent = _name(record[_PARENT:_PARENT + 8])
                if parent in _ROOT:
                    continue
                want = exact.get(raw.lower()) if parent in names else b"WORLD"
                if want != raw:
                    records[i] = record[:_PARENT] + want.ljust(8, b"\0") + record[_PARENT + 8:]
                    log.append(f"band 0 {_name(record)}: parent {raw.decode('latin-1')} -> "
                               f"{want.decode('latin-1')}")
        order, placed, pending = [], set(), list(range(count))
        while pending:                         # earliest record whose parent is already placed
            for i in pending:
                parent = _name(records[i][_PARENT:_PARENT + 8])
                if not _name(records[i]) or parent in _ROOT or parent in placed or parent not in names:
                    break
            else:
                i = pending[0]                 # a cycle: keep file order
            pending.remove(i)
            order.append(i)
            placed.add(_name(records[i]))
        if order != list(range(count)):
            log.append(f"band {band}: parts reordered so parents come first")
        out[start:start + count * size] = b"".join(records[i] for i in order)
    return bytes(out), log


def fix_file(path: Union[str, Path], out_dir: Union[str, Path, None] = None) -> List[str]:
    """Report the changes ``path`` needs; with ``out_dir`` also write the fixed copy there."""
    path = Path(path)
    kind = path.suffix.lower().lstrip(".")
    if kind not in ("vdf", "sdf"):
        raise ValueError(f"{path.name}: not a .vdf or .sdf")
    data, log = fix_bytes(path.read_bytes(), kind)
    if out_dir is not None:
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        (Path(out_dir) / path.name).write_bytes(data)
    return log
