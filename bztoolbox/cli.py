"""``bztoolbox`` command line.

The standalone utilities' command-line tools survive as subcommands so they
remain available for automation after the separate executables are retired::

    bztoolbox                                  # open the GUI
    bztoolbox gui --project path/to/mod        # GUI with a project open
    bztoolbox validate path/to/mod [--json]    # unified validation engine
    bztoolbox terrain generate --style ...     # (formerly HeightmapGen CLI)
    bztoolbox textures makemap ...             # (formerly BZMakeMAPCompat)
    bztoolbox help                             # every command

Delegated commands pass their arguments through unchanged, so the options
documented for the original tools still apply.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib
import json
import sys
from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence

from bztoolbox import APP_NAME, __version__


@dataclass(frozen=True)
class Delegate:
    group: str
    name: str
    target: str               # "module:function"
    summary: str
    takes_argv: bool = True   # function(argv) vs. reads sys.argv itself
    origin: str = ""

    def run(self, argv: Sequence[str]) -> int:
        module_name, _, attr = self.target.partition(":")
        func: Callable = getattr(importlib.import_module(module_name), attr)
        prog = f"bztoolbox {self.group} {self.name}"
        try:
            if self.takes_argv:
                with _argv([prog, *argv]):
                    result = func(list(argv))
            else:
                with _argv([prog, *argv]):
                    result = func()
        except SystemExit as exc:  # argparse --help / usage errors
            code = exc.code
            return code if isinstance(code, int) else (0 if code is None else 1)
        return int(result or 0) if isinstance(result, (int, type(None))) else 0


@contextlib.contextmanager
def _argv(values: List[str]):
    saved = sys.argv
    sys.argv = values
    try:
        yield
    finally:
        sys.argv = saved


DELEGATES: Sequence[Delegate] = (
    Delegate("odf", "validate", "battlezone.odf.validator:_cli_main",
             "Validate ODF files, a folder or a ZIP against Redux loader rules.", False, "BZN Toolbox"),
    Delegate("odf", "stats", "bztoolbox.odf_explorer:stats_main",
             "Craft and weapon stat tables (effective ODF values) of a project; CSV export.", True),
    Delegate("odf", "show", "bztoolbox.odf_explorer:show_main",
             "Effective fields of one ODF and where each value comes from.", True),
    Delegate("bzn", "port", "battlezone.bzn.bzcc_port:main",
             "Port a BZ2/BZCC mission onto a Redux ASCII template.", True, "BZN Toolbox"),
    Delegate("bzn", "classes", "battlezone.odf.class_labels:main",
             "Diff BZCC ODF class labels against Redux.", True, "BZN Toolbox"),
    Delegate("bzn", "convert", "battlezone.bzn.version_convert:main",
             "Convert a Battlezone 1 BZN between 1.5 (1045) and Redux (2016), reporting every change.", True),
    Delegate("bzn", "replace-class", "battlezone.bzn.class_replace:main",
             "Preview or apply class-aware object record replacement in a Redux mission.", True),
    Delegate("terrain", "hd-tiles", "bztoolbox.modules.world.hd_tiles:main",
             "Build and validate portable OpenShim HD terrain authoring bundles.", True),
    Delegate("terrain", "heightmap", "bztoolbox.modules.terrain_generator.heightmap_convert:main",
             "Convert legacy .HGT terrain to Redux .HG2 and back.", True),
    Delegate("terrain", "relight", "bztoolbox.modules.terrain_generator.relight:main",
             "Rebake .lgt light maps from their .hg2 terrain with Redux's stock lighting.", True),
    Delegate("terrain", "tunnel", "bztoolbox.modules.terrain_generator.tunnel:main",
             "Carve a cut-and-cover tunnel trench into an .hg2 and shade its .lgt under the roof.", True),
    Delegate("terrain", "generate","bztoolbox.modules.terrain_generator.cli:cli",
             "Generate an HG2 heightmap (and optional LGT/previews).", False, "HeightmapGen"),
    Delegate("terrain", "paint", "bztoolbox.modules.world.bzpaint:main",
             "MakeTRN-compatible MAT painting from HG2 + TRN rules.", True, "WorldBuilder"),
    Delegate("terrain", "legacy-port", "bztoolbox.modules.world.legacy_port_cli:main",
             "Port legacy Battlezone worlds/missions to Redux.", True, "WorldBuilder"),
    Delegate("terrain", "to-legacy", "bztoolbox.modules.world.redux_to_legacy:main",
             "Port a Redux world/mission to Battlezone 1.5 (atlas -> MAP tiles, palette, TRN, HGT, BZN).", True),
    Delegate("terrain", "msn2terrain", "bztoolbox.modules.world.msn2terrain:main",
             "Build terrain from a Battlezone MSN.", True, "WorldBuilder"),
    Delegate("terrain", "preview", "bztoolbox.modules.world.map_preview:main",
             "Render map preview images for TRN/HG2 folders.", False, "WorldBuilder"),
    Delegate("textures", "makemap", "bztoolbox.modules.textures.makemap_compat:main",
             "MakeMAP-compatible MAP encoder/decoder.", True, "TextureManager"),
    Delegate("textures", "lum", "bztoolbox.modules.textures.lum_cli:main",
             "Create/edit LUM tables, inspect Redux fog colors, and import/export lossless PNG.", True),
    Delegate("textures", "act", "bztoolbox.modules.textures.act_cli:main",
             "Generate tuned world ACT atmospheres individually or as a nine-world pack.", True),
    Delegate("textures", "recompress", "bztoolbox.modules.textures.recompress:main",
             "Bulk DDS recompression with backups.", False, "TextureManager"),
    Delegate("textures", "shrink-previews", "bztoolbox.modules.textures.shrink_previews:main",
             "Downscale oversized <mission>.bmp shell previews, with backups.", True),
    Delegate("meshes", "to-obj", "bztoolbox.modules.meshes.MeshToObj:main",
             "Convert Ogre .mesh/.mesh.xml to OBJ.", False, "OgreMeshTools"),
    Delegate("meshes", "normals", "bztoolbox.modules.meshes.recalculate_normals:main",
             "Recalculate normals in an Ogre .mesh.xml.", False, "OgreMeshTools"),
    Delegate("meshes", "port-legacy", "bztoolbox.modules.meshes.port_legacy:main",
             "Port Battlezone 1.5 .vdf/.sdf/.odf/.geo/.map files to Redux .mesh/.skeleton/.material + textures.",
             True),
    Delegate("meshes", "port-bz2", "battlezone.meshes.bz2_port:main",
             "Port Battlezone II .msh vehicles to 1.5 VDF/GEO/MAP and Redux .mesh files (no Blender).", True),
    Delegate("fonts", "dump-st", "bztoolbox.modules.fonts.dump_bzfont_st:main",
             "Dump stock bzfont.st sprite coordinates.", False, "Font Generator"),
    Delegate("fonts", "build", "bztoolbox.modules.fonts.build_cli:main",
             "Build bzfont.dds and bzfont_ru.dds from a font, fitted to the stock slots.", True),
)

_DELEGATE_INDEX = {(d.group, d.name): d for d in DELEGATES}


# ---------------------------------------------------------------------------
# Native commands
# ---------------------------------------------------------------------------

def _cmd_gui(args) -> int:
    from bztoolbox.app.shell import run

    project = args.project
    if project and project.endswith('"'):
        # Explorer's "Open in..." on a drive root passes "D:\", which Windows
        # argument parsing turns into D:" (a quote can never be part of a path).
        project = project[:-1] + "\\"
    return run(project=project, page=args.page)


def _cmd_validate(args) -> int:
    from battlezone.validation import CHECKS, DEFAULT_CHECKS, validate_project

    if args.list_checks:
        for check in CHECKS.values():
            flag = "default" if check.default else "opt-in"
            print(f"{check.id:10} {flag:8} {check.title}: {check.description}")
        return 0
    if not args.path:
        print("error: a folder to validate is required", file=sys.stderr)
        return 2
    checks = list(DEFAULT_CHECKS)
    if args.checks:
        checks = [c.strip() for c in args.checks.split(",") if c.strip()]
    if args.add:
        for c in args.add.split(","):
            if c.strip() and c.strip() not in checks:
                checks.append(c.strip())
    try:
        report = validate_project(args.path, checks)
    except (NotADirectoryError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        for issue in report.issues:
            if issue.severity == "info" and not args.verbose:
                continue
            location = f" {issue.location()}" if issue.location() else ""
            print(f"{issue.severity.upper():7} [{issue.check}]{location}: {issue.message}")
            if args.verbose and issue.suggestion:
                print(f"        fix: {issue.suggestion}")
        counts = report.counts
        print(f"\n{report.file_count} files, {counts['error']} error(s), {counts['warning']} warning(s), "
              f"{counts['info']} info")
    if report.counts["error"]:
        return 1
    if args.strict and report.counts["warning"]:
        return 1
    return 0


def _cmd_bzn_deps(args) -> int:
    import os

    from battlezone.bzn.scan import STOCK_SET, BZNParser

    names = sorted(BZNParser(args.bzn).parse(), key=str.lower)
    folder = args.odf_dir or os.path.dirname(os.path.abspath(args.bzn))
    local = {n.lower() for n in os.listdir(folder)} if os.path.isdir(folder) else set()
    rows = []
    for base in names:
        filename = f"{base}.odf"
        stock = filename.lower() in STOCK_SET
        present = filename.lower() in local
        rows.append({"odf": filename, "stock": stock, "present": present,
                     "status": "OK" if (stock or present) else "MISSING"})
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        for row in rows:
            print(f"{row['status']:8} {'stock ' if row['stock'] else 'custom'} {row['odf']}")
    return 1 if any(r["status"] == "MISSING" for r in rows) else 0


def _cmd_tools(args) -> int:
    from bztoolbox import external

    for status in external.resolve_all():
        if args.versions:
            external.probe_version(status)
        where = f"{status.path} ({status.source})" if status.found else "not found"
        extra = f"  {status.version}" if status.version else ""
        print(f"{status.tool.name:18} {where}{extra}")
        for problem in status.problems:
            print(f"{'':18} ! {problem}")
    games = external.detect_game_installs()
    print(f"{'Battlezone 98 Redux':18} {games[0] if games else 'not detected'}")
    return 0


def _cmd_selftest(args) -> int:
    """Open every page once (used by CI against the frozen build)."""
    import tempfile
    import time
    import tkinter as tk
    from pathlib import Path

    from bztoolbox.app.shell import Shell, _make_root
    from bztoolbox.modules.registry import PAGES
    from bztoolbox.settings import Settings

    root = _make_root()
    failures = []
    with tempfile.TemporaryDirectory() as tmp:
        shell = Shell(root, Settings(Path(tmp) / "settings.json"))
        for page in PAGES:
            if not page.available:
                print(f"skip  {page.id} (not in this build)")
                continue
            shell.navigate(page.id)
            deadline = time.time() + 0.3
            while time.time() < deadline:
                root.update()
                time.sleep(0.01)
            widget = shell._pages[page.id].widget
            ok = widget is not None and bool(widget.winfo_exists())
            print(f"{'ok  ' if ok else 'FAIL'}  {page.id}")
            if not ok:
                failures.append(page.id)
        shell.close(confirm=False)
    try:
        root.destroy()
    except tk.TclError:
        pass
    print(f"{len(failures)} page(s) failed" if failures else "all pages loaded")
    return 1 if failures else 0


def _cmd_deps(args) -> int:
    from battlezone.assets import build_graph

    try:
        graph = build_graph(args.path)
    except NotADirectoryError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    missing = graph.missing()
    if args.json:
        print(json.dumps(graph.to_dict(), indent=2))
        return 1 if missing else 0
    if args.why:
        node = graph.find(args.why)
        if node is None:
            print(f"error: {args.why} is not in the graph", file=sys.stderr)
            return 2
        print(f"{node.key} ({node.kind})")
        print("  used by (breaks if renamed or removed):")
        for key in graph.closure(node.key, reverse=True) or ["(nothing)"]:
            print(f"    {key}")
        print("  needs:")
        for key in graph.closure(node.key) or ["(nothing)"]:
            print(f"    {key}")
        return 0
    summary = graph.summary()
    print(f"{summary['files']} files, {summary['references']} references, "
          f"{summary['texture_bytes'] / 1048576:.1f} MB estimated texture memory")
    print(f"\nMissing ({len(missing)}):")
    for node, refs in missing:
        print(f"  {node.name:28} <- {', '.join(sorted({e.source for e in refs}))}")
    others = [item for item in graph.not_in_project() if item not in missing]
    print(f"\nNot in the project, probably stock ({len(others)}):")
    for node, refs in others[:50 if not args.verbose else None]:
        print(f"  {node.name:28} <- {', '.join(sorted({e.source for e in refs}))}")
    unreferenced = graph.unreferenced()
    print(f"\nNot referenced by anything in the project ({len(unreferenced)}):")
    for node in unreferenced:
        print(f"  {node.key}")
    if args.verbose:
        print("\nLargest textures:")
        for node in graph.textures_by_memory()[:20]:
            print(f"  {node.texture_bytes / 1048576:8.2f} MB  {node.key}")
    return 1 if missing else 0


def _cmd_zfs(args) -> int:
    from pathlib import Path

    from battlezone.archives.zfs import ZFSArchive, ZFSError, files_in_folder, write_zfs

    try:
        if args.zfs_command == "pack":
            sources = []
            for item in args.inputs:
                path = Path(item)
                sources += files_in_folder(path, args.recursive) if path.is_dir() else [path]
            entries = write_zfs(args.archive, sources, key=args.key or 0, compress=not args.store)
            packed = sum(e.packed_size for e in entries)
            print(f"wrote {args.archive}: {len(entries)} files, {packed} bytes of data")
            return 0
        archive = ZFSArchive(args.archive, key=args.key, decrypt_directory=args.decrypt_directory)
        if args.zfs_command == "list":
            if args.json:
                print(json.dumps([{"name": e.name, "size": e.size, "packed": e.packed_size,
                                   "method": e.method, "offset": e.offset, "time": e.time}
                                  for e in archive.entries], indent=2))
            else:
                h = archive.header
                print(f"{archive.path.name}: {h.format}, {len(archive)} files, key {h.key:#010x}")
                for e in archive.entries:
                    print(f"{e.size:>10} {e.packed_size:>10} {e.method:6} {e.name}")
        elif args.zfs_command == "extract":
            names = args.names or None
            written = archive.extract(names, args.output)
            print(f"extracted {len(written)} file(s) to {args.output}")
        elif args.zfs_command == "verify":
            problems = archive.verify()
            for problem in problems:
                print(f"problem: {problem}")
            print(f"{len(archive)} files, {len(problems)} problem(s)")
            return 1 if problems else 0
        for warning in archive.warnings:
            print(f"warning: {warning}", file=sys.stderr)
    except (OSError, ZFSError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


def _cmd_pak(args) -> int:
    from pathlib import Path

    from battlezone.archives.pak import PAKArchive, PAKError, files_in_folder, write_pak

    try:
        if args.pak_command == "pack":
            sources = []
            for item in args.inputs:
                path = Path(item)
                sources += files_in_folder(path) if path.is_dir() else [path]
            entries = write_pak(args.archive, sources, compress=not args.store)
            packed = sum(e.packed_size for e in entries)
            print(f"wrote {args.archive}: {len(entries)} files, {packed} bytes of data")
            return 0
        archive = PAKArchive(args.archive)
        if args.pak_command == "list":
            if args.json:
                print(json.dumps([{"name": e.name, "group": e.group_name, "size": e.size,
                                   "packed": e.packed_size, "method": e.method, "offset": e.offset}
                                  for e in archive.entries], indent=2))
            else:
                h = archive.header
                print(f"{archive.path.name}: {h.format}, {len(archive)} files, {len(archive.groups)} groups")
                for e in archive.entries:
                    print(f"{e.size:>10} {e.packed_size:>10} {e.method:5} {e.path}")
        elif args.pak_command == "extract":
            written = archive.extract(args.names or None, args.output, use_groups=args.groups, pic_to=args.pic_to)
            print(f"extracted {len(written)} file(s) to {args.output}")
        elif args.pak_command == "verify":
            problems = archive.verify()
            for problem in problems:
                print(f"problem: {problem}")
            print(f"{len(archive)} files, {len(problems)} problem(s)")
            return 1 if problems else 0
        for warning in archive.warnings:
            print(f"warning: {warning}", file=sys.stderr)
    except (OSError, PAKError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


def _cmd_model_fix(args) -> int:
    from battlezone.meshes.redux_fix import fix_file

    status = 0
    for path in args.files:
        try:
            log = fix_file(path, args.out)
        except (OSError, ValueError) as exc:
            print(f"{path}: {exc}")
            status = 1
            continue
        print(f"{path}: {'loads as is' if not log else f'{len(log)} change(s)'}")
        for line in log:
            print(f"  {line}")
    return status


def _cmd_vise(args) -> int:
    from battlezone.archives.vise import extract_vise

    try:
        count = extract_vise(args.installer, args.out)
    except (OSError, ValueError) as exc:
        print(f"{args.installer}: {exc}")
        return 1
    print(f"{count} file(s) written to {args.out}")
    return 0 if count else 1


def _cmd_pic(args) -> int:
    from pathlib import Path

    from PIL import Image

    from battlezone.images import softpic

    softpic.register()
    target = "." + args.to.lower().lstrip(".")
    sources = []
    for item in args.inputs:
        path = Path(item)
        if path.is_dir():
            wanted = (".pic",) if target != ".pic" else (".png", ".tga", ".bmp", ".jpg", ".dds")
            sources += sorted(p for p in path.iterdir() if p.suffix.lower() in wanted)
        else:
            sources.append(path)
    if not sources:
        print("error: nothing to convert", file=sys.stderr)
        return 1
    failed = converted = 0
    for source in sources:
        out_dir = Path(args.output) if args.output else source.parent
        out = out_dir / (source.stem + target)
        if out.exists() and not args.overwrite:
            print(f"skip {out} (exists; --overwrite to replace)")
            continue
        try:
            with Image.open(source) as image:
                image.load()
                out_dir.mkdir(parents=True, exist_ok=True)
                if target == ".pic":
                    image.save(out, format="SOFTPIC")
                else:
                    keep_alpha = "A" in image.mode and target in (".png", ".tga")
                    image.convert("RGBA" if keep_alpha else "RGB").save(out)
                print(f"{source.name} -> {out} ({image.width}x{image.height} {image.mode})")
                converted += 1
        except (OSError, ValueError) as exc:
            print(f"error: {source}: {exc}", file=sys.stderr)
            failed += 1
    print(f"converted {converted} file(s), {failed} failed")
    return 1 if failed else 0


def _cmd_launch(args) -> int:
    import time

    from bztoolbox import launch

    installs = launch.detect_installs()
    if args.list:
        for install in installs:
            print(install.label)
            print("    options: " + ", ".join(f"{f.key} ({f.arg})" for f in install.flags))
        return 0 if installs else 1
    game = (args.game or "redux").lower()
    if game in ("redux", "1.5", "steam", "gog"):
        matches = [i for i in installs if (i.kind == game) or (game in ("steam", "gog") and i.store == game
                                                                 and i.kind == "redux")]
        install = matches[0] if matches else None
    else:
        install = launch.install_at(args.game)
    if install is None:
        print(f"error: no {args.game or 'redux'} install found (try --list, or pass the game folder)", file=sys.stderr)
        return 2
    try:
        plan = launch.build_launch(install, args.mission or "", args.flag or [], args.extra or "",
                                   via_steam=args.steam)
    except (ValueError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.deploy:
        result = launch.deploy_project(args.deploy, install, args.name)
        print(f"deployed to {result.target}: {len(result.copied)} copied, {result.unchanged} unchanged")
    print(plan.command_line())
    if args.dry_run:
        return 0
    watch = launch.LogWatch(install)
    process = launch.start(plan)
    if not args.wait or plan.via_steam:
        return 0
    code = process.wait()
    time.sleep(1.0)
    print(f"game exited with code {code}")
    problems = 0
    for name, lines in watch.new_lines().items():
        flagged = launch.flagged(lines)
        problems += len(flagged)
        print(f"{name}: {len(lines)} new line(s), {len(flagged)} problem(s)")
        for line in flagged:
            print(f"  {line}")
    return 1 if problems else 0


def _cmd_projects(args) -> int:
    from battlezone.project import ProjectStore
    from bztoolbox import paths

    for project in ProjectStore(paths.projects_dir()).list():
        workshop = f"  workshop:{project.workshop_id}" if project.workshop_id else ""
        print(f"{project.name:32} {project.mod_path}{workshop}")
    return 0


def _cmd_clean_user_data(args) -> int:
    from bztoolbox import paths

    target = paths.user_data_dir()
    if not args.yes:
        if not sys.stdin.isatty():
            print("error: pass --yes to delete without a prompt", file=sys.stderr)
            return 2
        what = "settings, project profiles and caches" + ("" if args.keep_credentials else " and the saved Steam API key")
        answer = input(f"Delete {what} in {target}? [y/N] ")
        if answer.strip().lower() not in ("y", "yes"):
            return 1
    try:
        removed = paths.remove_user_data(credentials=not args.keep_credentials)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for item in removed:
        print(f"removed {item}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bztoolbox", description=f"{APP_NAME} {__version__}",
        epilog="Run 'bztoolbox help' for every command, including the migrated tool CLIs.")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    sub = parser.add_subparsers(dest="command")

    gui = sub.add_parser("gui", help="open the toolbox window (default)")
    gui.add_argument("--project", help="mod folder to open")
    gui.add_argument("--page", help="page id to show, e.g. project.validation")
    gui.set_defaults(func=_cmd_gui)

    val = sub.add_parser("validate", help="validate a mod folder with the unified engine")
    val.add_argument("path", nargs="?")
    val.add_argument("--checks", help="comma-separated checks to run instead of the defaults")
    val.add_argument("--add", help="comma-separated extra checks to add to the defaults")
    val.add_argument("--list-checks", action="store_true", help="list available checks")
    val.add_argument("--json", action="store_true", help="machine-readable output")
    val.add_argument("--strict", action="store_true", help="exit 1 on warnings too")
    val.add_argument("-v", "--verbose", action="store_true", help="include info findings and fixes")
    val.set_defaults(func=_cmd_validate)

    tools = sub.add_parser("tools", help="show external tools and game install detection")
    tools.add_argument("--versions", action="store_true", help="run each tool to report its version")
    tools.set_defaults(func=_cmd_tools)

    selftest = sub.add_parser("selftest", help="open every page once and report failures")
    selftest.set_defaults(func=_cmd_selftest)

    run = sub.add_parser("launch", help="deploy a mod to the addon folder and start a mission in Redux or 1.5")
    run.add_argument("--game", help="redux (default), 1.5, steam, gog, or a game folder")
    run.add_argument("--mission", help="mission to load, e.g. misn05.bzn (default: the menu)")
    run.add_argument("--flag", action="append", metavar="KEY",
                     help="launch option by key, repeatable (see --list): win, nointro, edit, develop, ...")
    run.add_argument("--extra", help="extra command-line arguments passed as they are")
    run.add_argument("--deploy", metavar="DIR", help="copy this mod folder into the game's addon folder first")
    run.add_argument("--name", help="addon folder name for --deploy (default: the mod folder's name)")
    run.add_argument("--steam", action="store_true", help="start the Steam copy through steam.exe -applaunch")
    run.add_argument("--wait", action="store_true", help="wait for the game to close and print log problems")
    run.add_argument("--dry-run", action="store_true", help="print the command without starting the game")
    run.add_argument("--list", action="store_true", help="list installs and their options")
    run.set_defaults(func=_cmd_launch)

    projects = sub.add_parser("projects", help="list known projects")
    projects.set_defaults(func=_cmd_projects)

    clean = sub.add_parser("clean-user-data",
                           help="delete this user's settings, project profiles, caches and saved credentials")
    clean.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    clean.add_argument("--keep-credentials", action="store_true", help="leave the saved Steam API key")
    clean.set_defaults(func=_cmd_clean_user_data)

    deps = sub.add_parser("bzn-deps", help="list ODFs a mission references and whether they are present")
    deps.add_argument("bzn")
    deps.add_argument("--odf-dir", help="folder to look for custom ODFs (default: beside the BZN)")
    deps.add_argument("--json", action="store_true")
    deps.set_defaults(func=_cmd_bzn_deps)

    deps = sub.add_parser("deps", help="asset dependency graph: missing, unreferenced, what uses a file")
    deps.add_argument("path", help="mod folder")
    deps.add_argument("--why", metavar="FILE", help="what uses FILE (breaks if it is renamed) and what it needs")
    deps.add_argument("--json", action="store_true", help="the whole graph as JSON")
    deps.add_argument("-v", "--verbose", action="store_true", help="all external references and largest textures")
    deps.set_defaults(func=_cmd_deps)

    zfs = sub.add_parser("zfs", help="list, extract, verify or pack ZFS archives")
    zfs_sub = zfs.add_subparsers(dest="zfs_command", required=True)
    for name, text in (("list", "list members"), ("extract", "extract members"),
                       ("verify", "decode every member and report problems"), ("pack", "build an archive")):
        cmd = zfs_sub.add_parser(name, help=text)
        cmd.add_argument("archive")
        cmd.add_argument("--key", help="number, 0x hex or password (default: the archive's own key)")
        if name != "pack":
            cmd.add_argument("--decrypt-directory", action="store_true", help="force directory decryption")
        cmd.set_defaults(func=_cmd_zfs)
    zfs_sub.choices["list"].add_argument("--json", action="store_true")
    zfs_sub.choices["extract"].add_argument("names", nargs="*", help="members to extract (default: all)")
    zfs_sub.choices["extract"].add_argument("-o", "--output", default=".", help="output folder")
    zfs_sub.choices["pack"].add_argument("inputs", nargs="+", help="files and/or folders to pack")
    zfs_sub.choices["pack"].add_argument("-r", "--recursive", action="store_true", help="include subfolders")
    zfs_sub.choices["pack"].add_argument("--store", action="store_true", help="do not compress")

    pak = sub.add_parser("pak", help="list, extract, verify or pack Battlezone II PAK archives")
    pak_sub = pak.add_subparsers(dest="pak_command", required=True)
    for name, text in (("list", "list members"), ("extract", "extract members"),
                       ("verify", "decode every member and report problems"), ("pack", "build an archive")):
        cmd = pak_sub.add_parser(name, help=text)
        cmd.add_argument("archive")
        cmd.set_defaults(func=_cmd_pak)
    pak_sub.choices["list"].add_argument("--json", action="store_true")
    pak_sub.choices["extract"].add_argument("names", nargs="*", help="members to extract (default: all)")
    pak_sub.choices["extract"].add_argument("-o", "--output", default=".", help="output folder")
    pak_sub.choices["extract"].add_argument("--pic-to", choices=("png", "tga", "bmp"),
                                            help="convert Softimage .pic textures to this format")
    pak_sub.choices["extract"].add_argument("-g", "--groups", action="store_true",
                                            help="put grouped members in their group's folder")
    pak_sub.choices["pack"].add_argument("inputs", nargs="+",
                                         help="files and/or folders (subfolders become groups)")
    pak_sub.choices["pack"].add_argument("--store", action="store_true", help="do not compress")

    fix = sub.add_parser("model-fix", help="check or fix 1.5 VDF/SDF files that Redux refuses to load")
    fix.add_argument("files", nargs="+", help=".vdf / .sdf files")
    fix.add_argument("--out", help="write fixed copies to this folder (default: only report)")
    fix.set_defaults(func=_cmd_model_fix)

    vise = sub.add_parser("vise", help="recover the files inside an Installer VISE setup program")
    vise.add_argument("installer")
    vise.add_argument("--out", required=True, help="folder for the recovered files")
    vise.set_defaults(func=_cmd_vise)

    pic = sub.add_parser("pic", help="convert Battlezone II Softimage .pic textures to or from PNG/TGA/BMP")
    pic.add_argument("inputs", nargs="+", help="files and/or folders (folders: every .pic, or every image for --to pic)")
    pic.add_argument("--to", default="png", choices=("png", "tga", "bmp", "pic"), help="output format (default png)")
    pic.add_argument("-o", "--output", help="output folder (default: next to each input)")
    pic.add_argument("--overwrite", action="store_true", help="replace existing outputs")
    pic.set_defaults(func=_cmd_pic)
    return parser


def print_help() -> None:
    build_parser().print_help()
    print("\nMigrated tool commands (arguments are passed through unchanged):")
    for d in DELEGATES:
        origin = f"  [{d.origin}]" if d.origin else ""
        print(f"  {d.group + ' ' + d.name:24} {d.summary}{origin}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        argv = ["gui"]
    if argv[0] in ("help", "-h", "--help"):
        print_help()
        return 0
    groups = {d.group for d in DELEGATES}
    if argv[0] in groups:
        if len(argv) < 2 or argv[1] in ("-h", "--help"):
            print(f"usage: bztoolbox {argv[0]} <command> [args...]\n")
            for d in DELEGATES:
                if d.group == argv[0]:
                    print(f"  {d.name:14} {d.summary}")
            return 0 if len(argv) >= 2 else 2
        delegate = _DELEGATE_INDEX.get((argv[0], argv[1]))
        if delegate is None:
            print(f"error: unknown command '{argv[0]} {argv[1]}'. Run 'bztoolbox help'.", file=sys.stderr)
            return 2
        return delegate.run(argv[2:])
    args = build_parser().parse_args(argv)
    if not getattr(args, "func", None):
        print_help()
        return 2
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
