"""Tests for the skills-based deep agent (no LLM, no RAG index needed)."""
import sqlite3
from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from agent import deep_agent as da
from agent import executor


class _ScriptedModel(GenericFakeChatModel):
    """Fake chat model that accepts bind_tools and replays scripted AI messages."""

    def bind_tools(self, tools: Any, **kwargs: Any):
        return self


@pytest.fixture
def databases(tmp_path, monkeypatch):
    monkeypatch.setattr(executor, "_load_docling_rag", lambda path: None)
    boi = tmp_path / "boi.sqlite"
    conn = sqlite3.connect(boi)
    conn.execute("CREATE TABLE waterstanden (terugkeertijd_jaar INT, waterstand_m_nap REAL)")
    conn.executemany("INSERT INTO waterstanden VALUES (?, ?)", [(10, 2.1), (100, 3.0), (1000, 3.6)])
    conn.commit()
    conn.close()
    return str(boi)


def _agent(monkeypatch, db: str, script: list[AIMessage]) -> da.DeepBOIAgent:
    model = _ScriptedModel(messages=iter(script))
    monkeypatch.setattr(da, "create_llm", lambda *a, **k: model)
    monkeypatch.setattr(da, "get_dual_schema_description", lambda *a, **k: "schema")
    return da.DeepBOIAgent(db_path=db, boi_db_path=db, model_provider="openai", model_name="x")


def _call(name: str, args: dict, call_id: str) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


def test_skills_are_discovered():
    assert {"boi-sql-query", "location-lookup", "visualisation", "documentation-search"} <= set(
        da.DeepBOIAgent.list_skills(None)
    )


def test_sql_and_visualization_steps_are_parsed(monkeypatch, databases):
    viz_args = {
        "kind": "line", "db": "boi", "log_x": True,
        "sql": "SELECT terugkeertijd_jaar, waterstand_m_nap FROM waterstanden ORDER BY 1",
        "x_field": "terugkeertijd_jaar", "y_field": "waterstand_m_nap",
    }
    agent = _agent(monkeypatch, databases, [
        _call("execute_boi_sql", {"query": "SELECT * FROM waterstanden"}, "1"),
        _call("create_visualization", viz_args, "2"),
        AIMessage(content="Design level at T=100 is 3.0 m+NAP."),
    ])

    answer, steps = agent.ask("plot the water levels")

    assert answer.startswith("Design level at T=100 is 3.0 m+NAP.")
    assert "**Data and scope**" in answer
    assert [s["type"] for s in steps] == ["execute_boi_sql", "visualization"]
    assert steps[0]["sql"] == "SELECT * FROM waterstanden"
    assert len(steps[1]["rows"]) == 3
    library, figure = da.render_visualization(steps[1])
    assert library == "plotly"
    assert figure.layout.xaxis.type == "log"


def test_visualization_rejects_bad_fields_and_writes(monkeypatch, databases):
    agent = _agent(monkeypatch, databases, [AIMessage(content="done")])
    tool = next(t for t in agent._agent.nodes["tools"].bound.tools_by_name.values()
                if t.name == "create_visualization")

    bad_field = tool.invoke({"kind": "line", "db": "boi", "x_field": "nope", "y_field": "waterstand_m_nap",
                             "sql": "SELECT waterstand_m_nap FROM waterstanden"})
    write = tool.invoke({"kind": "line", "db": "boi", "sql": "DELETE FROM waterstanden"})

    assert bad_field.startswith("ERROR") and "nope" in bad_field
    assert write.startswith("ERROR")
    assert agent._visualizations == []
