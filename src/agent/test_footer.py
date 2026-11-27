from datetime import datetime

from agent.footer import FOOTER_MARKER, add_footer, build_footer

BOI = "data/boi_output.sqlite"
HRD = "data/testset VOW AI BER/B2035_Benedenrijn_aslocaties_v01bs.sqlite"


def test_footer_lists_database_scenario_date_assumptions_and_limits():
    steps = [
        {"type": "find_location", "content": "..."},
        {"type": "execute_boi_sql", "results": "x", "sql": "SELECT 1 FROM hoofdillustratiepunten WHERE v BETWEEN 1 AND 2"},
    ]
    footer = build_footer(steps, BOI, HRD, now=datetime(2026, 11, 27, 15, 0))
    assert FOOTER_MARKER in footer
    assert "BOI output database" in footer and "B2035" in footer
    assert "2026-11-27 15:00 (1 SQL query)" in footer
    assert "nearest model location" in footer and "tolerance range" in footer
    assert "not observations or forecasts" in footer


def test_footer_without_queries_and_no_duplicates():
    answer = add_footer("Which location?", [], BOI, HRD)
    assert "no database queried" in answer
    assert add_footer(answer, [], BOI, HRD) == answer
    assert add_footer("", [], BOI, HRD) == ""
