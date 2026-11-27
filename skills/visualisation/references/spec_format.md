# Plot specification

Both the in-app visualizer (`src/agent/visualizer.py`) and `scripts/render.py` use the same declarative spec. Examples: `assets/spec_line_example.json`, `assets/spec_map_example.json`.

| Field | Used by | Meaning |
|---|---|---|
| `kind` | all | `none`, `line`, `bar`, `scatter`, `contour`, `map` |
| `reason` | all | One sentence explaining the choice |
| `title` | all | Chart or map title |
| `sql` | all | Single read-only SELECT returning the plotted data |
| `x_field`, `y_field` | charts | Column names or aliases in the SELECT list |
| `series_field` | charts | Optional column that splits the data into series |
| `z_field`, `z_label` | contour | Column and label for the contoured value; `x_field`/`y_field` form the grid |
| `log_x` | `render.py` only | Set `true` for a logarithmic x-axis (return period) |
| `x_label`, `y_label` | charts | Axis labels including the unit |
| `label_field` | map | Marker label column, normally `locatie_code` |
| `value_field` | map | Numeric column shown in the popup; also colours the markers on a blue-to-red scale with a legend (legend title from `z_label`) |
| `x_coord_field`, `y_coord_field` | map | RD New columns, default `x_coordinaat` / `y_coordinaat` |

## Choosing `kind`

| Situation | kind |
|---|---|
| Single number or definition, nothing to plot | `none` |
| Water level vs return period, frequency curves | `line` |
| Comparison across wind directions or locations | `bar` |
| Discharge vs water level | `scatter` |
| ZWL over a sea level x discharge grid at fixed wind | `contour` |
| ZWL vs wind speed, one line per sea level | `line` (with `series_field`) |
| Several locations, "along the Lek", "near Rotterdam" | `map` |

## Conventions

- Water levels in m+NAP, return period in years (log x-axis when it spans several decades), discharge in m3/s, wind in degrees.
- Map queries must come from `locaties` and return `locatie_code`, `x_coordinaat`, `y_coordinaat`, optionally one numeric value column.
- Coordinates are RD New (EPSG:28992) and are converted to WGS84 for the map.
- Do not add `LIMIT` unless the user asks for it; plot all rows returned (at most 5000 rows are fetched).
- If a chart adds nothing, return `kind: none` with a reason.
