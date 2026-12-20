# Battlezone 98 Modding Toolbox

**An all-in-one modding workspace for Battlezone 98 Redux.**

Battlezone 98 Modding Toolbox brings the major Battlezone modding workflows into one application. Instead of keeping a collection of separate utilities around, you can open a mod project and work on missions, terrain, textures, audio, localization, archives, validation, and Steam Workshop publishing from the same place. The tool provides limited BZ2/BZCC asset conversion tooling, for DXTBZ2, PIC, BZ2/BZCC terrain files or BZ2/BZCC BZNs.

The toolbox is designed to be useful whether you are building a complete campaign, converting an older map, preparing a few custom assets, diagnosing a broken mod, or publishing an update.

> **One project. One toolbox. One workflow.**

## What can it do?

The toolbox is organized around the way a mod is actually built rather than around individual file formats.

| Area | What it covers |
| --- | --- |
| **Projects** | Open and manage mod folders, keep Workshop metadata together, validate content, and inspect dependencies. |
| **Missions** | Inspect BZN files, find mission ODF dependencies, validate Redux ODFs, and assist with BZ2/BZCC mission ports. |
| **World & Terrain** | Build and convert terrain, create atlases, generate heightmaps, auto-paint maps, work with skies, and preview missions. |
| **Textures & Graphics** | Convert and batch-process textures, edit ACT palettes, work with MAP/LGT/DXTBZ2 files, convert Battlezone II Softimage `.pic` textures, generate fonts, and create holographic text assets. |
| **Models & Meshes** | Inspect Ogre meshes, recalculate normals, preview models, and export static meshes to OBJ. |
| **1.5 Asset Porting** | Convert Battlezone 1.5 VDF, SDF, GEO, ODF and MAP assets to Redux individually, in a folder batch, or by dropping files and folders onto the GUI. |
| **Audio** | Prepare Battlezone-style radio voiceovers, engine/turbo WAVs, soundtrack OGGs, and timing manifests. |
| **Localization** | Scan mod ODFs for player-visible names and build Battlezone-compatible localization table entries. |
| **Archives** | Browse, search, extract, verify, and build ZFS archives (including supported legacy and encrypted formats) and Battlezone II / BZ2R PAK texture packs. |
| **Workshop Publishing** | Check a mod before release, review changed files, fix common problems, and upload through your Steam client (or SteamCMD). |

**HD terrain authoring:** **World & Terrain → HD Terrain Tiles** builds portable
OpenShim diffuse/normal/specular/emissive tile bundles from independent source
images or the ready CR source export. Includes editable masters, runtime
manifests, full mip chains and validation. The normal atlas remains the fallback
when DX11 Enhanced or HD tiles are off. See the
[authoring guide](docs/world/HD_TERRAIN_TILES.md) or run `bztoolbox terrain hd-tiles --help`.

## Page gallery

