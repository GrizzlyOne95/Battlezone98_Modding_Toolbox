# Legacy model port (1.5 `.vdf`/`.sdf` to Redux Ogre assets)

Every legacy-model port in the toolbox is done by **BZRModelPorter** by
DivisionByZero, included verbatim (see `THIRD_PARTY_NOTICES.md`):

* `battlezone/meshes/port_models.py` is the original script;
* `battlezone/meshes/bzrmodelporter/` is its package;
* `battlezone/meshes/bzrmodelporter_notes.txt` and `bzrmodelporter_config.cfg`
  are its `notes.txt` and `_config.cfg`.

`tests/data/bzrmodelporter_manifest.json` holds the SHA-256 of each file and
`tests/meshes/test_bzrmodelporter.py` fails if one is edited. Do not edit them;
update them only by copying a new upstream version.

## Using it

* **Drag and drop**: drop `.vdf`/`.sdf`/`.odf`/`.geo`/`.map` files on
  `scripts/meshes/bzrmodelporter_drop.cmd` (or `port_legacy_drop.cmd`, same
  thing). Each converts into a `<name>_redux` folder beside itself. Options go
  in `bzrmodelporter_drop.args` (one per line).
* **Original, standalone**: `python battlezone/meshes/port_models.py file.odf`
  (or drop a file on it) works exactly as upstream; see
  `bzrmodelporter_notes.txt` for its options and `bzrmodelporter_config.cfg`
  for the config format (line 1 an `.act` palette, then resource folders; copy
  it to `config.cfg` beside the script).
* `bztoolbox meshes port-legacy FILE... [options]`, and the app page
  **Assets > 1.5 Asset Porting**.
* Python: `battlezone.meshes.legacy_port.port_file(path, out_dir,
  PortSettings(...), search=..., archives=..., palette=...)`.

## What the toolbox adds

Only resource resolution. Before running the unchanged script the toolbox
extracts what is not beside the model (the `.vdf`/`.sdf` for an `.odf`, part
`.geo` files, texture `.map` files) from the Battlezone 1.5 ZFS archives
(`--game15 DIR|auto`, `--zfs FILE`) into a temporary folder that the porter
gets as its last resource folder, writes the palette (`--palette`, default
`moon.act`) and the folders (`--textures DIR`) into a temporary `--config`
file, and runs `port_models.py ... --config CFG --dest OUT FILE`. The output
is byte-identical to running the original with the same inputs and options.

## Options

BZRModelPorter's own names: `--name --suffix --headlights --person --turret
--cockpit --skeletalanims --scope --scopetype --scopenation --scopescreen
--scopegun --scopetransform --scopetexture --nopovrots --flatcolors
--boundsmult --onlyonce --nowrite`. The older toolbox spellings still work
(`--out`, `--material-suffix`, `--animations`, `--scope-type`, `--scope-*`,
`--no-pov-rotations`, `--flat-colours`, `--bounds-scale`, `--skip-existing`,
`--dry-run`); `yes`/`no` are accepted for `True`/`False`. Defaults are the
porter's (for example material files end in `_port`, headlights are opt-in).

Removed because BZRModelPorter has no equivalent: `--bands`,
`--material-names`, `--normals`, `--format` (it always writes DDS textures),
`--no-headlights` (headlights are now opt-in via `--headlights`).

## Checking equivalence

`python scripts/meshes/bzrmodelporter_equivalence.py <corpus> <original_porter_dir> <out_dir>
--act PALETTE.act [--res DIR ...] [-- <porter flags>]` runs the original script and
the toolbox entry on every `.odf`/`.vdf`/`.sdf` in a folder and diffs the outputs
byte for byte (exit code 1 on any difference).
