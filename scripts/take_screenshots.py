"""Captures screenshots of the running UI into docs/screenshots/ for the README.

Usage (stack running on http://localhost:8205):
  pip install playwright && python -m playwright install chromium
  python scripts/take_screenshots.py
"""

from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://localhost:8205"
OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"


def sign_in(page, user_id: str) -> None:
    page.select_option("select[aria-label='demo identity']", user_id)
    page.wait_for_selector(".signin .chip.good", timeout=10000)
    page.wait_for_timeout(600)


def nav(page, label: str) -> None:
    page.get_by_role("button", name=label, exact=False).first.click()
    page.wait_for_timeout(900)


def shot(page, name: str) -> None:
    page.wait_for_timeout(1000)
    page.screenshot(path=str(OUT / name), full_page=True)
    print("saved", name)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(BASE)
        page.wait_for_timeout(800)

        sign_in(page, "prod-lin")
        nav(page, "Dashboard")
        shot(page, "01-dashboard-posture.png")

        nav(page, "Products")
        shot(page, "02-products-lifecycle-gate.png")

        sign_in(page, "ctl-owen")
        nav(page, "Controls & evidence")
        shot(page, "03-control-matrix-evidence.png")

        sign_in(page, "risk-novak")
        nav(page, "Risk register")
        shot(page, "04-risk-register.png")

        nav(page, "Exceptions")
        shot(page, "05-exceptions-separation-of-duties.png")

        nav(page, "Approvals")
        shot(page, "06-approval-queue-eligibility.png")

        sign_in(page, "prod-lin")
        nav(page, "Change reviews")
        shot(page, "07-change-reassessment.png")

        nav(page, "Incidents & findings")
        shot(page, "08-incidents-findings.png")

        sign_in(page, "analyst-hale")
        nav(page, "Ask (governed)")
        page.fill("textarea[aria-label='question']", "What is the custodian cut-off for same-day settlement instructions?")
        page.get_by_role("button", name="Ask", exact=True).click()
        page.wait_for_timeout(2000)
        shot(page, "09-ask-answered-with-citations.png")

        sign_in(page, "outsider-moss")
        nav(page, "Ask (governed)")
        page.get_by_role("button", name="Ask", exact=True).click()
        page.wait_for_timeout(2000)
        shot(page, "10-ask-refused-cohort.png")

        sign_in(page, "aud-patel")
        nav(page, "Audit trail & packs")
        shot(page, "11-audit-trail-hash-chain.png")

        nav(page, "API reference")
        shot(page, "12-api-reference.png")

        nav(page, "About this Project")
        shot(page, "13-kb-about.png")

        nav(page, "Term Glossary")
        shot(page, "14-kb-glossary.png")

        nav(page, "Tools & Frameworks")
        shot(page, "15-kb-tools-frameworks.png")

        nav(page, "Explain the Code")
        shot(page, "16-kb-explain-the-code.png")

        nav(page, "Check My Understanding")
        shot(page, "17-check-my-understanding.png")
        browser.close()


if __name__ == "__main__":
    main()