For step-by-step instructions, see the [wiki guides](https://github.com/GrizzlyOne95/Battlezone98_Modding_Toolbox/wiki): opening and testing a mod, fixing missing assets, textures, stock-file extraction, ODF edits, radio audio, Workshop publishing, and measured or symmetric map construction. The guides use the current UI and include tested settings and known limitations.

These screenshots come from the running Toolbox with a temporary example mod.
Select a thumbnail to view it at full size. Regenerate them on Windows with
`python -m scripts.capture_toolbox_pages` (Pillow required).

<details open>
<summary><strong>Home and Project (6 pages)</strong></summary>

| Page | Capabilities |
| --- | --- |
| <a href="docs/images/toolbox-pages/home.png"><img src="docs/images/toolbox-pages/home.png" width="430" alt="Home page"></a> | **Home:** Open recent projects, jump to common workflows, and check game and external-tool detection. |
| <a href="docs/images/toolbox-pages/project-overview.png"><img src="docs/images/toolbox-pages/project-overview.png" width="430" alt="Project Overview page"></a> | **Overview:** Edit shared project and Workshop metadata; see file, mission, and world counts. |
| <a href="docs/images/toolbox-pages/project-validation.png"><img src="docs/images/toolbox-pages/project-validation.png" width="430" alt="Project Validation page"></a> | **Validation:** Scan missions, ODFs, assets, TRNs, and Workshop layout; inspect findings and export a report. |
| <a href="docs/images/toolbox-pages/project-dependencies.png"><img src="docs/images/toolbox-pages/project-dependencies.png" width="430" alt="Project Dependencies page"></a> | **Dependencies:** Trace file references, find missing or unused assets, and inspect texture memory. |
| <a href="docs/images/toolbox-pages/project-localization.png"><img src="docs/images/toolbox-pages/project-localization.png" width="430" alt="Project Localization page"></a> | **Localization:** Scan ODF unit names and prepare entries for Redux localization tables. |
| <a href="docs/images/toolbox-pages/project-publish.png"><img src="docs/images/toolbox-pages/project-publish.png" width="430" alt="Workshop Publish page"></a> | **Workshop / Publish:** Manage upload profiles, review readiness and changed files, then publish to Steam Workshop. |

</details>

<details>
<summary><strong>Missions (3 pages)</strong></summary>

| Page | Capabilities |
| --- | --- |
| <a href="docs/images/toolbox-pages/missions-port.png"><img src="docs/images/toolbox-pages/missions-port.png" width="430" alt="BZCC to Redux Port page"></a> | **BZCC → Redux Port:** Convert a BZ2/BZCC mission with a Redux prototype; align objects to ported terrain and map ODFs and teams. |
| <a href="docs/images/toolbox-pages/missions-convert.png"><img src="docs/images/toolbox-pages/missions-convert.png" width="430" alt="BZN version conversion page"></a> | **1.5 ↔ Redux BZN:** Convert mission versions and review fields added, dropped, or changed before writing. |
| <a href="docs/images/toolbox-pages/missions-replace_class.png"><img src="docs/images/toolbox-pages/missions-replace_class.png" width="430" alt="Replace Object Class page"></a> | **Replace Object Class:** Rebuild selected records from a class-compatible prototype while preserving identity and placement; preview and back up changes. |

</details>

<details>
<summary><strong>World and Terrain (3 pages)</strong></summary>

| Page | Capabilities |
| --- | --- |
| <a href="docs/images/toolbox-pages/world-builder.png"><img src="docs/images/toolbox-pages/world-builder.png" width="430" alt="World Builder page"></a> | **World Builder:** Create worlds, port terrain, build atlases and skies, auto-paint, and preview missions. |
| <a href="docs/images/toolbox-pages/world-generate.png"><img src="docs/images/toolbox-pages/world-generate.png" width="430" alt="Generate Terrain page"></a> | **Generate Terrain:** Build procedural HG2 heightmaps and inspect height, lighting, and shaded previews. |
| <a href="docs/images/toolbox-pages/world-heightmap.png"><img src="docs/images/toolbox-pages/world-heightmap.png" width="430" alt="Heightmap Convert page"></a> | **Heightmap Convert:** Convert legacy HGT and Redux HG2 heightmaps with round-trip options. |

</details>

<details>
<summary><strong>Assets (5 pages)</strong></summary>

| Page | Capabilities |
| --- | --- |
| <a href="docs/images/toolbox-pages/assets-textures.png"><img src="docs/images/toolbox-pages/assets-textures.png" width="430" alt="Textures and Images page"></a> | **Textures & Images:** Edit ACT palettes and convert textures, MAP, LGT, DXTBZ2, and packed channels. |
| <a href="docs/images/toolbox-pages/assets-fonts.png"><img src="docs/images/toolbox-pages/assets-fonts.png" width="430" alt="Fonts page"></a> | **Fonts:** Configure glyphs and export a Battlezone font atlas. |
| <a href="docs/images/toolbox-pages/assets-holotext.png"><img src="docs/images/toolbox-pages/assets-holotext.png" width="430" alt="Holographic Text page"></a> | **Holographic Text:** Preview text and generate sprite sheets or DDS assets, materials, ODFs, and Lua. |
| <a href="docs/images/toolbox-pages/assets-meshes.png"><img src="docs/images/toolbox-pages/assets-meshes.png" width="430" alt="Models and Meshes page"></a> | **Models & Meshes:** Repair Ogre mesh normals, export OBJ geometry, and preview models when Ogre is available. |
| <a href="docs/images/toolbox-pages/assets-audio.png"><img src="docs/images/toolbox-pages/assets-audio.png" width="430" alt="Audio page"></a> | **Audio:** Master radio voiceovers, prepare engine WAV and music OGG files, and export timing manifests. |

</details>

<details>
<summary><strong>Archives (2 pages)</strong></summary>

| Page | Capabilities |
| --- | --- |
| <a href="docs/images/toolbox-pages/archives-zfs.png"><img src="docs/images/toolbox-pages/archives-zfs.png" width="430" alt="ZFS Archives page"></a> | **ZFS Archives:** Browse, filter, extract, verify, and pack ZFS archives. |
| <a href="docs/images/toolbox-pages/archives-pak.png"><img src="docs/images/toolbox-pages/archives-pak.png" width="430" alt="BZ2 PAK Archives page"></a> | **BZ2 PAK Archives:** Browse and pack PAKs, verify or extract members, and convert PIC textures on extraction. |

</details>

<details>
<summary><strong>Tools and Settings (3 pages)</strong></summary>

| Page | Capabilities |
| --- | --- |
| <a href="docs/images/toolbox-pages/tools-tasks.png"><img src="docs/images/toolbox-pages/tools-tasks.png" width="430" alt="Background Tasks page"></a> | **Background Tasks:** Track progress, cancel running work, and inspect errors. |
| <a href="docs/images/toolbox-pages/settings-general.png"><img src="docs/images/toolbox-pages/settings-general.png" width="430" alt="General Settings page"></a> | **General:** Configure the Redux install, data folders, update checks, and profile import. |
| <a href="docs/images/toolbox-pages/settings-external.png"><img src="docs/images/toolbox-pages/settings-external.png" width="430" alt="External Tools Settings page"></a> | **External Tools:** Detect or configure SteamCMD for Workshop uploads. |

</details>

## A unified modding workflow

The main advantage of the toolbox is that these features understand the same project.

Open a Battlezone mod folder and the rest of the application can use it automatically. You can inspect a mission, follow its ODF and asset dependencies, edit terrain or textures, scan localization, run validation, and then move directly into Workshop publishing without repeatedly pointing different programs at the same files.

Project metadata such as the Workshop item, title, tags, preview image, and publish state is stored in the toolbox's own data folder rather than inside your mod, so toolbox bookkeeping is not accidentally included in the upload.

## Project validation

The toolbox includes a shared validation system for catching many common Battlezone mod problems before they become difficult-to-debug runtime issues.

It can check things such as:

- mod and Workshop content structure
- mission references to missing custom ODFs
- Redux ODF class labels, sections, and known loader keys
- missing mesh, material, and texture references
- malformed TRN files and line-ending issues
- obsolete legacy MAP files in Workshop content
- other common packaging and compatibility problems

The normal validation pass is read-only. It reports what it found and where the problem is so you can decide what to change.

The Workshop page uses the same validation engine as its readiness check, so publishing is based on the same information you see elsewhere in the toolbox.

## Dependency analysis

Large Battlezone mods can become difficult to maintain because a single file may be referenced several layers away.

The **Dependencies** view maps relationships such as:

```text
mission -> BZN -> ODF -> mesh -> material -> texture
terrain -> TRN -> HG2 / MAT / LGT / palette / textures
```

You can use it to answer questions like:

- What uses this file?
- What will break if I rename it?
- Which references are missing from the project?
- Which files appear to be unused?
- Is a reference probably stock content rather than a missing custom asset?
- How big is the mod on disk, and roughly how much texture memory does each mission load?
- Which textures are not DDS and cost several times the memory they need?

This is especially useful when cleaning up old campaigns or consolidating large Workshop projects.

## Missions and ODFs

Mission checks live with the rest of the project checks: **Validation** reads ASCII and binary Redux BZN files and reports custom ODFs a mission places that are missing (it can also check another folder or a ZIP), and **Dependencies** shows everything a mission uses. **Missions › BZCC → Redux Port** converts BZ2/BZCC missions, terrain first and then the mission, with safe defaults and the full converter options under "Advanced".

The ODF validator is based on recovered Battlezone 98 Redux loader behavior and supporting stock-content research rather than only on old documentation. It is intended to catch errors that can otherwise result in silently ignored parameters, incorrect behavior, or crashes.

**Assets › ODF Explorer** (`bztoolbox odf show`, `bztoolbox odf stats`) shows the value the game uses for every field of a project ODF and where it comes from (the ODF, the stock copy it replaces, or the class prototype), plus sortable craft and weapon stat tables with CSV export. See [docs/odf/README.md](docs/odf/README.md).

There is also tooling for **BZ2/BZCC to Redux mission conversion**, including ODF/team mapping and conversion reports for areas that require manual review.

**Missions › 1.5 ↔ Redux BZN** (`bztoolbox bzn convert`) re-saves a Battlezone 1.5 mission (BZN version 1045; 1037–1044 from older patches, ASCII or binary) for Redux (2016), or a Redux mission for 1.5. It reads and writes every version-gated field the way BZNParser does, lists each field it added, dropped or converted, and refuses a conversion that would lose a value (for example a Redux-only `isCritical = true`, or an ODF name longer than the 8 bytes 1.5 can store) unless the loss is allowed explicitly. See [docs/missions/README.md](docs/missions/README.md#battlezone-15--redux-bzn-conversion).

## World and terrain tools

The toolbox includes the major WorldBuilder and HeightmapGen workflows in one place.

You can:

- create new Battlezone terrain and supporting files
- generate procedural HG2 heightmaps with live terrain and lighting previews
- convert and work with legacy terrain
- create custom and legacy texture atlases
- auto-paint terrain using elevation and terrain rules
- convert heightmaps, including legacy `.HGT` ↔ Redux `.HG2` (**World & Terrain › Heightmap Convert**, `bztoolbox terrain heightmap`)
- port a Redux world or mission back to Battlezone 1.5: atlas to tile MAPs, a 1.5-safe palette with LUM/TBL/ALB, TRN, sky, HGT, LGT and BZN (**World & Terrain › Redux → 1.5 Port**, `bztoolbox terrain to-legacy`; see [docs/world/REDUX_TO_LEGACY.md](docs/world/REDUX_TO_LEGACY.md))
- work with Battlezone sky assets
- visualize mission terrain
- use the evolving BZ2/BZCC terrain-port workflow where supported

Terrain formats such as HG2, LGT, MAT, and TRN are handled by shared codecs inside the toolbox so the different pages interpret the same files consistently.

## Textures and graphics

The graphics tools cover both modern Battlezone Redux assets and several original Battlezone formats.

Features include:

- PNG, TGA, and DDS conversion and batch processing
- DXT1/DXT5 compression, mipmaps, and power-of-two resizing
- optional normal, specular, and emissive texture generation
- ACT palette viewing and editing
- MAP image decoding, editing, and MakeMAP-compatible encoding
- LGT lightmap conversion
- DXTBZ2 texture conversion
- bulk DDS recompression and analysis
- channel packing and related texture utilities
- Battlezone font-atlas generation
- holographic-text sprite/material/ODF generation

The goal is to cover the common asset-preparation work without requiring a chain of separate converters.

## Models and meshes

The mesh tools work directly with Ogre binary `.mesh` files used by Battlezone Redux.

They can recalculate mesh normals to repair bad lighting and export static geometry to OBJ. The toolbox includes its own Ogre mesh reader, so normal repair and OBJ export do not require Ogre command-line utilities or Blender. The live 3D preview uses Ogre (`ogre-python`), which Windows and Linux release builds include.

### Porting Battlezone 1.5 models

Legacy `.vdf`/`.sdf`/`.odf`/`.geo`/`.map` files are ported to Redux with
BZRModelPorter by DivisionByZero, with the toolbox's bug fixes
(`battlezone/meshes/port_models.py`; `--exact` gives the original). Drop files on
`scripts/meshes/bzrmodelporter_drop.cmd`, run `bztoolbox meshes port-legacy`, or
use the **1.5 Asset Porting** page; missing stock parts and textures are
extracted from your 1.5 install's ZFS archives and handed to the porter. See
[docs/meshes/LEGACY_PORT.md](docs/meshes/LEGACY_PORT.md).

## Audio

The Audio page provides Battlezone-oriented export profiles rather than acting as a generic audio editor.

It can prepare:

- radio and unit voiceovers with Battlezone-style filtering and optional squelch beeps
- engine/thrust/turbo WAV loops in engine-friendly formats
- clean stereo OGG soundtrack files
- CSV timing manifests for Lua subtitles, mission events, and voice timing

Single files and folders can both be processed.

## Localization

The localization tools can scan a project for player-visible `unitName` values, avoid duplicate keys, and generate entries compatible with Battlezone's localization-table conventions.

Bulk translation helpers are also available for preparing multilingual tables, while still allowing the generated text to be reviewed before it becomes part of a release.

## ZFS archives

The built-in ZFS tools can browse an archive without extracting it, search its contents, extract files, verify archives, and create new archives.

Support includes the normal ZFS format, legacy MakeZFS/LZO archives, compression, directories, and supported encrypted members. ZFS and LZO handling is implemented inside the toolbox and does not require a separate native DLL.

## BZ2 PAK archives

The PAK page does the same for Battlezone II PAKs: the BZ2 / BZ2R texture packs (`bumps.pak`, `smtex.pak`, ...) and the BZ2 demo's `data.pak` (an older, uncompressed version of the format). Browse and filter members, extract with or without their group folders (e.g. "ISDF Buildings" or `effects\chunks`), verify that every member decodes, and pack a folder back into a PAK, with each subfolder becoming a group. New PAKs use the BZ2R format; members are zlib-compressed when that saves space.

The original BZ2 textures inside these PAKs are Softimage `.pic` files. Tick "Convert .pic textures to" on the PAK page to extract them straight to PNG, TGA or BMP. The Texture Manager also opens them like any other image, so they preview and convert to DDS, PNG or TGA (and back to `.pic`), one at a time or in a batch. From the command line, `bztoolbox pic` converts files or whole folders.

## Steam Workshop publishing

The Workshop page is intended to take a project from "looks ready" to uploaded without needing the old Battlezone uploader.

It can:

- detect or configure SteamCMD
- keep a local profile for each mod folder
- link a project to an existing owned Workshop item
- load Workshop metadata into the editor
- run Battlezone-specific readiness checks
- show files changed since the last publish
- apply supported one-click fixes for common content problems
- handle Steam Guard/mobile-approval states during upload
- publish through your running Steam client, with SteamCMD as the fallback

**Workshop uploads go through your running Steam client; SteamCMD is only needed as a fallback when Steam is not running.**

## Installation

Prebuilt releases are available for **Windows, macOS, and Linux**.

Download the latest build from the [Releases page](https://github.com/GrizzlyOne95/Battlezone98_Modding_Toolbox/releases/latest).

### Windows

Run `BZModdingToolbox-<version>-windows-setup.exe`.

- It installs for your account without an administrator prompt, or for all users if you choose.
- It adds a Start menu entry and registers under **Settings -> Apps** with its version and publisher.
- It can add an **Open in BZ Modding Toolbox** entry to the right-click menu of folders, and put the `bztoolbox` command line on `PATH`.
- To upgrade, run a newer setup (or use the toolbox's update banner). Setup shows that version's patch notes before changing files. It recognises the installed copy and updates it in place: same folder and options, no licence or options pages, and your settings and project profiles are kept. It asks before replacing a newer version with an older one.
- Uninstall from **Settings -> Apps**. It asks whether to delete your settings too.

Prefer not to install? `BZModdingToolbox-<version>-windows-portable.zip` is the same program: extract it and run `BZModdingToolbox.exe`. The command-line version is `bztoolbox.exe` in the same folder.

### macOS

Open `BZModdingToolbox-<version>-macos.dmg` and drag `BZModdingToolbox.app` into **Applications**.

Current builds are unsigned, so macOS may require **right-click -> Open** the first time.

### Linux

Extract the Linux archive and run `BZModdingToolbox/install.sh`. It installs for your user under `~/.local` (or for everyone under `/opt` with `sudo`) and adds a menu entry and the `BZModdingToolbox` / `bztoolbox` commands. Running a newer release's `install.sh` updates the installed copy in place. `install.sh --uninstall` removes it and `install.sh --purge` removes your settings too.

You can also run `BZModdingToolbox/BZModdingToolbox` straight from the extracted folder.

### Updates

The toolbox checks for a new release at most once a day and shows a banner when there is one. **View patch notes** displays the release changes inside the app. On installed Windows copies, **Update now** opens the same review before downloading and running setup; cancelling leaves the current version alone. Other copies get a link to the right download. The release notes are also included in every downloaded package. Turn the check off, or check now, under **Settings -> General**.

### Where your settings live

The toolbox never writes next to its program files. Settings, project profiles and caches are kept in one folder per user:

- Windows: `%APPDATA%\BattlezoneModdingToolbox`
- macOS: `~/Library/Application Support/BattlezoneModdingToolbox`
- Linux: `~/.config/BattlezoneModdingToolbox`

**Settings -> General** shows the folder. Set `BZTOOLBOX_HOME` to use a different one, or run `bztoolbox clean-user-data` to delete it along with the saved Steam API key.

### No extra modding utilities required

Release builds are intended to be self-contained. You do **not** need to separately install Python, FFmpeg, Blender, Ogre command-line tools, or an LZO library for the normal toolbox features.

SteamCMD is only needed to publish to the Steam Workshop without the Steam client running.

## Command line

Most users can stay entirely in the GUI, but the toolbox also exposes the shared core through `bztoolbox` for automation and batch work.

A few examples:

```text
bztoolbox
bztoolbox help

bztoolbox validate MyMod
bztoolbox deps MyMod
bztoolbox bzn-deps mission.bzn
bztoolbox gui --project MyMod

bztoolbox zfs list archive.zfs
bztoolbox zfs extract archive.zfs
bztoolbox zfs verify archive.zfs

bztoolbox pak list bumps.pak
bztoolbox pak extract bumps.pak -g -o out
bztoolbox pak extract data.pak -g --pic-to png -o out
bztoolbox pak pack new.pak folder

bztoolbox pic old_textures -o png
bztoolbox pic png --to pic

bztoolbox model-fix old.vdf old.sdf            # what Redux would reject
bztoolbox model-fix old.vdf --out fixed         # write fixed copies
bztoolbox vise setup.exe --out recovered        # files inside an Installer VISE setup

bztoolbox terrain ...
bztoolbox textures ...
bztoolbox meshes ...
bztoolbox odf ...
```

Run `bztoolbox help` or the help command for a specific module to see the available options.

## What happened to the standalone tools?

This project consolidates the functionality of eleven Battlezone modding utilities:

- BZN Toolbox
- WorldBuilder
- HeightmapGen
- Localization Tool
- Workshop Uploader
- HoloTextGen
- Font Generator
- OgreMeshTools
- ZFS Specialist
- TextureManager
- AudioTool

They now share one application shell, project model, validation system, file-format core, packaging process, and cross-platform release.

The original per-tool documentation has been retained under [`docs/`](docs/) for anyone who needs detailed format notes, conversion references, reverse-engineering research, or module-specific usage information.

## Running from source

Python 3.10+ with Tk is required.

```bash
pip install -r requirements.txt
python -m bztoolbox
```

To run the test suite:

```bash
pip install pytest
python -m pytest
```

For more information about the internals, see:

- [Architecture](docs/ARCHITECTURE.md)
- [Consolidation and migration notes](docs/MIGRATION.md)
- [Licensing](LICENSING.md)
- [Third-party notices](THIRD_PARTY_NOTICES.md)

## Contributing

Bug reports, compatibility findings, documentation improvements, and focused pull requests are welcome.

For format or engine-behavior issues, providing the smallest reproducible Battlezone asset or test case possible is especially useful.

## License

MIT. See [LICENSE](LICENSE), [LICENSING.md](LICENSING.md), and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
