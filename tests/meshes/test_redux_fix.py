import struct

from battlezone.meshes import legacy
from battlezone.meshes.redux_fix import fix_bytes


def _vdf(parts):
    """A minimal VDF: ``parts`` is ``[(name, parent)]`` for band 0, other bands empty."""
    count = len(parts)
    records = b""
    for band in range(legacy.VDF_BANDS):
        for name, parent in parts:
            record = bytearray(legacy._VDF_RECORD.size)
            if band == 0:
                struct.pack_into("8s", record, 0, name.encode())
                struct.pack_into("8s", record, 56, parent.encode())
            records += bytes(record)
    head = legacy._BWD_HEADER.pack(b"BWD2", 8, b"REV\0", 12, 0)
    vdfc = legacy._SECTION.pack(b"VDFC", 68) + bytes(60)
    vgeo = legacy._SECTION.pack(b"VGEO", 12 + len(records)) + struct.pack("<i", count)
    return head + vdfc + vgeo + records + legacy._SECTION.pack(b"EXIT", 8)


def _parts(data):
    return [(p.name, p.parent) for p in legacy.read_vdf(data).parts]


def test_parents_are_cased_rooted_and_ordered():
    data = _vdf([("gun", "BODY"), ("body", "WORLD"), ("fin", "nothere")])
    fixed, log = fix_bytes(data, "vdf")
    assert _parts(fixed) == [("body", "WORLD"), ("gun", "body"), ("fin", "WORLD")]
    assert len(fixed) == len(data)
    assert len(log) == 3


def test_a_good_model_is_left_byte_identical():
    data = _vdf([("body", "WORLD"), ("gun", "body")])
    assert fix_bytes(data, "vdf") == (data, [])
