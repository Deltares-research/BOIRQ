"""
SQL execution tools for the BOI Text-to-SQL agent.

Provides two LangChain-compatible tools:
  - get_schema  : returns the full database schema with domain notes
  - execute_sql : runs a read-only SELECT query and returns formatted results

Both tools close over the database path supplied at agent creation time via
make_tools(db_path).  The LLM therefore never needs to supply db_path as an
argument — it only needs to provide the SQL query for execute_sql.
"""
import sqlite3
import os
import importlib.util
from functools import lru_cache
from pathlib import Path
from langchain_core.tools import tool

from .input_guard import wrap_untrusted

# Keywords that must not appear in any submitted query
_BLOCKED = {
    "insert", "update", "delete", "drop", "create",
    "alter", "truncate", "replace", "attach", "detach",
    "pragma",
}

# Maximum rows returned to the LLM. 0 (default) means no limit; set BOI_MAX_ROWS=<n> to cap it.
MAX_ROWS = int(os.getenv("BOI_MAX_ROWS", "0") or 0)

# Persisted Docling FAISS index used by the search_documents tool.
_DEFAULT_RAG_INDEX_PATH = str(Path(__file__).resolve().parents[1] / "rag" / "faiss_index_local")


@lru_cache(maxsize=1)
def _load_docling_rag(index_path: str):
    """Load the persisted FAISS index once per process and keep it in memory.

    Uses an explicit file-path import (rather than a package import) so this
    module can be imported without src/rag being on sys.path or having an
    __init__.py, and to avoid a circular import with agent.agent (DoclingRAG
    imports create_llm from it).
    """
    module_path = Path(__file__).resolve().parents[1] / "rag" / "rag_docling.py"
    spec = importlib.util.spec_from_file_location("rag_docling", module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    rag = module.DoclingRAG(file_paths=[], faiss_save_path=index_path)
    rag.load_index()
    return rag

# ── Reach code → waterbody name lookup ───────────────────────────────────────
REACH_CODES: dict[str, str] = {
    "NW":  "Scheur",
    "NM":  "Nieuwe Maas",
    "OM":  "Oude Maas",
    "HY":  "Hollandsche IJssel",
    "LE":  "Lek",
    "NO":  "Noord",
    "SP":  "Spui",
    "DK":  "Dordtsche Kil",
    "HVL": "Haringvliet (left)",
    "HVR": "Haringvliet (right)",
    "HDR": "Hollandsch Diep (right)",
    "HDL": "Hollandsch Diep (left)",
    "HD":  "Hollandsch Diep",
    "AM":  "Amer",
    "GK":  "Gat van De Kampen",
    "NI":  "Nieuwe Merwede",
    "SG":  "Steurgat",
    "BM":  "Bergsche Maas",
    "DO":  "Donge",
    "WA":  "Waal",
    # Reach codes present in the data but not yet identified
    "BE":  "Beneden-Merwede",
    "BO":  "Boven Merwede",
    "GH":  "Gat van den Hardenhoek",
    "HK":  "unknown",
    "WK":  "unknown",
    "WT":  "unknown",
}

# ── Place name / landmark → approximate RD New (X, Y) coordinates ─────────────
# EPSG:28992, units metres.  Used by find_location() to resolve city/landmark names.
PLACE_NAMES: dict[str, tuple[int, int]] = {
    # Cities
    "rotterdam":           ( 92000, 437000),
    "dordrecht":           (110000, 420000),
    "gorinchem":           (128000, 425000),
    "tiel":                (142000, 428000),
    "nijmegen":            (190000, 424000),
    "hoek van holland":    ( 64000, 446000),
    "geertruidenberg":     (128000, 416000),
    "gouda":               (105000, 450000),
    "hardinxveld":         (127000, 429000),
    "sliedrecht":          (120000, 430000),
    "kinderdijk":          (112000, 436000),
    "woudrichem":          (128000, 422000),
    "heusden":             (140000, 415000),
    "alblasserdam":        (110000, 435000),
    "zaltbommel":          (147000, 425000),
    # Landmarks / infrastructure
    "maeslantkering":      ( 68000, 445000),
    "storm surge barrier": ( 68000, 445000),
    "stormvloedkering":    ( 68000, 445000),
    "haringvlietdam":      ( 90000, 416000),
    "haringvliet sluizen": ( 90000, 416000),
    # Waterbodies (approximate centre coordinates)
    "haringvliet":         ( 90000, 420000),
    "hollandsch diep":     (110000, 415000),
    "amer":                (128000, 416000),
    "waal":                (170000, 424000),
    "nieuwe maas":         ( 90000, 437000),
    "oude maas":           (100000, 432000),
    "lek":                 (120000, 440000),
    "noord":               (110000, 436000),
    "nieuwe merwede":      (120000, 418000),
    "bergsche maas":       (142000, 415000),
    "donge":               (128000, 412000),
    "dordtsche kil":       (107000, 420000),
    "hollandsche ijssel":  (105000, 448000),
    "spui":                (104000, 424000),
    "scheur":              ( 68000, 446000),
}


def make_tools(hrd_db_path: str, boi_db_path: str, rag_index_path: str | None = None):
    """
    Create all agent tools closed over both db paths.

    Args:
        hrd_db_path: Absolute or relative path to the HRD input SQLite database.
        boi_db_path: Absolute or relative path to the BOI output SQLite database.
        rag_index_path: Path to the persisted Docling FAISS index. Defaults to
            src/rag/faiss_index_local or the BOIRQ_RAG_INDEX_PATH env var.

    Returns:
        Tuple of (get_schema, think, execute_hrd_sql, execute_boi_sql, find_location,
        search_documents).
    """
    _hrd_db_path = str(Path(hrd_db_path))
    _boi_db_path = str(Path(boi_db_path))
    _domain_knowledge_path = str(Path(__file__).parent / "domain_knowledge.md")
    _boi_domain_docs_path = str(
        Path(__file__).parent.parent / "database_creator" / "database_schema_docs.md"
    )
    _rag_index_path = str(
        Path(rag_index_path or os.getenv("BOIRQ_RAG_INDEX_PATH", _DEFAULT_RAG_INDEX_PATH))
    )
    # Load eagerly at agent construction time, not lazily on first tool call.
    _docling_rag = _load_docling_rag(_rag_index_path)

    @tool
    def get_schema() -> str:
        """Return the full database schema including table names, column names,
        row counts, and domain notes for the BOI hydraulic database.
        Call this when you need to understand the available tables and columns
        before writing a SQL query.
        """
        from .schema import get_dual_schema_description
        return get_dual_schema_description(
            _hrd_db_path, _boi_db_path,
            _domain_knowledge_path, _boi_domain_docs_path,
        )

    @tool
    def think(plan: str | None = None, thought: str | None = None) -> str:
        """Record your reasoning and plan before executing any SQL queries.

        Call this FIRST — before any execute_hrd_sql or execute_boi_sql call —
        to explain your approach: which database(s) you will query, why, what
        information you expect to retrieve, and how the steps connect.

        Args:
            plan: Canonical natural-language explanation of your query plan.
            thought: Backward-compatible alias used by some model responses.

        Returns:
            The plan text, echoed back for the record.
        """
        resolved = plan if plan is not None else thought
        if resolved is None or not str(resolved).strip():
            raise ValueError("A non-empty 'plan' or 'thought' argument is required.")
        return str(resolved).strip()

    def _split_statements(query: str) -> list[str]:
        """Split complete SQLite statements without splitting quoted semicolons."""
        statements = []
        current = ""
        for character in query.strip():
            current += character
            if character == ";" and sqlite3.complete_statement(current):
                statements.append(current.strip().rstrip(";"))
                current = ""
        if current.strip():
            statements.append(current.strip().rstrip(";"))
        return statements

    def _validate_select(statement: str) -> str | None:
        """Return an error message unless a statement is a safe SELECT."""
        tokens = statement.split()
        if not tokens:
            return "ERROR: Empty query submitted."

        first_word = tokens[0].lower()
        if first_word != "select":
            return (
                f"ERROR: Only SELECT queries are permitted. "
                f"Received '{first_word.upper()}'. "
                "Rewrite as a SELECT statement."
            )

        query_lower = f" {statement.lower()} "
        for keyword in _BLOCKED:
            if f" {keyword} " in query_lower or f" {keyword}\n" in query_lower:
                return (
                    f"ERROR: Forbidden keyword '{keyword.upper()}' detected. "
                    "Only read-only SELECT queries are allowed."
                )
        return None

    def _run_select(db_path: str, query: str, label: str) -> str:
        """Run one or more read-only SELECT statements and format their results."""
        statements = _split_statements(query)
        if not statements:
            return "ERROR: Empty query submitted."

        for statement_number, statement in enumerate(statements, 1):
            validation_error = _validate_select(statement)
            if validation_error:
                return f"Statement {statement_number}: {validation_error}"

        try:
            conn = sqlite3.connect(db_path)
            conn.execute("PRAGMA query_only = ON")
            conn.row_factory = sqlite3.Row
            result_sections = []
            for statement_number, statement in enumerate(statements, 1):
                cursor = conn.execute(statement)
                rows = cursor.fetchmany(MAX_ROWS) if MAX_ROWS > 0 else cursor.fetchall()

                if not rows:
                    result = f"Query returned 0 rows.\n\nExecuted SQL:\n{statement}"
                else:
                    headers = list(rows[0].keys())
                    col_widths = [
                        max(len(header), max(len(str(row[header])) for row in rows))
                        for header in headers
                    ]

                    def fmt_row(row) -> str:
                        return " | ".join(
                            str(row[header]).ljust(col_widths[index])
                            for index, header in enumerate(headers)
                        )

                    header_line = " | ".join(
                        header.ljust(col_widths[index])
                        for index, header in enumerate(headers)
                    )
                    separator = "-+-".join("-" * width for width in col_widths)
                    result_block = "\n".join(
                        [header_line, separator] + [fmt_row(row) for row in rows]
                    )
                    count_note = (
                        f"(first {MAX_ROWS} rows shown — there may be more)"
                        if MAX_ROWS > 0 and len(rows) == MAX_ROWS
                        else f"({len(rows)} row{'s' if len(rows) != 1 else ''})"
                    )
                    result = (
                        f"Results {count_note}:\n{result_block}\n\n"
                        f"Executed SQL:\n{statement}"
                    )
                result_sections.append(
                    f"Statement {statement_number}:\n{result}"
                    if len(statements) > 1 else result
                )
            return "\n\n".join(result_sections)

        except sqlite3.OperationalError as exc:
            msg = str(exc)
            # Give the model actionable guidance when BOI tables are used in an HRD query
            if label == "HRD" and "no such table" in msg:
                _BOI_TABLES = {
                    "locaties", "waterstanden", "illustratiepunten",
                    "hoofdillustratiepunten", "percentielen",
                    "percentielen_per_windrichting", "frequentielijn", "datasets",
                }
                for tname in _BOI_TABLES:
                    if tname in msg:
                        return (
                            f"SQL ERROR: {msg}\n"
                            f"IMPORTANT: '{tname}' is a BOI-only table. "
                            f"The execute_hrd_sql tool can ONLY access HRD tables "
                            f"(HRDLocations, HydroDynamicData, HydroDynamicInputData, "
                            f"HydroDynamicResultData, ClosingSituations, HRDWindDirections).\n"
                            f"Fix: rewrite the query to use only HRD tables. "
                            f"Use HRDLocations.Name IN (...) to filter by location name — "
                            f"do NOT join to BOI tables.\n\n"
                            f"Executed SQL:\n{query.strip()}"
                        )
            return f"SQL ERROR: {msg}\n\nExecuted SQL:\n{query.strip()}"
        except Exception as exc:
            return f"ERROR executing query: {exc}"
        finally:
            if "conn" in locals():
                conn.close()

    @tool
    def execute_hrd_sql(query: str | None = None, sql: str | None = None) -> str:
        """Execute a read-only SELECT query against the HRD input database
        (Hydra Ring Database: HRDLocations, HydroDynamicData, HydroDynamicInputData,
        HydroDynamicResultData, ClosingSituations, HRDWindDirections, etc.).

        Use this tool for questions about raw Hydra-NL simulation inputs and
        computed water levels (ZWL).

        IMPORTANT: Only SELECT statements are accepted. Multiple SELECT statements
        may be separated by semicolons; each is validated and executed separately.

        Args:
            query: Canonical SQL SELECT statement against HRD tables (no prefix needed).
            sql: Backward-compatible alias used by some model responses.

        Returns:
            Formatted query results (all rows unless BOI_MAX_ROWS is set) and the executed SQL.
        """
        resolved = query if query is not None else sql
        if resolved is None or not str(resolved).strip():
            raise ValueError("A non-empty 'query' or 'sql' argument is required.")
        return _run_select(_hrd_db_path, str(resolved).strip(), "HRD")

    @tool
    def execute_boi_sql(query: str | None = None, sql: str | None = None) -> str:
        """Execute a read-only SELECT query against the BOI output database
        (probabilistic results: locaties, waterstanden, illustratiepunten,
        hoofdillustratiepunten, percentielen, percentielen_per_windrichting,
        frequentielijn, datasets).

        Use this tool for questions about design water levels, return periods,
        dominant scenarios, and exceedance frequencies.

        IMPORTANT: Only SELECT statements are accepted. Multiple SELECT statements
        may be separated by semicolons; each is validated and executed separately.
        Table names need NO prefix — use  locaties, waterstanden, etc. directly.

        Args:
            query: Canonical SQL SELECT statement against BOI output tables.
            sql: Backward-compatible alias used by some model responses.

        Returns:
            Formatted query results (all rows unless BOI_MAX_ROWS is set) and the executed SQL.
        """
        resolved = query if query is not None else sql
        if resolved is None or not str(resolved).strip():
            raise ValueError("A non-empty 'query' or 'sql' argument is required.")
        return _run_select(_boi_db_path, str(resolved).strip(), "BOI")

    @tool
    def find_location(
        chainage_km: float | None = None,
        reach_code: str | None = None,
        x_rd: float | None = None,
        y_rd: float | None = None,
        place_name: str | None = None,
        n: int = 5,
    ) -> str:
        """Resolve an approximate location to the nearest entries in HRDLocations.

        Call this tool FIRST when the user refers to a location approximately —
        by km marker, waterbody/reach name, Dutch city name, RD coordinates, or
        a landmark (e.g. "near the storm surge barrier", "on the Waal around km 130").

        The returned Name values can be used directly in execute_sql queries.

        Search modes (all optional, can be combined):
          - chainage_km : river chainage in km (e.g. 25.2 for Name suffix km0252)
          - reach_code  : two/three-letter code (e.g. "AM", "WA", "HVL")
          - x_rd / y_rd : Dutch RD New coordinates in metres (EPSG:28992)
          - place_name  : city, landmark, or waterbody name resolved via built-in
                          lookup (Rotterdam, Dordrecht, Maeslantkering, Waal, etc.)

        Args:
            chainage_km: Approximate river chainage in km.
            reach_code:  Reach / waterbody code (e.g. "AM", "NM", "WA").
            x_rd:        Approximate RD New X-coordinate in metres.
            y_rd:        Approximate RD New Y-coordinate in metres.
            place_name:  Dutch city or landmark name.
            n:           Number of closest results to return (default 5, max 20).

        Returns:
            Formatted table of the closest locations with Name, waterbody, chainage
            (km), and RD coordinates.  Use the exact Name in subsequent SQL queries.
        """
        _mode_notes: list[str] = []
        _where_parts: list[str] = []
        _params: list = []

        # ── 1. Resolve place_name ────────────────────────────────────────────
        if place_name:
            _pn = place_name.strip()
            _pn_lower = _pn.lower()
            _resolved = False

            # 1a. Treat as a reach code directly (e.g. "AM", "WA")
            _pn_upper = _pn.upper()
            if _pn_upper in REACH_CODES:
                reach_code = _pn_upper
                _mode_notes.append(
                    f"'{_pn}' \u2192 reach '{_pn_upper}' ({REACH_CODES[_pn_upper]})"
                )
                _resolved = True

            # 1b. PLACE_NAMES lookup (substring match both ways)
            if not _resolved:
                for _key, _coords in PLACE_NAMES.items():
                    if _key in _pn_lower or _pn_lower in _key:
                        x_rd = float(_coords[0])
                        y_rd = float(_coords[1])
                        _mode_notes.append(
                            f"'{_pn}' \u2192 ({_coords[0]}, {_coords[1]}) RD New"
                        )
                        _resolved = True
                        break

            # 1c. Match against REACH_CODES waterbody names
            if not _resolved:
                for _code, _wbname in REACH_CODES.items():
                    if _wbname != "unknown" and (
                        _wbname.lower() in _pn_lower or _pn_lower in _wbname.lower()
                    ):
                        reach_code = _code
                        _mode_notes.append(
                            f"'{_pn}' \u2192 reach '{_code}' ({_wbname})"
                        )
                        _resolved = True
                        break

            # 1d. Fallback: partial Name LIKE search
            if not _resolved:
                _mode_notes.append(f"'{_pn}' \u2192 partial Name match (fallback)")
                _where_parts.append("Name LIKE ?")
                _params.append(f"%{_pn}%")

        # ── 2. Build WHERE clause for reach code ─────────────────────────────
        if reach_code:
            _rc = reach_code.upper().strip()
            # Extract reach code from Name: as_NNNN_[RC]_kmNNNN
            # Position 9 onwards is always the reach code (after 'as_NNNN_')
            _where_parts.append(
                "SUBSTR(Name, 9, INSTR(SUBSTR(Name, 9), '_') - 1) = ?"
            )
            _params.append(_rc)
            if not any(_rc in note for note in _mode_notes):
                _mode_notes.append(
                    f"reach '{_rc}' ({REACH_CODES.get(_rc, 'unknown')})"
                )

        # ── 3. Guard: need at least one search criterion ──────────────────────
        if not _where_parts and chainage_km is None and x_rd is None:
            return (
                "ERROR: Provide at least one of: chainage_km, reach_code, "
                "x_rd/y_rd, or place_name."
            )

        # ── 4. Build ORDER BY ─────────────────────────────────────────────────
        if chainage_km is not None:
            _order_expr = (
                f"ABS(CAST(SUBSTR(Name, -4) AS REAL) / 10.0 - {float(chainage_km)})"
            )
            _mode_notes.append(f"chainage \u2248 {chainage_km} km")
        elif x_rd is not None and y_rd is not None:
            _order_expr = (
                f"((XCoordinate - {float(x_rd)}) * (XCoordinate - {float(x_rd)})"
                f" + (YCoordinate - {float(y_rd)}) * (YCoordinate - {float(y_rd)}))"
            )
        else:
            _order_expr = "Name"

        # ── 5. Execute ────────────────────────────────────────────────────────
        _n = max(1, min(int(n), 20))
        _where_sql = (
            f"WHERE {' AND '.join(_where_parts)}" if _where_parts else ""
        )
        _sql = (
            f"SELECT Name, "
            f"CAST(SUBSTR(Name, -4) AS REAL) / 10.0 AS chainage_km, "
            f"XCoordinate, YCoordinate "
            f"FROM HRDLocations "
            f"{_where_sql} "
            f"ORDER BY {_order_expr} "
            f"LIMIT {_n}"
        )

        try:
            _conn = sqlite3.connect(_hrd_db_path)
            _conn.execute("PRAGMA query_only = ON")
            _conn.row_factory = sqlite3.Row
            _rows = _conn.execute(_sql, _params).fetchall()
            _conn.close()
        except sqlite3.OperationalError as _exc:
            return f"DB ERROR: {_exc}"
        except Exception as _exc:
            return f"ERROR: {_exc}"

        if not _rows:
            return (
                f"No locations found.\n"
                f"Search: {', '.join(_mode_notes) or 'n/a'}"
            )

        # ── 6. Format output ──────────────────────────────────────────────────
        _header = (
            f"{'Name':<28} | {'Waterbody':<25} | "
            f"{'Chainage(km)':>12} | {'X (RD)':>10} | {'Y (RD)':>10}"
        )
        _sep = "-" * len(_header)
        _out_lines = [
            f"Nearest {len(_rows)} location(s) \u2014 "
            f"{', '.join(_mode_notes) or 'name order'}:",
            _header,
            _sep,
        ]
        for _row in _rows:
            _name = _row["Name"]
            _ch = _row["chainage_km"]
            _x = _row["XCoordinate"]
            _y = _row["YCoordinate"]
            _rc_parts = _name.split("_")
            _rc_in_name = _rc_parts[2] if len(_rc_parts) >= 3 else ""
            _wb = REACH_CODES.get(_rc_in_name, "unknown")
            _out_lines.append(
                f"{_name:<28} | {_wb:<25} | "
                f"{_ch:>12.1f} | {_x:>10.0f} | {_y:>10.0f}"
            )
        _out_lines.append(
            "\nUse the exact Name from this table in your execute_sql query."
        )
        return "\n".join(_out_lines)

    @tool
    def search_documents(query: str, k: int = 5) -> str:
        """Search the indexed reference documents (e.g. Hydra-Ring technical report) for
        supporting context on concepts, terminology, or methodology not covered by the
        SQL schema. Returns the top-k most relevant excerpts with their source and
        heading, for use as background context — not as query results.

        Args:
            query: Natural-language question or topic to search for.
            k: Number of chunks to retrieve (default 5, max 20).
        """
        docs = _docling_rag.search(query, k=max(1, min(int(k), 20)))
        return wrap_untrusted(_docling_rag.format_search_results(docs), "documents")

    return get_schema, think, execute_hrd_sql, execute_boi_sql, find_location, search_documents
