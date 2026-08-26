"""MCP server for BOIRQ database access.

This module exposes the existing BOIRQ read-only database tools, schema context,
domain documentation, and steering prompt through the Model Context Protocol.
The server itself is intentionally LLM-free: client agents decide how to use the
tools, and should load the BOIRQ instructions before answering user questions.
"""
from __future__ import annotations

import hashlib
import json
import os
import asyncio
from functools import lru_cache
from pathlib import Path
from typing import Any

import jwt
from mcp.server import MCPServer
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings

from .agent import _build_system_prompt
from .executor import PLACE_NAMES, REACH_CODES, make_tools
from .schema import get_dual_schema_description


DEFAULT_HRD_DB_PATH = (
    "data/testset VOW AI BER/B2035_Benedenrijn_aslocaties_v01bs.sqlite"
)
DEFAULT_BOI_DB_PATH = "data/boi_output.sqlite"

INSTRUCTIONS_VERSION_PREFIX = "boirq-instructions"


class EntraTokenVerifier:
    """Validate Microsoft Entra ID v2 access tokens for this MCP resource."""

    def __init__(self, tenant_id: str, audience: str) -> None:
        self.issuer = f"https://login.microsoftonline.com/{tenant_id}/v2.0"
        self.audience = audience
        self.jwks_client = jwt.PyJWKClient(
            f"https://login.microsoftonline.com/{tenant_id}/discovery/v2.0/keys"
        )

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            signing_key = await asyncio.to_thread(
                self.jwks_client.get_signing_key_from_jwt, token
            )
            claims = jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256"],
                audience=self.audience,
                issuer=self.issuer,
                options={"require": ["exp", "iss", "sub"]},
            )
        except jwt.PyJWTError:
            return None

        scopes = str(claims.get("scp", "")).split()
        return AccessToken(
            token=token,
            client_id=str(claims.get("azp") or claims.get("appid") or "unknown"),
            scopes=scopes,
            expires_at=int(claims["exp"]),
            subject=str(claims["sub"]),
            claims=claims,
        )


def _mcp_authentication() -> tuple[TokenVerifier, AuthSettings] | None:
    tenant_id = os.getenv("BOIRQ_ENTRA_TENANT_ID")
    audience = os.getenv("BOIRQ_ENTRA_AUDIENCE")
    resource_url = os.getenv("BOIRQ_MCP_RESOURCE_URL")
    if not tenant_id or not audience or not resource_url:
        return None

    issuer = f"https://login.microsoftonline.com/{tenant_id}/v2.0"
    verifier = EntraTokenVerifier(tenant_id, audience)
    settings = AuthSettings(
        issuer_url=issuer,
        resource_server_url=resource_url,
        required_scopes=os.getenv("BOIRQ_MCP_REQUIRED_SCOPES", "").split() or None,
    )
    return verifier, settings


_mcp_auth = _mcp_authentication()
mcp = MCPServer(
    "BOIRQ",
    token_verifier=_mcp_auth[0] if _mcp_auth else None,
    auth=_mcp_auth[1] if _mcp_auth else None,
)


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _resolve_path(value: str) -> str:
    path = Path(value)
    if path.is_absolute():
        return str(path)
    return str(_project_root() / path)


def _hrd_db_path() -> str:
    return _resolve_path(
        os.getenv("BOIRQ_HRD_DB_PATH")
        or os.getenv("BOI_DB_PATH")
        or DEFAULT_HRD_DB_PATH
    )


def _boi_db_path() -> str:
    return _resolve_path(
        os.getenv("BOIRQ_BOI_DB_PATH")
        or os.getenv("BOI_OUTPUT_DB_PATH")
        or DEFAULT_BOI_DB_PATH
    )


def _domain_knowledge_path() -> str:
    return str(Path(__file__).parent / "domain_knowledge.md")


def _boi_domain_docs_path() -> str:
    return str(Path(__file__).parent.parent / "database_creator" / "database_schema_docs.md")


def _require_instruction_ack() -> bool:
    return os.getenv("BOIRQ_REQUIRE_INSTRUCTIONS_ACK", "false").lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _schema_description() -> str:
    return get_dual_schema_description(
        _hrd_db_path(),
        _boi_db_path(),
        _domain_knowledge_path(),
        _boi_domain_docs_path(),
    )


def _system_prompt() -> str:
    return _build_system_prompt(_schema_description())


def _instructions_version(prompt: str) -> str:
    digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:16]
    return f"{INSTRUCTIONS_VERSION_PREFIX}-{digest}"


def _instruction_payload() -> dict[str, str]:
    prompt = _system_prompt()
    return {
        "instructions_version": _instructions_version(prompt),
        "system_prompt": prompt,
        "usage": (
            "Load this BOIRQ steering prompt into the client agent instructions "
            "before answering BOIRQ questions. If BOIRQ_REQUIRE_INSTRUCTIONS_ACK "
            "is enabled, pass instructions_version to SQL tools."
        ),
    }


def _check_instruction_ack(instructions_version: str | None) -> None:
    if not _require_instruction_ack():
        return
    expected = _instruction_payload()["instructions_version"]
    if instructions_version != expected:
        raise ValueError(
            "BOIRQ instructions have not been loaded or are stale. "
            "Call get_boirq_instructions first and retry with "
            f"instructions_version='{expected}'."
        )


@lru_cache(maxsize=1)
def _tools():
    return make_tools(_hrd_db_path(), _boi_db_path())


def _invoke_tool(index: int, arguments: dict[str, Any]) -> str:
    return str(_tools()[index].invoke(arguments))


