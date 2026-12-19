# Battlezone 98 Redux runtime LGT generator — spec

Source: `battlezone98redux.exe` (GOG), decompiled in Ghidra (bzr-ghidra MCP), 2026-12-19.
Reference implementation: `lgt_game_bake.py` (same folder). Verified against 9 game-written files:
mean abs diff ≤ 0.0001, exact match 99.989–100 %, max diff 1 (float truncation at the ×256 step).

| Sample | Time | Sun idx | MAD | Exact |
|---|---|---|---|---|
| hellgate* | 1200 | 4 | 0.0001 | 99.990 % |
| 3_towers | 1100 | 4 | 0.0000 | 99.996 % |
| call2arm | 900 | 3 | 0.0000 | 99.997 % |
| dustbowl | 900 | 3 | 0.0000 | 100.000 % |
| alyard | 1600 | 6 | 0.0000 | 99.998 % |
| fgm0657 | 645 | 2 | 0.0000 | 99.999 % |
| fgm0026 | 900 | 3 | 0.0000 | 100.000 % |
| lotgst01 | 900 | 3 | 0.0001 | 99.989 % |
| nmterr13 | 1200 | 4 | 0.0000 | 99.997 % |

\* `addon\hellgate.lgt` was baked from the stale `addon\hellgate.hg2` in the addon root, not the newer
`Legacy Instant Action\hellgate.hg2`. Against the newer hg2 it reads MAD 2.64 / 45 % exact. The
algorithm is right; that root lgt is out of date.

## Functions

| Address | Role |
|---|---|
| `0x0077dcb0` | Load or generate the LGT. Allocates, tries to load, otherwise loops cells, runs shadows, applies the floor, writes the file |
| `0x0077dc00` | Per cell: normal · sun → byte |
| `0x0077d7c0` | 6-neighbour weighted normal |
| `0x0077d410` | height float = `(raw & 0xFFF) * 0.02` |
| `0x0077d640` | height int = `raw & 0xFFF` (used by shadows) |
| `0x00492d60` / `0x0050ce30` | height / light cell address (128×128 zone table, cell coord + 0x1800) |
| `0x00783630` | Shadow pass ("Building shadows...") |
| `0x00780160` | TRN load: reads `[NormalView] Time` (default 1200), calls `0x0068a230(Time/100)` |
| `0x0068a230` / `0x0068a150` | Sun preset index and sun vector → `DAT_02ceb830` (x, y, z) |
| `0x0077e230` | Zone table setup. Missing zones point to a dummy zone filled with `(short)(int)([Size] Height / 0.1)` |
| `0x0077e490` | Reads Ambient / ShadowLuma / TerrainShadowLuma / carAmbient. **None of these are used by the LGT bake** |

## Load / write behaviour (0x0077dcb0)
- Size = `(presentZones + 1) * 65536` bytes. Block 0 is the border, block k = k-th present zone in zone-table order:
  zone index `(zoneZ+24)*128 + 24 + zoneX`, z-major, so blocks follow the HG2 zone order (south-west first, x fastest).
- It loads `<trn basename>.lgt` through the resource system. The file is used only if its size matches exactly.
- Otherwise it opens `<DAT_02cf3000><sep><trn name with .lgt>` (the writable addon dir) with `"r+bc"`, falling back
  to `"w+bc"`. It computes the map, then `fwrite`s the whole buffer.

## Sun vector
- `hour = Time / 100` (C int division). `idx = (((hour + 2) % 24) * 8) / 24`.
- Angle table at `0x8ed6e8`, stride 20 bytes (radians):
  idx 0 30°, 1 70°, 2 75°, 3 55°, 4 10°, 5 45°, 6 70°, 7 75°.
  The hour ranges are: 22–00 → 0, 01–03 → 1, 04–06 → 2, 07–09 → 3, 10–12 → 4, 13–15 → 5, 16–18 → 6, 19–21 → 7.
- Quaternion about axis (0,0,1) (`0x8ed6d4`) by angle `a`. It rotates (0,1,0), giving
  **L = (sin a, cos a, 0)** (x east, y up, z north). Computed in float32: `s=sin(a/2), c=cos(a/2)`,
  `Lx = (2s)·c`, `Ly = 1 − (2s)·s`, `Lz = 0`.
- No other TRN key (Azimuth, Elevation, Ambient, ...) affects it.

## Per-cell lighting (0x0077dc00 / 0x0077d7c0)
Heights `h(x,z) = float32((raw & 0xFFF) * 0.02)`. Grid spacing is taken as 1 (1 cell = 5 m, raw unit = 0.1 m).
Out-of-map neighbours read the dummy zone value `([Size] Height / 0.1) & 0xFFF` (default 0).
Let c = h(x,z), and with double-precision differences:
```
d12=h(x-1,z-1)-c  d13=h(x,z-1)-c  d14=h(x+1,z)-c  d15=h(x+1,z+1)-c  d16=h(x,z+1)-c  d17=h(x-1,z)-c
w1=rsqrt((d13-d12)^2+d13^2+1)  w2=rsqrt(d14^2+d13^2+1)  w3=rsqrt(d14^2+(d15-d14)^2+1)
w4=rsqrt((d15-d16)^2+d16^2+1)  w5=rsqrt(d17^2+d16^2+1)  w6=rsqrt(d17^2+(d17-d12)^2+1)
nx=(d13-d12)w1+d14w2+d14w3+(d15-d16)w4-d17w5-d17w6
ny=w1-w2-w3-w4-w5-w6
nz=-d13w1-d13w2+(d15-d14)w3+d16w4+d16w5+(d17-d12)w6
(nx,ny,nz) = float32 each, then multiplied by -rsqrt(nx²+ny²+nz²)
```
- `d = N·L`.
- byte = `0` if d < 1/256, `255` if d > 255/256, else `(int)(d*256)` (truncation).
- There is no ambient term.

## Shadows (0x00783630)
- Runs only if `Ly <= 0.999` (always true for the table). It uses integer heights `raw & 0xFFF` and marches along **x only**, per row z.
  - `step = float32(Ly*5 / (Lx*0.1))`, in raw units per cell.
- Lx > 0 for every preset, so the march runs from the east edge westward:
```
line = h[W-1] - step; line -= step          # quirk: double decrement before the first test (confirmed in asm)
for x = W-2 down to 0:
    if line > h[x]: light[x] = 0  (line kept)
    else:           line = h[x]
    line -= step
```
- The Lx ≤ 0 branch mirrors this from the west edge, with no double decrement. It is unreachable with the shipped table.

## Final
- Every byte below `56` (`DAT_008f05ec`) is set to 56. That covers shadowed cells, back-facing cells and the border block (memset 0 → 56).
- There is no blur or averaging.
- Shadow value = floor 56. Lit value = Lambert × 256. ShadowLuma and TerrainShadowLuma are runtime-only.
