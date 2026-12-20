# BZRModelPorter patches

`port_models.py` and `bzrmodelporter/` are DivisionByZero's BZRModelPorter, vendored with the author's
permission (see `THIRD_PARTY_NOTICES.md`). `tests/data/bzrmodelporter_manifest.json` records the SHA-256 of the
**original** of every file (`files`) and, for the files patched here, the SHA-256 of the patched version
(`patched`). A file may only differ from the original if it is listed under `patched` and described below; the
test `tests/meshes/test_bzrmodelporter.py` enforces that.

Every patched line carries a `Modding Toolbox patch` comment. `--exact` (`PortSettings(exact=True)`) switches
every change that alters output for a model the original handled without error back to the original behaviour:
`scripts/meshes/bzrmodelporter_equivalence.py` (run with `--exact`) must report every model byte-identical to the
original. Crash fixes (below) stay on in exact mode: they only change inputs the original died on or
corrupted.

The bug fixes were found by comparing against the fork in `BZ98RBlenderToolKit/bz98tools/bzrmodelporter`
(GPL). They are re-implemented here from the behaviour described rather than copied; the small ones (POV lookup,
turret detection condition, SDFC 13/13 vs 14/12 split) necessarily follow the fork's logic.

## Fixes

| # | Fix | File | Original | Patched | `--exact` |
|---|-----|------|----------|---------|-----------|
| 1 | Normal correction | `bzportmodels.py` `InterGeometry.correct_normals`, `create_igeom_from_geo`; `port_models.py` `--normalmode CORRECT\|NONE\|FLIP` | The call was commented out, and the function took the cross product of three vertex *normals* (meaningless), so inverted parts (e.g. custom SDFs with inward normals) lit wrong | Compares each vertex normal with the face normal from the triangle's positions and flips the whole part when most disagree. Default CORRECT; NONE = old behaviour; FLIP always inverts. Stock models are not touched (no stock model flips) | NONE |
| 2 | Turret cockpit detection | `bzportmodels.py` `port_bwd2` | A TODO: a VDF with a turret rotator, cockpit geometry and an eyepoint got one merged skeleton unless something animated, so the cockpit turned with the turret | Forces separate cockpit files in that case (unless `--turret False`) | off |
| 3 | POV lookup | `bzportmodels.py` `InterModel.get_pov_ibone` | Bone name slice `[5:8] == 'pov'`, last match wins; "No POV found" for eyepoint objects named otherwise | Also accepts the eyepoint-class object; first match wins, warns on several | name slice only |
| 4 | 32-bit indices | `bzportmodels.py` `build_submesh` | 16-bit index buffer overflowed above 65535 vertices; the flag was assigned to a misspelled attribute (`indexes_32_bit`) so it never reached the serializer | `<I` indices and `indices_32_bit` when needed | same (only changes models the original corrupted) |
| 5 | `bzbwd2.py` NameError | `bz/bzbwd2.py` `get_parent`, `get_primary_parent` | Called the free function `get_object_by_name` | `self.get_object_by_name` | same |
| 6 | Animation slices / zero frames | `bzportmodels.py` `process_animation` | Track slices stored on the iobject keyed by animation index (a second animation with the same index inherited them); `end_frame` used `framecount - 1` = -1 for an empty animation | Slices are local to the animation; zero-frame animations skip cleanly | same output |
| 7 | BWD2 EXIT chunks / SDFC death names | `bz/bzbwd2_serializer.py` | Skipped a fixed 3/2/1/2 `EXIT` chunks, losing every later chunk (ANIM...) in files with more; read the SDFC death names as 13+13 bytes, losing the audio name of CR's 14/12 files | Skips any number of `EXIT` chunks; splits the 26-byte region 13/13 or 14/12 | same on the corpus |
| 8 | Materials / textures | `bzportmodels.py` `create_material_string`, `texture_out_*`, `port_bwd2`, `port_geo` | `foo.tga_D.dds` for a texture named with an extension; a face whose `.map` is missing got a material pointing at a texture that was never written; `settings.scope.texture.lower()` crashed on `None` | Directory/extension stripped; a missing `.map` falls back to the face's flat colour; `None` scope texture means `__scope` | strip and fallback off; None guard stays |
| 9 | Damaged closing `EXIT` size | `bz/bzbwd2_serializer.py` | Many 1.x-era SDFs store the last `EXIT` size as `08 00` plus two junk bytes; the seek raised `OSError: [Errno 22]` | An `EXIT` size whose low two bytes are 8 is read as 8 | same on intact files |
| 10 | Scope without an eyepoint | `bzportmodels.py` `port_bwd2` | An automatic fixed sniper scope on a model with no POV raised `Exception: No POV found` and nothing was written | The scope is skipped with a message; `--scope True` still raises | same on the corpus (only changes inputs the original died on) |

**Not ported from the fork**: `bone.size = compute_scale()` (it creates scale-0 bones for zero-scale objects such as
NULL slots; the bones keep scale 1), the walker-cockpit stabiliser, Blender/PNG input and the asset-resolver
caching. The fork's BWD2 *writer* changes (re-emitting EXIT counts, raw strings) were not ported either: this
porter only reads BWD2 files.

## Options restored from the toolbox's earlier porter

These are new `port_models.py` options (defaults reproduce the original); the toolbox wrapper
(`legacy_port.py`) exposes them on the CLI, the drop script and the GUI page.

| Option | `port_models.py` | Behaviour |
|--------|------------------|-----------|
| Bands | `--bands 0,4` | Band = `lod*4 + rep`. Default VDF 0,4 (model + cockpit), SDF 0. Band 4 is the cockpit, any other single band replaces band 0 as the model (e.g. 8 = low-poly). Animations only come from the real primary band |
| Material names | `--materialnames porter\|model\|texture` | `porter`: `<model>_BZBase_<tex>` material, `<tex>_D` texture (original). `model`: `<model>_<tex>` for both (cannot clash with stock). `texture`: the legacy texture name. Cockpit materials get `_cockpit` in the last two |
| Texture format | `--texformat dds\|png\|none` | The diffuse textures (and `.map` ports) as DDS (original), PNG, or not written; materials reference the matching file |
| Normals | `--normals stored\|smooth\|flat` | `stored`: the GEO's vertex normals (original). `smooth`: averaged face normals per position within a part. `flat`: each face's own normal |
| Exact | `--exact` | Original behaviour byte for byte (see above) |

Done in the wrapper only (no porter change): `--no-headlights` (headlight bones are on by default in the
toolbox, off with `--exact`), `--material-suffix` (the porter's `--suffix`), `--skip-existing` (`--onlyonce`),
`--dry-run` (`--nowrite`, now prints the files it would write), the `.map`/`.geo`/`.odf` inputs, the ZFS resource
staging, and the per-model report (person/cockpit/submesh/warnings) printed after each port.
