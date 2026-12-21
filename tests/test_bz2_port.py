"""BZ2 .msh -> BZ1 VDF/GEO port: naming, mapping, cockpit placement, file round trips."""

import os
from pathlib import Path

import numpy as np
import pytest

from battlezone.meshes import bz2_port
from battlezone.meshes.bz2msh import MshGroup, MshKey, MshNode

IDENT = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
BZ2_DATA = Path(os.environ.get("BZ2_DATA", "_no_bz2_data_"))   # unpacked BZ2 1.0 data folder


def node(name, pos=(0.0, 0.0, 0.0), parent=None, mesh=False, tex="tank00.pic"):
    n = MshNode(name, IDENT + (tuple(pos),), parent=parent)
    if mesh:
        n.positions = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
        n.normals = [(0, 0, -1)] * 3
        n.uvs = [(0, 0), (1, 0), (0, 1)]
        n.groups = [MshGroup(tex, (1, 1, 1, 1), [(0, 1, 2)])]
    if parent is not None:
        parent.children.append(n)
    return n


def tank():
    root = node("main_body", mesh=True)
    turret = node("turret", (0, 2, -1), root, mesh=True)
    recoil = node("recoil", (0, 0, 2), turret, mesh=True)
    node("hp_gun_2", (1, 0, 1), recoil)
    node("hp_gun_1", (-1, 0, 1), recoil)
    node("hp_cannon_1", (0, 0, 1), recoil)
    node("hp_eyepoint", (0, 1, 1.5), root)
    node("flame_1", (0.5, 0, -2), root)
    node("hp_com_1", (0, 0, 0), root)
    node("light", (0, 0, 0), root, mesh=True, tex="")
    return root


def test_registry_avoids_stock_and_taken(tmp_path):
    reg = bz2_port.PrefixRegistry(tmp_path / "r.json")
    assert "avt" in reg.reserved                     # stock list is shipped
    assert reg.prefix_for("ivtank") == "ivt"
    assert reg.prefix_for("ivtug") == "ivu"           # ivt taken -> next letter of the name
    assert reg.prefix_for("avtank") not in reg.reserved
    reg.save()
    again = bz2_port.PrefixRegistry(tmp_path / "r.json")
    assert again.prefix_for("ivtug") == "ivu"         # stable across runs
    with pytest.raises(bz2_port.PortError):
        again.assign("ivscout", "ivt")
    with pytest.raises(bz2_port.PortError):
        again.assign("ivscout", "avt")
    assert again.assign("ivscout", "zz9") == "zz9"


def test_registry_reserves_folder(tmp_path):
    (tmp_path / "mod").mkdir()
    (tmp_path / "mod" / "ivt11bda.geo").write_bytes(b"")
    reg = bz2_port.PrefixRegistry(None)
    assert reg.reserve_folder(tmp_path / "mod") == 1
    assert reg.prefix_for("ivtank") != "ivt"


def test_mapping_and_hardpoint_order():
    report = {"dropped": [], "warnings": []}
    parts = bz2_port.build_exterior(tank(), report)
    by_src = {p.source: p for p in parts}
    assert by_src["main_body"].suffix == "bda" and by_src["turret"].class_id == 65
    assert by_src["recoil"].suffix == "bga" and by_src["recoil"].parent is by_src["turret"]
    assert [by_src[n].suffix for n in ("hp_cannon_1", "hp_gun_1", "hp_gun_2")] == ["gc1", "gc2", "gc3"]
    assert by_src["hp_eyepoint"].class_id == 40 and by_src["flame_1"].suffix == "fl1"
    assert set(report["dropped"]) == {"hp_com_1", "light"}
    # parents precede children
    index = {id(p): i for i, p in enumerate(parts)}
    assert all(p.parent is None or index[id(p.parent)] < index[id(p)] for p in parts)


