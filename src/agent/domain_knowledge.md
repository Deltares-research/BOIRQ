# HRD Database Domain Knowledge
# B2035_Benedenrijn_aslocaties_v01bs — Hydra Ring Database

This is the **Hydra Ring Database (HRD)** for the Benedenrijn tidal river reaches (Rhine), scenario B2035.
It stores the raw hydraulic model simulation results (Hydra-NL) used in Dutch flood risk assessments (BOI).
The database does NOT contain pre-calculated return periods — it stores the full set of hydraulic
simulation inputs and the resulting water levels.

## Table categories

**Useful / queryable tables** (always prefer these):
HRDLocations, HydroDynamicData, HydroDynamicInputData, HRDInputVariables,
HydroDynamicResultData, HRDResultVariables, ClosingSituations, HRDWindDirections,
UncertaintyModelFactor

**General metadata tables** (less relevant for data queries — rarely need to join):
General, Afvoeren D-Hydro, Sluitfunctie Europoortkering

**Empty tables** (no data, do NOT query):
ClosingCriterions, ClosingScenarios, ClosingCriterionsPerDirection,
BetaUClosingCriterions, AlphaClosingCriterions, AlphaPfImplic,
PfImplic, Seiches, WaterLevel, Geometrie

---

## Recommended query workflow

1. **Start with HRDLocations** — filter by Name or by x/y coordinates to find the location(s) of interest.
2. **Join HydroDynamicData** — this gives the list of all (closing situation, wind direction) combinations
   that were simulated for each location.
3. **Join HydroDynamicInputData + HRDInputVariables** — to get the driving variables
   (Rhine discharge, wind speed, sea level at Hoek van Holland) for each simulation.
4. **Join HydroDynamicResultData** — to get the computed water level (ZWL) output for each simulation.

---


## General

METADATA TABLE — rarely useful for data queries.
Single row with general dataset info: region name ("Tidal river reaches Rhine"),
track ID (3000), coordinate system (EPSG:28992 Dutch RD New), and creation date.

---

## LocationTypes

Lookup table for location type (Axis, Toe, Axis and Toe, Near shore lake, Near shore coastal).
Most locations in this dataset are type 1 (Axis).

---

## HRDLocations

**STEP 1 of every query — always start here.**
Contains all 388 locations that were actually calculated during the Hydra-NL run.
- HRDLocationId: numeric primary key (e.g. 38020001)
- Name: human-readable location code, format "as_NNNN_XX_kmNNNN"
  (XX = reach code, e.g. AM = Amerongen; kmNNNN = chainage in decimetres)
- XCoordinate / YCoordinate: Dutch RD New coordinates in metres (EPSG:28992).
  Filter by coordinate range to find locations in a geographic area.
- WaterLevelCorrection: additive correction on computed water levels (normally 0.0)
- BedLevel: bed level at the location in m+NAP

Use this table to:
  - Find a location by name: WHERE Name = 'as_0001_AM_km0252'
  - Find locations in an area: WHERE XCoordinate BETWEEN x1 AND x2 AND YCoordinate BETWEEN y1 AND y2
  - List all locations: SELECT Name, XCoordinate, YCoordinate FROM HRDLocations

---

## ClosingSituations

Lookup table for the storm-surge barrier status — only 2 rows:
- ClosingSituationId = 1 → "open barrier"   (barrier is open, tidal influence applies)
- ClosingSituationId = 2 → "closed barrier"  (barrier is closed, Rhine discharge dominates)
HydroDynamicData lists simulations for both situations; always join on ClosingSituationId.

---

## HRDWindDirections

Lookup table mapping HRDWindDirectionId → wind direction in degrees (16 compass points).
  ID 1=225° (SW), 2=247.5° (WSW), 3=270° (W), 4=292.5° (WNW), 5=315° (NW),
  6=337.5° (NNW), 7=360° (N), 8=22.5° (NNE), 9=45° (NE), 10=67.5° (ENE),
  11=90° (E), 12=112.5° (ESE), 13=135° (SE), 14=157.5° (SSE), 15=180° (S), 16=202.5° (SSW).
Always join via HRDWindDirectionId. Wind is stored in degrees — use wd.Direction for filtering.

---

## HRDInputVariables

