"""Port Battlezone 1.5 models to Redux with BZRModelPorter (DivisionByZero).

BZRModelPorter is vendored: ``battlezone/meshes/port_models.py`` and
``battlezone/meshes/bzrmodelporter/``, with the small patches listed in
``battlezone/meshes/bzrmodelporter_PATCHES.md`` (bug fixes plus the options the
toolbox's earlier porter had). ``exact=True`` / ``--exact`` switches every
behaviour change off and reproduces the original porter byte for byte. This
module never converts anything itself. It only

* maps the toolbox's options onto ``port_models.py`` flags,
* resolves resources: stock parts and textures that are not beside the model
  are pulled out of the Battlezone 1.5 ZFS archives into a temporary folder,
  which is handed to the porter as one more resource folder, and
* runs ``port_models.py`` exactly as a user would (``--config`` with the
  ``.act`` palette and the resource folders, ``--dest`` with the output).

With ``exact`` the output is byte-identical to running the original porter with
the same inputs, options and resource folders.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import re
import runpy
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Union

PORTER_DIR = Path(__file__).resolve().parent
PORTER_SCRIPT = PORTER_DIR / "port_models.py"
PORTABLE_SUFFIXES = (".vdf", ".sdf", ".odf", ".geo", ".map")

# 1.5 archives in lookup order: data first, then the 16-bit texture set (no
# palette needed), then the 8-bit sets.
LEGACY_ARCHIVES = ("bzone152.zfs", "bzone.zfs", "bzhw16q.zfs", "bzhw16l.zfs", "bzhw16.zfs", "bz15hw16l.zfs",
                   "bz15hw16.zfs", "bzsw.zfs", "bzhw.zfs", "bz15sw.zfs", "bz15hw.zfs")

# Failure markers port_models.py prints; it always exits 0.
_FAILURE_MARKERS = ("!! Error handling file", "Invalid filepath")


def legacy_archives(install_dir: Union[str, Path]) -> List[Path]:
    """The Battlezone 1.5 install's ZFS archives that exist, in lookup order."""
    install = Path(install_dir)
    present = {p.name.lower(): p for p in install.glob("*.zfs")} if install.is_dir() else {}
    return [present[name] for name in LEGACY_ARCHIVES if name in present]


def palette_act_bytes(value: Optional[str]) -> bytes:
    """The 768-byte ``.act`` for ``value``: an .act path, a stock palette name, or ``moon.act`` when empty."""
    from battlezone.terrain.palettes import get_stock_palette_bytes
    if not value:
        return get_stock_palette_bytes("moon.act")
    if Path(value).is_file():
        return Path(value).read_bytes()
    try:
        return get_stock_palette_bytes(value)
    except KeyError:
        raise ValueError(f"{value}: neither an .act file nor a stock palette name") from None


