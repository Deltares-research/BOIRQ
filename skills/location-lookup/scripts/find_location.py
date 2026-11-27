"""Resolve approximate locations to the nearest HRD location codes."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HRD_DB = ROOT / "data" / "testset VOW AI BER" / "B2035_Benedenrijn_aslocaties_v01bs.sqlite"
PLACES = json.loads((Path(__file__).resolve().parents[1] / "assets" / "places.json").read_text("utf-8"))
REACH_CODES = PLACES["reach_codes"]
PLACE_NAMES = PLACES["place_names_rd"]

REACH_SQL = "SUBSTR(Name, 9, INSTR(SUBSTR(Name, 9), '_') - 1)"


def resolve_place(place, reach, x, y, notes, where, params):
    """Translate a free-text place into a reach code or RD coordinates."""
    key = place.strip().lower()
    if place.strip().upper() in REACH_CODES:
        reach = place.strip().upper()
        notes.append(f"'{place}' -> reach {reach} ({REACH_CODES[reach]})")
        return reach, x, y
    for code, waterbody in REACH_CODES.items():
        if waterbody != "unknown" and waterbody.lower() == key:
            notes.append(f"'{place}' -> reach {code} ({waterbody})")
            return code, x, y
    for name, (px, py) in PLACE_NAMES.items():
        if name in key or key in name:
            notes.append(f"'{place}' -> ({px}, {py}) RD New (approximate)")
            return reach, float(px), float(py)
    for code, waterbody in REACH_CODES.items():
        if waterbody != "unknown" and (waterbody.lower() in key or key in waterbody.lower()):
            notes.append(f"'{place}' -> reach {code} ({waterbody})")
            return code, x, y
    notes.append(f"'{place}' -> partial name match (fallback)")
    where.append("Name LIKE ?")
    params.append(f"%{place.strip()}%")
    return reach, x, y


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--place", help="city, landmark, waterbody or reach code")
    parser.add_argument("--reach", help="reach code, for example AM, WA, LE")
    parser.add_argument("--chainage-km", type=float, help="river chainage in km")
    parser.add_argument("--x", type=float, help="RD New X in metres")
    parser.add_argument("--y", type=float, help="RD New Y in metres")
    parser.add_argument("--db", default=str(HRD_DB), help="HRD sqlite path")
    parser.add_argument("-n", type=int, default=5, help="results to return (1-20)")
    args = parser.parse_args()

    notes, where, params = [], [], []
    reach, x, y = args.reach, args.x, args.y
    if args.place:
        reach, x, y = resolve_place(args.place, reach, x, y, notes, where, params)
    if reach:
        reach = reach.upper().strip()
        where.append(f"{REACH_SQL} = ?")
        params.append(reach)
        notes.append(f"reach {reach} ({REACH_CODES.get(reach, 'unknown')})")

    if not where and args.chainage_km is None and x is None:
        print("Error: give --place, --reach, --chainage-km or --x/--y.", file=sys.stderr)
        return 2

    if args.chainage_km is not None:
        order = "ABS(CAST(SUBSTR(Name, -4) AS REAL) / 10.0 - ?)"
        order_params = [args.chainage_km]
        notes.append(f"chainage near {args.chainage_km} km")
    elif x is not None and y is not None:
        order = "((XCoordinate - ?) * (XCoordinate - ?) + (YCoordinate - ?) * (YCoordinate - ?))"
        order_params = [x, x, y, y]
    else:
        order, order_params = "Name", []

    sql = (
        "SELECT Name, CAST(SUBSTR(Name, -4) AS REAL) / 10.0 AS chainage_km, XCoordinate, YCoordinate "
        f"FROM HRDLocations {'WHERE ' + ' AND '.join(where) if where else ''} "
        f"ORDER BY {order} LIMIT ?"
    )
    limit = max(1, min(args.n, 20))

    db = Path(args.db)
    if not db.exists():
        print(f"Error: database not found: {db}", file=sys.stderr)
        return 2
    try:
        with sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True) as conn:
            rows = conn.execute(sql, params + order_params + [limit]).fetchall()
    except sqlite3.Error as exc:
        print(f"DB error: {exc}", file=sys.stderr)
        return 1

    if not rows:
        print(f"No locations found. Search: {'; '.join(notes) or 'n/a'}")
        return 0

    print(f"Nearest {len(rows)} location(s): {'; '.join(notes)}")
    print(f"{'Name':<24} | {'Waterbody':<22} | {'km':>6} | {'X (RD)':>8} | {'Y (RD)':>8}")
    for name, km, rx, ry in rows:
        code = name.split("_")[2] if name.count("_") >= 3 else ""
        print(f"{name:<24} | {REACH_CODES.get(code, 'unknown'):<22} | {km:>6.1f} | {rx:>8.0f} | {ry:>8.0f}")
    print("Use the exact Name in SQL queries.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
