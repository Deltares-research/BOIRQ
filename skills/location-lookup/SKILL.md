---
name: location-lookup
description: Use this skill when a user refers to a location approximately (city, landmark, river or waterbody, reach code, km marker or RD coordinates) and you need the exact HRD location code (for example as_0091_AM_km0261) before querying BOI or HRD data.
---

# Location Lookup Skill

## Overview

BOI and HRD queries need an exact location code, `Name` in HRD (`HRDLocations`) or `locatie_code` in BOI (`locaties`). Users rarely know these codes. This skill resolves approximate input to the nearest real codes.

Code format: `as_NNNN_XX_kmNNNN`
- `XX` is the reach code (`AM` = Amer, `WA` = Waal, `LE` = Lek, ...).
- `kmNNNN` is the chainage in decimetres, so `km0261` = 26.1 km.
- X/Y coordinates are Dutch RD New (EPSG:28992) in metres.

## Instructions

1. Pick the input that best matches what the user said:
   - city or landmark ("near Gorinchem", "at the Maeslantkering") -> `--place`
   - river or waterbody ("along the Lek") -> `--place` or `--reach`
   - reach code ("AM") -> `--reach`
   - river km marker ("Waal around km 130") -> `--reach WA --chainage-km 130`
   - coordinates -> `--x` and `--y`
2. Run `scripts/find_location.py`. Always run it before the SQL query, even when you think you know the code.
3. Use the exact `Name` returned in the SQL query (see the `boi-sql-query` skill). Names are identical in both databases.
4. If several candidates are returned and the user's intent is ambiguous, state which one you chose and why, or ask the user.
5. For "along the <river>" questions, use `--reach` with a larger `-n` (up to 20), or query all locations of that reach with SQL.

## Usage

```bash
python skills/location-lookup/scripts/find_location.py --place Gorinchem
python skills/location-lookup/scripts/find_location.py --reach WA --chainage-km 130 -n 3
python skills/location-lookup/scripts/find_location.py --x 128000 --y 425000
```

## Rules

- Place coordinates in `assets/places.json` are approximate, so the nearest location may be a few km away. Tell the user.
- Never guess a location code. If nothing is found, say so and list what you tried.
- Reach codes marked "unknown" in `references/reach_codes.md` exist in the data but have no confirmed waterbody name.
- Only locations in the HRD database exist. A place with no nearby location is not covered by this dataset.
