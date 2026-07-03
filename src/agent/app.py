"""
BOI Text-to-SQL Agent — Streamlit web interface.

Run with:
    streamlit run src/agent/app.py
"""
import sys
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

# ── Path setup ────────────────────────────────────────────────────────────────
_SRC = str(Path(__file__).parent.parent)
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

load_dotenv()

# ── Defaults (matching run_agent.py) ─────────────────────────────────────────
_DB_PATH     = "data/testset VOW AI BER/B2035_Benedenrijn_aslocaties_v01bs.sqlite"
_BOI_DB_PATH = "data/boi_output.sqlite"
_PROVIDER    = "deltares"
_MODEL       = "qwen3:latest"
_TEMPERATURE = 0.1
_MAX_ITER    = 8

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

# ── Auto-initialize agent once ────────────────────────────────────────────────
if not st.session_state.agent_ready and not st.session_state.agent_error:
    with st.spinner("Initializing agent — loading schema and connecting to database…"):
        try:
            from agent import BOIAgent

            st.session_state.agent = BOIAgent(
                db_path=_DB_PATH,
                boi_db_path=_BOI_DB_PATH,
                model_provider=_PROVIDER,
                model_name=_MODEL,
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
    st.write(f"**Model:** {_MODEL}")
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
        for i, step in enumerate(msg.get("steps", []), 1):
            stype = step.get("type", "")
            if stype == "think":
                with st.expander(f"\U0001f9e0 Step {i} \u2014 Plan"):
                    st.markdown(step.get("content", ""))
            elif stype in ("execute_hrd_sql", "execute_boi_sql"):
                db_label = "HRD database" if stype == "execute_hrd_sql" else "BOI output database"
                with st.expander(f"\U0001f50d Step {i} \u2014 Query ({db_label})"):
                    if step.get("sql"):
                        st.code(step["sql"], language="sql")
                    if step.get("results"):
                        st.text(step["results"])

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
                answer, steps = st.session_state.agent.ask(user_input)
            except Exception as exc:
                answer = f"⚠️ Error: {exc}"
                steps = []

        st.markdown(answer)
        for i, step in enumerate(steps, 1):
            stype = step.get("type", "")
            if stype == "think":
                with st.expander(f"\U0001f9e0 Step {i} \u2014 Plan"):
                    st.markdown(step.get("content", ""))
            elif stype in ("execute_hrd_sql", "execute_boi_sql"):
                db_label = "HRD database" if stype == "execute_hrd_sql" else "BOI output database"
                with st.expander(f"\U0001f50d Step {i} \u2014 Query ({db_label})"):
                    if step.get("sql"):
                        st.code(step["sql"], language="sql")
                    if step.get("results"):
                        st.text(step["results"])

    st.session_state.messages.append(
        {"role": "assistant", "content": answer, "steps": steps}
    )
