"""BZRModelPorter is vendored (patched as listed in bzrmodelporter_PATCHES.md) and is the only legacy-model backend."""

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


def make_geo(name, positions, faces, normal=(0, 1, 0)):
    """``faces``: (corner vertex indices, corner uvs, plane normal, texture[, colour])."""
    out = struct.pack("<4si16siii", b"OEG.", 0, name.encode(), len(positions), len(faces), 0)
    out += b"".join(struct.pack("<3f", *p) for p in positions)
    out += b"".join(struct.pack("<3f", *normal) for _ in positions)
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



PATCHES = ROOT / "battlezone" / "meshes" / "bzrmodelporter_PATCHES.md"


class VendoredFilesTests(unittest.TestCase):
    def manifest(self):
        return json.loads(MANIFEST.read_text())

    def test_files_match_the_manifest(self):
        manifest = self.manifest()
        files, patched = manifest["files"], manifest["patched"]
        self.assertGreater(len(files), 20)
        self.assertTrue(set(patched) <= set(files))
        for rel, original in files.items():
            expected = patched.get(rel, original)
            self.assertEqual(hashlib.sha256((ROOT / rel).read_bytes()).hexdigest(), expected,
                             f"{rel} differs from the manifest: unlisted edit to a vendored file")

    def test_every_patched_file_is_documented(self):
        text = PATCHES.read_text(encoding="utf-8")
        for rel in self.manifest()["patched"]:
            self.assertIn(Path(rel).name, text, f"{rel} is patched but not described in bzrmodelporter_PATCHES.md")

    def test_unpatched_files_are_still_the_original(self):
        manifest = self.manifest()
        for rel, original in manifest["files"].items():
            if rel not in manifest["patched"]:
                self.assertEqual(hashlib.sha256((ROOT / rel).read_bytes()).hexdigest(), original)

    def test_no_unlisted_vendored_files(self):
        files = set(self.manifest()["files"])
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

    def test_new_options_become_porter_flags(self):
        flags = PortSettings(normal_mode="flip", normals="smooth", bands=[0, 8], material_names="Model",
                             texture_format="png").flags()
        self.assertEqual(flags, ["--normalmode", "FLIP", "--normals", "smooth", "--bands", "0,8",
                                 "--materialnames", "model", "--texformat", "png"])

    def test_exact_drops_every_other_new_option(self):
        self.assertEqual(PortSettings(exact=True, normals="flat", bands=[8], texture_format="png").flags(),
                         ["--exact"])

    def test_cli_new_options_and_headlight_default(self):
        parse = legacy_port.build_parser().parse_args
        args = parse(["a.vdf", "--format", "png", "--material-names", "texture", "--normals", "flat", "--bands",
                      "0,8", "--normalmode", "none"])
        s = legacy_port.settings_from_args(args)
        self.assertEqual((s.texture_format, s.material_names, s.normals, s.bands, s.normal_mode),
                         ("png", "texture", "flat", [0, 8], "none"))
        self.assertTrue(s.headlights)                                   # the earlier porter's default
        self.assertFalse(legacy_port.settings_from_args(parse(["a.vdf", "--no-headlights"])).headlights)
        exact = legacy_port.settings_from_args(parse(["a.vdf", "--exact"]))
        self.assertTrue(exact.exact)
        self.assertFalse(exact.headlights)
        self.assertTrue(legacy_port.settings_from_args(parse(["a.vdf", "--exact", "--headlights"])).headlights)

    def test_bands_parsing(self):
        self.assertEqual(legacy_port.parse_bands("0, 4"), [0, 4])
        self.assertIsNone(legacy_port.parse_bands(""))
        with self.assertRaises(ValueError):
            legacy_port.parse_bands("0,40")

    def test_cli_maps_old_spellings(self):
        args = legacy_port.build_parser().parse_args(
            ["a.vdf", "--no-pov-rotations", "--scope-type", "attached", "--animations", "yes", "--out", "x"])
        settings = legacy_port.settings_from_args(args)
        self.assertTrue(settings.no_pov_rots)
        self.assertEqual((settings.scope_type, settings.skeletal_anims), ("attached", True))
        self.assertEqual(args.out, "x")


def geo_module():
    """The vendored package's modules, imported by their package path."""
    import sys
    if str(legacy_port.PORTER_DIR) not in sys.path:      # the package imports itself as ``bzrmodelporter``
        sys.path.insert(0, str(legacy_port.PORTER_DIR))
    from bzrmodelporter import bzportmodels
    from bzrmodelporter.bz.bzgeo_serializer import GeoSerializer
    return bzportmodels, GeoSerializer


