"""Generate the synthetic novated lease schedule and quote PDFs (ADR-0037, issue #192).

Every name, number and amount here is INVENTED. The layout (a heading, a few details, then a table
of label and value rows) follows what a lessor prints on a schedule or a quote. Chromium "prints"
an HTML page to PDF, as a browser does, so the result is the same kind of file: a PDF with a text
layer.

The tests never run this: they read the committed PDFs, so CI needs no browser. Run it only to
change a fixture, then commit the PDFs and update the golden tests:

    uv run python scripts/make_lease_document_fixtures.py

One-time: ``uv run playwright install chromium``. Writes, in
``fixtures/sample_household/documents``:

* ``lease_schedule_sample.pdf``: the figures of the household's existing lease (Alex's, fortnightly
  423.08 split 192.31 and 230.77, running costs 110.00, residual 21,500.00, taxable value
  9,000.00, 25 November 2024 to 24 November 2028).
* ``lease_quote_sample.pdf``: the figures of the household's "Quote A" (fortnightly 380.00 split
  240.00 and 140.00, running costs 95.00, residual 18,000.00, taxable value 8,000.00, 1 February
  2027 to 31 January 2031). It words three labels differently ("Repayment frequency", "Proposed
  start date" and "Proposed end date"), as a quote does.

An existing file is left alone (a PDF carries a creation time, so regenerating changes its bytes);
pass ``--force`` to rewrite them.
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
td { padding: 3pt 4pt; vertical-align: top; }
td.label { width: 60%; }
td.value { text-align: right; }
"""


def row(label: str, value: str) -> str:
    return f'<tr><td class="label">{label}</td><td class="value">{value}</td></tr>'


def lease_html(
    *,
    title: str,
    frequency_label: str,
    start_label: str,
    end_label: str,
    figures: dict[str, str],
) -> str:
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>
<h1>Sample Lessor</h1>
<h2>{title}</h2>
<table>
{row("Customer", "Alex Sample")}
{row("Employer", "Sample Employer")}
{row("Reference", "SAMPLE-LEASE-0001")}
{row("Vehicle", "Sample hatchback")}
</table>
<h2>Payments</h2>
<table>
{row(frequency_label, figures["frequency"])}
{row("Total lease payment", figures["payment"])}
{row("Pre-tax portion", figures["pre_tax"])}
{row("Post-tax portion", figures["post_tax"])}
{row("Running costs included", figures["running"])}
</table>
<h2>Term</h2>
<table>
{row(start_label, figures["start"])}
{row(end_label, figures["end"])}
{row("Residual payment", figures["residual"])}
{row("Taxable value a year", figures["taxable"])}
</table>
<p>This is an invented document for testing. Nothing here is real.</p>
</body></html>"""


SCHEDULE = lease_html(
    title="Novated lease schedule",
    frequency_label="Payment frequency",
    start_label="Lease start date",
    end_label="Lease end date",
    figures={
        "frequency": "Fortnightly",
        "payment": "$423.08",
        "pre_tax": "$192.31",
        "post_tax": "$230.77",
        "running": "$110.00",
        "start": "25/11/2024",
        "end": "24/11/2028",
        "residual": "$21,500.00",
        "taxable": "$9,000.00",
    },
)
QUOTE = lease_html(
    title="Novated lease quote",
    frequency_label="Repayment frequency",
    start_label="Proposed start date",
    end_label="Proposed end date",
    figures={
        "frequency": "Fortnightly",
        "payment": "$380.00",
        "pre_tax": "$240.00",
        "post_tax": "$140.00",
        "running": "$95.00",
        "start": "01/02/2027",
        "end": "31/01/2031",
        "residual": "$18,000.00",
        "taxable": "$8,000.00",
    },
)
FILES = {"lease_schedule_sample.pdf": SCHEDULE, "lease_quote_sample.pdf": QUOTE}


def main() -> None:
    force = "--force" in sys.argv
    HOUSEHOLD.mkdir(parents=True, exist_ok=True)
    todo = [(n, h) for n, h in FILES.items() if force or not (HOUSEHOLD / n).exists()]
    if not todo:
        return
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        for name, html in todo:
            page.set_content(html)
            path = HOUSEHOLD / name
            page.pdf(path=str(path), format="A4", margin={"top": "20mm", "bottom": "20mm"})
            print(f"wrote {path.relative_to(ROOT)}")
        browser.close()


if __name__ == "__main__":
    main()