@dataclass
class PortSettings:
    """``port_models.py`` options; ``None``/False leave the porter's own default."""
    name: Optional[str] = None
    suffix: Optional[str] = None                 # material suffix (porter default "_port")
    headlights: bool = False
    person: Optional[bool] = None                # None = Auto
    turret: Optional[bool] = None
    cockpit: Optional[bool] = None
    skeletal_anims: Optional[bool] = None
    scope: Optional[bool] = None
    scope_type: str = "auto"
    scope_nation: Optional[str] = None
    scope_screen: Optional[Sequence[float]] = None   # X Y Z SCALE BEHIND_DIST
    scope_gun: Optional[str] = None
    scope_transform: Optional[Sequence[float]] = None  # 12 floats
    scope_texture: Optional[str] = None
    no_pov_rots: bool = False
    flat_colors: bool = False
    bounds_mult: Optional[Sequence[float]] = None
    only_once: bool = False
    no_write: bool = False
    # Patched-porter options (see bzrmodelporter_PATCHES.md); ignored by the porter when ``exact``.
    exact: bool = False                          # reproduce the original porter byte for byte
    normal_mode: Optional[str] = None            # None = porter default (correct), or "correct" / "none" / "flip"
    normals: Optional[str] = None                # None = stored, or "stored" / "smooth" / "flat"
    bands: Optional[Sequence[int]] = None        # VDF/SDF bands (lod*4 + rep); None = VDF 0,4 / SDF 0
    material_names: Optional[str] = None         # None = "porter", or "model" / "texture"
    texture_format: Optional[str] = None         # None = "dds", or "png" / "none"

    def flags(self) -> List[str]:
        out: List[str] = []

        def value(flag, val):
            if val is not None:
                out.extend([flag, str(val)])

        def ternary(flag, val):
            if val is not None:
                out.extend([flag, "True" if val else "False"])

        def many(flag, vals):
            if vals is not None:
                out.append(flag)
                out.extend(repr(float(v)) for v in vals)

        value("--name", self.name)
        value("--suffix", self.suffix)
        if self.headlights:
            out.append("--headlights")
        ternary("--person", self.person)
        ternary("--turret", self.turret)
        ternary("--cockpit", self.cockpit)
        ternary("--skeletalanims", self.skeletal_anims)
        ternary("--scope", self.scope)
        if self.scope_type and self.scope_type.lower() != "auto":
            out.extend(["--scopetype", self.scope_type.upper()])
        value("--scopenation", self.scope_nation or None)
        many("--scopescreen", self.scope_screen)
        value("--scopegun", self.scope_gun or None)
        many("--scopetransform", self.scope_transform)
        value("--scopetexture", self.scope_texture)
        if self.no_pov_rots:
            out.append("--nopovrots")
        if self.flat_colors:
            out.append("--flatcolors")
        many("--boundsmult", self.bounds_mult)
        if self.only_once:
            out.append("--onlyonce")
        if self.no_write:
            out.append("--nowrite")
        if self.exact:
            out.append("--exact")
            return out
        value("--normalmode", self.normal_mode.upper() if self.normal_mode else None)
        value("--normals", self.normals.lower() if self.normals else None)
        if self.bands is not None:
            out.extend(["--bands", ",".join(str(int(b)) for b in self.bands)])
        value("--materialnames", self.material_names.lower() if self.material_names else None)
        value("--texformat", self.texture_format.lower() if self.texture_format else None)
        return out


@dataclass
class PortRun:
    source: Path
    out_dir: Path
    ok: bool
    log: str = ""
    written: List[Path] = field(default_factory=list)
    staged: List[str] = field(default_factory=list)   # files taken from the 1.5 archives
    planned: List[str] = field(default_factory=list)  # files a --nowrite run would have written
    warnings: List[str] = field(default_factory=list)
    report: List[str] = field(default_factory=list)   # what the porter decided, one line each

    def summary(self) -> str:
        """The porter's decisions (person/cockpit/submeshes), warnings and files, as plain text."""
        lines = [f"{self.source.name}: {'ported' if self.ok else 'nothing ported'} -> {self.out_dir}", *self.report]
        lines += [f"  warning: {w}" for w in self.warnings]
        if self.staged:
            lines.append(f"  from the 1.5 archives: {', '.join(self.staged)}")
        if self.planned:
            lines.append("  dry run, would write: " + ", ".join(Path(p).name for p in self.planned))
        elif self.written:
            lines.append("  wrote: " + ", ".join(p.name for p in self.written))
        return "\n".join(lines)


_REPORT_PATTERNS = (
    (re.compile(r"^classLabel: (.+)$"), "  ODF {0}"),
    (re.compile(r"^Is Pilot: (.+)$"), "  person: {0}"),
    (re.compile(r"^Is Skeletally Animated: (.+)$"), "  skeletal animations: {0}"),
    (re.compile(r"^Use Scope: (.+)$"), "  scope: {0}"),
    (re.compile(r"^Seperate cockpit files: (.+)$"), "  separate cockpit files: {0}"),
    (re.compile(r"^Turret cockpit detected.*$"), "  turret cockpit detected"),
    (re.compile(r"^Build submesh (.+?); Material: (.+)$"), "  submesh {0}: material {1}"),
    (re.compile(r"^Vertex count: (\d+), Tri count: (\d+)$"), "    {0} vertices, {1} triangles"),
    (re.compile(r"^(\d+ inverted face-vertex normals .*)$"), "  {0}"),
    (re.compile(r"^ > (Correcting normals)$"), "  {0}"),
)
_WARNING_PATTERNS = (re.compile(r"^(Could not find .+)$"), re.compile(r"^(Failed to .+)$"), re.compile(r"^(WARNING: .+)$"),
                     re.compile(r"^!! (Error handling file .+)$"), re.compile(r"^(Invalid filepath.+)$"))