def test_cockpit_goes_on_matching_slots_at_the_eye():
    report = {"dropped": [], "warnings": []}
    parts = bz2_port.build_exterior(tank(), report)
    croot = node("hp_eyepoint")
    node("obj9", (0, -1, -1.5), croot, mesh=True)          # authored in vehicle space below the eye
    node("recoil_1", (0, 1, 1), croot, mesh=True)
    bz2_port.attach_cockpit(parts, croot, report)
    body = next(p for p in parts if p.suffix == "bda")
    gun = next(p for p in parts if p.suffix == "bga")
    np.testing.assert_allclose(body.cockpit.positions[0], (0, 0, 0), atol=1e-6)
    # recoil_1 world = eye + (0,1,1) = (0,2,2.5); bga world = (0,2,1) -> local (0,0,1.5)
    np.testing.assert_allclose(gun.cockpit.positions[0], (0, 0, 1.5), atol=1e-6)


def test_writes_reloadable_vdf_and_geo(tmp_path):
    from battlezone.meshes.bzrmodelporter.bz.bzbwd2 import VDF
    from battlezone.meshes.bzrmodelporter.bz.bzbwd2_serializer import VDFSerializer
    from battlezone.meshes.bzrmodelporter.bz.bzgeo import Geo
    from battlezone.meshes.bzrmodelporter.bz.bzgeo_serializer import GeoSerializer

    report = {"dropped": [], "warnings": []}
    parts = bz2_port.build_exterior(tank(), report)
    croot = node("hp_eyepoint")
    node("obj9", (0, -1, -1.5), croot, mesh=True)
    bz2_port.attach_cockpit(parts, croot, report)
    bz2_port.write_vdf(tmp_path / "t.vdf", "ivtank", "ivt", parts, variant="b")
    vdf = VDF()
    with open(tmp_path / "t.vdf", "rb") as f:
        VDFSerializer(f).read(vdf)
    names = [o.name for o in vdf.all_geo_objects(raw=True) if o.name != "NULL"]
    assert "ivt1bbda" in names and "ivt2bbda" in names and "ivt1bgc1" in names
    bda = vdf.get_object(1, 0, 0, raw=True)
    assert bda.name == "ivt2bbda" and bda.parent == "WORLD"
    bz2_port.write_geo(tmp_path / "x.geo", "ivt1bbda", parts[0], {"tank00": "tank00"})
    geo = Geo()
    with open(tmp_path / "x.geo", "rb") as f:
        GeoSerializer(f).read(geo)
    assert geo.vert_count == 3 and len(geo.face_list) == 1
    face = geo.face_list[0]
    assert [n.vertex_index for n in face.wireframe] == [0, 2, 1]     # winding reversed for BZ1


def test_map_from_png(tmp_path):
    from PIL import Image
    Image.new("RGBA", (2, 1), (10, 20, 30, 40)).save(tmp_path / "a.png")
    assert bz2_port.write_map_from_image(tmp_path / "a.png", tmp_path / "a.map") == (2, 1)
    data = (tmp_path / "a.map").read_bytes()
    assert data[:8] == bytes([8, 0, 3, 0, 1, 0, 0, 0]) and data[8:12] == bytes([30, 20, 10, 40])


@pytest.mark.skipif(not (BZ2_DATA / "ivtank00.msh").is_file(), reason="BZ2 1.0 data not installed")
def test_ivtank_end_to_end(tmp_path):
    r = bz2_port.port_unit(BZ2_DATA, "ivtank", tmp_path, redux=False)
    assert r["prefix"] == "ivt" and "ivtank_cockpit.msh" in r["sources"]
    assert {p["geo"] for p in r["parts"]} >= {"ivt11bda", "ivt21bda", "ivt21bga", "ivt11pov", "ivt11fl1"}
    assert (tmp_path / "ivtank00.map").is_file()
    assert "nacelles" not in r


@pytest.mark.skipif(not BZ2_DATA.is_dir(), reason="needs BZ2 1.0 data (set BZ2_DATA)")
def test_ivscout_throttle_animation_end_to_end(tmp_path):
    r = bz2_port.port_unit(BZ2_DATA, "ivscout", tmp_path, redux=False)
    rigged = {p["from"].lower() for p in r["nacelles"]["parts"]}
    assert rigged == {"lwing", "rwing", "fin_ul", "fin_ur", "fin_ll", "fin_lr"}
    assert 0.1 < r["nacelles"]["pitchThrotNacelle"] < 0.5


