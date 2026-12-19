# Legacy model port (1.5 `.vdf`/`.sdf` to Redux Ogre assets)

Every legacy-model port in the toolbox is done by **BZRModelPorter** by
DivisionByZero, vendored with the author's permission (see
`THIRD_PARTY_NOTICES.md`) and patched as listed in
`battlezone/meshes/bzrmodelporter_PATCHES.md`:

* `battlezone/meshes/port_models.py` is the script;
* `battlezone/meshes/bzrmodelporter/` is its package;
* `battlezone/meshes/bzrmodelporter_notes.txt` and `bzrmodelporter_config.cfg`
  are its `notes.txt` and `_config.cfg` (unchanged).

`tests/data/bzrmodelporter_manifest.json` holds the SHA-256 of the original of
each file (`files`) and of the patched version of each patched file
(`patched`); `tests/meshes/test_bzrmodelporter.py` fails if a file differs from
what the manifest says. `--exact` (below) reproduces the original byte for byte.

## Using it

* **Drag and drop**: drop `.vdf`/`.sdf`/`.odf`/`.geo`/`.map` files on
  `scripts/meshes/bzrmodelporter_drop.cmd` (or `port_legacy_drop.cmd`, same
  thing). Each converts into a `<name>_redux` folder beside itself. Options go
  in `bzrmodelporter_drop.args` (one per line).
* **Standalone**: `python battlezone/meshes/port_models.py file.odf` (or drop a
  file on it); `--help` lists every option and `bzrmodelporter_notes.txt` the
  upstream notes. `bzrmodelporter_config.cfg` shows the config format (line 1 an
  `.act` palette, then resource folders; copy it to `config.cfg` beside the
  script).
* `bztoolbox meshes port-legacy FILE... [options]`, and the app page
  **Assets > 1.5 Asset Porting** (single file, folder batch, drag and drop).
* Python: `battlezone.meshes.legacy_port.port_file(path, out_dir,
  PortSettings(...), search=..., archives=..., palette=...)`; the returned
  `PortRun` has `ok`, `written`, `planned` (dry run), `warnings`, `report` and
  `summary()`.

## What the toolbox adds

* Resource resolution: before running the script the toolbox extracts what is
  not beside the model (the `.vdf`/`.sdf` for an `.odf`, part `.geo` files,
  texture `.map` files) from the Battlezone 1.5 ZFS archives (`--game15
  DIR|auto`, `--zfs FILE`) into a temporary folder that the porter gets as its
  last resource folder, writes the palette (`--palette`, default `moon.act`) and
  the folders (`--textures DIR`) into a temporary `--config` file, and runs
  `port_models.py ... --config CFG --dest OUT FILE`.
* A per-model report after each port (person, cockpit files, submeshes and
  materials, warnings such as `Could not find x.map`, files written or, with
  `--dry-run`, the files it would write); `--verbose` prints the porter's full
  log.
* The bug fixes and options in `bzrmodelporter_PATCHES.md`.

## Options

BZRModelPorter's own: `--name --suffix --headlights --person --turret --cockpit
--skeletalanims --scope --scopetype --scopenation --scopescreen --scopegun
--scopetransform --scopetexture --nopovrots --flatcolors --boundsmult
--onlyonce --nowrite`. The older toolbox spellings also work (`--out`,
`--material-suffix`, `--animations`, `--scope-type`, `--scope-*`,
`--no-pov-rotations`, `--flat-colours`, `--bounds-scale`, `--skip-existing`,
`--dry-run`); `yes`/`no` are accepted for `True`/`False`.

Restored from the toolbox's earlier porter (new porter options):

| Option | Meaning |
|--------|---------|
| `--bands 0,4` | VDF/SDF bands to port, band = lod*4 + rep. Default VDF 0,4, SDF 0. 0 = model, 4 = cockpit; another band replaces the model (8 = low-poly) |
| `--materialnames porter\|model\|texture` (`--material-names`) | `porter`: `<model>_BZBase_<tex>` (default); `model`: `<model>_<tex>` for materials and textures; `texture`: the legacy texture name |
| `--texformat dds\|png\|none` (`--format`) | diffuse texture format (default dds) |
| `--normals stored\|smooth\|flat` | vertex normals: the GEO's (default), averaged per position, or per face |
| `--normalmode correct\|none\|flip` | `correct` (default) flips a part whose normals mostly disagree with its winding |
| `--no-headlights` / `--headlights` | headlight bones; **on by default** in the toolbox (as before), off with `--exact` |
| `--exact` | the original porter, byte for byte: no fixes, no headlights, and the options above ignored |

## Checking equivalence

`python scripts/meshes/bzrmodelporter_equivalence.py <corpus> <original_porter_dir> <out_dir>
--act PALETTE.act [--res DIR ...] [--keep-original] [-- <porter flags>]` runs the
original script and the toolbox entry with `--exact` on every
`.odf`/`.vdf`/`.sdf` in a folder and diffs the outputs byte for byte (exit code 1
on any difference). Checked on the 160 stock 1.5 models whose files exist: all
identical to the original porter.
