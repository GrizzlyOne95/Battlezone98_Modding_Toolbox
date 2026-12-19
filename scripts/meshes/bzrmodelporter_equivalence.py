"""Check the toolbox's legacy-model entry against the original BZRModelPorter.

    python scripts/meshes/bzrmodelporter_equivalence.py <corpus_dir> <original_porter_dir> <out_dir>
        --act PALETTE.act [--res DIR ...] [-- <extra port_models.py flags>]

For every .odf/.vdf/.sdf (recursively) in the corpus this runs the ORIGINAL
``port_models.py`` (subprocess, cwd = its folder, ``--config`` listing the
palette and the ``--res`` folders) and the toolbox entry (``meshes port-legacy``
with the same flags, palette and folders) into ``<out_dir>/original/<model>``
and ``<out_dir>/toolbox/<model>``, then compares every output file byte for
byte. Exit code 1 if any model differs or either side wrote nothing.

The toolbox side runs with ``--exact`` (the patched porter's switch that turns
every behaviour change off), so it must match the original on every model.
``--keep-original`` reuses an earlier run's ``original/`` output (the original
porter does not change), which halves the run time.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from battlezone.meshes.legacy_port import main as toolbox_main  # noqa: E402


def files_of(folder: Path) -> dict:
    return {p.relative_to(folder).as_posix(): p for p in sorted(folder.rglob("*")) if p.is_file()}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("corpus")
    ap.add_argument("original")
    ap.add_argument("out")
    ap.add_argument("--act", required=True, help=".act palette (config line 1 / --palette)")
    ap.add_argument("--keep-original", action="store_true", help="reuse <out_dir>/original from an earlier run")
    ap.add_argument("--no-exact", action="store_true", help="run the toolbox side without --exact (expect differences)")
    ap.add_argument("--res", action="append", default=[], help="resource folder (repeatable)")
    ap.add_argument("flags", nargs="*", help="extra port_models.py flags, after --")
    args = ap.parse_args(argv)

    corpus, original, out = Path(args.corpus).resolve(), Path(args.original).resolve(), Path(args.out).resolve()
    script = original / "port_models.py"
    models = sorted(p for p in corpus.rglob("*") if p.suffix.lower() in (".odf", ".vdf", ".sdf") and p.is_file())
    out.mkdir(parents=True, exist_ok=True)
    config = out / "equivalence_config.cfg"
    config.write_bytes("\n".join([str(Path(args.act).resolve()), *(str(Path(r).resolve()) for r in args.res)])
                       .encode() + b"\n")

    rows, bad = [], 0
    for index, model in enumerate(models):
        tag = f"{index:04d}_{model.stem}_{model.suffix[1:].lower()}"
        dest_orig, dest_tool = out / "original" / tag, out / "toolbox" / tag
        dest_orig.mkdir(parents=True, exist_ok=True)
        dest_tool.mkdir(parents=True, exist_ok=True)
        if not (args.keep_original and any(dest_orig.iterdir())):
            subprocess.run([sys.executable, str(script), *args.flags, "--config", str(config), "--dest",
                            str(dest_orig), str(model)], cwd=original, capture_output=True)
        argv_tool = [*args.flags, "--palette", str(Path(args.act).resolve()), "--dest", str(dest_tool)]
        if not args.no_exact:
            argv_tool.append("--exact")
        for res in args.res:
            argv_tool += ["--textures", str(Path(res).resolve())]
        with contextlib.redirect_stdout(io.StringIO()):
            toolbox_main([*argv_tool, str(model)])
        a, b = files_of(dest_orig), files_of(dest_tool)
        same = [n for n in a if n in b and a[n].read_bytes() == b[n].read_bytes()]
        differ = sorted((set(a) | set(b)) - set(same))
        status = "identical" if not differ and a else ("EMPTY" if not a and not b else "DIFF")
        bad += status != "identical"
        rows.append((model.name, len(a | b), len(same), status, differ))

    width = max([len(r[0]) for r in rows] + [5])
    print(f"{'model':<{width}}  files  identical  result")
    for name, total, same, status, differ in rows:
        print(f"{name:<{width}}  {total:>5}  {same:>9}  {status}")
        for d in differ:
            print(f"{'':<{width}}    differs: {d}")
    print(f"\n{len(rows) - bad}/{len(rows)} models identical")
    return 1 if bad or not rows else 0


if __name__ == "__main__":
    raise SystemExit(main())