@mcp.tool()
def get_boirq_instructions() -> dict[str, str]:
    """Return the BOIRQ steering prompt and current instructions_version.

    Client agents should load this prompt before using BOIRQ query tools. Hosted
    integrations such as Microsoft 365 Copilot should also place this content in
    their declarative agent instructions when possible.
    """
    return _instruction_payload()


@mcp.tool()
def get_schema() -> str:
    """Return the live dual HRD/BOI database schema and domain notes."""
    return _invoke_tool(0, {})


@mcp.tool()
def think(plan: str | None = None, thought: str | None = None) -> str:
    """Record the query plan before SQL execution.

    Call this before execute_hrd_sql or execute_boi_sql to state which database,
    tables, and columns will be used and why.
    """
    return _invoke_tool(1, {"plan": plan, "thought": thought})


@mcp.tool()
def execute_hrd_sql(
    query: str | None = None,
    sql: str | None = None,
    instructions_version: str | None = None,
) -> str:
    """Execute read-only SELECT SQL against the HRD input database.

    Use for raw Hydra-NL simulation tables such as HRDLocations,
    HydroDynamicData, HydroDynamicInputData, and HydroDynamicResultData. Only
    SELECT statements are allowed. If instruction acknowledgement is enabled,
    pass the current instructions_version from get_boirq_instructions.
    """
    _check_instruction_ack(instructions_version)
    return _invoke_tool(2, {"query": query, "sql": sql})


@mcp.tool()
def execute_boi_sql(
    query: str | None = None,
    sql: str | None = None,
    instructions_version: str | None = None,
) -> str:
    """Execute read-only SELECT SQL against the BOI output database.

    Use for probabilistic BOI tables such as locaties, waterstanden,
    illustratiepunten, hoofdillustratiepunten, percentielen, and frequentielijn.
    Only SELECT statements are allowed. If instruction acknowledgement is
    enabled, pass the current instructions_version from get_boirq_instructions.
    """
    _check_instruction_ack(instructions_version)
    return _invoke_tool(3, {"query": query, "sql": sql})


@mcp.tool()
def find_location(
    chainage_km: float | None = None,
    reach_code: str | None = None,
    x_rd: float | None = None,
    y_rd: float | None = None,
    place_name: str | None = None,
    n: int = 5,
) -> str:
    """Resolve an approximate location to exact HRDLocations.Name values."""
    return _invoke_tool(
        4,
        {
            "chainage_km": chainage_km,
            "reach_code": reach_code,
            "x_rd": x_rd,
            "y_rd": y_rd,
            "place_name": place_name,
            "n": n,
        },
    )


@mcp.resource(
    "boirq://prompts/system",
    name="BOIRQ System Prompt",
    mime_type="text/markdown",
)
def system_prompt_resource() -> str:
    """Return the full BOIRQ steering prompt."""
    return _instruction_payload()["system_prompt"]


@mcp.resource(
    "boirq://schema/dual-database",
    name="BOIRQ Dual Database Schema",
    mime_type="text/plain",
)
def dual_database_schema_resource() -> str:
    """Return the live dual HRD/BOI database schema."""
    return _schema_description()


@mcp.resource(
    "boirq://docs/hrd-domain-knowledge",
    name="BOIRQ HRD Domain Knowledge",
    mime_type="text/markdown",
)
def hrd_domain_knowledge_resource() -> str:
    """Return HRD domain knowledge documentation."""
    return Path(_domain_knowledge_path()).read_text(encoding="utf-8")


@mcp.resource(
    "boirq://docs/boi-schema",
    name="BOIRQ BOI Schema Documentation",
    mime_type="text/markdown",
)
def boi_schema_docs_resource() -> str:
    """Return BOI output schema documentation."""
    return Path(_boi_domain_docs_path()).read_text(encoding="utf-8")


@mcp.resource(
    "boirq://data/reach-codes",
    name="BOIRQ Reach Codes",
    mime_type="application/json",
)
def reach_codes_resource() -> str:
    """Return reach code to waterbody mappings."""
    return json.dumps(REACH_CODES, ensure_ascii=False, indent=2)


@mcp.resource(
    "boirq://data/place-names",
    name="BOIRQ Place Names",
    mime_type="application/json",
)
def place_names_resource() -> str:
    """Return place name to RD coordinate mappings."""
    return json.dumps(PLACE_NAMES, ensure_ascii=False, indent=2)


@mcp.prompt(
    name="boirq_query_assistant",
    description="Load the BOIRQ steering prompt for hydraulic database questions.",
)
def boirq_query_assistant(user_question: str | None = None) -> str:
    """Return the BOIRQ assistant instructions, optionally with a user question."""
    prompt = _instruction_payload()["system_prompt"]
    if user_question:
        return f"{prompt}\n\nUser question:\n{user_question}"
    return prompt


def main() -> None:
    """Run the MCP server using the configured transport."""
    transport = os.getenv("BOIRQ_MCP_TRANSPORT", "stdio")
    if transport == "streamable-http":
        mcp.run(
            transport="streamable-http",
            host=os.getenv("BOIRQ_MCP_HOST", "127.0.0.1"),
            port=int(os.getenv("BOIRQ_MCP_PORT", "8000")),
            streamable_http_path=os.getenv("BOIRQ_MCP_PATH", "/mcp"),
        )
        return
    if transport == "sse":
        mcp.run(
            transport="sse",
            host=os.getenv("BOIRQ_MCP_HOST", "127.0.0.1"),
            port=int(os.getenv("BOIRQ_MCP_PORT", "8000")),
        )
        return
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()