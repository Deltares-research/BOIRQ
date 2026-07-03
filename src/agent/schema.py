"""
Database schema loader for the BOI Text-to-SQL agent.

Reads table structure from the SQLite database and merges it with
domain knowledge from domain_knowledge.md to produce a rich schema
description suitable for inclusion in an LLM system prompt.
"""
import sqlite3
from pathlib import Path

# Tables to expose to the agent, ordered by query relevance.
# USEFUL (always query these):
#   HRDLocations → HydroDynamicData → HydroDynamicInputData/HRDInputVariables
#   → HydroDynamicResultData → ClosingSituations / HRDWindDirections
# METADATA (rarely query):
#   General, Afvoeren D-Hydro, Sluitfunctie Europoortkering
# EMPTY (omitted — no rows):
#   ClosingCriterions, ClosingScenarios, ClosingCriterionsPerDirection,
#   BetaUClosingCriterions, AlphaClosingCriterions, AlphaPfImplic,
#   PfImplic, Seiches, WaterLevel, Geometrie
TABLE_ORDER = [
    # ── Core query tables ────────────────────────────────────────────────────
    "HRDLocations",
    "HydroDynamicData",
    "HydroDynamicInputData",
    "HRDInputVariables",
    "HydroDynamicResultData",
    "HRDResultVariables",
    "ClosingSituations",
    "HRDWindDirections",
    "UncertaintyModelFactor",
    # ── Metadata / reference tables ──────────────────────────────────────────
    "LocationTypes",
    "General",
    "Afvoeren D-Hydro",
    "Sluitfunctie Europoortkering",
]


def _load_domain_knowledge(domain_knowledge_path: str) -> dict:
    """Parse domain_knowledge.md into a dict keyed by lowercase table name."""
    sections: dict[str, str] = {}
    path = Path(domain_knowledge_path)
    if not path.exists():
        return sections

    current_section: str | None = None
    section_lines: list[str] = []

    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            if current_section is not None:
                sections[current_section] = "\n".join(section_lines).strip()
            current_section = line[3:].strip().lower()
            section_lines = []
        elif current_section is not None:
            # Skip HTML comment lines (<!-- ... -->)
            stripped = line.strip()
            if stripped.startswith("<!--") and stripped.endswith("-->"):
                continue
            section_lines.append(line)

    if current_section is not None:
        sections[current_section] = "\n".join(section_lines).strip()

    return sections


def get_schema_description(db_path: str, domain_knowledge_path: str | None = None) -> str:
    """
    Build a schema description string by introspecting the database and
    merging with domain knowledge.

    Args:
        db_path: Path to the SQLite database file.
        domain_knowledge_path: Optional path to domain_knowledge.md.

    Returns:
        Multi-line string describing all tables, columns, and domain context.
    """
    domain_text = (
        _load_domain_knowledge(domain_knowledge_path)
        if domain_knowledge_path
        else {}
    )

    conn = sqlite3.connect(str(Path(db_path)))
    conn.execute("PRAGMA query_only = ON")

    parts: list[str] = []

    for table in TABLE_ORDER:
        # Quote table name to handle names with spaces
        quoted = f'"{table}"'
        cursor = conn.execute(f"PRAGMA table_info({quoted})")
        columns = cursor.fetchall()
        if not columns:
            continue

        cursor = conn.execute(f"SELECT COUNT(*) FROM {quoted}")
        row_count = cursor.fetchone()[0]

        col_lines: list[str] = []
        for col in columns:
            _, col_name, col_type, not_null, _, is_pk = col
            markers = []
            if is_pk:
                markers.append("PK")
            if not_null:
                markers.append("NOT NULL")
            marker_str = f" [{', '.join(markers)}]" if markers else ""
            col_lines.append(f"    {col_name} {col_type}{marker_str}")

        section_lines = [
            f"TABLE {table}  ({row_count:,} rows)",
            "  COLUMNS:",
        ] + col_lines

        dk = domain_text.get(table, "").strip()
        if dk:
            # Indent domain knowledge under the table
            indented_dk = "\n".join(f"  {ln}" for ln in dk.splitlines())
            section_lines += ["  DOMAIN NOTES:", indented_dk]

        parts.append("\n".join(section_lines))

    conn.close()
    return "\n\n".join(parts)


