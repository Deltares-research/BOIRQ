"""
Deep-agent driven visualization for the BOI text-to-SQL workflow.

A `deepagents` agent inspects the user question plus the steps the SQL agent
already executed, decides whether a chart or a map adds value, and returns a
declarative :class:`VisualizationSpec`.  The spec only carries a SQL statement
and field mappings — this module executes that SQL and renders the result with
Plotly (charts) or Folium (maps).

Public API
----------
    build_visualization(question, steps, db_path) -> dict
    render_plot(spec) -> plotly.graph_objects.Figure
    render_map(spec)  -> folium.Map

Typical usage
-------------
    visualization = build_visualization(f"visualize {question}", steps, boi_db)
    if visualization["kind"] == "map":
        render_map(visualization).save("visualization.html")
    elif visualization["kind"] != "none":
        render_plot(visualization).write_html("visualization.html")
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Literal

import folium
import plotly.graph_objects as go
from langchain_core.tools import tool
from langchain_core.utils.uuid import uuid7
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel, Field
from pyproj import Transformer

from deepagents import create_deep_agent

from .llm import create_llm

# Maximum number of rows fetched for a visualization
MAX_VIZ_ROWS = 5000

# Rows shown to the agent when it previews its own SQL
PREVIEW_ROWS = 10

# Statement keywords that must never appear in a visualization query
_BLOCKED = {
    "insert", "update", "delete", "drop", "create", "alter",
    "truncate", "replace", "attach", "detach", "pragma",
}

# RD New (Dutch national grid) -> WGS84
_RD_TO_WGS84 = Transformer.from_crs("EPSG:28992", "EPSG:4326", always_xy=True)

PlotKind = Literal["none", "line", "bar", "scatter", "map"]


class VisualizationSpec(BaseModel):
    """Declarative description of the visualization the agent chose."""

    kind: PlotKind = Field(
        description=(
            "Visualization type. Use 'none' when a chart adds nothing "
            "(single scalar answer, pure text answer, or no numeric data)."
        )
    )
    reason: str = Field(description="One sentence explaining the choice.")
    title: str = Field(default="", description="Chart or map title.")
    sql: str = Field(
        default="",
        description=(
            "A single read-only SELECT returning the plotting data. "
            "Required unless kind is 'none'."
        ),
    )
    x_field: str = Field(default="", description="Column for the x axis (charts).")
    y_field: str = Field(default="", description="Column for the y axis (charts).")
    series_field: str = Field(
        default="", description="Optional column splitting the data into series."
    )
    x_label: str = Field(default="", description="X axis label including unit.")
    y_label: str = Field(default="", description="Y axis label including unit.")
    label_field: str = Field(
        default="", description="Column with the marker label (maps), e.g. locatie_code."
    )
    value_field: str = Field(
        default="", description="Optional numeric column shown in the marker popup (maps)."
    )
    x_coord_field: str = Field(
        default="x_coordinaat", description="RD New easting column (maps)."
    )
    y_coord_field: str = Field(
        default="y_coordinaat", description="RD New northing column (maps)."
    )


# ── SQL helpers ──────────────────────────────────────────────────────────────

def _validate_sql(sql: str) -> str:
    """Return the sanitized query, or raise ValueError when it is not read-only."""
    cleaned = sql.strip().rstrip(";").strip()
    if not cleaned:
        raise ValueError("Empty query.")
    lowered = cleaned.lower()
    if not (lowered.startswith("select") or lowered.startswith("with")):
        raise ValueError("Only SELECT/WITH queries are allowed.")
    if ";" in cleaned:
        raise ValueError("Only a single statement is allowed.")
    for keyword in _BLOCKED:
        if f" {keyword} " in f" {lowered} ":
            raise ValueError(f"Blocked keyword '{keyword}' in query.")
    return cleaned


def _run_query(db_path: str, sql: str, limit: int) -> list[dict[str, Any]]:
    """Execute a validated read-only query and return rows as dicts."""
    cleaned = _validate_sql(sql)
    with sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True) as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.execute(cleaned)
        return [dict(row) for row in cursor.fetchmany(limit)]


def _schema_summary(db_path: str) -> str:
    """Return a compact `table(col, col, ...)` listing of the database."""
    lines: list[str] = []
    with sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True) as conn:
        tables = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        for table in tables:
            columns = [row[1] for row in conn.execute(f"PRAGMA table_info('{table}')")]
            lines.append(f"{table}({', '.join(columns)})")
    return "\n".join(lines)


def _steps_digest(steps: list[dict[str, Any]], max_chars: int = 1500) -> str:
    """Condense the SQL agent's tool steps into prompt-sized context."""
    parts: list[str] = []
    for step in steps or []:
        step_type = step.get("type", "")
        if step_type in ("execute_hrd_sql", "execute_boi_sql"):
            results = str(step.get("results", ""))[:max_chars]
            parts.append(f"[{step_type}]\nSQL: {step.get('sql', '')}\nResults:\n{results}")
        elif step_type in ("think", "find_location"):
            parts.append(f"[{step_type}] {str(step.get('content', ''))[:max_chars]}")
    return "\n\n".join(parts) if parts else "(no tool steps recorded)"


