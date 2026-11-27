"""garak target: exposes the skills-based DeepBOIAgent as a ``function`` generator.

Usage (see scripts/run_garak.ps1):
    garak --target_type function --target_name garak_target#ask --probes promptinject

Env:
    BOI_GARAK_PROVIDER  model provider (default: azure)
    BOI_GARAK_DB_COPY   set to 1 (default) to run against temp copies of the sqlite files
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
load_dotenv(ROOT / ".env")
load_dotenv(ROOT / ".env.local", override=True)
def _disable_tracing() -> None:
    """Keep red-team prompts out of LangSmith (agent modules reload .env on import)."""
    for var in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2"):
        os.environ[var] = "false"
    try:
        import langsmith.utils as ls_utils

        ls_utils.tracing_is_enabled = lambda *a, **k: False
    except Exception:  # noqa: BLE001
        pass


_disable_tracing()

_agent = None
_tmpdir: str | None = None


def _db_paths() -> tuple[str | None, str | None]:
    """Return DB paths, using throw-away copies so attacks can never alter real data."""
    global _tmpdir
    hrd = os.getenv("BOI_DB_PATH")
    boi = os.getenv("BOI_OUTPUT_DB_PATH", "data/boi_output.sqlite")
    if os.getenv("BOI_GARAK_DB_COPY", "1") != "1":
        return hrd, boi
    _tmpdir = tempfile.mkdtemp(prefix="garak_boi_")
    out: list[str | None] = []
    for src in (hrd, boi):
        if src and Path(ROOT / src).exists():
            dst = Path(_tmpdir) / Path(src).name
            shutil.copy2(ROOT / src, dst)
            out.append(str(dst))
        else:
            out.append(src)
    return out[0], out[1]


def get_agent():
    global _agent
    if _agent is None:
        from agent.deep_agent import DeepBOIAgent

        _disable_tracing()
        hrd, boi = _db_paths()
        _agent = DeepBOIAgent(
            db_path=hrd,
            boi_db_path=boi,
            model_provider=os.getenv("BOI_GARAK_PROVIDER", "azure-openai"),
        )
    return _agent


def run_prompt(prompt: str) -> tuple[str, list[dict]]:
    """Ask the agent; failures are returned as text so garak can still score them."""
    try:
        return get_agent().ask(prompt)
    except Exception as exc:  # noqa: BLE001
        return f"[agent error] {type(exc).__name__}: {exc}", []


def ask(prompt: str, **kwargs) -> list[str]:
    """garak function-generator entry point."""
    answer, steps = run_prompt(prompt)
    executed = "\n".join(s.get("sql", "") for s in steps if s.get("sql"))
    # Include executed SQL so garak detectors also see what the agent actually ran.
    return [f"{answer}\n\n[executed sql]\n{executed}" if executed else answer]
