---
name: boi-sql-query
description: Use this skill to answer questions about Hydra-NL / BOI hydraulic data (design water levels, return periods, bed levels, wind direction, Rhine discharge, barrier open/closed) by writing and running read-only SQL against the BOI output and HRD SQLite databases. Also use it for decimeringshoogte (decimation height) questions, that is the water level change per factor-10 change in exceedance probability.
---

# BOI SQL Query Skill

## Overview

Two SQLite databases are available:

| Database | Default path | Contains |
|---|---|---|
| BOI output | `data/boi_output.sqlite` | Design water levels per return period (`waterstanden`), locations, illustration points |
| HRD | `data/testset VOW AI BER/B2035_Benedenrijn_aslocaties_v01bs.sqlite` | Raw Hydra-NL simulations (location x barrier x wind direction -> ZWL) |

Use BOI output for return-period questions and HRD for raw simulated levels.

## Instructions

1. Resolve the location first. If the user gives a place name (for example "Gorinchem") instead of a code like `as_0091_AM_km0261`, use the `find_location` tool.
2. Read `references/query_patterns.md` for join patterns. Read `references/schema_cheatsheet.md` only if a column or table is unclear.
3. Write a single `SELECT` statement. Never modify data.
4. Run it with `scripts/run_sql.py` (see usage below). It rejects non-SELECT statements and returns all matching rows (no row limit unless `BOI_MAX_ROWS` is set).
5. Never add `LIMIT` clauses or cut the result yourself, unless the user asks for a top-N. Show and report every row returned; if the result is long, present it complete and add a short summary.
6. Answer using `assets/answer_template.md`: state the result, the units (m+NAP, m3/s, degrees), the database used and the executed SQL.
7. If the user asks for a plot or map, hand the result to the `visualisation` skill.
8. For decimeringshoogte (decimation height) questions, you MUST read `references/decimering.md` first, then use the "decimeringshoogte for one or more locations" pattern in `query_patterns.md`. Do not search the documentation for it and never use the `frequentielijn` table. If the user gives no return periods, use 100 and 1000 years.

## Usage

```bash
python skills/boi-sql-query/scripts/run_sql.py --db boi --query "SELECT ..."
python skills/boi-sql-query/scripts/run_sql.py --db hrd --query "SELECT ..." --json
```

`--db` accepts `boi`, `hrd`, or a path to a `.sqlite` file.

## Rules

- Water levels are in m+NAP. Wind direction is in degrees, discharge in m3/s.
- For HRD, always join `HydroDynamicResultData` with `HRDResultColumnId = 1` (ZWL).
- Barrier: `ClosingSituationId` 1 = open, 2 = closed.
- Do not query the empty HRD tables listed in `references/schema_cheatsheet.md`.
- Wind directions are discrete (16 compass points). Map a requested value such as 247 degrees to the nearest one (247.5).
- Never invent values. If the query returns no rows, say so and suggest what to check.
