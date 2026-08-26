"""
Run the BOI Text-to-SQL agent interactively in the terminal.

Usage:
    python run_agent.py
    python run_agent.py --provider deltares --model your-model-name
    python run_agent.py --question "Which locations have the highest water levels?"
"""
import argparse
import os
import sys
from pathlib import Path


# Allow importing from src/
sys.path.insert(0, str(Path(__file__).parent / "src"))

from dotenv import load_dotenv
load_dotenv(".env.local")
load_dotenv()

from agent.utils import generate_uid, init_langsmith_session

def main():
    parser = argparse.ArgumentParser(description="Run the BOI Text-to-SQL agent.")
    parser.add_argument(
        "--visualize",
        action="store_true",
        help="Choose and save a visualization for each question when possible.",
    )
    parser.add_argument("--question", help="Run one question instead of the built-in list.")
    args = parser.parse_args()

    if args.visualize:
        try:
            from agent.visualizer import (
                build_visualization,
                create_visualization_agent,
                render_map,
                render_plot,
            )
        except ImportError as exc:
            raise SystemExit(
                "Visualization requires a separate environment with a compatible "
                "deepagents installation."
            ) from exc

    from agent import BOIAgent
    from agent.agent import get_default_model_name
    db = "data/testset VOW AI BER/B2035_Benedenrijn_aslocaties_v01bs.sqlite"
    boi_db = "data/boi_output.sqlite"
    provider = os.getenv("BOI_MODEL_PROVIDER", "ollama")
    model = get_default_model_name(provider)
    temperature = 0.1
    #question = "What is the bed level at location as_0091_AM_km0261?"
    #question = "For a closed barrier situation and a wind direction of around 247 and with a discharge Rijn being 600 what are the outcomes of the calculations of ZWL for location as_0091_AM_km0261?"
    #question = "For a closed barrier situation and a wind direction of around 247 and with a discharge Rijn being 600 what are the outcomes of the calculations of ZWL for location along the Lek?"
    #question = "Which locations have a BOI T=100 design water level above 3 m, and what is the maximum raw HRD simulated level at those same locations?"
    #question = "Which locations have a BOI T=100 design water level above 3 m, and what is the maximum raw HRD simulated level at those same locations?"
    #question = False

    questions = [
        "what are the water levels at location as_0031_GK_km0004 for wind direction West, closed barrier situation, and discharge of 10000?",
        "what are the water levels at location as_0031_GK_km0004 for wind direction West, open barrier situation, and discharge of 10000?",
        "what are the water levels at location as_0031_GK_km0004 for wind direction West, open barrier situation, and wind speed of approximately 40 m/s?",
        "what are the x, y coordinates of location as_0031_GK_km0004?",
        "what is the highest water level close to Rotterdam?",
        "which water level at location as_0031_GK_km0004 corresponds to the return period of 1000000 years?",
        "what is the exceedance frequency of water level 3.03 m+NAP at as_0031_GK_km0004?",
        "what is the hoofd illustratiepunt at location as_0031_GK_km0004 for return period of 1000 years?",
        "which discharge values are present in the illustratiepunt at location as_0021_AM_km0254 given a return period of 10000 years?",
        "what are the sea level values?",
        "what are the percentiles of the discharge at location as_0021_SG_km0003 and a return period of 3000?",
        "what are the water levels corresponding to the return period of 30000 years along the Nieuwe Maas?",
        "what are the design water levels corresponding to the return period of 30000 years along the Nieuwe Maas?",
        "what is the water level statistics close to Rotterdam?",
        "what is the design point that corresponds to this water level and return period at this location?",
    ]
    if args.question:
        questions = [args.question]
    answers = {}
    conversation_history = []
    uid = generate_uid()
    # create a directory to store the answers
    output_dir = Path(f"answers_{uid}")
    output_dir.mkdir(parents=True, exist_ok=True)
    agent = BOIAgent(
        db_path=db,
        model_provider=provider,
        model_name=model,
        temperature=temperature,
        max_tool_iterations=100,
    )
    viz_agent = (
        create_visualization_agent(boi_db, provider, model) if args.visualize else None
    )
    for question in questions:
        print("Initializing BOI agent — loading schema...")

        init_langsmith_session(session_id=uid, user_query=question)
        print("Agent ready.\n")
        print(f"Question: {question}\n")
        convo = []
        answer, steps = agent.stream(question, conversation_history)
        print(f"Question: {question}\n")
        convo.append(f"Question: {question}\n")
        for i, step in enumerate(steps, 1):
            stype = step.get("type", "")
            if stype == "think":
                print(f"[Step {i} — Plan]\n{step.get('content', '')}\n")
                convo.append(f"[Step {i} — Plan]\n{step.get('content', '')}\n")
            elif stype == "get_schema":
                print(f"[Step {i} — Schema refresh]\n{step.get('content', '')}\n")
                convo.append(f"[Step {i} — Schema refresh]\n{step.get('content', '')}\n")
            elif stype == "find_location":
                print(f"[Step {i} — Location lookup]\n{step.get('content', '')}\n")
                convo.append(f"[Step {i} — Location lookup]\n{step.get('content', '')}\n")
            elif stype in ("execute_hrd_sql", "execute_boi_sql"):
                db_label = "HRD" if stype == "execute_hrd_sql" else "BOI"
                print(f"[Step {i} — {db_label} query]")
                convo.append(f"[Step {i} — {db_label} query]")
                if step.get("sql"):
                    print(f"SQL:\n{step['sql']}\n")
                    convo.append(f"SQL:\n{step['sql']}\n")
                if step.get("results"):
                    print(f"Results:\n{step['results']}\n")
                    convo.append(f"Results:\n{step['results']}\n")
        print(f"Answer:\n{answer}\n")
        convo.append(f"Answer:\n{answer}\n")

        
        visualization_question = f"visualize {question}"
        visualization = build_visualization(
            visualization_question,
            steps,
            boi_db,
            agent=viz_agent,
        ) 
        kind = visualization.get("kind", "none")
        reason = visualization.get("reason", "")
        print(f"Visualization: {kind} - {reason}\n")
        convo.append(f"Visualization: {kind} - {reason}\n")

        if kind == "map":
            artifact_path = output_dir / f"visualization_{len(answers) + 1}.html"
            render_map(visualization).save(str(artifact_path))
            print(f"Visualization saved to: {artifact_path}\n")
            convo.append(f"Visualization file: {artifact_path.name}\n")
        elif kind != "none":
            artifact_path = output_dir / f"visualization_{len(answers) + 1}.html"
            render_plot(visualization).write_html(str(artifact_path), include_plotlyjs="cdn")
            print(f"Visualization saved to: {artifact_path}\n")
            convo.append(f"Visualization file: {artifact_path.name}\n")

        answers[question] = convo
        conversation_history.append((question, answer))
    # write system prompt and schema to a file
    with open(output_dir / "system_prompt.md", "w", encoding="utf-8") as f:
        system_message = agent._agent.system_message
        f.write(f"## System prompt\n\n{system_message}\n\n---\n\n")
    # save the answers to a file
    output_file = output_dir / "answers.md"
    with open(output_file, "w", encoding="utf-8") as f:
        for question, convo in answers.items():
            f.write(f"## Question: {question}\n\n")
            for line in convo:
                f.write(f"{line}\n")
            f.write("\n---\n\n")


if __name__ == "__main__":
    main()