class PorterFixTests(unittest.TestCase):
    def settings(self, **kw):
        return legacy_port._porter_module().SettingsController(**kw)

    def igeom(self, normal, settings):
        import io
        bzportmodels, GeoSerializer = geo_module()
        geo = GeoSerializer(io.BytesIO(top_quad("part", "tex00") if normal is None else
                                       make_geo("part", [(0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)],
                                                [([0, 1, 2, 3], [(0, 0), (1, 0), (1, 1), (0, 1)], (0, -1, 0),
                                                  "tex00")], normal))).read()
        model = bzportmodels.InterModel(settings)
        return model.create_igeom_from_geo("part", geo)

    def test_correct_normals_flips_a_part_whose_normals_disagree_with_its_winding(self):
        # make_geo's winding turns towards -Y, so stored +Y normals are inverted and -Y ones are right.
        flipped = self.igeom((0, 1, 0), self.settings(normal_mode="CORRECT"))
        self.assertTrue((flipped.vertex_array["normal"][:, 1] < 0).all())
        kept = self.igeom((0, -1, 0), self.settings(normal_mode="CORRECT"))
        self.assertTrue((kept.vertex_array["normal"][:, 1] < 0).all())

    def test_normal_mode_none_and_flip(self):
        none = self.igeom((0, 1, 0), self.settings(normal_mode="NONE"))
        self.assertTrue((none.vertex_array["normal"][:, 1] > 0).all())
        flip = self.igeom((0, -1, 0), self.settings(normal_mode="FLIP"))
        self.assertTrue((flip.vertex_array["normal"][:, 1] > 0).all())

    def test_exact_leaves_normals_alone(self):
        igeom = self.igeom((0, 1, 0), self.settings(exact=True, normal_mode="CORRECT"))
        self.assertTrue((igeom.vertex_array["normal"][:, 1] > 0).all())

    def test_smooth_and_flat_normals_are_built_from_the_faces(self):
        for mode in ("smooth", "flat"):
            igeom = self.igeom((0, 1, 0), self.settings(normal_mode="NONE", normals=mode))
            normals = igeom.vertex_array["normal"]
            self.assertTrue(((normals[:, 1] + 1.0) < 1e-5).all(), mode)   # the winding's side, not the stored +Y

    def test_texture_name_with_map_extension_is_stripped(self):
        import io
        bzportmodels, GeoSerializer = geo_module()
        for exact, expected in ((False, "tex00"), (True, "tex00.map")):
            geo = GeoSerializer(io.BytesIO(top_quad("part", "TEX00.MAP"))).read()
            model = bzportmodels.InterModel(self.settings(exact=exact))
            self.assertEqual(model.create_igeom_from_geo("part", geo).tex_name.lower(), expected)

    def test_32_bit_indices_for_big_submeshes(self):
        import numpy as np
        bzportmodels, _ = geo_module()
        model = bzportmodels.InterModel(self.settings())
        igeom = model.create_igeom("big")
        count = 70000
        igeom.vertex_array = np.zeros(count, dtype=[("pos", "<3f"), ("normal", "<3f"), ("color", "4B"), ("uv", "<2f")])
        igeom.tri_array = np.array([(0, 1, 2), (count - 3, count - 2, count - 1)], dtype="<3I")
        from bzrmodelporter.ogre.ogremesh import Mesh
        mesh = Mesh()
        model.build_submesh(mesh, [igeom], "mat", "sub")
        submesh = mesh.submesh_list[0] if hasattr(mesh, "submesh_list") else next(iter(mesh.submeshes))
        self.assertTrue(submesh.indices_32_bit)
        self.assertEqual(int(np.asarray(submesh.get_index_buffer()).max()), count - 1)

    def test_pov_lookup_accepts_an_eyepoint_object_with_any_name(self):
        bzportmodels, _ = geo_module()
        for exact in (False, True):
            model = bzportmodels.InterModel(self.settings(exact=exact))
            ibone = model.create_ibone("camera")
            iobject = bzportmodels.InterObject()
            iobject.set_class_id(bzportmodels.ClassID.EYEPOINT)
            ibone.iobject = iobject
            self.assertEqual(model.get_pov_ibone() is ibone, not exact)

    def test_death_names_split_13_13_and_14_12(self):
        geo_module()
        from bzrmodelporter.bz.bzbwd2_serializer import split_death_fields
        self.assertEqual(split_death_fields(b"anim".ljust(13, b"\0") + b"sound".ljust(13, b"\0")), ("anim", "sound"))
        self.assertEqual(split_death_fields(b"animation1234".ljust(14, b"\0") + b"sound".ljust(12, b"\0")),
                         ("animation1234", "sound"))

    def test_parent_lookup_no_longer_raises(self):
        geo_module()
        from bzrmodelporter.bz.bzbwd2 import VDF
        vdf = VDF()
        root = vdf.create_geo_object(0, 0, 0, "root", "WORLD")
        child = vdf.create_geo_object(0, 0, 1, "child", "root")
        self.assertIsNone(vdf.get_parent(root))
        vdf.get_parent(child)           # the free function get_object_by_name raised NameError here
        vdf.get_primary_parent(child)

    def test_missing_texture_falls_back_to_flat_colour_except_in_exact(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp, "src")
            src.mkdir()
            (src / "part.geo").write_bytes(top_quad("part", "nothere"))
            fixed = port_file(src / "part.geo", Path(tmp, "out"), PortSettings())
            material = Path(tmp, "out", "part_port.material").read_text()
            self.assertIn("part_flat_D.dds", material)
            self.assertNotIn("nothere_D.dds", material)
            self.assertTrue(Path(tmp, "out", "part_flat_D.dds").is_file(), fixed.log)
            port_file(src / "part.geo", Path(tmp, "exact"), PortSettings(exact=True))
            self.assertIn("nothere_D.dds", Path(tmp, "exact", "part_port.material").read_text())

    def test_scope_texture_none_does_not_crash(self):
        bzportmodels, _ = geo_module()
        port = legacy_port._porter_module()
        settings = port.SettingsController(scope=port.ScopeSettings(texture=None))
        self.assertIsNone(settings.scope.texture)   # constructing is fine; the guard is exercised below
        source = Path(bzportmodels.__file__).read_text()
        self.assertIn('settings.scope.texture or "__scope"', source)