def _roll(deg, pos):
    c, s = np.cos(np.radians(deg)), np.sin(np.radians(deg))
    return ((c, s, 0.0), (-s, c, 0.0), (0.0, 0.0, 1.0), tuple(pos))


def winged(left_deg=0.0, right_deg=0.0):
    root = node("main_body", mesh=True)
    node("flame_1", (0, 0, -2), root)
    for name, x, deg in (("lwing", -1.0, left_deg), ("rwing", 1.0, right_deg)):
        wing = node(name, parent=root, mesh=True)
        wing.matrix = _roll(deg, (x, 0.5, 0))
    return root


def test_throttle_poses_become_mirrored_nacelles():
    """Wings that roll 20 deg (mirrored) in the forward pose and back in reverse:
    BZ1's pitch about the GEO's local x, signed by posit_x, must reproduce the
    forward pose at full throttle and keep the rest geometry in place."""
    model = winged()
    poses = {"forward": winged(20, -20), "neutral": winged(), "reverse": winged(-20, 20)}
    bz2_port.rest_at_neutral(model, poses)
    report = {"dropped": [], "warnings": []}
    parts = bz2_port.build_exterior(model, report)
    rest = {p.source: bz2_port._apply(p.positions, p.world) for p in parts}
    gain = bz2_port.rig_nacelles(parts, poses, report)
    assert gain == pytest.approx(np.radians(20))
    wings = [p for p in parts if p.source in ("lwing", "rwing")]
    assert [p.class_id for p in wings] == [67, 67]
    fwd = {n.name: n for n in poses["forward"].walk()}
    for part in wings:
        assert np.allclose(bz2_port._apply(part.positions, part.world), rest[part.source])
        local = part.local()
        angle = gain * (1.0 if local[3, 0] >= 0 else -1.0)
        c, s = np.cos(angle), np.sin(angle)
        pitch = np.array([[1, 0, 0], [0, c, s], [0, -s, c]])
        moved = part.positions @ pitch @ local[:3, :3] + local[3, :3]
        moved = bz2_port._apply(moved, part.parent.world)
        src = fwd[part.source]
        want = bz2_port._apply(np.asarray(model_vertices(src)), bz2_port._world(src))
        assert np.allclose(moved, want, atol=1e-6)


def model_vertices(n):
    return n.positions


def _quat_z(deg):
    h = np.radians(deg) / 2
    return (float(np.cos(h)), 0.0, 0.0, float(np.sin(h)))


def test_throttle_poses_average_the_key_loops():
    """Each throttle list is a loop; a pose is its mean rotation (closing key counted once).
    Kind 2 keys are absolute, kind 3 keys turn the rest matrix."""
    model = winged()
    loop = lambda kind, mid: [MshKey(t, kind, _quat_z(d) + (0.0,) * 3)
                              for t, d in ((0, mid - 10), (1, mid), (2, mid + 10), (3, mid - 10))]
    model.animations = {"neutral": {"lwing": loop(2, 0)}, "forward": {"lwing": loop(2, 20)},
                        "reverse": {"lwing": loop(2, -20), "rwing": loop(3, 30)}}
    poses = bz2_port.throttle_poses(model)

    def roll(pose, name):
        m = next(n for n in poses[pose].walk() if n.name == name).matrix
        return np.degrees(np.arctan2(-m[0][1], m[0][0]))   # quaternion angle about +z
    assert roll("forward", "lwing") == pytest.approx(20.0)      # keys 10/20/30 (+ closing 10)
    assert roll("neutral", "lwing") == pytest.approx(0.0)
    assert roll("reverse", "rwing") == pytest.approx(30.0)      # kind 3 on an unrotated rest
    assert roll("neutral", "rwing") == pytest.approx(0.0)       # no list: rest kept
    assert bz2_port.throttle_poses(winged()) is None
