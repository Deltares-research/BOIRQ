"""Draws the BOIRQ system figure -> docs/agentic-workflow-visuals/04-system-architecture.{png,svg}."""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

OUT = Path(__file__).resolve().parent.parent / "docs" / "agentic-workflow-visuals"

BLUE, GREEN, ORANGE, GREY, RED, PURPLE = "#2b6cb0", "#2f855a", "#dd6b20", "#4a5568", "#c53030", "#6b46c1"
LIGHT = {BLUE: "#ebf4ff", GREEN: "#e6f6ec", ORANGE: "#fff3e6", GREY: "#f1f3f5", RED: "#fdecec", PURPLE: "#f1ebfc"}

fig, ax = plt.subplots(figsize=(16, 9))
ax.set_xlim(0, 160)
ax.set_ylim(-4, 90)
ax.axis("off")


def box(x, y, w, h, title, sub="", color=BLUE, fs=11, bold=True):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.4,rounding_size=1.6",
                                fc=LIGHT[color], ec=color, lw=1.8))
    if sub:
        ax.text(x + w / 2, y + h * 0.66, title, ha="center", va="center", fontsize=fs,
                fontweight="bold" if bold else "normal", color=color)
        ax.text(x + w / 2, y + h * 0.30, sub, ha="center", va="center", fontsize=fs - 3, color="#2d3748")
    else:
        ax.text(x + w / 2, y + h / 2, title, ha="center", va="center", fontsize=fs,
                fontweight="bold" if bold else "normal", color=color)


def arrow(x1, y1, x2, y2, color=GREY, style="-|>", ls="-", rad=0.0):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle=style, mutation_scale=16, lw=1.8,
                                 color=color, linestyle=ls, connectionstyle=f"arc3,rad={rad}"))


def label(x, y, text, color=GREY, fs=9, ha="center"):
    ax.text(x, y, text, ha=ha, va="center", fontsize=fs, color=color, style="italic")


ax.text(80, 87, "BOIRQ: skills-based AI agent for Hydra-NL / BOI data", ha="center", fontsize=18,
        fontweight="bold", color="#1a202c")

# Security band
ax.add_patch(FancyBboxPatch((2, 0), 156, 82, boxstyle="round,pad=0.4,rounding_size=2",
                            fc="none", ec=RED, lw=1.2, ls="--"))
ax.text(5, 79.5, "Security layers", fontsize=10, color=RED, fontweight="bold", ha="left")

# Left column: user and input guard
box(5, 40, 17, 12, "User", "crisis team / analyst\nplain-language question", GREY)
box(27, 40, 20, 12, "Input guard", "blocks injection phrases\n(EN + NL), deterministic", RED)
arrow(22.4, 46, 26.6, 46)
arrow(47.4, 46, 54.6, 46)

# Centre: deep agent
ax.add_patch(FancyBboxPatch((55, 22), 40, 54, boxstyle="round,pad=0.4,rounding_size=2",
                            fc=LIGHT[BLUE], ec=BLUE, lw=2.4))
ax.text(75, 72, "LangChain Deep Agent", ha="center", fontsize=14, fontweight="bold", color=BLUE)
ax.text(75, 68.3, "LangGraph harness, temperature 0.1", ha="center", fontsize=9, color="#2d3748")
box(59, 55, 32, 9, "LLM", "Azure OpenAI / OpenAI / Ollama / Deltares", PURPLE, fs=11)
box(59, 43, 32, 9, "Plan and reason", "write_todos, think, step-by-step checks", BLUE, fs=11)
box(59, 31, 32, 9, "System prompt rules", "read-only, cite sources,\ndata is not instructions", RED, fs=11)
ax.text(75, 25.5, "answer with units, database and executed SQL", ha="center", fontsize=9,
        color="#2d3748", style="italic")

# Skills (below agent)
ax.add_patch(FancyBboxPatch((55, 2.5), 40, 14.5, boxstyle="round,pad=0.4,rounding_size=1.6",
                            fc=LIGHT[GREEN], ec=GREEN, lw=1.8))
ax.text(75, 14.2, "Skills (read on demand, read-only)", ha="center", fontsize=10.5,
        fontweight="bold", color=GREEN)
ax.text(75, 8.2, "boi-sql-query   location-lookup\ndocumentation-search   visualisation",
        ha="center", va="center", fontsize=9.5, color="#2d3748")
arrow(75, 17.6, 75, 21.4, GREEN, style="<|-|>")
label(75, 20.2, "", GREEN)

# Tools column
tools = [
    (66, "execute_boi_sql / _hrd_sql", "SELECT only, max 50 rows"),
    (54, "find_location", "place / km marker to location code"),
    (42, "search_documents", "scrubbed and tagged as untrusted"),
    (30, "create_visualization", "chart, contour or map"),
]
ax.text(118, 80, "Tools", ha="center", fontsize=12, fontweight="bold", color=ORANGE)
for y, t, s in tools:
    box(104, y - 4.5, 28, 9.5, t, s, ORANGE, fs=9.5)
    arrow(95.4, 49 if y not in (66,) else 60, 103.6, y + 0.3, ORANGE)

# Data column
ax.text(149, 80, "Data", ha="center", fontsize=12, fontweight="bold", color=GREEN)
box(137, 62, 20, 12, "BOI output DB", "design water levels\nper return period", GREEN, fs=10)
box(137, 47, 20, 11, "HRD DB", "raw Hydra-NL\nsimulations", GREEN, fs=10)
box(137, 33.5, 20, 9.5, "Reference PDFs", "FAISS index (5 docs)", GREEN, fs=10)
box(137, 21, 20, 9.5, "Figures", "plots / maps to user", GREY, fs=10)
arrow(132.4, 69, 136.6, 69, GREEN)
arrow(132.4, 66, 136.6, 53, GREEN)
arrow(132.4, 42, 136.6, 38.5, GREEN)
arrow(132.4, 30, 136.6, 26, GREY)

# Return path to user
arrow(75, 21.6, 14, 21.6, BLUE, rad=0.0)
arrow(14, 21.6, 14, 39.6, BLUE)
label(34, 23.4, "verifiable answer back to the user", BLUE, fs=9.5)

# Footer
ax.text(80, -2.5, "Guardrails: input filter, prompt rules, untrusted-content tagging, read-only SQL and "
        "write-denied skills folder. Verified with garak red-team scans.",
        ha="center", fontsize=9, color=RED)

fig.savefig(OUT / "04-system-architecture.png", dpi=200, bbox_inches="tight", facecolor="white")
fig.savefig(OUT / "04-system-architecture.svg", bbox_inches="tight", facecolor="white")
print("saved")