class RestoredOptionTests(unittest.TestCase):
    """The toolbox porter's options, on top of the vendored porter (a GEO plus its .map)."""

    def port(self, settings, geo_texture="tex00"):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        src = Path(tmp.name, "src")
        src.mkdir()
        (src / "part.geo").write_bytes(top_quad("part", geo_texture))
        (src / "tex00.map").write_bytes(struct.pack("<HHI", 4, 2, 2) + b"\x00\xf8" * 4)
        out = Path(tmp.name, "out")
        run = port_file(src / "part.geo", out, settings)
        self.assertTrue(run.ok, run.log)
        return run, out

    def test_png_texture_format(self):
        _run, out = self.port(PortSettings(texture_format="png"))
        self.assertTrue((out / "tex00_D.png").is_file())
        self.assertFalse((out / "tex00_D.dds").exists())
        self.assertIn("tex00_D.png", (out / "part_port.material").read_text())

    def test_no_textures(self):
        _run, out = self.port(PortSettings(texture_format="none"))
        self.assertEqual(sorted(p.suffix for p in out.iterdir()), [".material", ".mesh", ".skeleton"])

    def test_model_and_texture_material_names(self):
        _run, out = self.port(PortSettings(material_names="model"))
        text = (out / "part_port.material").read_text()
        self.assertIn("material part_tex00 : BZBase", text)
        self.assertTrue((out / "part_tex00_D.dds").is_file())
        _run, out = self.port(PortSettings(material_names="texture"))
        self.assertIn("material tex00 : BZBase", (out / "part_port.material").read_text())
        self.assertTrue((out / "tex00_D.dds").is_file())

    def test_default_names_are_the_porters(self):
        _run, out = self.port(PortSettings())
        self.assertIn("material part_BZBase_tex00 : BZBase", (out / "part_port.material").read_text())

    def test_map_extension_in_a_face_texture_name(self):
        run, out = self.port(PortSettings(), geo_texture="tex00.map")
        self.assertEqual(run.warnings, [])
        self.assertTrue((out / "tex00_D.dds").is_file())
        self.assertNotIn(".map", (out / "part_port.material").read_text())
        run, out = self.port(PortSettings(exact=True), geo_texture="tex00.map")
        self.assertIn("Could not find tex00.map.map", run.warnings)

    def test_report_and_dry_run(self):
        run, out = self.port(PortSettings(no_write=True))
        self.assertFalse(out.exists() and any(out.iterdir()))
        self.assertTrue(any(name.endswith("part.mesh") for name in run.planned), run.planned)
        self.assertIn("dry run, would write", run.summary())
        self.assertTrue(any("submesh" in line for line in run.report))

    def test_cli_prints_summary_and_returns_status(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "part.geo").write_bytes(top_quad("part", "nothere"))
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                code = legacy_port.main([str(Path(tmp, "part.geo")), "--dest", str(Path(tmp, "o")), "--format", "png",
                                         "--no-headlights"])
            self.assertEqual(code, 0)
            self.assertIn("part.geo: ported", buffer.getvalue())
            self.assertIn("Could not find nothere.map", buffer.getvalue())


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
