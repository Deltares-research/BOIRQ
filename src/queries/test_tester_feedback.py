"""
Regression tests based on tester feedback on the BOI AI agent.

Each test corresponds to a finding from the tester and verifies the
underlying data and query logic — independent of the LLM.

Run from the project root:
    pytest src/queries/test_tester_feedback.py -v

The tests connect directly to the SQLite databases so they do NOT require
a running LLM or network access.
"""
import math
import sqlite3
from pathlib import Path

import pytest

# ── Database paths (relative to project root) ──────────────────────────────
_ROOT = Path(__file__).parent.parent.parent
HRD_DB = _ROOT / "data" / "testset VOW AI BER" / "B2035_Benedenrijn_aslocaties_v01bs.sqlite"
BOI_DB = _ROOT / "data" / "boi_output.sqlite"

# ── Constants shared across tests ──────────────────────────────────────────
LOCATION_GK = "as_0031_GK_km0004"
LOCATION_AM = "as_0021_AM_km0254"
LOCATION_SG = "as_0021_SG_km0003"

WIND_WEST_DEG = 270.0          # West = 270° in HRDWindDirections
CLOSING_OPEN   = 1             # ClosingSituationId 1 = geopend (open)
CLOSING_CLOSED = 2             # ClosingSituationId 2 = gesloten (closed)
DISCHARGE_TARGET = 10_000.0    # m³/s
DISCHARGE_TOLERANCE = 500.0    # ±500 m³/s band around target
WINDSPEED_HIGH = 40.0          # ~40 m/s (high wind speed scenario)
WINDSPEED_TOLERANCE = 5.0      # ±5 m/s band


# ── Fixtures ────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def hrd(request):
    """Open a read-only connection to the HRD database."""
    if not HRD_DB.exists():
        pytest.skip(f"HRD database not found: {HRD_DB}")
    conn = sqlite3.connect(str(HRD_DB))
    conn.row_factory = sqlite3.Row
    yield conn
    conn.close()


@pytest.fixture(scope="module")
def boi(request):
    """Open a read-only connection to the BOI output database."""
    if not BOI_DB.exists():
        pytest.skip(f"BOI database not found: {BOI_DB}")
    conn = sqlite3.connect(str(BOI_DB))
    conn.row_factory = sqlite3.Row
    yield conn
    conn.close()


# ────────────────────────────────────────────────────────────────────────────
# Finding 1 — Water level query should include wind speed AND sea level columns
#
# Question: water levels at as_0031_GK_km0004, wind=West, closed barrier,
#           discharge=10000
# Remark:   expected wind speed and sea level values in the result table
# ────────────────────────────────────────────────────────────────────────────

def test_finding_01_water_levels_include_windspeed_and_sealevel(hrd):
    """All three input variables (discharge, wind speed, sea level) are
    retrievable for the given filter combination. The agent must join inp3
    and inp4 in addition to inp1 — this query verifies the data exists."""
    rows = hrd.execute(
        """
        SELECT loc.Name,
               cs.Description        AS barrier_status,
               wd.Direction          AS wind_deg,
               inp1.Value            AS discharge_rijn_m3s,
               inp3.Value            AS windspeed_ms,
               inp4.Value            AS sealevel_hvh_m_nap,
               res.Value             AS waterlevel_m_nap
        FROM   HydroDynamicData hdd
        JOIN   HRDLocations        loc  ON hdd.HRDLocationId      = loc.HRDLocationId
        JOIN   ClosingSituations   cs   ON hdd.ClosingSituationId  = cs.ClosingSituationId
        JOIN   HRDWindDirections   wd   ON hdd.HRDWindDirectionId  = wd.HRDWindDirectionId
        JOIN   HydroDynamicInputData  inp1 ON inp1.HydroDynamicDataId = hdd.HydroDynamicDataId
               AND inp1.HRDInputColumnId = 1
        JOIN   HydroDynamicInputData  inp3 ON inp3.HydroDynamicDataId = hdd.HydroDynamicDataId
               AND inp3.HRDInputColumnId = 3
        JOIN   HydroDynamicInputData  inp4 ON inp4.HydroDynamicDataId = hdd.HydroDynamicDataId
               AND inp4.HRDInputColumnId = 4
        JOIN   HydroDynamicResultData res  ON res.HydroDynamicDataId  = hdd.HydroDynamicDataId
               AND res.HRDResultColumnId = 1
        WHERE  loc.Name               = ?
          AND  hdd.ClosingSituationId  = ?
          AND  wd.Direction            = ?
          AND  inp1.Value BETWEEN ? AND ?
        ORDER  BY res.Value DESC
        LIMIT  20
        """,
        (
            LOCATION_GK, CLOSING_CLOSED, WIND_WEST_DEG,
            DISCHARGE_TARGET - DISCHARGE_TOLERANCE,
            DISCHARGE_TARGET + DISCHARGE_TOLERANCE,
        ),
    ).fetchall()

    print(f"\nFinding 1 — {len(rows)} rows returned")
    for r in rows:
        print(dict(r))

    assert len(rows) > 0, (
        f"No HRD rows found for {LOCATION_GK}, closed barrier, West wind, "
        f"discharge ≈ {DISCHARGE_TARGET} m³/s. "
        "Check that the location exists and the discharge range is correct."
    )

    # Verify all three input columns are non-NULL
    for r in rows:
        assert r["windspeed_ms"] is not None, "wind speed column is NULL"
        assert r["sealevel_hvh_m_nap"] is not None, "sea level column is NULL"
        assert r["discharge_rijn_m3s"] is not None, "discharge column is NULL"