def parse_log(log: str):
    """(report lines, warnings, files written, files a dry run would write) from the porter's output."""
    report: List[str] = []
    warnings: List[str] = []
    written: List[str] = []
    planned: List[str] = []
    for raw in log.splitlines():
        line = raw.rstrip()
        for pattern, template in _REPORT_PATTERNS:
            match = pattern.match(line)
            if match:
                report.append(template.format(*match.groups()))
                break
        for pattern in _WARNING_PATTERNS:
            match = pattern.match(line)
            if match and match.group(1) not in warnings:
                warnings.append(match.group(1))
        if line.startswith("Written to "):
            written.append(line[len("Written to "):])
        elif line.startswith("*File write suppressed* "):
            planned.append(line[len("*File write suppressed* "):])
    return report, warnings, written, planned


# ---------------------------------------------------------------------------
# Resource resolution (the only thing the toolbox adds)
# ---------------------------------------------------------------------------

_porter_cli = None


def _porter_module():
    """``port_models.py`` imported as a module (its ``__main__`` block does not run)."""
    global _porter_cli
    if _porter_cli is None:
        sys.path.insert(0, str(PORTER_DIR))
        try:
            spec = importlib.util.spec_from_file_location("bzrmodelporter_port_models", PORTER_SCRIPT)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        finally:
            sys.path.remove(str(PORTER_DIR))
        _porter_cli = module
    return _porter_cli


class _Resources:
    """Finds ``name`` the way the porter does (beside the model, then its resource folders), then in the archives."""

    def __init__(self, input_dir: Path, folders: Sequence[Path], archives: Sequence, stage: Path):
        self.local: Dict[str, Path] = {}
        for root, _dirs, files in os.walk(input_dir):
            for f in files:
                self.local.setdefault(f.lower(), Path(root, f))
        for folder in folders:
            if folder.is_dir():
                for f in folder.iterdir():
                    if f.is_file():
                        self.local.setdefault(f.name.lower(), f)
        self.archives = archives
        self.stage = stage
        self.staged: List[str] = []

    def get(self, name: str) -> Optional[bytes]:
        path = self.local.get(name.lower())
        if path is not None:
            return path.read_bytes()
        for archive in self.archives:
            entry = archive.get(name) or archive.get(name.lower())
            if entry is not None:
                data = archive.read(entry)
                (self.stage / name.lower()).write_bytes(data)
                self.local[name.lower()] = self.stage / name.lower()
                self.staged.append(name.lower())
                return data
        return None


def _stage_geo(res: _Resources, geo_name: str) -> None:
    from battlezone.meshes.legacy import ModelError, read_geo
    data = res.get(f"{geo_name}.geo")
    if data is None:
        return
    try:
        textures = {face.texture for face in read_geo(data).faces}
    except ModelError:
        return
    for texture in sorted(textures):
        if texture:
            res.get(f"{texture}.map")


def _stage_model(res: _Resources, name: str, ext: str) -> None:
    from battlezone.meshes.legacy import ModelError, read_sdf, read_vdf
    data = res.get(f"{name}.{ext}")
    if data is None:
        return
    try:
        model = (read_vdf if ext == "vdf" else read_sdf)(data)
    except ModelError:
        return
    for part in sorted({p.name for p in model.parts}):
        _stage_geo(res, part)


def _stage_for(path: Path, res: _Resources) -> None:
    suffix = path.suffix.lower()
    if suffix in (".vdf", ".sdf"):
        _stage_model(res, path.stem, suffix[1:])
    elif suffix == ".geo":
        _stage_geo(res, path.stem)
    elif suffix == ".odf":
        porter = _porter_module()
        try:
            class_label, base_name, _nation = porter.portconfig_from_odf(path)
        except Exception:  # noqa: BLE001 - the porter reports the bad ODF itself
            return
        if porter.is_vehicle_type(class_label):
            _stage_model(res, base_name, "vdf")
        elif porter.is_building_type(class_label):
            _stage_model(res, base_name, "sdf")


# ---------------------------------------------------------------------------
# Running the porter
# ---------------------------------------------------------------------------

def _snapshot(folder: Path) -> Dict[Path, tuple]:
    if not folder.is_dir():
        return {}
    return {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in folder.rglob("*") if p.is_file()}


