---
name: visualisation
description: Use this skill for requests related to visualisation in order to create plots and visual representations of data.
---

# Visualisation Skill

## Overview

Visualising data retrieved for water safety analysis always should be plotted in a certain way to ensure clarity and accuracy.
Plots should be labeled appropriately, axes should be clearly defined, and color schemes should be chosen to enhance readability and interpretation of the data.
Consistency in visualisation style across different plots is also important to facilitate comparison and understanding.

## Workflow

1. Get the data with the `boi-sql-query` skill (resolve places with `location-lookup` first).
2. Choose the plot type below and write a spec as described in `references/spec_format.md` (examples in `assets/`).
3. Render it with `python skills/visualisation/scripts/render.py --spec spec.json --db boi --out visualization.html`.
4. If a plot adds nothing (single value, text-only answer), say so instead of plotting.

## Instructions

# Plot type load (ZWL) vs wind speed (Hydra-NL "Belasting bij verschillende meerpeilen")

Use the HRD database. Fix location, wind direction, closing situation and Rhine discharge, then plot ZWL (y, m+NAP) against wind speed (x, m/s) with one line per sea level at Hoek van Holland (`series_field`). Example: `assets/spec_load_vs_windspeed_example.json`.
Our data shows water level at a river location, not wave overtopping load, and sea levels run 1.2-8 m+NAP. Say so when comparing with Hydra-NL screenshots.

# Plot type contours of sea level vs discharge ("Contouren")

Use the HRD database with `kind: contour`. Fix location, wind direction, closing situation and wind speed, then draw ZWL contours over sea level (x) and discharge (y). The grid is coarse (6 wind speeds, 9 sea levels, 12 discharges), so mention that contours are interpolated. Example: `assets/spec_contour_example.json`.

# Plot type wind speed per wind direction

Approximation only: use `illustratiepunten.windsnelheid_ms` per `windrichting` for one location, return period and barrier status as a bar chart. This is the wind speed at the illustration point, not the expected wind speed from the wind statistics. Say so in the answer. Example: `assets/spec_wind_per_direction_example.json`.

# Not available in the data

Do not attempt these; tell the user the data is not in the databases:
- Conditional exceedance probability of wind speed given wind direction.
- Conditional exceedance probability of sea level given wind direction.
- Any plot that needs the Hydra-NL wind or sea-level statistics files (for example `ovkanswind.txt`, `ovkanszeews.txt`).

# Plot type water level vs return period

This plot should display water level on the y-axis and return period on the x-axis. Ensure that both axes are labeled clearly, and consider use logarithmic scale for the return period if appropriate. Use distinct colors or markers to differentiate between different datasets or scenarios.
Usually different locations are labeled as filled markers, while different scenarios or datasets may be represented using different colors or line styles.
Include a legend to clearly indicate the meaning of each marker, color, or line style used in the plot.
Ensure that the plot is visually balanced, avoiding overcrowding of data points and maintaining sufficient spacing between elements for readability.

# Plot type exceedance-frequency curve (overschrijdingsfrequentielijn)

ALWAYS use a logarithmic x-axis (`kind=line`, `log_x=true`): x = exceedance frequency (per year, from `frequentielijn.overschrijdingsfrequentie`), y = water level (m+NAP). Never plot this curve on a linear x-axis. Sort points by frequency, label the axes with units, and use one line per location or scenario.

# Plot type hydrograph

This plot should display water level or flow rate on the y-axis and time on the x-axis. Ensure that both axes are labeled clearly, and consider using appropriate time intervals for the x-axis. Use distinct colors or line styles to differentiate between different locations, scenarios, or datasets.
Include a legend to clearly indicate the meaning of each line or color used in the plot.
Ensure that the plot is visually balanced, avoiding overcrowding of data points and maintaining sufficient spacing between elements for readability.

# Plot a map

Maps should be plotted using folium to visualize spatial data related to water safety. Ensure that markers, polygons, or other map elements are clearly distinguishable and appropriately labeled. Use different colors or icons to represent different types of data or scenarios, and include a legend to explain the meaning of each map element.
Usually a map is used to visualise the decimerings hoogte that is the difference of water levels at all location between different return periods or scenarios. Ensure that the color scale or markers used to represent these differences are intuitive and easily interpretable.
Every map MUST have a descriptive `title` in the spec, shown on the map. Include the quantity, unit, return period or scenario, and area, for example "Water level at T = 100,000 years (m+NAP), Benedenrijn B2035".
Colour the markers by a numeric value: set `value_field` (the numeric column) and `z_label` (legend title incl. unit). The renderer then draws a blue-to-red scale with a legend.

## Always explore extra map layers

Before answering any map request, ALWAYS check whether additional layers can be added and add the useful ones (or mention what was skipped and why):
- other return periods or scenarios for comparison, and the difference (decimeringshoogte) between them;
- reach/dike-section (traject/dijkvak) boundaries or labels, and other location sets in the databases (BOI and HRD);
- other quantities available per location (water level, wave height, wave period, frequency, design values).
Inspect the schema (`get_schema`) to find candidates. Keep the map readable: use a layer control so layers can be toggled, and give each layer its own legend.