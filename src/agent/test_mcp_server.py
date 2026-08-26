"""Focused tests for the BOIRQ MCP server surface."""
import sqlite3

import pytest

from agent import mcp_server


@pytest.mark.anyio
async def test_mcp_server_registers_tools_resources_and_prompts():
    tools = await mcp_server.mcp.list_tools()
    resources = await mcp_server.mcp.list_resources()
    prompts = await mcp_server.mcp.list_prompts()

    tool_names = {tool.name for tool in tools}
    resource_uris = {str(resource.uri) for resource in resources}
    prompt_names = {prompt.name for prompt in prompts}

    assert "get_boirq_instructions" in tool_names
    assert "execute_hrd_sql" in tool_names
    assert "execute_boi_sql" in tool_names
    assert "boirq://prompts/system" in resource_uris
    assert "boirq_query_assistant" in prompt_names


def test_execute_sql_can_require_instruction_acknowledgement(tmp_path, monkeypatch):
    database_path = tmp_path / "test.sqlite"
    connection = sqlite3.connect(database_path)
    connection.execute("CREATE TABLE locations (name TEXT)")
    connection.execute("INSERT INTO locations VALUES ('Lek')")
    connection.commit()
    connection.close()

    monkeypatch.setenv("BOIRQ_HRD_DB_PATH", str(database_path))
    monkeypatch.setenv("BOIRQ_BOI_DB_PATH", str(database_path))
    monkeypatch.setenv("BOIRQ_REQUIRE_INSTRUCTIONS_ACK", "true")
    mcp_server._tools.cache_clear()

    with pytest.raises(ValueError, match="BOIRQ instructions have not been loaded"):
        mcp_server.execute_boi_sql(query="SELECT name FROM locations")

    instructions = mcp_server.get_boirq_instructions()
    result = mcp_server.execute_boi_sql(
        query="SELECT name FROM locations",
        instructions_version=instructions["instructions_version"],
    )

    assert "Lek" in result