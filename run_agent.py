"""
Run the BOI Text-to-SQL agent interactively in the terminal.

Usage:
    python run_agent.py
    python run_agent.py --provider deltares --model your-model-name
    python run_agent.py --question "Which locations have the highest water levels?"
"""
import argparse
import sys
from pathlib import Path


# Allow importing from src/
sys.path.insert(0, str(Path(__file__).parent / "src"))

from dotenv import load_dotenv
load_dotenv()

from agent.utils import generate_uid, init_langsmith_session


def main():
    from agent import BOIAgent
    db = "data/testset VOW AI BER/B2035_Benedenrijn_aslocaties_v01bs.sqlite"
    provider = "deltares"
    model = "qwen3:latest"
    temperature = 0.1
    question = "What is the bed level at location as_0091_AM_km0261?"
    question = "For a closed barrier situation and a wind direction of around 247 and with a discharge Rijn being 600 what are the outcomes of the calculations of ZWL for location as_0091_AM_km0261?"
    question = "For a closed barrier situation and a wind direction of around 247 and with a discharge Rijn being 600 what are the outcomes of the calculations of ZWL for location along the Lek?"
    question = "Which locations have a BOI T=100 design water level above 3 m, and what is the maximum raw HRD simulated level at those same locations?"
    question = "Which locations have a BOI T=100 design water level above 3 m, and what is the maximum raw HRD simulated level at those same locations?"

    print("Initializing BOI agent — loading schema...")
    agent = BOIAgent(
        db_path=db,
        model_provider=provider,
        model_name=model,
        temperature=temperature,
        max_tool_iterations=8,
    )
    print("Agent ready.\n")

    if question:
        # Single question mode
        uid = generate_uid()
        init_langsmith_session(session_id=uid, user_query=question or "")
        answer, steps = agent.ask(question)
        print(f"Question: {question}\n")
        for i, step in enumerate(steps, 1):
            stype = step.get("type", "")
            if stype == "think":
                print(f"[Step {i} — Plan]\n{step.get('content', '')}\n")
            elif stype in ("execute_hrd_sql", "execute_boi_sql"):
                db_label = "HRD" if stype == "execute_hrd_sql" else "BOI"
                print(f"[Step {i} — {db_label} query]")
                if step.get("sql"):
                    print(f"SQL:\n{step['sql']}\n")
                if step.get("results"):
                    print(f"Results:\n{step['results']}\n")
        print(f"Answer:\n{answer}\n")
    else:
        # Interactive loop
        agent.run_interactive()


if __name__ == "__main__":
    main()
