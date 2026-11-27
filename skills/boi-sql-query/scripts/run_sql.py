"""Run a single read-only SELECT against a BOI or HRD SQLite database."""

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
# 0 (default) means no row limit; set BOI_MAX_ROWS=<n> to cap the output.
MAX_ROWS = int(os.getenv("BOI_MAX_ROWS", "0") or 0)
DATABASES = {
    "boi": ROOT / "data" / "boi_output.sqlite",
    "hrd": ROOT / "data" / "testset VOW AI BER" / "B2035_Benedenrijn_aslocaties_v01bs.sqlite",
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, help="boi, hrd, or path to a .sqlite file")
    parser.add_argument("--query", required=True, help="a single SELECT statement")
    parser.add_argument("--json", action="store_true", help="print JSON instead of a table")
    args = parser.parse_args()

    query = args.query.strip().rstrip(";")
    if ";" in query:
        print("Error: only a single statement is allowed.", file=sys.stderr)
        return 2
    if not query.lower().startswith(("select", "with")):
        print("Error: only SELECT queries are allowed.", file=sys.stderr)
        return 2

    db_path = DATABASES.get(args.db.lower(), Path(args.db))
    if not db_path.exists():
        print(f"Error: database not found: {db_path}", file=sys.stderr)
        return 2

    try:
        with sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True) as conn:
            cursor = conn.execute(query)
            columns = [c[0] for c in cursor.description or []]
            rows = cursor.fetchmany(MAX_ROWS + 1) if MAX_ROWS > 0 else cursor.fetchall()
    except sqlite3.Error as exc:
        print(f"SQL error: {exc}", file=sys.stderr)
        return 1

    truncated = MAX_ROWS > 0 and len(rows) > MAX_ROWS
    rows = rows[:MAX_ROWS] if MAX_ROWS > 0 else rows

    if args.json:
        data = [dict(zip(columns, row)) for row in rows]
        print(json.dumps({"columns": columns, "rows": data, "truncated": truncated}, default=str))
    else:
        print(" | ".join(columns))
        for row in rows:
            print(" | ".join(str(v) for v in row))
        print(f"({len(rows)} rows{', truncated at ' + str(MAX_ROWS) if truncated else ''})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
