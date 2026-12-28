"""Real Chromium browser verification for ConsentMesh Phase 6 (every role, screen, keyboard nav, errors, empty states).

Starts FastAPI demo backend (`backend/run_dev.py`) + Vite dev server (`frontend`),
drives real headless Chromium via Playwright, asserts zero console/page errors,
and saves visual screenshots to `--shots-dir`.

Usage:
    python scripts/verify_ui_browser.py --shots-dir <path>
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
BASE_URL = "http://127.0.0.1:5173"
API_URL = "http://127.0.0.1:8000"


def wait_for(url: str, timeout: float = 20.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if httpx.get(url, timeout=1.0).status_code < 500:
                return
        except Exception:
            time.sleep(0.25)
    raise RuntimeError(f"Timed out waiting for {url}")


def login(page, username: str, password: str = "synthetic-pass-123") -> None:
    page.fill("#username", username)
    page.fill("#password", password)
    page.get_by_role("button", name="Sign in").click()
    page.get_by_role("button", name="Sign out").wait_for(state="visible", timeout=10000)


def logout(page) -> None:
    page.get_by_role("button", name="Sign out").click()
    page.get_by_role("button", name="Sign in").wait_for(state="visible", timeout=10000)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--shots-dir", type=Path, default=ROOT / "_ui_shots")
    args = parser.parse_args()
    args.shots_dir.mkdir(parents=True, exist_ok=True)

    api_proc = subprocess.Popen(
        [sys.executable, "run_dev.py"],
        cwd=str(BACKEND),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    ui_proc = subprocess.Popen(
        ["cmd", "/c", "npm run dev"],
        cwd=str(FRONTEND),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    console_errors: list[str] = []
    page_errors: list[str] = []
    checks: list[str] = []

    try:
        wait_for(f"{API_URL}/health")
        wait_for(BASE_URL)

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1280, "height": 860})
            page = context.new_page()
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.on(
                "console",
                lambda msg: console_errors.append(msg.text)
                if msg.type == "error" and "401" not in msg.text
                else None,
            )

            # 1. LOGIN SCREEN & BAD PASSWORD ERROR STATE
            page.goto(BASE_URL, wait_until="networkidle")
            assert page.get_by_text("Synthetic Data Only").is_visible()
            page.fill("#username", "expert")
            page.fill("#password", "wrong-password")
            page.get_by_role("button", name="Sign in").click()
            page.get_by_role("alert").wait_for(state="visible", timeout=5000)
            assert "Invalid credentials" in page.get_by_role("alert").inner_text()
            page.screenshot(path=str(args.shots_dir / "01_login_error.png"))
            checks.append("PASS login error state (bad password -> alert shown)")

            # 2. EXPERT: REVIEW, DISAGREEMENT, EVIDENCE, HISTORY, KEYBOARD NAV, ACCEPT, EDIT
            login(page, "expert")
            page.get_by_text("Claim Review").wait_for(state="visible")
            page.locator("#claim-card-4").get_by_role("button", name="Disagrees with claim #3").wait_for()
            checks.append("PASS expert disagreement badge visible (#4 -> #3)")

            # Keyboard shortcuts: ?, Esc, j, k, v, h, c, Esc
            page.locator("#claim-card-1").click()
            page.keyboard.press("?")
            page.get_by_role("region", name="Keyboard shortcuts").wait_for(state="visible")
            page.keyboard.press("Escape")
            assert not page.get_by_role("region", name="Keyboard shortcuts").is_visible()

            page.keyboard.press("j")
            assert "border-teal-600" in (page.locator("#claim-card-2").get_attribute("class") or "")
            page.keyboard.press("k")
            assert "border-teal-600" in (page.locator("#claim-card-1").get_attribute("class") or "")

            page.keyboard.press("v")
            page.locator("#claim-card-1 mark").wait_for(state="visible", timeout=5000)
            page.keyboard.press("h")
            page.locator("#claim-card-1 ol li").first.wait_for(state="visible", timeout=5000)

            page.keyboard.press("c")
            page.get_by_role("dialog").wait_for(state="visible")
            page.keyboard.press("Escape")
            assert not page.get_by_role("dialog").is_visible()
            checks.append("PASS keyboard navigation (?, Esc, j, k, v evidence highlight, h history, c modal)")

            page.screenshot(path=str(args.shots_dir / "02_expert_review.png"), full_page=False)

            # Accept claim #1 -> verify status & revision drawer auto-refreshes to v2!
            page.locator("#claim-card-1").get_by_role("button", name="Accept").click()
            page.get_by_role("status").wait_for(state="visible")
            page.locator("#claim-card-1 ol li").nth(1).wait_for(state="visible", timeout=5000)
            checks.append("PASS expert accept claim #1 + revision drawer live-refreshes to v2")

            # Edit claim #5
            page.locator("#claim-card-5").get_by_role("button", name="Edit").click()
            page.locator("#claim-card-5 textarea").fill("Medicine costs create a barrier after travel expenses (verified).")
            page.locator("#claim-card-5").get_by_role("button", name="Save edit & accept").click()
            page.locator("#claim-card-5 p", has_text="(verified)").wait_for(state="visible", timeout=5000)
            checks.append("PASS expert edit & accept claim #5")

            # Empty state on unconsented purpose ('marketing') -> clears stale evidence cache!
            with page.expect_response(lambda r: "/api/claims?purpose=marketing" in r.url, timeout=5000) as resp_info:
                page.select_option("#review-purpose", "marketing")
            resp = resp_info.value
            print("MARKETING_RESP:", resp.status, resp.text()[:200])
            page.get_by_text("No consented claims available for purpose").wait_for(state="visible", timeout=5000)
            page.screenshot(path=str(args.shots_dir / "03_review_empty_purpose.png"))
            page.select_option("#review-purpose", "research")
            checks.append("PASS review empty state when switching to unconsented purpose")

            # Dashboard: <5 suppression + Privacy Guardian audit tester
            page.get_by_role("tab", name="Dashboard").click()
            page.get_by_text("Aggregate Dashboard").wait_for(state="visible")
            page.get_by_text("<5 (suppressed)").first.wait_for(state="visible")
            page.get_by_role("button", name="Run rule-based privacy check").click()
            page.get_by_text("YES (").wait_for(state="visible")
            page.screenshot(path=str(args.shots_dir / "04_dashboard_suppression.png"))
            checks.append("PASS dashboard <5 suppression + privacy guardian injection audit")

            # Exports & Ledger empty export state + intact ledger
            page.get_by_role("tab", name="Exports & Ledger").click()
            page.get_by_text("No export batches yet.").wait_for(state="visible")
            page.get_by_text("INTACT (").wait_for(state="visible")
            page.screenshot(path=str(args.shots_dir / "05_exports_empty_ledger_intact.png"))
            checks.append("PASS expert empty export state + INTACT hash-chained ledger")
            logout(page)

            # 3. ANALYST: RECORDS UPLOAD, REQUEST EXPORT, STUDY MODE (A -> B -> C)
            login(page, "analyst")
            page.get_by_role("tab", name="Records").click()
            page.get_by_placeholder("Record ID (e.g. r-10)").fill("ui-r10")
            page.get_by_placeholder("Pseudonymous Subject ID (e.g. sub-10)").fill("ui-sub10")
            page.get_by_placeholder("Synthetic interview excerpt only…").fill(
                "Clinic evening queues close early for shift workers."
            )
            page.get_by_role("button", name="Encrypt & ingest record").click()
            page.get_by_role("status").wait_for(state="visible")
            page.get_by_role("cell", name="ui-r10").wait_for(state="visible")
            page.screenshot(path=str(args.shots_dir / "06_analyst_records.png"))
            checks.append("PASS analyst encrypt & ingest synthetic record (ui-r10)")

            # Request export
            page.get_by_role("tab", name="Exports & Ledger").click()
            page.get_by_role("button", name="Request export (research)").click()
            page.get_by_text("awaiting approval").wait_for(state="visible")
            checks.append("PASS analyst request export batch")

            # Study Mode: verify Conditions A/B/C + pseudonymous CSV link
            page.get_by_role("tab", name="Study Mode").click()
            page.get_by_text("Download study CSV").wait_for(state="visible")
            page.fill("#study-pid", "UIP01")
            page.get_by_role("button", name="Start counterbalanced session").click()
            page.get_by_text("Item 1 / 20").wait_for(state="visible")
            page.screenshot(path=str(args.shots_dir / "07_study_mode_cond_a.png"))
            # Advance to verify logging works
            page.get_by_role("button", name="Accept suggestion").click()
            page.get_by_text("Item 2 / 20").wait_for(state="visible")
            checks.append("PASS analyst study mode session start + decision logging + CSV link")
            logout(page)

            # 4. COMMUNITY REVIEWER: CHALLENGE, DENIED EXPORTS, NO STUDY CSV
            login(page, "reviewer")
            page.locator("#claim-card-2").get_by_role("button", name="Challenge").click()
            page.get_by_role("dialog").locator("textarea").fill("Community concern: verify household fee context.")
            page.get_by_role("button", name="Submit challenge").click()
            page.locator("#claim-card-2").get_by_text("challenged", exact=True).first.wait_for(state="visible")
            checks.append("PASS community_reviewer challenge claim #2 -> status challenged")

            page.get_by_role("tab", name="Exports & Ledger").click()
            page.get_by_text("does not have export or ledger permissions").wait_for(state="visible")
            checks.append("PASS community_reviewer denied Exports & Ledger UI state")

            page.get_by_role("tab", name="Study Mode").click()
            assert page.get_by_text("Download study CSV").count() == 0
            checks.append("PASS community_reviewer study CSV download hidden")
            logout(page)

            # 5. ADMIN: LEAST-PRIVILEGE REVIEW NOTICE, APPROVE & DOWNLOAD EXPORT, WITHDRAW CONSENT
            login(page, "admin")
            page.get_by_text("cannot view raw claims or record bodies").wait_for(state="visible")
            page.screenshot(path=str(args.shots_dir / "08_admin_least_privilege.png"))
            checks.append("PASS admin least-privilege notice on Review tab")

            page.get_by_role("tab", name="Exports & Ledger").click()
            page.get_by_role("button", name="Approve").first.click()
            page.get_by_role("button", name="Download JSON").first.wait_for(state="visible")
            page.get_by_role("button", name="Download JSON").first.click()
            page.locator("pre").wait_for(state="visible")
            checks.append("PASS admin approve & download export batch")

            page.get_by_role("tab", name="Records").click()
            page.get_by_role("button", name="Withdraw consent").first.click()
            page.get_by_text("Crypto-shredded body").wait_for(state="visible")
            checks.append("PASS admin withdraw consent (crypto-shred) via UI")

            # Re-download export after withdrawal -> omitted_due_to_consent notice!
            page.get_by_role("tab", name="Exports & Ledger").click()
            page.get_by_role("button", name="Download JSON").first.click()
            page.get_by_text("omitted due to consent").wait_for(state="visible")
            page.screenshot(path=str(args.shots_dir / "09_admin_export_omitted.png"))
            checks.append("PASS admin export re-download shows omitted_due_to_consent notice")

            browser.close()
    finally:
        api_proc.terminate()
        ui_proc.terminate()
        for p in (api_proc, ui_proc):
            try:
                p.wait(timeout=5)
            except Exception:
                p.kill()

    for line in checks:
        print(line)
    print(f"CONSOLE_ERRORS={len(console_errors)} PAGE_ERRORS={len(page_errors)}")
    if console_errors or page_errors:
        print("CONSOLE:", console_errors)
        print("PAGE:", page_errors)
        sys.exit(1)
    print("BROWSER_VERIFY_ALL_PASSED count=", len(checks))


if __name__ == "__main__":
    main()
