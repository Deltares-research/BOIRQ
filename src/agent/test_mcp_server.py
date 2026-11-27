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


@pytest.mark.anyio
async def test_api_key_token_verifier_accepts_configured_key():
    verifier = mcp_server.ApiKeyTokenVerifier("expected-key")

    token = await verifier.verify_token("expected-key")

    assert token is not None
    assert token.client_id == "api-key"
    assert token.subject == "api-key"
    assert token.scopes == ["boirq.read"]
    assert await verifier.verify_token("wrong-key") is None


def test_mcp_authentication_uses_api_key(monkeypatch):
    monkeypatch.setenv("BOIRQ_MCP_API_KEY", "expected-key")
    monkeypatch.setenv("BOIRQ_MCP_RESOURCE_URL", "https://boirq.example/mcp")

    auth = mcp_server._mcp_authentication()

    assert auth is not None
    verifier, settings = auth
    assert isinstance(verifier, mcp_server.ApiKeyTokenVerifier)
    assert str(settings.resource_server_url) == "https://boirq.example/mcp"


def test_mcp_authentication_is_disabled_without_api_key(monkeypatch):
    monkeypatch.delenv("BOIRQ_MCP_API_KEY", raising=False)
    monkeypatch.delenv("BOIRQ_MCP_RESOURCE_URL", raising=False)

    assert mcp_server._mcp_authentication() is None
