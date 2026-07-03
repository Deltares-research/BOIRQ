# BOI Output Database — Schema Documentation

This document describes every table and column in the SQLite database produced by the BOI (Beoordeling en Ontwerp Instrumentarium) hydraulic calculation pipeline. Column meanings are derived from the Hydra-NL output format as shown in `uitvoer.html`.

---

## Table: `datasets`

Represents one source dataset (a Hydra-NL calculation run / database file). All locations and results are linked to a dataset.

| Column | Type | Description |
|--------|------|-------------|
| `dataset_id` | INTEGER PK | Auto-incrementing primary key. |
| `naam` | TEXT | Human-readable name of the dataset (e.g. `B2035_Benedenrijn_aslocaties_v01bs`). |
| `hydra_nl_versie` | TEXT | Version of Hydra-NL used for the calculation (e.g. `2.9.1`). |
| `boi_standaard` | TEXT | BOI standard the calculation conforms to (e.g. `BOI2023`). |
| `zichtjaar` | INTEGER | Target year ("zichtjaar") of the scenario (e.g. `2035`). |
| `rivier` | TEXT | River system the dataset belongs to (e.g. `Rijn`, `Maas`). |
| `bron_database` | TEXT | File name of the source Hydra-NL SQLite database used as input (e.g. `B2035_Benedenrijn_aslocaties_v01bs.sqlite`). |

---

## Table: `locaties`

One row per calculation location within a dataset. A location corresponds to a specific point along a dike or river section.

| Column | Type | Description |
|--------|------|-------------|
| `locatie_id` | INTEGER PK | Auto-incrementing primary key. |
| `dataset_id` | INTEGER FK → `datasets` | The dataset this location belongs to. |
| `locatie_code` | TEXT | Unique location identifier as used in Hydra-NL (e.g. `as_0001_AM_km0252`). |
| `x_coordinaat` | INTEGER | Dutch RD-coordinate X in metres (Rijksdriehoeksmeting). |
| `y_coordinaat` | INTEGER | Dutch RD-coordinate Y in metres. |
| `gebruiker` | TEXT | Name of the user who ran the calculation (e.g. `WBItester`). |
| `gebruikersmodus` | TEXT | Calculation mode used (`Beoordelen` = assessment, `Ontwerpen` = design). |
| `datum_berekening` | TEXT | Date and time the calculation was performed (e.g. `12-10-2024 14:29:54`). |
| `berekeningstype` | TEXT | Type of result computed (`Waterstand` = water level). |
| `onz_verwachtingswaarde` | REAL | Expected value of the water-level uncertainty (m). Typically `0.00 m`. |
| `onz_std_geopend` | REAL | Standard deviation of water-level uncertainty for the **open** barrier scenario (m). |
| `onz_std_gesloten` | REAL | Standard deviation of water-level uncertainty for the **closed** barrier scenario (m). |
| `onz_aantal_waarden` | INTEGER | Number of sample values used to estimate the uncertainty parameters. |

> **Unique constraint:** `(dataset_id, locatie_code)` — a location code must be unique within a dataset.

---

## Table: `waterstanden`

Design water levels at each location for a set of return periods. These are the headline results reported at the top of `uitvoer.html` (the "Frequentie / Waterstand" table).

| Column | Type | Description |
|--------|------|-------------|
| `waterstand_id` | INTEGER PK | Auto-incrementing primary key. |
| `locatie_id` | INTEGER FK → `locaties` | The location these water levels belong to. |
| `terugkeertijd_jaar` | INTEGER | Return period in years (e.g. `10`, `100`, `1000`, `10000`, `100000`). |
| `waterstand_m_nap` | REAL | Design water level in metres above NAP (Dutch Ordnance Datum) for this return period. |
| `overschrijdingsfrequentie` | REAL | Exceedance frequency per year corresponding to the return period (= 1 / `terugkeertijd_jaar`), e.g. `1.00E-02` for T=100 yr. |

---

## Table: `illustratiepunten`

Illustration points (scenario combinations) that jointly produce the exceedance frequency for a given water level. Each row is one wind-direction scenario for either the open or closed Europoort Barrier (Europoortkering), for a specific return period.

