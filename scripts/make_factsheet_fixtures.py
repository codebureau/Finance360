"""Generate the synthetic fund factsheet PDF (ADR-0034 section 10, issue #136).

Every name, number and amount here is INVENTED. The layout (a heading, a few fund facts, a printed
"portfolio as at" date, then an asset allocation table and a regional allocation table, each a
label and a weight with a total line) follows a fund manager's factsheet. Chromium "prints" an HTML
page to PDF, as a browser does, so the result is the same kind of file: a PDF with a text layer.

The tests never run this: they read the committed PDF, so CI needs no browser. Run it only to change
a fixture, then commit the PDF and update the golden tests:

    uv run python scripts/make_factsheet_fixtures.py

One-time: ``uv run playwright install chromium``. Writes, in
``fixtures/sample_household/documents``:

* ``factsheet_sample_high_growth.pdf``: the factsheet of the invented "Sample High Growth
  Option", which has no Exposure profile in the sample household. It shows:
  - an asset allocation table whose printed total is 99.8% (within the one point tolerance), with
    one row, "Private credit", that the sample profile does not map to any Exposure label, so it is
    left to type: the mapped rows add to 99.2%, a 0.8 point shortfall that resolves to Not
    classified;
  - a regional allocation table whose printed total is 100.2% (also within tolerance), all rows
    mapped;
  - no sector table, so Sector and Exposure currency stay blank.

An existing file is left alone (a PDF carries a creation time, so regenerating changes its bytes);
pass ``--force`` to rewrite it.
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
HOUSEHOLD = ROOT / "fixtures" / "sample_household" / "documents"
NAME = "factsheet_sample_high_growth.pdf"

CSS = """
body { font-family: Arial, sans-serif; font-size: 11pt; margin: 0; }
h1 { font-size: 16pt; margin: 0 0 4pt 0; }
h2 { font-size: 13pt; margin: 14pt 0 4pt 0; border-bottom: 1px solid #888; }
table { border-collapse: collapse; width: 100%; }
td, th { padding: 3pt 4pt; vertical-align: top; }
th { text-align: right; border-bottom: 1px solid #888; }
th.name, td.name { text-align: left; width: 60%; }
td.value { text-align: right; }
tr.total td { font-weight: bold; border-top: 1px solid #888; }
"""

#: Weights as printed, to one decimal place. They add up to 99.8%.
ASSET_CLASSES = [
    ("Australian equities", "38.2%"),
    ("International equities", "41.6%"),
    ("Listed property", "6.0%"),
    ("Infrastructure", "5.5%"),
    ("Cash", "7.9%"),
    ("Private credit", "0.6%"),  # the profile has no mapping for this wording
]
ASSET_TOTAL = "99.8%"
#: They add up to 100.2%.
REGIONS = [
    ("Australia", "52.0%"),
    ("North America", "24.5%"),
    ("Europe", "9.0%"),
    ("United Kingdom", "3.0%"),
    ("Japan", "4.5%"),
    ("Asia Pacific", "2.2%"),
    ("Emerging markets", "5.0%"),
]
REGION_TOTAL = "100.2%"
FACTS = [
    ("Fund", "Sample High Growth Option"),
    ("Management fee", "0.85% a year"),
    ("Suggested minimum investment period", "7 years"),
]


def _table(head: str, rows: list[tuple[str, str]], total: str) -> str:
    body = "".join(f'<tr><td class="name">{a}</td><td class="value">{b}</td></tr>' for a, b in rows)
    return (
        f'<table><tr><th class="name">{head}</th><th>Weight</th></tr>{body}'
        f'<tr class="total"><td class="name">Total</td><td class="value">{total}</td></tr></table>'
    )


def factsheet_html() -> str:
    facts = "".join(
        f'<tr><td class="name">{a}</td><td class="value">{b}</td></tr>' for a, b in FACTS
    )
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>
<h1>Sample High Growth Option Factsheet</h1>
<table>{facts}
<tr><td class="name">Portfolio as at</td><td class="value">30 June 2026</td></tr></table>
<h2>Asset allocation</h2>
{_table("Asset class", ASSET_CLASSES, ASSET_TOTAL)}
<h2>Regional allocation</h2>
{_table("Region", REGIONS, REGION_TOTAL)}
<h2>Important information</h2>
<p>This is an invented factsheet for testing. Nothing here is real.</p>
</body></html>"""


def main() -> None:
    force = "--force" in sys.argv
    HOUSEHOLD.mkdir(parents=True, exist_ok=True)
    path = HOUSEHOLD / NAME
    if path.exists() and not force:
        return
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_content(factsheet_html())
        page.pdf(path=str(path), format="A4", margin={"top": "20mm", "bottom": "20mm"})
        browser.close()
    print(f"wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
