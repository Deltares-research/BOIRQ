"""Render a visualisation spec (JSON) to an HTML file with Plotly or Folium."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATABASES = {
    "boi": ROOT / "data" / "boi_output.sqlite",
    "hrd": ROOT / "data" / "testset VOW AI BER" / "B2035_Benedenrijn_aslocaties_v01bs.sqlite",
}
MAX_ROWS = 5000


def fetch_rows(db_path: Path, sql: str) -> list[dict]:
    cleaned = sql.strip().rstrip(";").strip()
    if ";" in cleaned or not cleaned.lower().startswith(("select", "with")):
        raise ValueError("Only a single SELECT/WITH statement is allowed.")
    with sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(r) for r in conn.execute(cleaned).fetchmany(MAX_ROWS)]


def render_chart(spec: dict, rows: list[dict]):
    import plotly.graph_objects as go

    x_field, y_field = spec["x_field"], spec["y_field"]
    series_field = spec.get("series_field") or ""
    groups: dict[str, list[dict]] = {}
    for row in rows:
        groups.setdefault(str(row.get(series_field, "")) if series_field else "", []).append(row)

    fig = go.Figure()
    for name, group in groups.items():
        x, y = [r[x_field] for r in group], [r[y_field] for r in group]
        if spec["kind"] == "bar":
            fig.add_trace(go.Bar(x=x, y=y, name=name or y_field))
        else:
            mode = "markers" if spec["kind"] == "scatter" else "lines+markers"
            fig.add_trace(go.Scatter(x=x, y=y, mode=mode, name=name or y_field))

    fig.update_layout(
        title=spec.get("title") or spec.get("reason", ""),
        xaxis_title=spec.get("x_label") or x_field,
        yaxis_title=spec.get("y_label") or y_field,
        template="plotly_white",
        showlegend=bool(series_field),
    )
    if spec.get("log_x") or "frequentie" in str(x_field).lower():
        fig.update_xaxes(type="log")
    return fig


def render_contour(spec: dict, rows: list[dict]):
    import plotly.graph_objects as go

    x_field, y_field, z_field = spec["x_field"], spec["y_field"], spec["z_field"]
    xs = sorted({r[x_field] for r in rows})
    ys = sorted({r[y_field] for r in rows})
    lookup = {(r[x_field], r[y_field]): r[z_field] for r in rows}
    z = [[lookup.get((x, y)) for x in xs] for y in ys]

    fig = go.Figure(go.Contour(x=xs, y=ys, z=z, colorbar_title=spec.get("z_label") or z_field,
                               contours_showlabels=True, connectgaps=True))
    fig.update_layout(
        title=spec.get("title") or spec.get("reason", ""),
        xaxis_title=spec.get("x_label") or x_field,
        yaxis_title=spec.get("y_label") or y_field,
        template="plotly_white",
    )
    return fig


def render_map(spec: dict, rows: list[dict]):
    import folium
    from pyproj import Transformer

    to_wgs84 = Transformer.from_crs("EPSG:28992", "EPSG:4326", always_xy=True)
    x_field = spec.get("x_coord_field") or "x_coordinaat"
    y_field = spec.get("y_coord_field") or "y_coordinaat"
    label_field = spec.get("label_field") or "locatie_code"
    value_field = spec.get("value_field") or ""

    points = []
    for row in rows:
        if row.get(x_field) is None or row.get(y_field) is None:
            continue
        lon, lat = to_wgs84.transform(float(row[x_field]), float(row[y_field]))
        label = str(row.get(label_field, ""))
        value = None
        if value_field and row.get(value_field) is not None:
            label = f"{label}: {row[value_field]}"
            try:
                value = float(row[value_field])
            except (TypeError, ValueError):
                pass
        points.append((lat, lon, label, value))
    if not points:
        raise ValueError("No rows with usable RD coordinates.")

    values = [p[3] for p in points if p[3] is not None]
    colormap = None
    if len(values) > 1 and max(values) > min(values):
        import branca.colormap as cm

        colormap = cm.LinearColormap(
            ["#2c7bb6", "#abd9e9", "#ffffbf", "#fdae61", "#d7191c"],
            vmin=min(values), vmax=max(values),
            caption=spec.get("z_label") or value_field,
        )

    fmap = folium.Map(
        location=[sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points)],
        zoom_start=10,
    )
    for lat, lon, label, value in points:
        color = colormap(value) if colormap is not None and value is not None else "#1f77b4"
        folium.CircleMarker([lat, lon], radius=6, color=color, fill=True, fill_color=color,
                            fill_opacity=0.9, popup=label, tooltip=label).add_to(fmap)
    if colormap is not None:
        colormap.add_to(fmap)
    title = spec.get("title") or spec.get("reason") or ""
    if title:
        import html

        fmap.get_root().html.add_child(folium.Element(
            '<div style="position:fixed;top:10px;left:50%;transform:translateX(-50%);z-index:9999;'
            'background:rgba(255,255,255,0.9);padding:6px 14px;border:1px solid #888;border-radius:4px;'
            f'font:600 16px sans-serif;">{html.escape(str(title))}</div>'
        ))
    if len(points) > 1:
        fmap.fit_bounds([[p[0], p[1]] for p in points])
    return fmap


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", required=True, help="path to a spec JSON file")
    parser.add_argument("--db", default="boi", help="boi, hrd, or path to a .sqlite file")
    parser.add_argument("--out", default="visualization.html", help="output HTML path")
    args = parser.parse_args()

    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    if spec.get("kind", "none") == "none":
        print(f"No visualisation needed: {spec.get('reason', '')}")
        return 0

    db_path = DATABASES.get(args.db.lower(), Path(args.db))
    try:
        rows = fetch_rows(db_path, spec["sql"])
        if not rows:
            print("Error: the query returned no rows.", file=sys.stderr)
            return 1
        if spec["kind"] == "map":
            figure = render_map(spec, rows)
        elif spec["kind"] == "contour":
            figure = render_contour(spec, rows)
        else:
            figure = render_chart(spec, rows)
    except (ValueError, KeyError, sqlite3.Error) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if spec["kind"] == "map":
        figure.save(args.out)
    else:
        figure.write_html(args.out)
    print(f"Saved {spec['kind']} with {len(rows)} rows to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
