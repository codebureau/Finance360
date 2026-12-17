"""Generate the synthetic payslip PDF (ADR-0024 section 8, issue #173).

Every name, number and amount here is INVENTED. The figures are Alex's Salary and Lease in the
sample household (gross 120,000.00 a year, fortnightly: 4,615.38 a pay before packaging; the Lease's
pre-tax portion 192.31 and post-tax portion 230.77 a fortnight), so the payslip's checks against the
Lease show "matches". Chromium "prints" an HTML page to PDF, as a payroll system does, so the
result is the same kind of file: a PDF with a text layer.

The tests never run this: they read the committed PDF, so CI needs no browser. Run it only to change
the fixture, then commit the PDF and update the golden tests:

    uv run python scripts/make_payslip_fixtures.py

One-time: ``uv run playwright install chromium``. Writes
``fixtures/sample_household/documents/payslip_sample.pdf`` and
``fixtures/documents/payslip_sample_post_packaging_gross.pdf`` (a payslip whose "Gross pay" is
already after packaging, so the profile's sum check disagrees). An existing file is left alone (a
PDF carries a creation time, so regenerating changes its bytes); pass ``--force`` to rewrite it.
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
HOUSEHOLD = ROOT / "fixtures" / "sample_household" / "documents"
VARIANTS = ROOT / "fixtures" / "documents"

CSS = """
body { font-family: Arial, sans-serif; font-size: 11pt; margin: 0; }
h1 { font-size: 16pt; margin: 0 0 4pt 0; }
h2 { font-size: 13pt; margin: 14pt 0 4pt 0; border-bottom: 1px solid #888; }
table { border-collapse: collapse; width: 100%; }
td { padding: 3pt 4pt; vertical-align: top; }
td.label { width: 60%; }
td.value { text-align: right; }
"""


def row(label: str, value: str) -> str:
    return f'<tr><td class="label">{label}</td><td class="value">{value}</td></tr>'


def payslip_html(gross: str = "$4,615.38") -> str:
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>
<h1>Sample Employer Pty Ltd</h1>
<h2>Payslip</h2>
<table>
{row("Employee", "Alex Sample")}
{row("Employee number", "SAMPLE-0001")}
{row("Pay frequency", "Fortnightly")}
{row("Pay period", "05/10/2026 - 18/10/2026")}
{row("Pay date", "23/10/2026")}
</table>
<h2>This pay</h2>
<table>
{row("Gross pay", gross)}
{row("Pre-tax packaging", "$192.31")}
{row("Taxable pay", "$4,423.07")}
{row("Tax withheld", "$1,018.00")}
{row("Post-tax lease deduction", "$230.77")}
{row("Net pay", "$3,174.30")}
</table>
<h2>Year to date</h2>
<table>
{row("Gross pay", "$46,153.80")}
{row("Tax withheld", "$10,180.00")}
</table>
</body></html>"""


def main() -> None:
    force = "--force" in sys.argv
    HOUSEHOLD.mkdir(parents=True, exist_ok=True)
    VARIANTS.mkdir(parents=True, exist_ok=True)
    pages = {
        HOUSEHOLD / "payslip_sample.pdf": payslip_html(),
        # "Gross pay" printed after packaging: 4,423.07 + 192.31 is not 4,423.07.
        VARIANTS / "payslip_sample_post_packaging_gross.pdf": payslip_html("$4,423.07"),
    }
    pages = {path: html for path, html in pages.items() if force or not path.exists()}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        for path, html in pages.items():
            page.set_content(html)
            page.pdf(path=str(path), format="A4", margin={"top": "20mm", "bottom": "20mm"})
            print(f"wrote {path.relative_to(ROOT)}")
        browser.close()


if __name__ == "__main__":
    main()