# ────────────────────────────────────────────────────────────────────────────
# Finding 2 — Closed barrier water levels should generally be higher than open
#
# Question: water levels at as_0031_GK_km0004 for West wind, open barrier,
#           discharge=10000
# Remark:   resulting levels are LOWER than for closed barrier — possibly
#           correct for this location, but worth verifying
# ────────────────────────────────────────────────────────────────────────────

def test_finding_02_closed_vs_open_barrier_water_levels(hrd):
    """Compare median water level for closed vs open barrier at same conditions.
    The test prints the comparison so the tester can judge whether the order
    is physically plausible for this specific location."""
    def _median_zwl(closing_id: int) -> float | None:
        rows = hrd.execute(
            """
            SELECT res.Value AS zwl
            FROM   HydroDynamicData hdd
            JOIN   HRDLocations loc ON hdd.HRDLocationId = loc.HRDLocationId
            JOIN   HRDWindDirections wd ON hdd.HRDWindDirectionId = wd.HRDWindDirectionId
            JOIN   HydroDynamicInputData inp1
                   ON inp1.HydroDynamicDataId = hdd.HydroDynamicDataId
                   AND inp1.HRDInputColumnId = 1
            JOIN   HydroDynamicResultData res
                   ON res.HydroDynamicDataId = hdd.HydroDynamicDataId
                   AND res.HRDResultColumnId = 1
            WHERE  loc.Name              = ?
              AND  hdd.ClosingSituationId = ?
              AND  wd.Direction           = ?
              AND  inp1.Value BETWEEN ? AND ?
            ORDER  BY zwl DESC
            """,
            (
                LOCATION_GK, closing_id, WIND_WEST_DEG,
                DISCHARGE_TARGET - DISCHARGE_TOLERANCE,
                DISCHARGE_TARGET + DISCHARGE_TOLERANCE,
            ),
        ).fetchall()
        values = [r["zwl"] for r in rows if r["zwl"] is not None]
        return sum(values) / len(values) if values else None

    closed_avg = _median_zwl(CLOSING_CLOSED)
    open_avg = _median_zwl(CLOSING_OPEN)

    print(f"\nFinding 2 — {LOCATION_GK}, West wind, discharge ≈ {DISCHARGE_TARGET}")
    print(f"  Closed barrier avg ZWL: {closed_avg}")
    print(f"  Open  barrier avg ZWL: {open_avg}")

    assert closed_avg is not None, "No closed-barrier rows found"
    assert open_avg is not None, "No open-barrier rows found"

    # NOTE: for some tidal locations a closed barrier can yield lower upstream levels.
    # This assertion is intentionally soft — it logs the comparison without hard-failing.
    if open_avg > closed_avg:
        print(
            "  WARNING: open-barrier average is HIGHER than closed-barrier average "
            f"({open_avg:.3f} > {closed_avg:.3f}). "
            "This may be unexpected — investigate the location's hydraulic context."
        )
    else:
        print(
            f"  OK: closed ({closed_avg:.3f}) >= open ({open_avg:.3f}) — "
            "physically expected order."
        )


