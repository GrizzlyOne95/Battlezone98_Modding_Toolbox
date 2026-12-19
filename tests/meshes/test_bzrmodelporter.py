"""BZRModelPorter is vendored unchanged and is the only legacy-model port backend."""

import hashlib
import json
import struct
import tempfile
import unittest
from pathlib import Path

from battlezone.meshes import legacy_port
from battlezone.meshes.legacy_port import PortSettings, port_file

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "tests" / "data" / "bzrmodelporter_manifest.json"


def make_geo(name, positions, faces):
    """``faces``: (corner vertex indices, corner uvs, plane normal, texture[, colour])."""
    out = struct.pack("<4si16siii", b"OEG.", 0, name.encode(), len(positions), len(faces), 0)
    out += b"".join(struct.pack("<3f", *p) for p in positions)
    out += b"".join(struct.pack("<3f", 0, 1, 0) for _ in positions)
    for index, face in enumerate(faces):
        corners, uvs, normal, texture = face[:4]
        colour = face[4] if len(face) > 4 else (10, 20, 30)
        out += struct.pack("<iiBBBffffi3s13sii", index, len(corners), *colour, *normal, 0.0, 0,
                           b"\x04\x01\x00", texture.encode(), -1, 0)
        out += b"".join(struct.pack("<iiff", v, v, *uv) for v, uv in zip(corners, uvs))
    return out


def top_quad(name, texture="tex00", size=1.0):
    """A square in the XZ plane; corners in the stock order (inward plane normal -Y)."""
    positions = [(0, 0, 0), (size, 0, 0), (size, 0, size), (0, 0, size)]
    uvs = [(0, 0), (1, 0), (1, 1), (0, 1)]
    return make_geo(name, positions, [([0, 1, 2, 3], uvs, (0, -1, 0), texture)])


def make_bwd(kind, name, records, bands, anim=b""):
    """``records``: (band, slot, name, matrix12, parent, class); ``anim``: an ANIM chunk (make_anim)."""
    count = max(slot for _, slot, *_ in records) + 1
    fmt = struct.Struct("<8s12f8s7fii" if kind == "vdf" else "<8s12f8s7fiii4f")
    table = bytearray(fmt.size * count * bands)
    for band, slot, part, matrix, parent, klass in records:
        extra = (0,) * 5 if kind == "sdf" else ()
        fields = (part.encode(), *matrix, parent.encode(), 0, 0, 0, 1, 1, 1, 1, klass, 0) + extra
        fmt.pack_into(table, (band * count + slot) * fmt.size, *fields)
    block = (b"VDFC" if kind == "vdf" else b"SDFC")
    size = 68 if kind == "vdf" else 78
    header = struct.pack("<4si4sii", b"BWD2", 8, b"REV\0", 12, 0)
    body = struct.pack("<4si", block, size) + name.encode().ljust(size - 8, b"\0")
    geo_tag = b"VGEO" if kind == "vdf" else b"SGEO"
    return (header + body + struct.pack("<4sii", geo_tag, 12 + len(table), count) + bytes(table) + anim
            + struct.pack("<4si", b"EXIT", 8))



class VendoredFilesTests(unittest.TestCase):
    def test_files_match_the_manifest(self):
        files = json.loads(MANIFEST.read_text())["files"]
        self.assertGreater(len(files), 20)
        for rel, digest in files.items():
            self.assertEqual(hashlib.sha256((ROOT / rel).read_bytes()).hexdigest(), digest,
                             f"{rel} was edited; BZRModelPorter must stay verbatim")

    def test_no_unlisted_vendored_files(self):
        files = set(json.loads(MANIFEST.read_text())["files"])
        found = {p.relative_to(ROOT).as_posix() for p in (ROOT / "battlezone/meshes/bzrmodelporter").rglob("*.py")}
        self.assertEqual(found, files & found)


class SettingsTests(unittest.TestCase):
    def test_defaults_add_no_flags(self):
        self.assertEqual(PortSettings().flags(), [])

    def test_flags_use_porter_names(self):
        flags = PortSettings(headlights=True, person=True, turret=False, skeletal_anims=True, scope_type="fixed",
                             no_pov_rots=True, flat_colors=True, bounds_mult=(1, 2, 3), only_once=True,
                             suffix="_x").flags()
        self.assertEqual(flags, ["--suffix", "_x", "--headlights", "--person", "True", "--turret", "False",
                                 "--skeletalanims", "True", "--scopetype", "FIXED", "--nopovrots", "--flatcolors",
                                 "--boundsmult", "1.0", "2.0", "3.0", "--onlyonce"])

    def test_cli_maps_old_spellings(self):
        args = legacy_port.build_parser().parse_args(
            ["a.vdf", "--no-pov-rotations", "--scope-type", "attached", "--animations", "yes", "--out", "x"])
        settings = legacy_port.settings_from_args(args)
        self.assertTrue(settings.no_pov_rots)
        self.assertEqual((settings.scope_type, settings.skeletal_anims), ("attached", True))
        self.assertEqual(args.out, "x")


class PortTests(unittest.TestCase):
    def test_geo_port_runs_the_porter(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp, "my src")
            src.mkdir()
            (src / "part.geo").write_bytes(top_quad("part"))
            run = port_file(src / "part.geo", Path(tmp, "out"))
            self.assertTrue(run.ok, run.log)
            self.assertTrue(Path(tmp, "out", "part.mesh").is_file())

    def test_missing_resources_are_taken_from_archives(self):
        from battlezone.archives.zfs import write_zfs
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp, "src")
            src.mkdir()
            record = ("hull", 0, "hull", IDENTITY_MATRIX, "WORLD", 0)
            model = make_bwd("vdf", "box", [(0, 0, *record[2:])], 28)
            (src / "box.vdf").write_bytes(model)
            zfs = Path(tmp, "stock.zfs")
            write_zfs(zfs, [("hull.geo", top_quad("hull"))])
            run = port_file(src / "box.vdf", Path(tmp, "out"), archives=[zfs])
            # The synthetic VDF is only complete enough for the toolbox's reader, so the porter itself may
            # reject it; what is under test is that the part came out of the archive.
            self.assertEqual(run.staged, ["hull.geo"])

    def test_bad_extension_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "x.txt").write_text("x")
            with self.assertRaises(ValueError):
                port_file(Path(tmp, "x.txt"), Path(tmp, "out"))


IDENTITY_MATRIX = (1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0)


if __name__ == "__main__":
    unittest.main()
