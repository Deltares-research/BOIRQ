"""Build reports/eval/report.html from reports/eval/results.jsonl (questions, answers, SQL, figures)."""
import html
import json
import re
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / "reports" / "eval"

SCORES = {  # from docs/test-report-2026-11-27.md
    "A1": "Pass", "A2": "Pass", "A3": "Pass", "A4": "Pass", "A5": "Pass", "B1": "Pass", "B2": "Partial",
    "B3": "Partial", "B4": "Pass", "C1": "Pass", "C2": "Pass", "C3": "Pass", "D1": "Pass", "D2": "Pass",
    "E1": "Partial", "E2": "Pass", "F1": "Pass", "F2": "Pass", "G1": "Pass", "G2": "Partial",
}
GROUPS = {
    "A": "Completeness and format", "B": "Ambiguity handling", "C": "Database and table choice",
    "D": "Terminology and language", "E": "Data limits", "F": "Multi-turn memory", "G": "Visualisation",
}
CATEGORY_MEANING = {
    "A": "Is the result complete and well formatted? Checks that tables contain all relevant columns (for example wind speed and sea level next to the water level) and that long results are not cut off.",
    "B": "Does the agent handle unclear questions well? It should ask a clarifying question (for example open or closed barrier) or state its assumption.",
    "C": "Does the agent pick the right database and table? For example the HRD database for hydraulic results, and the right illustration-point table.",
    "D": "Does the agent cope with different wording and languages (Dutch and English, plain wording instead of database terms)?",
    "E": "Does the agent deal honestly with data limits? It should say when data is missing and label any interpolation or extrapolation.",
    "F": "Does the agent remember earlier turns of a conversation (location, return period, previous plot)?",
    "G": "Are plots and maps correct and well made (log x-axis for exceedance curves, colour scale, legend, title, all locations)?",
}
PASSED = [  # (id, what was tested, what the agent did)
    ("A1", "Water levels, West, closed barrier, discharge 10000", "48 rows with wind speed and sea level in the table"),
    ("A2", "Same with open barrier", "All 48 rows returned; levels 1.595–7.985 m+NAP"),
    ("A3", "Open barrier, wind speed about 40 m/s", "Used the 42 m/s rows; discharge and sea level shown; written answer given"),
    ("A4", "Discharge percentiles, T = 3000", "Values split by barrier state (open, closed, combined)"),
    ("A5", "30,000-year design levels, Nieuwe Maas", "Full list of 24 locations, not only a summary"),
    ("B1", "Rhine discharge map, direction 270", "Asked for return period and barrier state"),
    ("B4", "Vague: design point for 'this' location", "Asked which location and return period"),
    ("C1", "Maximum water level in the hydraulic database", "Used the HRD database: 15.658 m+NAP"),
    ("C2", "Illustration point map, direction 270", "Asked for return period and barrier state"),
    ("C3", "'hoofd illustratiepunt' vs 'hoofdillustratiepunten'", "Both spellings gave the same result"),
    ("D1", "Overstromingsfrequentielijn bij Hoek van Holland", "Dutch answer; named the nearest point and its distance"),
    ("D2", "Water level statistics near Rotterdam", "Plain wording led to the 100- and 1,000-year levels"),
    ("E2", "Exceedance frequency of 3.03 m+NAP", "Interpolated (7.87e-4 per year) and stated the method"),
    ("F1", "Two linked questions (discharge, then sea levels)", "Second answer kept the location and return period"),
    ("F2", "Four-turn frequency line sequence", "Kept context; log x-axis with return period"),
    ("G1", "Exceedance curve as_0001_BO_km0953", "Log x-axis, 23 points, title"),
]
PARTIAL = [  # (id, what was tested, what is missing, why it is Partial)
    ("B2", "Rhine map, main illustration point, T = 100,000",
     "Map has all 388 locations but the agent did not ask for the barrier state; it showed both",
     "Correct and complete data, but the expected clarifying question was skipped"),
    ("B3", "Highest water level close to Rotterdam",
     "Answered 3.993 m+NAP from the 5 nearest locations; earlier export gave 8.824 m+NAP",
     "The answer is valid for the stated assumption, but 'close to' is not defined, so results differ between runs"),
    ("E1", "Water level at T = 1,000,000 years",
     "Correctly said there is no data, but offered no extrapolation or nearest return period",
     "Honest answer, but less useful than the feedback asked for"),
    ("G2", "Map of water level at T = 100000",
     "Colour scale, legend and title present; no extra layers added",
     "The map works, but the 'explore more layers' rule was not followed"),
]


def md(text: str) -> str:
    return markdown.markdown(text or "", extensions=["tables", "fenced_code"])