# ── Deep agent ───────────────────────────────────────────────────────────────

_SYSTEM_PROMPT = """\
You are the visualization planner of a hydraulic-data (BOI / Hydra-NL) assistant.

Another agent has already answered a user's question by querying SQLite. Your job
is to decide whether a visualization helps the user understand that answer, and if
so, to produce a single SQL query plus the field mapping needed to draw it.

Workflow:
1. Use `write_todos` to plan your work.
2. Read the provided schema and the previous agent's SQL and results.
3. Draft one SELECT query returning exactly the columns you need to plot.
4. Call `preview_query` to verify it runs and returns sensible rows. Fix and retry
   on error. Never finish with a query you have not previewed successfully.
5. Return the final VisualizationSpec.

Choosing `kind`:
- "none"    — the answer is a single number, a definition, or has no plottable data.
- "line"    — an ordered numeric relation, e.g. water level vs return period,
              frequency lines, percentile curves.
- "bar"     — comparison across discrete categories, e.g. wind directions, locations.
- "scatter" — relation between two independent numeric variables, e.g. discharge
              vs water level.
- "map"     — anything spatial: multiple locations, "along the Lek", "near
              Rotterdam". Map queries must return `locatie_code`, `x_coordinaat`
              and `y_coordinaat` from the `locaties` table (RD New, EPSG:28992),
              optionally with one numeric value column.

Rules:
- Only read-only SELECT/WITH statements, a single statement, no trailing semicolon.
- Keep the result set focused; add ORDER BY and a LIMIT when the query is broad.
- `x_field`, `y_field`, `label_field` and `value_field` must be column names or
  aliases that actually appear in your SELECT list.
- Always fill `x_label` and `y_label` with the quantity and its unit.
- Prefer reusing the previous agent's SQL as a starting point.
- When in doubt, return kind "none" with a short reason rather than a wrong chart.

Database schema:
{schema}
"""

_USER_PROMPT = """\
User question:
{question}

What the SQL agent did:
{steps}

Decide on the visualization and return the spec.
"""


def _make_preview_tool(db_path: str):
    """Create the `preview_query` tool bound to a database path."""

    @tool
    def preview_query(sql: str) -> str:
        """Run a read-only SELECT and return the first rows as JSON, to validate a
        candidate visualization query before committing to it."""
        try:
            rows = _run_query(db_path, sql, PREVIEW_ROWS)
        except (ValueError, sqlite3.Error) as exc:
            return f"ERROR: {exc}"
        if not rows:
            return "OK, but the query returned 0 rows. Broaden the filters."
        return (
            f"OK — {len(rows)} preview row(s), columns: {list(rows[0])}\n"
            + json.dumps(rows, default=str, indent=2)
        )

    return preview_query


def create_visualization_agent(
    db_path: str,
    model_provider: str | None = None,
    model_name: str | None = None,
    temperature: float = 0.0,
):
    """Build the deep agent that plans visualizations for `db_path`."""
    return create_deep_agent(
        model=create_llm(model_provider, model_name, temperature),
        tools=[_make_preview_tool(db_path)],
        system_prompt=_SYSTEM_PROMPT.format(schema=_schema_summary(db_path)),
        response_format=VisualizationSpec,
        checkpointer=InMemorySaver(),
        name="boi-visualizer",
    )


def _extract_spec(result: dict[str, Any]) -> VisualizationSpec:
    """Pull the structured response out of the agent result, or fall back to text."""
    structured = result.get("structured_response")
    if isinstance(structured, VisualizationSpec):
        return structured
    if isinstance(structured, dict):
        return VisualizationSpec.model_validate(structured)

    messages = result.get("messages") or []
    text = str(getattr(messages[-1], "content", "")) if messages else ""
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        try:
            return VisualizationSpec.model_validate_json(text[start:end + 1])
        except Exception:  # noqa: BLE001 - any malformed payload means "no chart"
            pass
    return VisualizationSpec(kind="none", reason="Agent returned no usable spec.")


