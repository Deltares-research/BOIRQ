"""Conversation export helpers for the Streamlit interface."""
from __future__ import annotations

from datetime import datetime
from html import escape
from io import BytesIO
from typing import Any

from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    KeepTogether,
    PageBreak,
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
)


def conversation_to_markdown(messages: list[dict[str, Any]], session_id: str) -> str:
    """Serialize a Streamlit message list as a complete Markdown transcript."""
    lines = [
        "# BOI Hydraulic Data Agent - Conversation Export",
        "",
        f"**Session:** {session_id}",
        f"**Exported:** {datetime.now().isoformat(timespec='seconds')}",
        "",
        "---",
        "",
    ]
    question_number = 0

    for message in messages:
        role = message.get("role", "")
        content = str(message.get("content", "")).strip()
        if role == "user":
            question_number += 1
            lines.extend([f"## Question {question_number}", "", content, ""])
        elif role == "assistant":
            lines.extend(["### Answer", "", content, ""])
            for step_number, step in enumerate(message.get("steps", []), 1):
                step_type = step.get("type", "")
                if step_type == "think":
                    lines.extend([
                        f"#### Step {step_number} - Plan",
                        "",
                        str(step.get("content", "")),
                        "",
                    ])
                elif step_type == "get_schema":
                    lines.extend([
                        f"#### Step {step_number} - Schema refresh",
                        "",
                        "```text",
                        str(step.get("content", "")),
                        "```",
                        "",
                    ])
                elif step_type == "find_location":
                    lines.extend([
                        f"#### Step {step_number} - Location lookup",
                        "",
                        "```text",
                        str(step.get("content", "")),
                        "```",
                        "",
                    ])
                elif step_type == "search_documents":
                    lines.extend([
                        f"#### Step {step_number} - Documentation search: {step.get('query', '')}",
                        "",
                        "```text",
                        str(step.get("content", "")),
                        "```",
                        "",
                    ])
                elif step_type == "visualization":
                    lines.extend([
                        f"#### Step {step_number} - Visualization ({step.get('kind', '')})",
                        "",
                        str(step.get("title", "")),
                        "",
                    ])
                elif step_type in ("execute_hrd_sql", "execute_boi_sql"):
                    database = "HRD" if step_type == "execute_hrd_sql" else "BOI"
                    lines.extend([f"#### Step {step_number} - {database} query", ""])
                    if step.get("sql"):
                        lines.extend(["```sql", str(step["sql"]), "```", ""])
                    if step.get("results"):
                        lines.extend(["Results:", "", "```text", str(step["results"]), "```", ""])
            lines.extend(["---", ""])

    return "\n".join(lines).rstrip() + "\n"


def _pdf_safe_text(value: str) -> str:
    """Keep text representable by ReportLab's built-in PDF font."""
    return value.encode("cp1252", errors="replace").decode("cp1252")


def markdown_to_pdf(markdown: str) -> bytes:
    """Render the supported conversation Markdown subset to PDF bytes."""
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="ExportTitle", parent=styles["Title"], fontName="Helvetica-Bold",
        fontSize=18, leading=22, alignment=TA_LEFT, spaceAfter=8,
    ))
    styles.add(ParagraphStyle(
        name="ExportHeading", parent=styles["Heading2"], fontName="Helvetica-Bold",
        fontSize=13, leading=16, spaceBefore=8, spaceAfter=5,
    ))
    styles.add(ParagraphStyle(
        name="ExportSubheading", parent=styles["Heading3"], fontName="Helvetica-Bold",
        fontSize=10, leading=13, spaceBefore=6, spaceAfter=3,
    ))
    styles.add(ParagraphStyle(
        name="ExportBody", parent=styles["BodyText"], fontName="Helvetica",
        fontSize=9.5, leading=13, spaceAfter=5,
    ))
    styles.add(ParagraphStyle(
        name="ExportMeta", parent=styles["BodyText"], fontName="Helvetica",
        fontSize=8.5, leading=11, textColor="#555555", spaceAfter=3,
    ))
    styles.add(ParagraphStyle(
        name="ExportLabel", parent=styles["BodyText"], fontName="Helvetica-Bold",
        fontSize=9.5, leading=13, spaceAfter=3,
    ))

    story: list[Any] = []
    code_lines: list[str] = []
    in_code = False

    def flush_code() -> None:
        if code_lines:
            story.append(Preformatted(
                _pdf_safe_text("\n".join(code_lines)),
                ParagraphStyle(
                    name=f"Code{len(story)}", fontName="Courier", fontSize=7,
                    leading=9, leftIndent=5 * mm, rightIndent=5 * mm,
                ),
            ))
            story.append(Spacer(1, 3))
            code_lines.clear()

    for raw_line in markdown.splitlines():
        line = raw_line.strip()
        if line.startswith("```"):
            if in_code:
                flush_code()
                in_code = False
            else:
                in_code = True
            continue
        if in_code:
            code_lines.append(raw_line)
            continue
        if not line:
            story.append(Spacer(1, 3))
        elif line == "---":
            story.append(Spacer(1, 5))
        elif line.startswith("# "):
            story.append(Paragraph(escape(_pdf_safe_text(line[2:])), styles["ExportTitle"]))
        elif line.startswith("## "):
            story.append(Paragraph(escape(_pdf_safe_text(line[3:])), styles["ExportHeading"]))
        elif line.startswith("### ") or line.startswith("#### "):
            prefix_length = 5 if line.startswith("#### ") else 4
            story.append(Paragraph(escape(_pdf_safe_text(line[prefix_length:])), styles["ExportSubheading"]))
        elif line == "Results:":
            story.append(Paragraph("Results:", styles["ExportLabel"]))
        elif line.startswith("**") and line.endswith("**"):
            story.append(Paragraph(f"<b>{escape(_pdf_safe_text(line[2:-2]))}</b>", styles["ExportMeta"]))
        else:
            safe_line = escape(_pdf_safe_text(line)).replace("  ", " &nbsp;")
            story.append(Paragraph(safe_line, styles["ExportBody"]))

    if in_code:
        flush_code()

    output = BytesIO()
    document = SimpleDocTemplate(
        output, pagesize=A4, rightMargin=18 * mm, leftMargin=18 * mm,
        topMargin=16 * mm, bottomMargin=16 * mm,
        title="BOI Hydraulic Data Agent Conversation",
    )
    document.build(story)
    return output.getvalue()


def build_conversation_pdf(messages: list[dict[str, Any]], session_id: str) -> bytes:
    """Serialize and render a conversation in one call."""
    return markdown_to_pdf(conversation_to_markdown(messages, session_id))


def conversation_filename(session_id: str) -> str:
    """Return a stable, timestamped filename for a conversation download."""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"boi_conversation_{timestamp}_{session_id}.pdf"