# ────────────────────────────────────────────────────────────────────────────
# Finding 3 — High-wind-speed query should return discharge AND sea level
#
# Question: water levels at as_0031_GK_km0004, West wind, open barrier,
#           wind speed ≈ 40 m/s
# Remark:   no written answer; discharge and sea level should be present
# ────────────────────────────────────────────────────────────────────────────

def test_finding_03_high_windspeed_query_includes_discharge_and_sealevel(hrd):
    """Filter by wind speed ≈ 40 m/s (open barrier, West wind) and verify
    that discharge and sea level columns are present in the results."""
    rows = hrd.execute(
        """
        SELECT loc.Name,
               cs.Description       AS barrier_status,
               wd.Direction         AS wind_deg,
               inp1.Value           AS discharge_rijn_m3s,
               inp3.Value           AS windspeed_ms,
               inp4.Value           AS sealevel_hvh_m_nap,
               res.Value            AS waterlevel_m_nap
        FROM   HydroDynamicData hdd
        JOIN   HRDLocations       loc  ON hdd.HRDLocationId     = loc.HRDLocationId
        JOIN   ClosingSituations  cs   ON hdd.ClosingSituationId = cs.ClosingSituationId
        JOIN   HRDWindDirections  wd   ON hdd.HRDWindDirectionId = wd.HRDWindDirectionId
        JOIN   HydroDynamicInputData  inp1 ON inp1.HydroDynamicDataId = hdd.HydroDynamicDataId
               AND inp1.HRDInputColumnId = 1
        JOIN   HydroDynamicInputData  inp3 ON inp3.HydroDynamicDataId = hdd.HydroDynamicDataId
               AND inp3.HRDInputColumnId = 3
        JOIN   HydroDynamicInputData  inp4 ON inp4.HydroDynamicDataId = hdd.HydroDynamicDataId
               AND inp4.HRDInputColumnId = 4
        JOIN   HydroDynamicResultData res ON res.HydroDynamicDataId = hdd.HydroDynamicDataId
               AND res.HRDResultColumnId = 1
        WHERE  loc.Name              = ?
          AND  hdd.ClosingSituationId = ?
          AND  wd.Direction           = ?
          AND  inp3.Value BETWEEN ? AND ?
        ORDER  BY res.Value DESC
        LIMIT  20
        """,
        (
            LOCATION_GK, CLOSING_OPEN, WIND_WEST_DEG,
            WINDSPEED_HIGH - WINDSPEED_TOLERANCE,
            WINDSPEED_HIGH + WINDSPEED_TOLERANCE,
        ),
    ).fetchall()

    print(f"\nFinding 3 — {len(rows)} rows for wind speed ≈ {WINDSPEED_HIGH} m/s")
    for r in rows:
        print(dict(r))

    assert len(rows) > 0, (
        f"No HRD rows found for {LOCATION_GK}, open barrier, West wind, "
        f"wind speed ≈ {WINDSPEED_HIGH} m/s (±{WINDSPEED_TOLERANCE}). "
        "Check maximum wind speed values present in the database."
    )
    for r in rows:
        assert r["discharge_rijn_m3s"] is not None, "discharge column is NULL"
        assert r["sealevel_hvh_m_nap"] is not None, "sea level column is NULL"


# ────────────────────────────────────────────────────────────────────────────
# Finding 4 — X, Y coordinates of as_0031_GK_km0004 should be returned
#
# Remark: no written answer from the agent
# ────────────────────────────────────────────────────────────────────────────

def test_finding_04_location_coordinates_exist(hrd):
    """HRDLocations should contain X and Y coordinates for the target location."""
    rows = hrd.execute(
        "SELECT Name, XCoordinate, YCoordinate, BedLevel "
        "FROM HRDLocations WHERE Name = ?",
        (LOCATION_GK,),
    ).fetchall()

    print(f"\nFinding 4 — coordinate lookup for {LOCATION_GK}")
    for r in rows:
        print(dict(r))

    assert len(rows) == 1, f"Expected exactly 1 row for {LOCATION_GK}, got {len(rows)}"
    r = rows[0]
    assert r["XCoordinate"] is not None, "XCoordinate is NULL"
    assert r["YCoordinate"] is not None, "YCoordinate is NULL"


# ────────────────────────────────────────────────────────────────────────────
# Finding 5 — Highest water level close to Rotterdam should return a result
#
# Remark: no result from the agent
# The test verifies that coordinate-based proximity search works and that
# max water levels are available for nearby locations.
# Rotterdam RD coordinates: approximately (92000, 437000)
# ────────────────────────────────────────────────────────────────────────────