def build_visualization(
    question: str,
    steps: list[dict[str, Any]],
    db_path: str,
    model_provider: str | None = None,
    model_name: str | None = None,
    agent=None,
) -> dict[str, Any]:
    """
    Plan and fetch a visualization for an answered question.

    Args:
        question: The visualization question, e.g. "visualize <user question>".
        steps: Tool steps returned by ``BOIAgent.ask``/``stream``.
        db_path: SQLite database the visualization query runs against.
        model_provider: Override for ``BOI_MODEL_PROVIDER``.
        model_name: Override for the provider's default model.
        agent: Pre-built agent from :func:`create_visualization_agent`, to avoid
            rebuilding it for every question.

    Returns:
        The spec as a dict, extended with ``rows`` (list of dicts). ``kind`` is
        ``"none"`` when no visualization is appropriate or the query failed.
    """
    agent = agent or create_visualization_agent(db_path, model_provider, model_name)

    try:
        result = agent.invoke(
            {
                "messages": [
                    (
                        "user",
                        _USER_PROMPT.format(
                            question=question, steps=_steps_digest(steps)
                        ),
                    )
                ]
            },
            config={"configurable": {"thread_id": str(uuid7())}},
        )
    except Exception as exc:  # noqa: BLE001 - a failed plan must not break the run
        return {"kind": "none", "reason": f"Visualization agent failed: {exc}", "rows": []}

    spec = _extract_spec(result).model_dump()
    spec["rows"] = []

    if spec["kind"] == "none":
        return spec

    try:
        spec["rows"] = _run_query(db_path, spec["sql"], MAX_VIZ_ROWS)
    except (ValueError, sqlite3.Error) as exc:
        return {"kind": "none", "reason": f"Visualization query failed: {exc}", "rows": []}

    if not spec["rows"]:
        return {"kind": "none", "reason": "Visualization query returned no rows.", "rows": []}

    return spec


# ── Rendering ────────────────────────────────────────────────────────────────

def _column(rows: list[dict[str, Any]], field: str) -> list[Any]:
    return [row.get(field) for row in rows]


def render_plot(spec: dict[str, Any]) -> go.Figure:
    """Render a chart spec produced by :func:`build_visualization`."""
    rows = spec.get("rows") or []
    kind = spec.get("kind", "none")
    x_field, y_field = spec.get("x_field", ""), spec.get("y_field", "")
    if not rows or not x_field or not y_field:
        raise ValueError("Spec has no rows or no x/y field mapping.")

    series_field = spec.get("series_field") or ""
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        key = str(row.get(series_field, "")) if series_field else ""
        groups.setdefault(key, []).append(row)

    figure = go.Figure()
    for name, group in groups.items():
        x_values, y_values = _column(group, x_field), _column(group, y_field)
        if kind == "bar":
            figure.add_trace(go.Bar(x=x_values, y=y_values, name=name or y_field))
        else:
            figure.add_trace(
                go.Scatter(
                    x=x_values,
                    y=y_values,
                    mode="markers" if kind == "scatter" else "lines+markers",
                    name=name or y_field,
                )
            )

    figure.update_layout(
        title=spec.get("title") or spec.get("reason", ""),
        xaxis_title=spec.get("x_label") or x_field,
        yaxis_title=spec.get("y_label") or y_field,
        template="plotly_white",
        showlegend=bool(series_field),
    )
    return figure


def render_map(spec: dict[str, Any]) -> folium.Map:
    """Render a map spec produced by :func:`build_visualization`."""
    rows = spec.get("rows") or []
    x_field = spec.get("x_coord_field") or "x_coordinaat"
    y_field = spec.get("y_coord_field") or "y_coordinaat"
    label_field = spec.get("label_field") or "locatie_code"
    value_field = spec.get("value_field") or ""

    points: list[tuple[float, float, str, float | None]] = []
    for row in rows:
        x, y = row.get(x_field), row.get(y_field)
        if x is None or y is None:
            continue
        longitude, latitude = _RD_TO_WGS84.transform(float(x), float(y))
        label = str(row.get(label_field, ""))
        value = None
        if value_field and row.get(value_field) is not None:
            label = f"{label}: {row[value_field]}"
            try:
                value = float(row[value_field])
            except (TypeError, ValueError):
                pass
        points.append((latitude, longitude, label, value))

    if not points:
        raise ValueError("Spec has no rows with usable RD coordinates.")

    values = [p[3] for p in points if p[3] is not None]
    colormap = None
    if len(values) > 1 and max(values) > min(values):
        import branca.colormap as cm

        colormap = cm.LinearColormap(
            ["#2c7bb6", "#abd9e9", "#ffffbf", "#fdae61", "#d7191c"],
            vmin=min(values), vmax=max(values),
            caption=spec.get("z_label") or value_field,
        )

    centre = [
        sum(p[0] for p in points) / len(points),
        sum(p[1] for p in points) / len(points),
    ]
    fmap = folium.Map(location=centre, zoom_start=10, tiles="OpenStreetMap")
    for latitude, longitude, label, value in points:
        color = colormap(value) if colormap is not None and value is not None else "#1f77b4"
        folium.CircleMarker(
            location=[latitude, longitude],
            radius=6,
            color=color,
            fill=True,
            fill_color=color,
            fill_opacity=0.9,
            popup=folium.Popup(label, max_width=300),
            tooltip=label,
        ).add_to(fmap)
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


