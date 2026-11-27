"""Record a ~2-3 minute walkthrough of the Streamlit deep agent (skills) as a video.

Setup (once):
    pip install playwright
    playwright install firefox     (default browser; use --browser chromium for Chromium)

Usage:
    set BOIRQ_DEMO_TOKEN=<access token>      (only if the app asks for a token)
    python scripts/record_deep_agent_demo.py --url http://localhost:8501
    python scripts/record_deep_agent_demo.py --url https://<mcp-host>/mcp/

The video is written to demo_videos/ (WebM). Narrate over it afterwards, or
use the CAPTION lines below as the voice-over script.
"""
import argparse
import os
import time
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

# (caption shown on screen, question sent to the agent)
STEPS = [
    ("1. SQL skill: the agent writes and runs a query to look up a single value",
     "What is the bed level at location as_0091_AM_km0261?"),
    ("2. Location skill: the agent filters locations by a design water level threshold",
     "Which locations have a BOI T=100 design water level above 3 m?"),
    ("3. Visualisation skill: the agent queries the data and renders an inline plot",
     "Plot the BOI design water level against return period for highest and lowest water levels for T=1000."),
    ("4. Visualisation skill: the agent looks up coordinates and draws an inline map",
     "Show a map of the locations along the Lek."),
    ("5. Documentation skill: the agent searches the reports for the answer",
     "What model uncertainty is applied to wave height for the Hollandsche IJssel?"),
]

ANSWER_TIMEOUT_MS = 180_000

_captions: list[tuple[float, str]] = []
_t0 = time.monotonic()


def show_caption(page: Page, text: str) -> None:
    _captions.append((time.monotonic() - _t0, text))
    page.evaluate(
        """(text) => {
            let el = document.getElementById('demo-caption');
            if (!el) {
                el = document.createElement('div');
                el.id = 'demo-caption';
                el.style.cssText = 'position:fixed;bottom:110px;left:50%;transform:translateX(-50%);'
                    + 'z-index:999999;pointer-events:none;background:rgba(0,0,0,.8);color:#fff;padding:10px 20px;'
                    + 'border-radius:8px;font:600 18px sans-serif;max-width:80%;text-align:center';
                document.body.appendChild(el);
            }
            el.textContent = text;
        }""",
        text,
    )


def ask(page: Page, caption: str, question: str) -> None:
    show_caption(page, caption)
    page.wait_for_timeout(2000)
    box = page.get_by_test_id("stChatInputTextArea")
    box.click()
    box.press_sequentially(question, delay=35)
    box.press("Enter")
    # Wait for the "Thinking…" spinner to appear and then disappear.
    page.get_by_text("Thinking…").first.wait_for(state="visible", timeout=30_000)
    page.get_by_text("Thinking…").first.wait_for(state="hidden", timeout=ANSWER_TIMEOUT_MS)
    page.wait_for_timeout(1500)
    page.mouse.wheel(0, 100_000)
    page.wait_for_timeout(5000)


def _srt_time(seconds: float) -> str:
    ms = int(seconds * 1000)
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def write_srt(path: Path, total: float) -> None:
    lines = []
    for i, (start, text) in enumerate(_captions, 1):
        end = _captions[i][0] if i < len(_captions) else total
        lines += [str(i), f"{_srt_time(start)} --> {_srt_time(end)}", text, ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8501")
    parser.add_argument("--out", default="demo_videos")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--browser", choices=["chromium", "firefox", "webkit"], default="firefox")
    parser.add_argument("--width", type=int, default=1600)
    parser.add_argument("--height", type=int, default=900)
    args = parser.parse_args()

    out = Path(args.out)
    out.mkdir(exist_ok=True)

    with sync_playwright() as p:
        browser = getattr(p, args.browser).launch(headless=args.headless)
        size = {"width": args.width, "height": args.height}
        context = browser.new_context(
            viewport=size,
            screen=size,
            device_scale_factor=1,
            record_video_dir=str(out),
            record_video_size=size,
        )
        global _t0
        _t0 = time.monotonic()
        page = context.new_page()
        page.goto(args.url)
        page.get_by_test_id("stSidebar").get_by_text("Agent engine").wait_for(timeout=60_000)

        show_caption(page, "BOI Hydraulic Data Agent: deep agent with skills")
        page.wait_for_timeout(3000)

        token = os.getenv("BOIRQ_DEMO_TOKEN")
        token_box = page.get_by_test_id("stSidebar").get_by_label("Access token")
        if token_box.count():
            if token:
                token_box.fill(token)
                token_box.press("Enter")
            else:
                show_caption(page, "Type your access token in the sidebar and press Enter")
                print("Waiting for you to type the access token in the browser window...")
            page.get_by_text("Access token verified").wait_for(timeout=300_000)
            page.wait_for_timeout(2000)

        show_caption(page, "Select the 'Deep agent (skills)' engine in the sidebar")
        page.get_by_test_id("stRadioGroup").get_by_text("Deep agent (skills)").click()
        page.wait_for_timeout(2500)
        page.get_by_test_id("stChatInputTextArea").wait_for(timeout=120_000)
        page.wait_for_function(
            "() => !document.querySelector('[data-testid=\"stChatInputTextArea\"]').disabled",
            timeout=180_000,
        )

        for caption, question in STEPS:
            ask(page, caption, question)

        show_caption(page, "Expand the steps to see which skills the agent used")
        page.wait_for_timeout(4000)
        total = time.monotonic() - _t0

        context.close()  # finalises the video file
        browser.close()

    write_srt(out / "deep_agent_demo.srt", total)
    print(f"Video and captions (deep_agent_demo.srt) saved in {out.resolve()}")


if __name__ == "__main__":
    main()