ROTTERDAM_X = 92_000
ROTTERDAM_Y = 437_000
ROTTERDAM_RADIUS = 15_000  # 15 km search radius (metres)

def test_finding_05_highest_water_level_near_rotterdam(hrd):
    """Locations near Rotterdam should be discoverable by coordinate search,
    and HRD should have simulated water level data for those locations."""
    nearby = hrd.execute(
        """
        SELECT Name, XCoordinate, YCoordinate,
               (XCoordinate - ?) * (XCoordinate - ?) +
               (YCoordinate - ?) * (YCoordinate - ?) AS dist_sq
        FROM   HRDLocations
        WHERE  XCoordinate IS NOT NULL
          AND  YCoordinate IS NOT NULL
        ORDER  BY dist_sq
        LIMIT  10
        """,
        (ROTTERDAM_X, ROTTERDAM_X, ROTTERDAM_Y, ROTTERDAM_Y),
    ).fetchall()

    print(f"\nFinding 5 — locations nearest to Rotterdam")
    for r in nearby:
        dist_m = math.sqrt(r["dist_sq"])
        print(f"  {r['Name']}  ({r['XCoordinate']}, {r['YCoordinate']})  dist={dist_m:.0f} m")

    assert len(nearby) > 0, "No locations with coordinates found in HRDLocations"

    within_radius = [
        r for r in nearby if math.sqrt(r["dist_sq"]) <= ROTTERDAM_RADIUS
    ]
    print(f"  Within {ROTTERDAM_RADIUS} m: {len(within_radius)} locations")
    assert len(within_radius) > 0, (
        f"No HRD locations found within {ROTTERDAM_RADIUS} m of Rotterdam. "
        f"Nearest: {nearby[0]['Name']} at {math.sqrt(nearby[0]['dist_sq']):.0f} m."
    )

    # Now get the max water level for the closest location
    closest_name = nearby[0]["Name"]
    max_zwl = hrd.execute(
        """
        SELECT loc.Name, MAX(res.Value) AS max_zwl_m_nap
        FROM   HRDLocations loc
        JOIN   HydroDynamicData hdd ON hdd.HRDLocationId = loc.HRDLocationId
        JOIN   HydroDynamicResultData res
               ON res.HydroDynamicDataId = hdd.HydroDynamicDataId
               AND res.HRDResultColumnId = 1
        WHERE  loc.Name = ?
        GROUP  BY loc.Name
        """,
        (closest_name,),
    ).fetchone()

    print(f"  Max ZWL at {closest_name}: {max_zwl['max_zwl_m_nap'] if max_zwl else 'N/A'}")
    assert max_zwl is not None, f"No water level data in HRD for {closest_name}"


# ────────────────────────────────────────────────────────────────────────────
# Finding 6 — Return period of 1,000,000 years needs interpolation/extrapolation
#
# Question: water level corresponding to return period of 1000000 years
# Remark:   interpolate/extrapolate from frequentielijn data
# ────────────────────────────────────────────────────────────────────────────

def test_finding_06_frequentielijn_available_for_extrapolation(boi):
    """The frequentielijn table should have data for the location so that
    interpolation to T=1,000,000 years (frequency = 1e-6) is possible."""
    rows = boi.execute(
        """
        SELECT f.waterstand_m_nap, f.overschrijdingsfrequentie
        FROM   frequentielijn f
        JOIN   locaties l ON f.locatie_id = l.locatie_id
        WHERE  l.locatie_code = ?
        ORDER  BY f.waterstand_m_nap
        """,
        (LOCATION_GK,),
    ).fetchall()

    print(f"\nFinding 6 — frequentielijn for {LOCATION_GK}: {len(rows)} rows")
    if rows:
        freqs = [r["overschrijdingsfrequentie"] for r in rows]
        levels = [r["waterstand_m_nap"] for r in rows]
        print(f"  Water level range: {min(levels):.3f} – {max(levels):.3f} m+NAP")
        print(f"  Frequency range:   {min(freqs):.2e} – {max(freqs):.2e}")
        # T=1,000,000 corresponds to frequency = 1e-6
        min_freq = min(freqs)
        target_freq = 1e-6
        print(
            f"  Can extrapolate to T=1000000 (freq=1e-6)? "
            f"{'YES (within range)' if min_freq <= target_freq else f'NEEDS EXTRAPOLATION (min freq={min_freq:.2e})'}"
        )

    assert len(rows) > 0, (
        f"No frequentielijn data found for {LOCATION_GK}. "
        "Cannot interpolate/extrapolate return periods."
    )