**Maps HRDInputColumnId to the type of each driving (input) variable** — 3 rows:
- HRDInputColumnId = 1 → "Discharge Rijn"   — Rhine discharge at Lobith in m³/s
- HRDInputColumnId = 3 → "Wind speed"        — wind speed in m/s
- HRDInputColumnId = 4 → "Waterlevel HvH"    — sea level at Hoek van Holland in m+NAP
Join this table to HydroDynamicInputData on HRDInputColumnId to label input values by type.
OR use the IDs directly as filters when joining HydroDynamicInputData.

---

## HRDResultVariables

Maps HRDResultColumnId to the result variable — only 1 row:
- HRDResultColumnId = 1 → "ZWL" — computed water level (Zekere WaterLijn) in m+NAP
Always filter AND res.HRDResultColumnId = 1 when joining HydroDynamicResultData.

---

## HydroDynamicData

**STEP 2 — the central join table (3,338,352 rows).**
Each row represents one unique combination of (location × closing situation × wind direction)
that was simulated in Hydra-NL. It acts as the hub to connect:
  - HRDLocations    (which location)
  - ClosingSituations (barrier open or closed)
  - HRDWindDirections (which wind direction)
  - HydroDynamicInputData (driving variable values for this simulation)
  - HydroDynamicResultData (computed water level for this simulation)

---

## HydroDynamicInputData

**STEP 3 — driving variable values for each simulation (10,015,056 rows).**
Each HydroDynamicDataId has up to 3 rows (one per input variable type).
- HydroDynamicDataId: links to HydroDynamicData
- HRDInputColumnId: variable type (1=Discharge Rijn, 3=Wind speed, 4=Waterlevel HvH)
- Value: numeric value in the unit of that variable

To get all three inputs side by side, join three times with different aliases:
  JOIN HydroDynamicInputData inp1 ON hdd.HydroDynamicDataId = inp1.HydroDynamicDataId
       AND inp1.HRDInputColumnId = 1   -- Discharge Rijn (m³/s)
  JOIN HydroDynamicInputData inp3 ON hdd.HydroDynamicDataId = inp3.HydroDynamicDataId
       AND inp3.HRDInputColumnId = 3   -- Wind speed (m/s)
  JOIN HydroDynamicInputData inp4 ON hdd.HydroDynamicDataId = inp4.HydroDynamicDataId
       AND inp4.HRDInputColumnId = 4   -- Sea level HvH (m+NAP)

---

## HydroDynamicResultData

**STEP 4 — the output: computed water levels (3,338,352 rows).**
One row per simulation, containing the Hydra-NL result:
- HydroDynamicDataId: links back to HydroDynamicData
- HRDResultColumnId: always 1 (ZWL)
- Value: water level in m+NAP
Always include AND res.HRDResultColumnId = 1 in your JOIN condition.

---

## UncertaintyModelFactor

Model uncertainty correction factors per (location, barrier status) — 776 rows.
- Mean: mean additive correction to the water level
- Standarddeviation: standard deviation of the model factor
Not critical for most queries. Use only when uncertainty-adjusted results are explicitly needed.

---

## Afvoeren D-Hydro

METADATA TABLE — inputs for previously performed D-Hydro hydraulic model calculations (12 rows).
Contains correlated discharge values at multiple Rhine/Meuse stations:
Rijn_Lobith, Lek_Hagestein, Waal_Tiel, Maas_Lith (all in m³/s).
Useful for understanding boundary conditions but not directly linked to the HydroDynamic tables.

---

## Sluitfunctie Europoortkering

METADATA TABLE — generic closing-function inputs for the Europoortkering barrier (504 rows).
Defines conditions under which the barrier closes as a function of wind direction, discharge,
wind speed, sea level, and predicted water levels at Rotterdam and Dordrecht.
Should generally be ignored for data queries; use ClosingSituations instead.

---

## Empty tables (no data — do not query)

The following tables exist in the schema but contain zero rows in this database:
ClosingCriterions, ClosingScenarios, ClosingCriterionsPerDirection,
BetaUClosingCriterions, AlphaClosingCriterions, AlphaPfImplic,
PfImplic, Seiches, WaterLevel, Geometrie.

## Sluitfunctie Europoortkering

Closing function / rule for the Europoortkering (Rotterdam Waterway barrier) — 504 rows.
Defines the conditions under which the barrier closes, as a function of:
- Windrichting (degrees), Afvoer (m³/s), Windsnelheid (m/s), Zeewaterstand (m+NAP)
- Predicted water levels at Rotterdam and Dordrecht
Useful for understanding when ClosingSituationId = 2 (closed barrier) is expected to apply.
