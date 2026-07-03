import uuid
from datetime import datetime
import logging
import os

logger = logging.getLogger(__name__)

_session_id: str = ""
_user_query: str = ""

def generate_uid() -> str:
    """Return a run UID of the form ``YYYYMMDD_HHMMSS_<4 hex chars>``."""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    short_hash = uuid.uuid4().hex[:4]
    return f"{timestamp}_{short_hash}"

def _langsmith_configured() -> bool:
    """Return True if LangSmith tracing is active via env vars."""
    return (os.environ.get("LANGCHAIN_TRACING_V2", "").lower() == "true"
            and bool(os.environ.get("LANGCHAIN_API_KEY")))


def init_langsmith_session(session_id: str, user_query: str = "") -> None:
    """Store session metadata used by subsequent ``get_langsmith_config()`` calls.

    Safe to call even when LangSmith env vars are not configured —
    tracing is simply skipped in that case.

    Args:
        session_id: Unique identifier for this run (the UID used for the
            session folder under ``runs/``).
        user_query: The top-level user query; stored in metadata for
            filtering in the LangSmith UI.
    """
    global _session_id, _user_query
    _session_id = session_id
    _user_query = user_query

    if _langsmith_configured():
        logger.info("LangSmith tracing enabled for session %s", session_id)
    else:
        logger.debug("LangSmith env vars not set — tracing disabled")