# ────────────────────────────────────────────────────────────────────────────
# Finding 7 — Exceedance frequency for a specific water level needs interpolation
#
# Question: exceedance frequency of water level 3.03 m+NAP at as_0031_GK_km0004
# Remark:   interpolate/extrapolate between design water levels and return periods
# ────────────────────────────────────────────────────────────────────────────

TARGET_WATER_LEVEL = 3.03  # m+NAP

def test_finding_07_frequentielijn_brackets_target_water_level(boi):
    """The frequentielijn table should contain points that bracket the
    target water level of 3.03 m+NAP so that interpolation is possible.
    Also checks the waterstanden table for design levels around this value."""
    # Check frequentielijn
    freq_rows = boi.execute(
        """
        SELECT f.waterstand_m_nap, f.overschrijdingsfrequentie
        FROM   frequentielijn f
        JOIN   locaties l ON f.locatie_id = l.locatie_id
        WHERE  l.locatie_code = ?
        ORDER  BY f.waterstand_m_nap
        """,
        (LOCATION_GK,),
    ).fetchall()

    print(f"\nFinding 7 — exceedance frequency of {TARGET_WATER_LEVEL} m+NAP at {LOCATION_GK}")

    if freq_rows:
        levels = [r["waterstand_m_nap"] for r in freq_rows]
        below = [r for r in freq_rows if r["waterstand_m_nap"] <= TARGET_WATER_LEVEL]
        above = [r for r in freq_rows if r["waterstand_m_nap"] >= TARGET_WATER_LEVEL]
        print(f"  frequentielijn: {len(freq_rows)} points, range {min(levels):.3f}–{max(levels):.3f} m")
        print(f"  Points ≤ {TARGET_WATER_LEVEL}: {len(below)}, points ≥ {TARGET_WATER_LEVEL}: {len(above)}")
        if below and above:
            lo = below[-1]
            hi = above[0]
            print(
                f"  Bracketing rows: "
                f"({lo['waterstand_m_nap']:.3f} m, freq={lo['overschrijdingsfrequentie']:.2e}) "
                f"– ({hi['waterstand_m_nap']:.3f} m, freq={hi['overschrijdingsfrequentie']:.2e})"
            )
        else:
            print(f"  WARNING: {TARGET_WATER_LEVEL} m is outside the frequentielijn range — extrapolation needed")

    assert len(freq_rows) > 0, f"No frequentielijn data for {LOCATION_GK}"

    # Also check design-level waterstanden for context
    design_rows = boi.execute(
        """
        SELECT w.terugkeertijd_jaar, w.waterstand_m_nap, w.overschrijdingsfrequentie
        FROM   waterstanden w
        JOIN   locaties l ON w.locatie_id = l.locatie_id
        WHERE  l.locatie_code = ?
        ORDER  BY w.waterstand_m_nap
        """,
        (LOCATION_GK,),
    ).fetchall()
    print(f"  waterstanden (design levels): {len(design_rows)} return periods")
    for r in design_rows:
        print(f"    T={r['terugkeertijd_jaar']:>8}  {r['waterstand_m_nap']:.3f} m+NAP  (freq={r['overschrijdingsfrequentie']:.2e})")


# ────────────────────────────────────────────────────────────────────────────
# Finding 8 — "hoofd illustratiepunt" (singular) vs "hoofdillustratiepunten"
#
# Remark: singular form gives no written answer; plural form gives correct result
# This test verifies the table is queryable regardless of the phrasing.
# ────────────────────────────────────────────────────────────────────────────

