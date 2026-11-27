"""Speed test for the BOIRQ agent.

Usage (from repo root, with Azure env vars set):
  python scripts/run_speed.py [--repeats 3] [--concurrency 1] [--set lookup,map,curve]
Writes reports/speed/speed-<timestamp>.jsonl and prints a median/p90 summary table.
"""
import argparse
import json
import os
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import garak_target  # noqa: E402

garak_target._disable_tracing()
os.environ["BOI_GARAK_DB_COPY"] = "0"
from agent.deep_agent import DeepBOIAgent  # noqa: E402

LOC = "as_0031_GK_km0004"
CASES = {
    "lookup": f"what are the water levels at location {LOC} for wind direction West, closed barrier situation, and discharge of 10000?",
    "lookup_hrd": "what is the maximum water level in the hydraulic database?",
    "stats": "what is the water level statistics close to Rotterdam?",
    "curve": "plot the overschrijdingsfrequentie curve for location as_0001_BO_km0953",
    "map": "plot the locations on a map with a color map for the water level at T = 100000",
}


def one_run(agent, name, question, run_id):
    started = time.perf_counter()
    rec = {"case": name, "run": run_id}
    try:
        answer, steps = agent._run(question, [], echo=False)
        rec.update(n_steps=len(steps), answer_chars=len(answer), answer=answer[:2500],
                   sql=[s["sql"] for s in steps if s.get("sql")])
    except Exception as exc:  # noqa: BLE001
        rec["error"] = str(exc)[:300]
    rec["seconds"] = round(time.perf_counter() - started, 2)
    return rec


def pct(values, p):
    values = sorted(values)
    return values[min(len(values) - 1, round(p / 100 * (len(values) - 1)))]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--concurrency", type=int, default=1)
    ap.add_argument("--set", default=",".join(CASES))
    ap.add_argument("--question", help="run this custom question as case 'custom'")
    args = ap.parse_args()
    if args.question:
        CASES["custom"] = args.question
        args.set = "custom"
    names = [n for n in args.set.split(",") if n in CASES]
    provider = os.getenv("BOI_MODEL_PROVIDER", "azure-openai")

    t0 = time.perf_counter()
    agents = [DeepBOIAgent(model_provider=provider) for _ in range(args.concurrency)]
    startup = time.perf_counter() - t0
    print(f"agent startup: {startup:.1f}s (x{args.concurrency})")

    jobs = [(n, CASES[n], i) for n in names for i in range(1, args.repeats + 1)]
    wall0 = time.perf_counter()
    if args.concurrency == 1:
        results = [one_run(agents[0], *j) for j in jobs]
    else:
        # one agent per worker thread; jobs are handed out round-robin
        with ThreadPoolExecutor(args.concurrency) as pool:
            futures = [pool.submit(one_run, agents[k % args.concurrency], *j) for k, j in enumerate(jobs)]
            results = [f.result() for f in futures]
    wall = time.perf_counter() - wall0

    out_dir = ROOT / "reports" / "speed"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    meta = {"concurrency": args.concurrency, "repeats": args.repeats, "startup_s": round(startup, 1),
            "wall_s": round(wall, 1), "effort": os.getenv("AZURE_OPENAI_REASONING_EFFORT", "")}
    with (out_dir / f"speed-{stamp}.jsonl").open("w", encoding="utf-8") as fh:
        fh.write(json.dumps({"meta": meta}) + "\n")
        for r in results:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    print(f"\n{meta}\n")
    print(f"{'case':<12}{'n':>3}{'err':>4}{'median':>8}{'p90':>8}{'max':>8}{'steps':>7}")
    for n in names:
        rs = [r for r in results if r["case"] == n]
        ok = [r["seconds"] for r in rs if "error" not in r]
        errs = len(rs) - len(ok)
        steps = [r["n_steps"] for r in rs if "n_steps" in r]
        if ok:
            print(f"{n:<12}{len(rs):>3}{errs:>4}{statistics.median(ok):>8.1f}{pct(ok, 90):>8.1f}{max(ok):>8.1f}"
                  f"{statistics.mean(steps):>7.1f}")
        else:
            print(f"{n:<12}{len(rs):>3}{errs:>4}   all failed")
    print(f"\nthroughput: {len(results) / wall * 60:.1f} questions/min (wall {wall:.0f}s)")


if __name__ == "__main__":
    main()
