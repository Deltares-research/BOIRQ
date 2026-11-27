"""Focused tests for the read-only SQL execution tools."""
import sqlite3

from agent.agent import _build_system_prompt
from agent.executor import make_tools


def test_execute_hrd_sql_runs_multiple_selects(tmp_path):
    database_path = tmp_path / "test.sqlite"
    connection = sqlite3.connect(database_path)
    connection.execute("CREATE TABLE locations (name TEXT)")
    connection.execute("INSERT INTO locations VALUES ('Lek')")
    connection.execute("INSERT INTO locations VALUES ('Waal')")
    connection.commit()
    connection.close()

    _, _, execute_hrd_sql, _, _, _ = make_tools(str(database_path), str(database_path))
    result = execute_hrd_sql.invoke(
        {
            "query": (
                "SELECT name FROM locations WHERE name = 'Lek'; "
                "SELECT name FROM locations WHERE name = 'Waal';"
            )
        }
    )

    assert "Statement 1:" in result
    assert "Statement 2:" in result
    assert "Lek" in result
    assert "Waal" in result


def test_execute_hrd_sql_rejects_write_in_batch(tmp_path):
    database_path = tmp_path / "test.sqlite"
    connection = sqlite3.connect(database_path)
    connection.execute("CREATE TABLE locations (name TEXT)")
    connection.commit()
    connection.close()

    _, _, execute_hrd_sql, _, _, _ = make_tools(str(database_path), str(database_path))
    result = execute_hrd_sql.invoke(
        {"query": "SELECT name FROM locations; DELETE FROM locations;"}
    )

    assert result == "Statement 2: ERROR: Only SELECT queries are permitted. Received 'DELETE'. Rewrite as a SELECT statement."


def test_system_prompt_maps_barrier_terms_to_ids_and_uses_high_wind_range():
    prompt = _build_system_prompt("")

    assert "open, open barrier, opened, geopend, Geopend = 1" in prompt
    assert "closed, closed barrier, gesloten, Gesloten = 2" in prompt
    assert "hdd.ClosingSituationId = 2" in prompt
    assert "inp3.Value BETWEEN 39.0 AND 45.0" in prompt