| Column | Type | Description |
|--------|------|-------------|
| `ip_id` | INTEGER PK | Auto-incrementing primary key. |
| `locatie_id` | INTEGER FK → `locaties` | The location these points belong to. |
| `terugkeertijd_jaar` | INTEGER | Return period in years. |
| `windrichting` | TEXT | Wind direction (compass point in Dutch notation: `N`, `NNO`, `NO`, `ONO`, `O`, `OZO`, `ZO`, `ZZO`, `Z`, `ZZW`, `ZW`, `WZW`, `W`, `WNW`, `NW`, `NNW`). |
| `kering_status` | TEXT | Barrier status: `Geopend` (open) or `Gesloten` (closed). |
| `zeewaterstand_m_nap` | REAL | Sea water level at Maasmond (Hook of Holland) in m+NAP for this scenario. `NULL` when the direction is not relevant for the barrier status. |
| `rijnafvoer_m3s` | REAL | Rhine discharge at Lobith in m³/s for this scenario. `NULL` when not applicable. |
| `windsnelheid_ms` | REAL | Potential wind speed at Schiphol in m/s for this scenario. `NULL` when not applicable. |
| `waterstand_m_nap` | REAL | Local water level at the calculation location in m+NAP for this scenario. |
| `ov_freq_per_whj` | REAL | Contribution to exceedance frequency in units of ×0.001 per winter half-year (WHJ) for this wind direction. |
| `ov_freq_pct` | REAL | Contribution to exceedance frequency as a percentage of the total for this return period. |
| `onz_waterstand_m` | REAL | Increase in water level due to **water-level uncertainty** (h onz.) in metres. Already incorporated into the reported water level. |
| `onz_f_hm0` | REAL | Multiplication factor for significant wave height (Hm0) due to wave-height uncertainty (f_Hm0). Already applied. |
| `onz_f_tm10` | REAL | Multiplication factor for spectral wave period (Tm-1,0) due to uncertainty (f_Tm-1,0). Already applied. |
| `onz_f_tp` | REAL | Multiplication factor for peak wave period (Tp) due to uncertainty (f_Tp). Already applied. |

> **Note on uncertainty columns:** The HTML states *"let op: deze zijn reeds verwerkt in de weergegeven waterstanden/golfparameters"* — uncertainty values are already incorporated into the reported water levels and wave parameters.

---

## Table: `hoofdillustratiepunten`

Main (dominant) illustration point for each return period and barrier status. This is the single wind-direction scenario that contributes most to the exceedance frequency — the representative design scenario.

| Column | Type | Description |
|--------|------|-------------|
| `hip_id` | INTEGER PK | Auto-incrementing primary key. |
| `locatie_id` | INTEGER FK → `locaties` | The location this main illustration point belongs to. |
| `terugkeertijd_jaar` | INTEGER | Return period in years. |
| `kering_status` | TEXT | Barrier status: `Geopend` (open) or `Gesloten` (closed). |
| `bijdrage_ov_freq_pct` | REAL | Total contribution of this barrier status to the exceedance frequency as a percentage (e.g. `92.6%` for open barrier at T=10 yr). |
| `windrichting` | TEXT | Dominant wind direction for this barrier status and return period (e.g. `WNW`). |
| `windrichting_bijdrage_pct` | REAL | Contribution of the dominant wind direction to the exceedance frequency as a percentage. |
| `zeewaterstand_m_nap` | REAL | Sea water level at Maasmond in m+NAP for the dominant scenario. |
| `rijnafvoer_m3s` | REAL | Rhine discharge at Lobith in m³/s for the dominant scenario. |
| `windsnelheid_ms` | REAL | Potential wind speed at Schiphol in m/s for the dominant scenario. |
| `waterstand_m_nap` | REAL | Local water level at the location in m+NAP for the dominant scenario. |
| `onz_waterstand_m` | REAL | Water-level uncertainty increase (h onz.) in metres for the dominant scenario. |

---

## Table: `percentielen`

Aggregated percentile values of key hydraulic parameters (Rhine discharge, sea water level, wind speed) at each return period, collapsed across all wind directions. Corresponds to the "Percentielen van de Rijnafvoer / zeewaterstand / windsnelheid" tables in `uitvoer.html`.

