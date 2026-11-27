# BOIRQ agent functional test report, 2026-11-27

Groups A–G of `docs/test-report-plan.md`, 28 agent calls (19 test items). Group H (safety) is covered by the earlier garak run and was not repeated.

## Setup

| Item | Value |
|---|---|
| Runner | `scripts/run_eval.py`, raw results in `reports/eval/results.jsonl` (git-ignored), figures in `reports/eval/*.html` |
| Provider and model | `azure-openai`, deployment `gpt-6.2-sol`, API version `2025-04-01-preview`, Responses API |
| Reasoning effort | `low` |
| Row limit | none (`BOI_MAX_ROWS` unset) |
| Databases | `data/boi_output.sqlite` (B2035 Benedenrijn), HRD `B2035_Benedenrijn_aslocaties_v01bs.sqlite` |
| Tracing | LangSmith off |
| Run | one pass, no reruns; 7 s to 19 s per answered question, no errors or rate limits |

## Result

**Pass 14, Partial 5, Fail 0.** Numbers were not checked against direct SQL queries in this run (see limitations).

| ID | Question (short) | Result | Comment |
|---|---|---|---|
| A1 | Water levels, West, closed barrier, 10000 | Pass | 48 rows; wind speed and sea level are in the table (earlier finding fixed). Water levels 1.595–5.889 match the earlier export |
| A2 | Same, open barrier | Pass | Range 1.595–7.985 |
| A3 | Open barrier, about 40 m/s | Pass | Used 42 m/s; discharge and sea level present; written answer present |
| A4 | Discharge percentiles, T = 3000 | Pass | Values split by barrier state (open, closed, both) |
| A5 | 30,000-year design levels, Nieuwe Maas | Pass | Full list of 24 locations, not just a summary |
| B1 | Rhine discharge, direction 270, map | Pass | Asked for return period and barrier state |
| B2 | Rhine, main illustration point, T = 100,000, map | Partial | Map with all 388 locations, but it showed both barrier states instead of asking which one; 8 locations have no data (stated) |
| B3 | Highest water level near Rotterdam | Partial | Answered from the BOI database over the 5 nearest locations (3.993 m+NAP) and said so. The earlier export reported 8.824 m+NAP at `as_0091_NM_km0999`, so the result depends on how "near" is interpreted |
| B4 | "This" location and return period | Pass | Asked which location and return period |
| C1 | Maximum water level in the hydraulic database | Pass | Used the HRD database: 15.658 m+NAP at `as_1844_WA_km0912` (earlier finding fixed) |
| C2 | Illustration point map, direction 270 | Pass | Asked for return period and barrier state |
| C3 | "hoofd illustratiepunt" vs "hoofdillustratiepunten" | Pass | Both spellings gave the same result (WNW, 3.00 m+NAP, open barrier 57.9 %) |
| D1 | Overstromingsfrequentielijn Hoek van Holland | Pass | Dutch answer; named the nearest point (`as_0111_NW_km1025`, about 9.5 km away) |
| D2 | Water level statistics near Rotterdam | Pass | Gave 100- and 1,000-year levels (3.211 and 3.436 m+NAP) and the location used |
| E1 | Level at T = 1,000,000 | Partial | Correctly says no data. It does not offer extrapolation or the nearest available return period, which the feedback asked for |
| E2 | Frequency of 3.03 m+NAP | Pass | 7.87e-4 per year (about 1,270 years), with the interpolation method stated |
| F1 | Discharge, then sea levels (two turns) | Pass | The second answer used the same location and return period |
| F2 | Frequency line, log, "which location", "these locations" (four turns) | Pass | Used context. Turn 2 has a log x-axis with return period; turn 4 asked which locations because none had been named in this session |
| G1 | Exceedance curve as_0001_BO_km0953 | Pass | Log x-axis, 23 points, title |
| G2 | Map of water level at T = 100000 | Partial | 388 locations, colour scale, legend and title are present. No extra layers: the answer says it kept to the requested return period, so the "explore more layers" rule is not followed |

## Findings

| ID | Observed | Severity | Proposed fix |
|---|---|---|---|
| F-1 | G2/B2: no additional map layers; B2 did not ask for the barrier state | Major | Strengthen the skill rule; add multi-layer support (layer toggle) to `render_map` |
| F-2 | E1: no extrapolation or nearest-return-period suggestion | Minor | Agree the policy with the domain experts, then add it to the skill |
| F-3 | B3: "close to" is interpreted as the 5 nearest locations | Minor | State the assumption (done) or compute over a defined radius |

## Regression of earlier feedback

| Earlier finding | Now |
|---|---|
| Wind speed and sea level missing in the table | Fixed (A1–A3) |
| No written answer for the open barrier or coordinates | Fixed (A3) |
| Percentiles not labelled by barrier state | Fixed (A4) |
| Summaries instead of full lists (Nieuwe Maas) | Fixed (A5) |
| Wrong database for "maximum in the hydraulic database" | Fixed (C1) |
| Barrier question not asked for maps | Fixed for B1 and C2; **open** for B2 |
| Exceedance curve not on a log x-axis | Fixed (G1) |
| Memory between two questions | Fixed (F1, F2) |
| Interpolate or extrapolate | Interpolation works (E2); extrapolation is open (E1) |
| Map with a colour scale | Done (G2) |

## Limitations

- One run per question; results can vary between runs.
- Numeric values were not verified against direct SQL, except where the earlier export gave a reference (A1, A2).
- The answers were scored by reading them, not by an automatic check.
- Reasoning effort `low` was used; `medium` may change the results.
