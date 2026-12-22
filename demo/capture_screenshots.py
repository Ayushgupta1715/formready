"""Capture 4 crisp high-res screenshots of FormReady for GitHub README & DEV.to post."""

from __future__ import annotations

from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "demo" / "screenshots"
URL = "http://127.0.0.1:8080"


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", headless=True)
        except Exception:
            browser = p.chromium.launch(channel="msedge", headless=True)

        context = browser.new_context(viewport={"width": 1440, "height": 840}, device_scale_factor=1.5)
        page = context.new_page()
        page.goto(URL, wait_until="networkidle")
        page.wait_for_timeout(450)

        # 1. Initial audit (NOT READY)
        page.click("button:has-text('SSC Notice v1')")
        page.wait_for_timeout(500)
        page.screenshot(path=str(OUT_DIR / "01_enroll_not_ready.png"))
        print("Saved 01_enroll_not_ready.png")

        # 2. Local Auto-Fix + Before/After Wipe Slider
        page.click("button:has-text('Auto-Fix Locally')")
        page.wait_for_timeout(550)
        page.evaluate("applyWipe(50)")
        page.wait_for_timeout(200)
        page.screenshot(path=str(OUT_DIR / "02_autofix_wipe_slider.png"))
        print("Saved 02_autofix_wipe_slider.png")

        # 3. Approve -> Heartbeat NO_REPLY -> Corrigendum #2 Diff
        page.click("button:has-text('Approve Staged')")
        page.wait_for_timeout(400)
        page.click("button:has-text('Heartbeat Check')")
        page.wait_for_timeout(400)
        page.click("button:has-text('Simulate Corrigendum #2')")
        page.wait_for_timeout(650)
        page.evaluate("applyWipe(50)")
        page.wait_for_timeout(150)
        page.screenshot(path=str(OUT_DIR / "03_corrigendum_alert_diff.png"))
        print("Saved 03_corrigendum_alert_diff.png")

        # 4. Honest Guardrail on US Passport 2x2 in preset
        page.click("button:has-text('US Passport (Blurry Test)')")
        page.wait_for_timeout(550)
        page.screenshot(path=str(OUT_DIR / "04_honest_guardrail_blurry.png"))
        print("Saved 04_honest_guardrail_blurry.png")

        # Reset back cleanly
        page.click("button:has-text('SSC Notice v1')")
        browser.close()


if __name__ == "__main__":
    main()