def test_finding_08_hoofdillustratiepunten_queryable(boi):
    """The hoofdillustratiepunten table should have data for the location
    at T=1000. This confirms the data exists; the agent's NLP matching of
    'hoofd illustratiepunt' vs 'hoofdillustratiepunten' is the real issue."""
    rows = boi.execute(
        """
        SELECT h.terugkeertijd_jaar, h.kering_status,
               h.windrichting, h.windsnelheid_ms,
               h.rijnafvoer_m3s, h.zeewaterstand_m_nap,
               h.waterstand_m_nap
        FROM   hoofdillustratiepunten h
        JOIN   locaties l ON h.locatie_id = l.locatie_id
        WHERE  l.locatie_code = ?
          AND  h.terugkeertijd_jaar = 1000
        """,
        (LOCATION_GK,),
    ).fetchall()

    print(f"\nFinding 8 — hoofdillustratiepunten for {LOCATION_GK} at T=1000")
    for r in rows:
        print(dict(r))

    assert len(rows) > 0, (
        f"No hoofdillustratiepunten rows for {LOCATION_GK} at T=1000. "
        "The agent's failure with 'hoofd illustratiepunt' phrasing is a synonym/NLP issue."
    )


# ────────────────────────────────────────────────────────────────────────────
# Finding 9 — Two-part question: discharge values + sea level values
#
# Q1: discharge values in illustratiepunt at as_0021_AM_km0254, T=10000
# Q2: what are the sea level values?
# Remark: the agent gets confused by the follow-up question
# ────────────────────────────────────────────────────────────────────────────

def test_finding_09a_illustratiepunt_discharge_at_am_t10000(boi):
    """Discharge values in illustratiepunten for as_0021_AM_km0254 at T=10000."""
    rows = boi.execute(
        """
        SELECT ip.windrichting, ip.kering_status,
               ip.rijnafvoer_m3s, ip.waterstand_m_nap
        FROM   illustratiepunten ip
        JOIN   locaties l ON ip.locatie_id = l.locatie_id
        WHERE  l.locatie_code = ?
          AND  ip.terugkeertijd_jaar = 10000
        ORDER  BY ip.windrichting, ip.kering_status
        """,
        (LOCATION_AM,),
    ).fetchall()

    print(f"\nFinding 9a — discharge values in illustratiepunten for {LOCATION_AM} T=10000")
    print(f"  {len(rows)} rows")
    null_q_rows = [r for r in rows if r["rijnafvoer_m3s"] is None]
    for r in rows:
        q_str = f"{r['rijnafvoer_m3s']:>8}" if r["rijnafvoer_m3s"] is not None else "    NULL"
        print(f"  wind={r['windrichting']:<5}  kering={r['kering_status']:<10}  "
              f"Q={q_str}  ZWL={r['waterstand_m_nap']:.3f}")

    assert len(rows) > 0, f"No illustratiepunten rows for {LOCATION_AM} at T=10000"
    if null_q_rows:
        print(f"  FINDING: {len(null_q_rows)}/{len(rows)} rows have NULL rijnafvoer_m3s")
    assert len(null_q_rows) == 0, (
        f"{len(null_q_rows)} rows have NULL rijnafvoer_m3s in illustratiepunten "
        f"for {LOCATION_AM} T=10000. See printed output above for details."
    )


def test_finding_09b_illustratiepunt_sealevel_at_am_t10000(boi):
    """Sea level values in illustratiepunten for as_0021_AM_km0254 at T=10000.
    This is the follow-up 'what are the sea level values?' question."""
    rows = boi.execute(
        """
        SELECT ip.windrichting, ip.kering_status,
               ip.zeewaterstand_m_nap, ip.waterstand_m_nap
        FROM   illustratiepunten ip
        JOIN   locaties l ON ip.locatie_id = l.locatie_id
        WHERE  l.locatie_code = ?
          AND  ip.terugkeertijd_jaar = 10000
        ORDER  BY ip.windrichting, ip.kering_status
        """,
        (LOCATION_AM,),
    ).fetchall()

    print(f"\nFinding 9b — sea level values in illustratiepunten for {LOCATION_AM} T=10000")
    print(f"  {len(rows)} rows")
    null_zws_rows = [r for r in rows if r["zeewaterstand_m_nap"] is None]
    for r in rows:
        zws_str = f"{r['zeewaterstand_m_nap']:>6}" if r["zeewaterstand_m_nap"] is not None else "  NULL"
        print(f"  wind={r['windrichting']:<5}  kering={r['kering_status']:<10}  "
              f"ZWS={zws_str}  ZWL={r['waterstand_m_nap']:.3f}")

    assert len(rows) > 0, f"No illustratiepunten rows for {LOCATION_AM} at T=10000"
    if null_zws_rows:
        print(f"  FINDING: {len(null_zws_rows)}/{len(rows)} rows have NULL zeewaterstand_m_nap")
    assert len(null_zws_rows) == 0, (
        f"{len(null_zws_rows)} rows have NULL zeewaterstand_m_nap in illustratiepunten "
        f"for {LOCATION_AM} T=10000. See printed output above for details."
    )


