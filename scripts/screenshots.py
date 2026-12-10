"""Screenshot every page for the report: uv run --with playwright python scripts/screenshots.py

Starts the app headless on a local port, opens each page in Chromium (one-off setup:
`uv run --with playwright playwright install chromium-headless-shell`) and saves PNGs in
report/screenshots/. The live monitor is opened at 16:40:45, after the battery drop.
"""

import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from playwright.sync_api import sync_playwright  # noqa: E402

from app import common, replay  # noqa: E402

PORT = 8599
OUT = ROOT / "report" / "screenshots"
BASE = f"http://localhost:{PORT}"


def wait_for_server(timeout_s: float = 60) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            urllib.request.urlopen(f"{BASE}/_stcore/health", timeout=2)
            return
        except OSError:
            time.sleep(1)
    raise RuntimeError("streamlit did not start")


def settle(page) -> None:
    page.wait_for_selector("[data-testid='stApp']")
    page.wait_for_timeout(1500)
    page.wait_for_function(
        "!document.querySelector('[data-testid=\"stStatusWidget\"]')", timeout=60_000
    )
    page.wait_for_timeout(1500)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    with common.day_index() as index:
        spans = replay.spans(index.segments())
    stairs = replay.playhead_of(spans, datetime(2026, 12, 10, 16, 40, 45))
    shots = [
        ("1_start", "/"),
        ("2_monitor_stairs_override", f"/monitor?t={stairs:.0f}"),
        ("3_timeline", "/timeline"),
        ("5_ask", "/ask"),
        ("6_scenarios", "/scenarios"),
        ("7_rules", "/rules"),
        ("8_about", "/about"),
    ]
    server = subprocess.Popen(
        [
            sys.executable, "-m", "streamlit", "run", str(ROOT / "app" / "Home.py"),
            "--server.headless", "true", "--server.port", str(PORT),
            "--browser.gatherUsageStats", "false",
        ],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )  # fmt: skip
    try:
        wait_for_server()
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 1300})
            for name, path in shots:
                page.goto(BASE + path)
                settle(page)
                page.screenshot(path=OUT / f"{name}.png")
                print(f"  saved {name}.png")
                if name == "3_timeline":
                    page.get_by_label("Search the captions").fill("truck")
                    page.keyboard.press("Enter")
                    settle(page)
                    page.get_by_role("button", name="Details").first.click()
                    settle(page)
                    page.screenshot(path=OUT / "4_timeline_truck_details.png")
                    print("  saved 4_timeline_truck_details.png")
                if name == "5_ask":
                    page.get_by_role("button", name=common.DAY_STARTERS[1]).click()
                    settle(page)
                    page.screenshot(path=OUT / "5b_ask_cached_answer.png")
                    print("  saved 5b_ask_cached_answer.png")
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=10)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
