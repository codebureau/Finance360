"""Generate the synthetic super statement PDF (ADR-0034 section 10, issue #106).

Every name, number and amount here is INVENTED. The layout (a heading, a period, a balance roll,
then a table of Investment options with units, a unit price and a value, and a total line)
follows a super fund annual statement. Chromium "prints" an HTML page to PDF, as a browser does,
so the result is the same kind of file: a PDF with a text layer.

The tests never run this: they read the committed PDF, so CI needs no browser. Run it only to change
the fixture, then commit the PDF and update the golden test:

    uv run python scripts/make_super_statement_fixtures.py

One-time: ``uv run playwright install chromium``. Writes:

* ``fixtures/sample_household/documents/super_statement_sample.pdf`` (the household's file)

The figures add up: Opening 100,000.00 + Contributions received 12,000.00 + Investment returns
6,500.00 - Withdrawals 1,200.00 = Closing balance 117,300.00, and the four Investment options (each
units x unit price, rounded to the cent) add up to 117,300.00 exactly.

An existing file is left alone (a PDF carries a creation time, so regenerating changes its bytes);
pass ``--force`` to rewrite it.
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
HOUSEHOLD = ROOT / "fixtures" / "sample_household" / "documents"

CSS = """
body { font-family: Arial, sans-serif; font-size: 11pt; margin: 0; }
h1 { font-size: 16pt; margin: 0 0 4pt 0; }
h2 { font-size: 13pt; margin: 14pt 0 4pt 0; border-bottom: 1px solid #888; }
table { border-collapse: collapse; width: 100%; }
td, th { padding: 3pt 4pt; vertical-align: top; }
th { text-align: right; border-bottom: 1px solid #888; }
th.name, td.name { text-align: left; width: 40%; }
td.value, td.label { text-align: right; }
td.label { text-align: left; width: 60%; }
tr.total td { font-weight: bold; border-top: 1px solid #888; }
"""

#: ``(name, units, unit price, value)``: each value is units x price, rounded to the cent.
OPTIONS = [
    ("Sample Growth Option", "12,500.250000", "$2.480000", "$31,000.62"),
    ("Sample Balanced Option", "20,000.000000", "$1.750000", "$35,000.00"),
    ("Sample High Growth Option", "8,000.500000", "$3.200000", "$25,601.60"),
    ("Sample Conservative Option", "10,000.000000", "$2.569778", "$25,697.78"),
]
ROLL = [
    ("Opening balance", "$100,000.00"),
    ("Contributions received", "$12,000.00"),
    ("Investment returns", "$6,500.00"),
    ("Withdrawals", "$1,200.00"),
    ("Closing balance", "$117,300.00"),
]


def statement_html() -> str:
    roll = "".join(
        f'<tr><td class="label">{a}</td><td class="value">{b}</td></tr>' for a, b in ROLL
    )
    options = "".join(
        f'<tr><td class="name">{n}</td><td class="value">{u}</td>'
        f'<td class="value">{p}</td><td class="value">{v}</td></tr>'
        for n, u, p, v in OPTIONS
    )
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>
<h1>Sample Super Fund Annual Statement</h1>
<table>
<tr><td class="label">Member</td><td class="value">Sample Member</td></tr>
<tr><td class="label">Year ended</td><td class="value">30 June 2026</td></tr>
</table>
<h2>Your account balance</h2>
<table>{roll}</table>
<h2>Your investment options</h2>
<table>
<tr><th class="name">Investment option</th><th>Units</th><th>Unit price</th><th>Value</th></tr>
{options}
<tr class="total"><td class="name">Total investment</td><td></td><td></td>
<td class="value">$117,300.00</td></tr>
</table>
<h2>Important information</h2>
<p>This is an invented statement for testing. Nothing here is real.</p>
</body></html>"""


def main() -> None:
    force = "--force" in sys.argv
    HOUSEHOLD.mkdir(parents=True, exist_ok=True)
    path = HOUSEHOLD / "super_statement_sample.pdf"
    if path.exists() and not force:
        return
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_content(statement_html())
        page.pdf(path=str(path), format="A4", margin={"top": "20mm", "bottom": "20mm"})
        print(f"wrote {path.relative_to(ROOT)}")
        browser.close()


if __name__ == "__main__":
    main()
