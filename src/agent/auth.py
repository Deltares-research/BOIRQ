"""User verification for the Streamlit app.

The token only proves who the user is; the LLM and embeddings keep using the shared
keys from the environment. A user is accepted when either:
  * Azure Easy Auth (Entra ID) signed them in - the platform injects the token and
    principal headers, or
  * the token they typed matches one of the access tokens in BOIRQ_APP_TOKENS
    (comma-separated). With nothing configured, nobody gets in.
"""
import os
import secrets
from collections.abc import Mapping
from dataclasses import dataclass

_TOKEN_HEADER = "x-ms-token-aad-access-token"
_USER_HEADER = "x-ms-client-principal-name"


@dataclass(frozen=True)
class UserIdentity:
    source: str  # "signin" | "token"
    user: str | None = None


def _allowed_tokens() -> list[str]:
    return [t.strip() for t in os.getenv("BOIRQ_APP_TOKENS", "").split(",") if t.strip()]


def verify_user(headers: Mapping[str, str] | None, token: str = "") -> UserIdentity | None:
    """Return the verified identity, or None when the user is not authenticated."""
    lowered = {k.lower(): v for k, v in (headers or {}).items()}
    if lowered.get(_TOKEN_HEADER) or lowered.get(_USER_HEADER):
        return UserIdentity("signin", lowered.get(_USER_HEADER))
    token = (token or "").strip()
    if token and any(secrets.compare_digest(token, t) for t in _allowed_tokens()):
        return UserIdentity("token")
    return None