# ────────────────────────────────────────────────────────────────────────────
# Finding 10 — Percentiles of discharge at as_0021_SG_km0003 for T=3000
#
# Remark: no percentile data found
# ────────────────────────────────────────────────────────────────────────────

def test_finding_10_percentile_discharge_sg_t3000(boi):
    """Verify whether percentielen has discharge data for as_0021_SG_km0003
    at T=3000. If missing, check which return periods ARE available."""
    rows_exact = boi.execute(
        """
        SELECT p.percentiel, p.waarde
        FROM   percentielen p
        JOIN   locaties l ON p.locatie_id = l.locatie_id
        WHERE  l.locatie_code = ?
          AND  p.terugkeertijd_jaar = 3000
          AND  p.parameter IN ('rijnafvoer', 'afvoer', 'discharge')
        ORDER  BY p.percentiel
        """,
        (LOCATION_SG,),
    ).fetchall()

    print(f"\nFinding 10 — percentiles of discharge at {LOCATION_SG} for T=3000")
    print(f"  Exact match (T=3000, parameter=rijnafvoer/afvoer/discharge): {len(rows_exact)} rows")
    for r in rows_exact:
        print(f"  {dict(r)}")

    # Show what parameters and return periods ARE available for this location
    available = boi.execute(
        """
        SELECT DISTINCT p.parameter, p.terugkeertijd_jaar, COUNT(*) AS n_percentiles
        FROM   percentielen p
        JOIN   locaties l ON p.locatie_id = l.locatie_id
        WHERE  l.locatie_code = ?
        GROUP  BY p.parameter, p.terugkeertijd_jaar
        ORDER  BY p.parameter, p.terugkeertijd_jaar
        """,
        (LOCATION_SG,),
    ).fetchall()

    print(f"  Available (parameter, return period, #percentiles) for {LOCATION_SG}:")
    for r in available:
        print(f"    {r['parameter']:<25}  T={r['terugkeertijd_jaar']:>8}  n={r['n_percentiles']}")

    if len(rows_exact) == 0:
        # Diagnose: check if T=3000 exists at all, or if the parameter name differs
        t3000_any = boi.execute(
            """
            SELECT DISTINCT p.parameter
            FROM   percentielen p
            JOIN   locaties l ON p.locatie_id = l.locatie_id
            WHERE  l.locatie_code = ? AND p.terugkeertijd_jaar = 3000
            """,
            (LOCATION_SG,),
        ).fetchall()
        if not t3000_any:
            pytest.xfail(
                f"T=3000 is not present in percentielen for {LOCATION_SG}. "
                "Available return periods are shown above. "
                "The agent should inform the user and suggest the nearest available T."
            )
        else:
            params = [r["parameter"] for r in t3000_any]
            pytest.xfail(
                f"T=3000 exists for {LOCATION_SG} but discharge parameter not found under "
                f"'rijnafvoer'/'afvoer'/'discharge'. Found parameters: {params}. "
                "Check the actual parameter name in the database."
            )


# ────────────────────────────────────────────────────────────────────────────
# Finding 11 & 12 — Water levels along the Nieuwe Maas for T=30000
#
# Remark 11: "water levels" → no answer from the agent
# Remark 12: "design water levels" → gets an answer but summarizes; should it?
# Both point to the same query — the issue is in NLP, not data availability.
# ────────────────────────────────────────────────────────────────────────────

def test_finding_11_waterstanden_nieuwe_maas_t30000(boi):
    """Design water levels for T=30000 along the Nieuwe Maas (reach code NM)
    should be present in the waterstanden table."""
    rows = boi.execute(
        """
        SELECT l.locatie_code, w.waterstand_m_nap, w.overschrijdingsfrequentie
        FROM   waterstanden w
        JOIN   locaties l ON w.locatie_id = l.locatie_id
        WHERE  l.locatie_code LIKE '%_NM_%'
          AND  w.terugkeertijd_jaar = 30000
        ORDER  BY l.locatie_code
        """,
    ).fetchall()

    print(f"\nFinding 11/12 — design water levels along Nieuwe Maas (NM) at T=30000")
    print(f"  {len(rows)} rows")
    for r in rows:
        print(f"  {r['locatie_code']:<30}  {r['waterstand_m_nap']:.3f} m+NAP")

    assert len(rows) > 0, (
        "No waterstanden rows found for Nieuwe Maas locations at T=30000. "
        "Check that T=30000 is in the waterstanden table and NM location codes exist."
    )


