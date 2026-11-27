# Schema cheat sheet

Full details: `src/agent/domain_knowledge.md` (HRD) and `src/database_creator/database_schema_docs.md` (BOI).

## BOI output (Dutch column names)

| Table | Key columns |
|---|---|
| `datasets` | `dataset_id`, `naam`, `zichtjaar`, `rivier`, `boi_standaard` |
| `locaties` | `locatie_id`, `dataset_id`, `locatie_code`, `x_coordinaat`, `y_coordinaat`, `onz_std_geopend`, `onz_std_gesloten` |
| `waterstanden` | `locatie_id`, `terugkeertijd_jaar`, `waterstand_m_nap`, `overschrijdingsfrequentie` |
| `illustratiepunten` | `locatie_id`, `terugkeertijd_jaar`, `windrichting` (Dutch compass: N, NNO, NO, ... ) |
| `frequentielijn` | `locatie_id`, `waterstand_m_nap`, `overschrijdingsfrequentie` (continuous curve at uneven frequencies, NOT the design points; do not use for decimeringshoogte or return-period questions, use `waterstanden`) |

## HRD (Hydra Ring Database)

Workflow: `HRDLocations` -> `HydroDynamicData` -> `HydroDynamicInputData` + `HRDInputVariables` -> `HydroDynamicResultData`.

| ID | Meaning |
|---|---|
| `HRDInputColumnId` 1 | Discharge Rijn (m3/s) |
| `HRDInputColumnId` 3 | Wind speed (m/s) |
| `HRDInputColumnId` 4 | Waterlevel Hoek van Holland (m+NAP) |
| `HRDResultColumnId` 1 | ZWL, computed water level (m+NAP) |
| `ClosingSituationId` 1 / 2 | open / closed barrier |

Wind direction IDs: 1=225, 2=247.5, 3=270, 4=292.5, 5=315, 6=337.5, 7=360, 8=22.5, 9=45, 10=67.5, 11=90, 12=112.5, 13=135, 14=157.5, 15=180, 16=202.5 degrees. Prefer filtering on `HRDWindDirections.Direction`.

Empty tables (do not query): ClosingCriterions, ClosingScenarios, ClosingCriterionsPerDirection, BetaUClosingCriterions, AlphaClosingCriterions, AlphaPfImplic, PfImplic, Seiches, WaterLevel, Geometrie.

## Glossary

| Term | Meaning |
|---|---|
| BOI | Beoordelings- en Ontwerpinstrumentarium |
| HRD | Hydraulische Randvoorwaarden database |
| ZWL | Zekere waterlijn, computed water level |
| Terugkeertijd | Return period (years) |
| Decimeringshoogte | Water-level difference per factor-10 change in return period |
| Afvoer | Discharge |
| Zichtjaar | Target year of the scenario |
