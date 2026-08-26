"""Tests for conversation Markdown and PDF exports."""
from agent.export import (
    build_conversation_pdf,
    conversation_filename,
    conversation_to_markdown,
)


def test_conversation_to_markdown_includes_full_transcript():
    messages = [
        {"role": "user", "content": "What is the water level at Rotterdam?"},
        {
            "role": "assistant",
            "content": "The level is 3.03 m+NAP at 247 degrees.",
            "steps": [
                {"type": "think", "content": "Find the location and query BOI."},
                {"type": "get_schema", "content": "BOI schema"},
                {"type": "find_location", "content": "Rotterdam"},
                {
                    "type": "execute_boi_sql",
                    "sql": "SELECT waterstand_m_nap FROM waterstanden",
                    "results": "3.03",
                },
            ],
        },
    ]

    markdown = conversation_to_markdown(messages, "session-123")

    assert "## Question 1" in markdown
    assert "The level is 3.03 m+NAP" in markdown
    assert "Find the location and query BOI." in markdown
    assert "SELECT waterstand_m_nap FROM waterstanden" in markdown
    assert "3.03" in markdown


def test_empty_conversation_has_header_and_valid_pdf():
    markdown = conversation_to_markdown([], "session-123")
    pdf = build_conversation_pdf([], "session-123")

    assert "BOI Hydraulic Data Agent" in markdown
    assert "session-123" in markdown
    assert pdf.startswith(b"%PDF")


def test_conversation_filename_contains_session_id():
    filename = conversation_filename("session-123")

    assert filename.startswith("boi_conversation_")
    assert filename.endswith("_session-123.pdf")