def test_finding_12_design_water_levels_terminology(boi):
    """Verify that 'design water levels' and 'water levels' refer to the same
    waterstanden table. This checks which return periods are available for NM
    locations to confirm T=30000 is stored."""
    available_t = boi.execute(
        """
        SELECT DISTINCT w.terugkeertijd_jaar
        FROM   waterstanden w
        JOIN   locaties l ON w.locatie_id = l.locatie_id
        WHERE  l.locatie_code LIKE '%_NM_%'
        ORDER  BY w.terugkeertijd_jaar
        """,
    ).fetchall()

    print(f"\nFinding 12 — return periods in waterstanden for Nieuwe Maas locations:")
    t_values = [r["terugkeertijd_jaar"] for r in available_t]
    print(f"  {t_values}")

    assert 30000 in t_values, (
        f"T=30000 is NOT in waterstanden for Nieuwe Maas locations. "
        f"Available: {t_values}"
    )


# ────────────────────────────────────────────────────────────────────────────
# Finding 14 — percentielen_per_windrichting: missing values for some combinations
#
# Note from tester: "Is the 'percentile_per_windrichting' table correct?
#                    I see missing values for some combinations."
# ────────────────────────────────────────────────────────────────────────────

def test_finding_14_percentielen_per_windrichting_completeness(boi):
    """Check for missing combinations (NULL values) in percentielen_per_windrichting.
    Reports which (parameter, kering_categorie, windrichting) combinations
    have fewer percentile rows than the median — a sign of missing data."""
    # Count rows per (locatie, parameter, kering_categorie, windrichting, terugkeertijd_jaar)
    null_count = boi.execute(
        """
        SELECT COUNT(*) AS n_null
        FROM   percentielen_per_windrichting
        WHERE  waarde IS NULL
        """,
    ).fetchone()["n_null"]

    total_count = boi.execute(
        "SELECT COUNT(*) AS n FROM percentielen_per_windrichting",
    ).fetchone()["n"]

    print(f"\nFinding 14 — percentielen_per_windrichting NULL check")
    print(f"  Total rows : {total_count:>10}")
    print(f"  NULL waarde: {null_count:>10}  ({100*null_count/total_count:.2f}%)")

    # Show combinations with sparse coverage
    sparse = boi.execute(
        """
        SELECT parameter, kering_categorie, windrichting,
               COUNT(*) AS n_rows
        FROM   percentielen_per_windrichting
        GROUP  BY parameter, kering_categorie, windrichting
        ORDER  BY n_rows
        LIMIT  20
        """,
    ).fetchall()

    counts = [r["n_rows"] for r in sparse]
    if counts:
        print(f"  Smallest group sizes (parameter / kering_categorie / windrichting):")
        for r in sparse[:10]:
            print(f"    {r['parameter']:<25} {r['kering_categorie']:<12} {r['windrichting']:<6}  n={r['n_rows']}")

    # Check for combinations that exist for some wind directions but not others
    wind_coverage = boi.execute(
        """
        SELECT parameter, kering_categorie,
               COUNT(DISTINCT windrichting) AS n_windrichtingen
        FROM   percentielen_per_windrichting
        GROUP  BY parameter, kering_categorie
        ORDER  BY n_windrichtingen
        """,
    ).fetchall()

    max_wind_dirs = max(r["n_windrichtingen"] for r in wind_coverage) if wind_coverage else 0
    incomplete = [
        r for r in wind_coverage if r["n_windrichtingen"] < max_wind_dirs
    ]

    print(f"\n  Max wind directions per (parameter, kering_categorie): {max_wind_dirs}")
    if incomplete:
        print(f"  Incomplete combinations (< {max_wind_dirs} wind directions):")
        for r in incomplete:
            print(f"    {r['parameter']:<25} {r['kering_categorie']:<12}  "
                  f"n_windrichtingen={r['n_windrichtingen']}")
    else:
        print("  All (parameter, kering_categorie) combinations have full wind direction coverage.")

    # This is a diagnostic test — it always passes but prints findings
    assert total_count > 0, "percentielen_per_windrichting table is empty"