# ── BOI output database ───────────────────────────────────────────────────────

BOI_TABLE_ORDER = [
    "datasets",
    "locaties",
    "waterstanden",
    "illustratiepunten",
    "hoofdillustratiepunten",
    "percentielen",
    "percentielen_per_windrichting",
    "frequentielijn",
]


def _load_boi_domain_knowledge(domain_docs_path: str) -> dict:
    """Parse database_schema_docs.md into a dict keyed by lowercase table name.

    Handles Markdown headers of the form ``## Table: `tablename` ``.
    """
    sections: dict[str, str] = {}
    path = Path(domain_docs_path)
    if not path.exists():
        return sections

    current_table: str | None = None
    section_lines: list[str] = []

    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## Table: "):
            if current_table is not None:
                sections[current_table] = "\n".join(section_lines).strip()
            # "## Table: `datasets`" → "datasets"
            raw = line[len("## Table: "):].strip().strip("`").lower()
            current_table = raw
            section_lines = []
        elif current_table is not None:
            section_lines.append(line)

    if current_table is not None:
        sections[current_table] = "\n".join(section_lines).strip()

    return sections


def get_dual_schema_description(
    hrd_db_path: str,
    boi_db_path: str,
    hrd_domain_knowledge_path: str | None = None,
    boi_domain_docs_path: str | None = None,
) -> str:
    """
    Build a combined schema description for both the HRD input database and the
    BOI output database, suitable for inclusion in an LLM system prompt.

    HRD tables are accessed without any prefix.
    BOI output tables are accessed with the ``boi.`` prefix.

    Args:
        hrd_db_path: Path to the HRD SQLite database.
        boi_db_path: Path to the BOI output SQLite database.
        hrd_domain_knowledge_path: Optional path to domain_knowledge.md.
        boi_domain_docs_path: Optional path to database_schema_docs.md.

    Returns:
        Multi-line schema description string covering both databases.
    """
    hrd_section = get_schema_description(hrd_db_path, hrd_domain_knowledge_path)

    boi_domain = (
        _load_boi_domain_knowledge(boi_domain_docs_path)
        if boi_domain_docs_path
        else {}
    )

    conn = sqlite3.connect(str(Path(boi_db_path)))
    conn.execute("PRAGMA query_only = ON")

    boi_parts: list[str] = []
    for table in BOI_TABLE_ORDER:
        quoted = f'"{table}"'
        cursor = conn.execute(f"PRAGMA table_info({quoted})")
        columns = cursor.fetchall()
        if not columns:
            continue

        cursor = conn.execute(f"SELECT COUNT(*) FROM {quoted}")
        row_count = cursor.fetchone()[0]

        col_lines: list[str] = []
        for col in columns:
            _, col_name, col_type, not_null, _, is_pk = col
            markers = []
            if is_pk:
                markers.append("PK")
            if not_null:
                markers.append("NOT NULL")
            marker_str = f" [{', '.join(markers)}]" if markers else ""
            col_lines.append(f"    {col_name} {col_type}{marker_str}")

        section_lines = [
            f"TABLE {table}  ({row_count:,} rows)",
            "  COLUMNS:",
        ] + col_lines

        dk = boi_domain.get(table, "").strip()
        if dk:
            indented_dk = "\n".join(f"  {ln}" for ln in dk.splitlines())
            section_lines += ["  DOMAIN NOTES:", indented_dk]

        boi_parts.append("\n".join(section_lines))

    conn.close()
    boi_section = "\n\n".join(boi_parts)

    return (
        "╔══ HRD INPUT DATABASE ═══════════════════════════════════════════════\n"
        "║  Tables accessed WITHOUT any prefix (e.g. HRDLocations, HydroDynamicData).\n"
        "╚════════════════════════════════════════════════════════════════════\n\n"
        + hrd_section
        + "\n\n"
        "╔══ BOI OUTPUT DATABASE ══════════════════════════════════════════════\n"
        "║  Queried via  execute_boi_sql  — NO table prefix needed.\n"
        "║  Use  locaties, waterstanden, etc.  directly (not boi.locaties).\n"
        "║  Link to HRD locations:  locaties.locatie_code = HRDLocations.Name\n"
        "╚════════════════════════════════════════════════════════════════════\n\n"
        + boi_section
    )
