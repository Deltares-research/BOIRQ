"""
BOI Text-to-SQL Agent — Streamlit web interface.

Run with:
    streamlit run src/agent/app.py
"""
import sys
import os
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

# ── Path setup ────────────────────────────────────────────────────────────────
_SRC = str(Path(__file__).parent.parent)
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

load_dotenv(".env.local")
load_dotenv()

from agent.utils import generate_uid, init_langsmith_session
from agent.agent import get_default_model_name
from agent.export import build_conversation_pdf, conversation_filename

# ── Defaults (matching run_agent.py) ─────────────────────────────────────────
_DB_PATH     = "data/testset VOW AI BER/B2035_Benedenrijn_aslocaties_v01bs.sqlite"
_BOI_DB_PATH = "data/boi_output.sqlite"
_PROVIDER    = os.getenv("BOI_MODEL_PROVIDER", "ollama")
_TEMPERATURE = 0.1
_MAX_ITER    = 100

# ── Page config ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="BOI Hydraulic Data Agent",
    page_icon="💧",
    layout="wide",
)

# ── Session state ─────────────────────────────────────────────────────────────
if "messages"    not in st.session_state:
    st.session_state.messages    = []
if "agent"       not in st.session_state:
    st.session_state.agent       = None
if "agent_ready" not in st.session_state:
    st.session_state.agent_ready = False
if "agent_error" not in st.session_state:
    st.session_state.agent_error = None
if "session_id" not in st.session_state:
    st.session_state.session_id = generate_uid()


def _conversation_history() -> list[tuple[str, str]]:
    """Return completed user/assistant turns from the current chat session."""
    history = []
    pending_question = None
    for message in st.session_state.messages:
        if message["role"] == "user":
            pending_question = message["content"]
        elif message["role"] == "assistant" and pending_question is not None:
            history.append((pending_question, message["content"]))
            pending_question = None
    return history


def _render_steps(steps: list[dict]) -> None:
    """Display the agent plan and database calls for one answer."""
    for i, step in enumerate(steps, 1):
        step_type = step.get("type", "")
        if step_type == "think":
            with st.expander(f"Step {i} - Plan"):
                st.markdown(step.get("content", ""))
        elif step_type == "get_schema":
            with st.expander(f"Step {i} - Schema refresh"):
                st.text(step.get("content", ""))
        elif step_type == "find_location":
            with st.expander(f"Step {i} - Location lookup"):
                st.text(step.get("content", ""))
        elif step_type in ("execute_hrd_sql", "execute_boi_sql"):
            db_label = "HRD database" if step_type == "execute_hrd_sql" else "BOI output database"
            with st.expander(f"Step {i} - Query ({db_label})"):
                if step.get("sql"):
                    st.code(step["sql"], language="sql")
                if step.get("results"):
                    st.text(step["results"])

# ── Auto-initialize agent once ────────────────────────────────────────────────
if not st.session_state.agent_ready and not st.session_state.agent_error:
    with st.spinner("Initializing agent — loading schema and connecting to database…"):
        try:
            from agent import BOIAgent

            st.session_state.agent = BOIAgent(
                db_path=_DB_PATH,
                boi_db_path=_BOI_DB_PATH,
                model_provider=_PROVIDER,
                model_name=get_default_model_name(_PROVIDER),
                temperature=_TEMPERATURE,
                max_tool_iterations=_MAX_ITER,
            )
            st.session_state.agent_ready = True
        except Exception as exc:
            st.session_state.agent_error = str(exc)

# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.title("⚙️ Configuration")
    st.write(f"**Provider:** {_PROVIDER}")
    st.write(f"**Model:** {get_default_model_name(_PROVIDER)}")
    st.write(f"**Temperature:** {_TEMPERATURE}")
    st.write(f"**Max iterations:** {_MAX_ITER}")
    st.divider()

    if st.session_state.agent_ready:
        st.success("Agent ready ✓")
    elif st.session_state.agent_error:
        st.error(f"Agent error:\n{st.session_state.agent_error}")
        if st.button("🔄 Retry initialization", use_container_width=True):
            st.session_state.agent_error = None
            st.rerun()
    else:
        st.info("Initializing…")

    st.divider()
    if st.button("🗑️ Clear conversation", use_container_width=True):
        st.session_state.messages = []
        st.rerun()

    st.download_button(
        "📥 Download conversation as PDF",
        data=(
            build_conversation_pdf(st.session_state.messages, st.session_state.session_id)
            if st.session_state.messages
            else b""
        ),
        file_name=conversation_filename(st.session_state.session_id),
        mime="application/pdf",
        disabled=not st.session_state.messages,
        use_container_width=True,
    )

# ── Main area — header ────────────────────────────────────────────────────────
st.title("💧 BOI Hydraulic Data Agent")
st.caption(
    "Ask natural-language questions about flood water levels, return periods, "
    "wind directions, barrier scenarios, and hydraulic conditions for the "
    "Benedenrijn 2035 dataset."
)

# ── Example questions (shown when conversation is empty) ─────────────────────
if not st.session_state.messages:
    st.subheader("Example questions")
    examples = [
        "What is the bed level at location as_0091_AM_km0261?",
        "Which locations have a BOI T=100 design water level above 3 m?",
        "For a closed barrier and wind direction ~247° with Rijn discharge 600, what are the ZWL values at as_0091_AM_km0261?",
        "Which locations have a BOI T=100 design water level above 3 m, and what is the maximum raw HRD simulated level at those same locations?",
        "For a closed barrier and wind direction ~247° with Rijn discharge 600, what are the ZWL values along the Lek?",
    ]
    for ex in examples:
        if st.button(ex, use_container_width=True, disabled=not st.session_state.agent_ready):
            st.session_state.messages.append({"role": "user", "content": ex})
            st.rerun()

# ── Display conversation history ──────────────────────────────────────────────
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        _render_steps(msg.get("steps", []))

# ── Chat input ────────────────────────────────────────────────────────────────
user_input = st.chat_input(
    "Ask a question about the hydraulic data…",
    disabled=not st.session_state.agent_ready,
)

if user_input:
    st.session_state.messages.append({"role": "user", "content": user_input})
    with st.chat_message("user"):
        st.markdown(user_input)

    with st.chat_message("assistant"):
        with st.spinner("Thinking…"):
            try:
                init_langsmith_session(
                    session_id=st.session_state.session_id,
                    user_query=user_input,
                )
                answer, steps = st.session_state.agent.stream(
                    user_input,
                    _conversation_history(),
                )
            except Exception as exc:
                answer = f"⚠️ Error: {exc}"
                steps = []

        st.markdown(answer)
        _render_steps(steps)

    st.session_state.messages.append(
        {"role": "assistant", "content": answer, "steps": steps}
    )