def _run_script(args: Sequence[str]) -> str:
    """Run ``port_models.py`` with ``args``; return its output."""
    if not getattr(sys, "frozen", False):
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        done = subprocess.run([sys.executable, str(PORTER_SCRIPT), *args], cwd=PORTER_DIR, env=env,
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
        return done.stdout + done.stderr
    # Frozen build: no Python to launch, so run the script in this process.
    buffer = io.StringIO()
    saved_argv, saved_path, saved_cwd = sys.argv, list(sys.path), os.getcwd()
    sys.argv = [str(PORTER_SCRIPT), *args]
    sys.path.insert(0, str(PORTER_DIR))
    os.chdir(PORTER_DIR)
    try:
        with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(buffer):
            try:
                runpy.run_path(str(PORTER_SCRIPT), run_name="__main__")
            except SystemExit as exc:
                if exc.code not in (None, 0):
                    buffer.write(f"exit {exc.code}\n")
    finally:
        sys.argv = saved_argv
        sys.path[:] = saved_path
        os.chdir(saved_cwd)
    return buffer.getvalue()


def port_file(path: Union[str, Path], out_dir: Union[str, Path], settings: Optional[PortSettings] = None, *,
              search: Iterable[Union[str, Path]] = (), archives: Iterable = (),
              palette: Optional[str] = None, config: Union[str, Path, None] = None) -> PortRun:
    """Port one ``.vdf``/``.sdf``/``.odf``/``.geo``/``.map`` into ``out_dir`` with the vendored porter.

    ``search`` are extra resource folders (the porter's config lines 2+),
    ``archives`` ZFS paths or archive objects searched after them, ``palette``
    an ``.act`` path or stock palette name (default moon.act) and ``config`` an
    optional BZRModelPorter config file whose folders are searched first.
    """
    settings = settings or PortSettings()
    path, out_dir = Path(path).resolve(), Path(out_dir).resolve()
    if path.suffix.lower() not in PORTABLE_SUFFIXES or not path.is_file():
        raise ValueError(f"{path}: expected an existing {', '.join(PORTABLE_SUFFIXES)} file")
    opened = []
    for archive in archives:
        if isinstance(archive, (str, Path)):
            from battlezone.archives.zfs import ZFSArchive
            archive = ZFSArchive(archive)
        opened.append(archive)
    folders = [Path(p) for p in search if str(p)]
    act_text: Optional[str] = None
    if config:
        lines = Path(config).read_text(errors="replace").split("\n")
        act_text = lines[0].rstrip("\r")
        folders = [Path(line.rstrip("\r")) for line in lines[1:] if line.strip()] + folders
    with tempfile.TemporaryDirectory(prefix="bzrmp_") as tmp:
        stage = Path(tmp, "resources")
        stage.mkdir()
        if palette or not act_text:
            act = Path(tmp, "palette.act")
            act.write_bytes(palette_act_bytes(palette))
            act_text = str(act)
        res = _Resources(path.parent, folders, opened, stage)
        _stage_for(path, res)
        cfg = Path(tmp, "config.cfg")
        cfg.write_bytes("\n".join([act_text, *map(str, folders), str(stage)]).encode("utf-8") + b"\n")
        out_dir.mkdir(parents=True, exist_ok=True)
        before = _snapshot(out_dir)
        log = _run_script([*settings.flags(), "--config", str(cfg), "--dest", str(out_dir), str(path)])
    after = _snapshot(out_dir)
    written = sorted(p for p, stat in after.items() if before.get(p) != stat)
    failed = any(marker in log for marker in _FAILURE_MARKERS)
    report, warnings, _logged_written, planned = parse_log(log)
    ok = not failed and (bool(written) or settings.no_write or settings.only_once)
    return PortRun(path, out_dir, ok, log, written, res.staged, planned, warnings, report)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _ternary(value: str) -> Optional[bool]:
    return {"auto": None, "yes": True, "true": True, "no": False, "false": False}[value.lower()]


def build_parser():
    import argparse
    tri = ("auto", "yes", "no", "true", "false")
    parser = argparse.ArgumentParser(
        prog="bztoolbox meshes port-legacy",
        description="Port Battlezone 1.5 models (.vdf/.sdf/.odf/.geo/.map) to Redux with BZRModelPorter "
                    "(DivisionByZero), run unchanged. Stock parts and textures missing beside the file are "
                    "taken from the 1.5 install's ZFS archives. Options use BZRModelPorter's names "
                    "(hyphenated spellings also work).",
        epilog="@FILE reads more arguments from FILE, one per line.",
        fromfile_prefix_chars="@")
    parser.add_argument("files", nargs="+", metavar="FILE", help=".vdf, .sdf, .odf, .geo or .map (any number)")
    parser.add_argument("--dest", "--out", dest="out", help="output folder (default: <name>_redux beside each file)")
    parser.add_argument("--name", help="output model name (one input only; default: the file name)")
    parser.add_argument("--suffix", "--material-suffix", dest="suffix", default=None,
                        help="appended to material file names (BZRModelPorter's default: _port)")
    parser.add_argument("--textures", action="append", default=[], metavar="DIR",
                        help="extra folder searched for .vdf/.sdf/.geo/.map files (repeatable)")
    parser.add_argument("--zfs", action="append", default=[], metavar="FILE",
                        help="ZFS archive searched after the folders (repeatable)")
    parser.add_argument("--game15", metavar="DIR",
                        help="Battlezone 1.5 install: search its ZFS archives for stock parts and textures "
                             "('auto' finds it)")
    parser.add_argument("--act", "--palette", dest="palette",
                        help=".act file or stock palette name for indexed .map files (default moon.act)")
    parser.add_argument("--config", help="a BZRModelPorter config file (line 1 .act, then resource folders)")
    parser.add_argument("--headlights", action="store_true",
                        help="create headlights automatically (the default here, unless --exact)")
    parser.add_argument("--no-headlights", action="store_true", help="do not create headlights")
    parser.add_argument("--person", choices=tri, default="auto", type=str.lower, help="force person (pilot)")
    parser.add_argument("--turret", choices=tri, default="auto", type=str.lower, help="force turret")
    parser.add_argument("--cockpit", choices=tri, default="auto", type=str.lower,
                        help="force/suppress separate cockpit mesh files")
    parser.add_argument("--skeletalanims", "--animations", dest="skeletalanims", choices=tri, default="auto",
                        type=str.lower, help="force/suppress skeletal person animations")
    parser.add_argument("--scope", choices=tri, default="auto", type=str.lower, help="force/suppress sniper scope")
    parser.add_argument("--scopetype", "--scope-type", dest="scopetype", default="auto", type=str.lower,
                        choices=("auto", "fixed", "attached", "geometry"))
    parser.add_argument("--scopenation", "--scope-nation", dest="scopenation")
    parser.add_argument("--scopescreen", "--scope-screen", dest="scopescreen", nargs=5, type=float,
                        metavar=("X", "Y", "Z", "SCALE", "BEHIND_DIST"))
    parser.add_argument("--scopegun", "--scope-gun", dest="scopegun")
    parser.add_argument("--scopetransform", "--scope-transform", dest="scopetransform", nargs=12, type=float,
                        metavar=("RX", "RY", "RZ", "UX", "UY", "UZ", "FX", "FY", "FZ", "PX", "PY", "PZ"))
    parser.add_argument("--scopetexture", "--scope-texture", dest="scopetexture")
    parser.add_argument("--nopovrots", "--no-pov-rotations", dest="nopovrots", action="store_true")
    parser.add_argument("--flatcolors", "--flat-colours", "--flatcolours", dest="flatcolors", action="store_true")
    parser.add_argument("--boundsmult", "--bounds-scale", dest="boundsmult", nargs=3, type=float,
                        metavar=("X", "Y", "Z"))
    parser.add_argument("--onlyonce", "--skip-existing", dest="onlyonce", action="store_true",
                        help="don't port when the mesh is already in the target directory")
    parser.add_argument("--nowrite", "--dry-run", dest="nowrite", action="store_true",
                        help="suppress file writing (for testing); prints the files it would write")
    parser.add_argument("--verbose", action="store_true", help="also print the porter's full log")
    parser.add_argument("--exact", action="store_true",
                        help="reproduce the original BZRModelPorter byte for byte: no bug fixes, headlights off "
                             "unless --headlights, and none of the options below")
    parser.add_argument("--normalmode", "--normal-mode", dest="normalmode", default=None, type=str.lower,
                        choices=("correct", "none", "flip"),
                        help="correct: flip a part's normals when most disagree with its winding (default); "
                             "none: as stored; flip: always invert")
    parser.add_argument("--normals", default=None, type=str.lower, choices=("stored", "smooth", "flat"),
                        help="stored: the GEO's normals (default); smooth: averaged per position; flat: per face")
    parser.add_argument("--bands", help="comma-separated VDF/SDF bands to port, band = lod*4 + rep (default VDF 0,4; "
                                        "SDF 0). 0 is the model, 4 the cockpit; another band replaces the model "
                                        "(8 = low-poly)")
    parser.add_argument("--materialnames", "--material-names", dest="materialnames", default=None, type=str.lower,
                        choices=("porter", "model", "texture"),
                        help="porter: <model>_BZBase_<texture> and <texture>_D (default); model: <model>_<texture> "
                             "for both (cannot clash with stock); texture: the legacy texture name, as stock does")
    parser.add_argument("--texformat", "--format", dest="texformat", default=None, type=str.lower,
                        choices=("dds", "png", "none"), help="diffuse texture format (default dds; none: no textures)")
    return parser


def parse_bands(text: Optional[str]) -> Optional[List[int]]:
    """``"0,4"`` -> ``[0, 4]``; None/empty -> None. Raises ValueError outside 0-27."""
    if not text:
        return None
    bands = [int(b) for b in text.replace(" ", "").split(",") if b]
    if not bands or any(b < 0 or b > 27 for b in bands):
        raise ValueError(f"--bands: bands are 0-27 (lod*4 + rep); got {text!r}")
    return bands


def settings_from_args(args) -> PortSettings:
    # The toolbox's earlier porter added headlight bones unless told not to; the original porter needs --headlights.
    headlights = args.headlights or not (args.no_headlights or args.exact)
    return PortSettings(
        exact=args.exact, normal_mode=args.normalmode, normals=args.normals, bands=parse_bands(args.bands),
        material_names=args.materialnames, texture_format=args.texformat,
        name=args.name, suffix=args.suffix, headlights=headlights, person=_ternary(args.person),
        turret=_ternary(args.turret), cockpit=_ternary(args.cockpit), skeletal_anims=_ternary(args.skeletalanims),
        scope=_ternary(args.scope), scope_type=args.scopetype, scope_nation=args.scopenation,
        scope_screen=args.scopescreen, scope_gun=args.scopegun, scope_transform=args.scopetransform,
        scope_texture=args.scopetexture, no_pov_rots=args.nopovrots, flat_colors=args.flatcolors,
        bounds_mult=args.boundsmult, only_once=args.onlyonce, no_write=args.nowrite)


def main(argv: Optional[Sequence[str]] = None,
         find_game15: Optional[Callable[[], Optional[Union[str, Path]]]] = None) -> int:
    """``bztoolbox meshes port-legacy``; ``find_game15`` resolves ``--game15 auto``."""
    parser = build_parser()
    args = parser.parse_args(argv)
    files = [Path(f) for f in args.files]
    for f in files:
        if f.suffix.lower() not in PORTABLE_SUFFIXES or not f.is_file():
            parser.error(f"{f}: expected an existing {', '.join(PORTABLE_SUFFIXES)} file")
    if args.name and len(files) > 1:
        parser.error("--name needs a single input file")
    try:
        palette_act_bytes(args.palette)
        parse_bands(args.bands)
    except ValueError as exc:
        parser.error(str(exc))
    game15 = args.game15
    if game15 and game15.lower() == "auto":
        game15 = find_game15() if find_game15 else None
        if game15:
            print(f"Battlezone 1.5: {game15}")
    archives = [*args.zfs, *(legacy_archives(game15) if game15 else [])]
    settings = settings_from_args(args)
    failures = 0
    for f in files:
        out = Path(args.out) if args.out else f.with_name(f.stem.lower() + "_redux")
        run = port_file(f, out, settings, search=args.textures, archives=archives, palette=args.palette,
                        config=args.config)
        if args.verbose:
            print(run.log, end="" if run.log.endswith("\n") else "\n")
        print(run.summary())
        if not run.ok:
            if not args.verbose:
                print(run.log[-1500:])
            failures += 1
    return 1 if failures else 0