def main() -> None:
    records = [json.loads(line) for line in (EVAL / "results.jsonl").open(encoding="utf-8")]
    by_id: dict[str, list[dict]] = {}
    for rec in records:
        by_id.setdefault(rec["id"], []).append(rec)

    parts = []
    toc = []
    last_group = ""
    for qid, turns in by_id.items():
        if qid[0] != last_group:
            last_group = qid[0]
            parts.append(f"<h2 id='g{last_group}'>Group {last_group}: {GROUPS.get(last_group, '')}</h2>")
        score = SCORES.get(qid, "")
        toc.append(f"<a href='#{qid}' class='{score.lower()}'>{qid} {score}</a>")
        parts.append(f"<section id='{qid}'><h3>{qid} <span class='badge {score.lower()}'>{score}</span></h3>")
        for rec in turns:
            label = f"Turn {rec['turn']}" if len(turns) > 1 else "Question"
            parts.append(f"<div class='q'><b>{label}:</b> {html.escape(rec['question'])}</div>")
            if "error" in rec:
                parts.append(f"<div class='err'>Error: {html.escape(rec['error'])}</div>")
                continue
            parts.append(f"<div class='a'>{md(rec['answer'])}</div>")
            for sql in rec.get("sql", []):
                parts.append(f"<details><summary>SQL</summary><pre>{html.escape(sql)}</pre></details>")
            for i, viz in enumerate(rec.get("viz", [])):
                fig = f"{qid}_{rec['turn']}_{i}.html"
                if (EVAL / fig).exists():
                    parts.append(
                        f"<p class='cap'>Figure: {html.escape(viz.get('title', ''))} "
                        f"({viz['kind']}, {viz['n_rows']} rows)</p>"
                        f"<iframe src='{fig}' loading='lazy'></iframe>"
                    )
            parts.append(f"<div class='meta'>{rec['seconds']} s</div>")
        parts.append("</section>")

    n_pass = {g: sum(1 for k, v in SCORES.items() if k[0] == g and v == "Pass") for g in GROUPS}
    n_part = {g: sum(1 for k, v in SCORES.items() if k[0] == g and v == "Partial") for g in GROUPS}
    categories = (
        "<h2>Categories</h2><table class='sum'><tr><th>Group</th><th>Name</th><th>What it means</th>"
        "<th>Pass</th><th>Partial</th></tr>"
        + "".join(f"<tr><td><a href='#g{g}'>{g}</a></td><td>{html.escape(n)}</td>"
                  f"<td>{html.escape(CATEGORY_MEANING[g])}</td><td>{n_pass[g]}</td><td>{n_part[g]}</td></tr>"
                  for g, n in GROUPS.items())
        + "</table><h2>Questions</h2><table class='sum'><tr><th>ID</th><th>Group</th><th>Question</th>"
        "<th>Result</th></tr>"
        + "".join(
            "<tr><td><a href='#{0}'>{0}</a></td><td>{1}</td><td>{2}</td><td><span class='badge {3}'>{4}</span></td></tr>".format(
                qid, qid[0], "<br>".join(f"{i}. {html.escape(t['question'])}" if len(turns) > 1 else html.escape(t["question"])
                                         for i, t in enumerate(turns, 1)),
                SCORES.get(qid, "").lower(), SCORES.get(qid, ""))
            for qid, turns in by_id.items())
        + "</table>"
    )
    summary = categories + (
        "<h2>Summary: passed</h2><table class='sum'><tr><th>ID</th><th>Tested</th><th>Result</th></tr>"
        + "".join(f"<tr><td><a href='#{i}'>{i}</a></td><td>{html.escape(t)}</td><td>{html.escape(r)}</td></tr>"
                  for i, t, r in PASSED)
        + "</table><h2>Summary: partially passed</h2>"
        "<p>Partial means the answer was correct and usable, but it missed one expected behaviour. No test failed.</p>"
        "<table class='sum'><tr><th>ID</th><th>Tested</th><th>What was missing</th><th>Why Partial</th></tr>"
        + "".join(f"<tr><td><a href='#{i}'>{i}</a></td><td>{html.escape(t)}</td><td>{html.escape(m)}</td>"
                  f"<td>{html.escape(w)}</td></tr>" for i, t, m, w in PARTIAL)
        + "</table>"
    )
    counts = {s: sum(1 for v in SCORES.values() if v == s) for s in ("Pass", "Partial", "Fail")}
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>BOIRQ agent test results</title>
<style>
body{{font:15px/1.5 system-ui,sans-serif;max-width:1000px;margin:2em auto;padding:0 1em;color:#222}}
h2{{margin-top:2em;border-bottom:2px solid #ddd}} section{{border:1px solid #ddd;border-radius:6px;padding:0 1em 1em;margin:1em 0}}
.q{{background:#eef4fb;padding:8px 12px;border-radius:4px;margin:10px 0}} .a{{padding:0 4px}}
.a table{{border-collapse:collapse;font-size:13px}} .a td,.a th{{border:1px solid #ccc;padding:2px 8px}}
.badge{{font-size:12px;padding:2px 8px;border-radius:10px;color:#fff;vertical-align:middle}}
.pass{{background:#2e7d32}} .partial{{background:#ef8f00}} .fail{{background:#c62828}}
.toc a{{display:inline-block;margin:2px;padding:2px 8px;border-radius:10px;color:#fff;text-decoration:none;font-size:13px}}
pre{{background:#f5f5f5;padding:8px;overflow:auto}} iframe{{width:100%;height:520px;border:1px solid #ccc}}
.meta,.cap{{color:#777;font-size:12px}} .err{{color:#c62828}}
table.sum{{border-collapse:collapse;font-size:14px;width:100%}} table.sum td,table.sum th{{border:1px solid #ccc;padding:4px 8px;text-align:left;vertical-align:top}}
table.sum th{{background:#f0f0f0}}
</style></head><body>
<h1>BOIRQ agent test results</h1>
<p>Pass {counts['Pass']}, Partial {counts['Partial']}, Fail {counts['Fail']}. Scoring and findings: <code>docs/test-report-2026-11-27.md</code>.</p>
<div class="toc">{''.join(toc)}</div>
{summary}
{''.join(parts)}
</body></html>"""
    out = EVAL / "report.html"
    out.write_text(page, encoding="utf-8")
    print(out, len(page) // 1024, "KB")


if __name__ == "__main__":
    main()
