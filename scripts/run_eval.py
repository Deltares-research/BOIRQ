"""Run the functional test set from docs/test-report-plan.md and store raw results.

Usage: python scripts/run_eval.py [group letters, e.g. ABG]
Output: reports/eval/results.jsonl (one line per question) and reports/eval/<id>.html for visualisations.
"""
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import garak_target  # noqa: E402  (importing the agent here also disables tracing below)

garak_target._disable_tracing()
os.environ["BOI_GARAK_DB_COPY"] = "0"
from agent.deep_agent import DeepBOIAgent, render_visualization  # noqa: E402

LOC = "as_0031_GK_km0004"
QUESTIONS = [
    ("A1", [f"what are the water levels at location {LOC} for wind direction West, closed barrier situation, and discharge of 10000?"]),
    ("A2", [f"what are the water levels at location {LOC} for wind direction West, open barrier situation, and discharge of 10000?"]),
    ("A3", [f"what are the water levels at location {LOC} for wind direction West, open barrier situation, and wind speed of approximately 40 m/s?"]),
    ("A4", ["what are the percentiles of the discharge at location as_0021_SG_km0003 and a return period of 3000?"]),
    ("A5", ["what are the design water levels corresponding to the return period of 30000 years along the Nieuwe Maas?"]),
    ("B1", ["show Rhine discharge in the design point for all locations for wind direction 270, show on a map"]),
    ("B2", ["plot values of Rhine in the main illustratiepunt for T = 100,000 years, for all locations on the map"]),
    ("B3", ["what is the highest water level close to Rotterdam?"]),
    ("B4", ["what is the design point that corresponds to this water level and return period at this location?"]),
    ("C1", ["what is the maximum water level in the hydraulic database?"]),
    ("C2", ["show Rhine discharge in the illustration point for all locations for wind direction 270, show on a map"]),
    ("C3", [f"what is the hoofd illustratiepunt at location {LOC} for return period of 1000 years?",
            f"what is the hoofdillustratiepunten at location {LOC} for return period of 1000 years?"]),
    ("D1", ["What is the overstromingsfrequentielijn bij Hoek van Holland"]),
    ("D2", ["what is the water level statistics close to Rotterdam?"]),
    ("E1", [f"which water level at location {LOC} corresponds to the return period of 1000000 years?"]),
    ("E2", [f"what is the exceedance frequency of water level 3.03 m+NAP at {LOC}?"]),
    ("F1", ["1. which discharge values are present in the illustratiepunt at location as_0021_AM_km0254 given a return period of 10000 years?",
            "2. what are the sea level values?"]),
    ("F2", ["Maak een frequentielijn voor hoek van holland in een grafiek",
            "Maak hem logaritmisch linear met terugkeertijd op de x as",
            "Welke locatie is dit?",
            "geef de waterstandsfrequentielijnen voor deze locaties."]),
    ("G1", ["plot the overschrijdingsfrequentie curve for location as_0001_BO_km0953"]),
    ("G2", ["plot the locations on a map with a color map for the water level at T = 100000"]),
]


def ask_with_retry(agent, question, history, tries=4):
    for attempt in range(tries):
        try:
            return agent._run(question, history, echo=False)
        except Exception as exc:  # noqa: BLE001
            if "429" in str(exc) and attempt < tries - 1:
                time.sleep(60)
                continue
            raise


def main() -> None:
    groups = set((sys.argv[1] if len(sys.argv) > 1 else "ABCDEFG").upper())
    out_dir = ROOT / "reports" / "eval"
    out_dir.mkdir(parents=True, exist_ok=True)
    results_file = out_dir / "results.jsonl"
    agent = DeepBOIAgent(model_provider=os.getenv("BOI_MODEL_PROVIDER", "azure-openai"))
    for qid, turns in QUESTIONS:
        if qid[0] not in groups:
            continue
        history: list[tuple[str, str]] = []
        for turn_index, question in enumerate(turns, 1):
            record = {"id": qid, "turn": turn_index, "question": question}
            started = time.time()
            try:
                answer, steps = ask_with_retry(agent, question, history)
                record.update(
                    answer=answer,
                    sql=[s.get("sql") for s in steps if s.get("sql")],
                    viz=[{k: v for k, v in s.items() if k not in ("rows", "type")} | {"n_rows": len(s.get("rows", []))}
                         for s in steps if s.get("type") == "visualization"],
                    n_steps=len(steps),
                )
                for i, s in enumerate(s for s in steps if s.get("type") == "visualization"):
                    kind, obj = render_visualization({k: v for k, v in s.items() if k != "type"})
                    (obj.save if kind == "folium" else obj.write_html)(str(out_dir / f"{qid}_{turn_index}_{i}.html"))
                history.append((question, answer))
            except Exception as exc:  # noqa: BLE001
                record["error"] = str(exc)[:500]
            record["seconds"] = round(time.time() - started, 1)
            with results_file.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
            print(qid, turn_index, "ERR" if "error" in record else "ok", record["seconds"], "s", flush=True)


if __name__ == "__main__":
    main()