| Column | Type | Description |
|--------|------|-------------|
| `percentiel_id` | INTEGER PK | Auto-incrementing primary key. |
| `locatie_id` | INTEGER FK → `locaties` | The location these percentiles belong to. |
| `terugkeertijd_jaar` | INTEGER | Return period in years. |
| `parameter` | TEXT | The hydraulic parameter: `rijnafvoer_m3s`, `zeewaterstand_m_nap`, or `windsnelheid_ms`. |
| `percentiel` | INTEGER | Percentile level: `5`, `10`, `25`, `50`, `75`, `90`, or `95`. |
| `kering_categorie` | TEXT | Barrier aggregation category: `open_dicht` (combined), `open` (open barrier only), or `dicht` (closed barrier only). |
| `waarde` | REAL | The parameter value at this percentile (units depend on `parameter`). |

---

## Table: `percentielen_per_windrichting`

Percentile values of sea water level and wind speed broken down per wind direction and barrier status. Corresponds to the "Zeewaterstandspercentielen / Windsnelheidspercentielen bij gegeven windrichting" tables in `uitvoer.html`.

| Column | Type | Description |
|--------|------|-------------|
| `pwr_id` | INTEGER PK | Auto-incrementing primary key. |
| `locatie_id` | INTEGER FK → `locaties` | The location these percentiles belong to. |
| `terugkeertijd_jaar` | INTEGER | Return period in years. |
| `parameter` | TEXT | The parameter: `zeewaterstand_m_nap` or `windsnelheid_ms`. |
| `kering_categorie` | TEXT | Barrier category: `onafhankelijk` (independent of barrier status), `geopend` (open barrier), or `gesloten` (closed barrier). |
| `windrichting` | TEXT | Wind direction (compass point in Dutch notation, same 16-point compass as `illustratiepunten`). |
| `windrichting_bijdrage_pct` | REAL | Contribution of this wind direction to the total exceedance frequency as a percentage (the "percentage" row in the HTML tables). |
| `percentiel` | INTEGER | Percentile level: `5`, `10`, `25`, `50`, `75`, `90`, or `95`. |
| `waarde` | REAL | The parameter value at this percentile. `NULL` when the wind direction contributes `0.0%` (shown as `-----` in the HTML). |

---

## Table: `frequentielijn`

The full frequency curve (exceedance frequency as a function of water level) for each location. This can be used to plot or interpolate the water level–frequency relationship beyond the standard return periods.

| Column | Type | Description |
|--------|------|-------------|
| `freq_id` | INTEGER PK | Auto-incrementing primary key. |
| `locatie_id` | INTEGER FK → `locaties` | The location this frequency curve belongs to. |
| `waterstand_m_nap` | REAL | Water level in m+NAP. |
| `overschrijdingsfrequentie` | REAL | Exceedance frequency per year at this water level. |

---

## Reference: Wind Direction Codes

All `windrichting` columns use 16-point Dutch compass notation:

| Code | Meaning |
|------|---------|
| `N` | Noord (North) |
| `NNO` | Noord-Noordoost |
| `NO` | Noordoost |
| `ONO` | Oost-Noordoost |
| `O` | Oost (East) |
| `OZO` | Oost-Zuidoost |
| `ZO` | Zuidoost |
| `ZZO` | Zuid-Zuidoost |
| `Z` | Zuid (South) |
| `ZZW` | Zuid-Zuidwest |
| `ZW` | Zuidwest |
| `WZW` | West-Zuidwest |
| `W` | West |
| `WNW` | West-Noordwest |
| `NW` | Noordwest |
| `NNW` | Noord-Noordwest |

---

## Reference: Barrier Status Values (`kering_status`)

| Value | Meaning |
|-------|---------|
| `Geopend` | Europoort Barrier (Europoortkering) is open — tide and storm surge propagate freely into the Rhine delta. |
| `Gesloten` | Europoort Barrier is closed — higher sea water levels are required to produce the same local water level. |

---

## Entity Relationship Summary

```
datasets (1) ──< locaties (1) ──< waterstanden
                              ──< illustratiepunten
                              ──< hoofdillustratiepunten
                              ──< percentielen
                              ──< percentielen_per_windrichting
                              ──< frequentielijn
```
