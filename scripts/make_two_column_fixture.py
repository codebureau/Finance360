"""Generate the synthetic two-column schedule PDF (ADR-0039, issue #196).

Every name, number and amount here is INVENTED. The layout is what a lessor prints: two columns of
label and value pairs side by side, so a right-hand label never starts its Line. Chromium "prints"
an HTML page to PDF, as a browser does, so the result has a text layer.

The tests never run this: they read the committed PDF. Run it only to change the fixture, then
commit the PDF and update the golden test:

    uv run python scripts/make_two_column_fixture.py

One-time: ``uv run playwright install chromium``. Writes ``fixtures/documents/
sample_two_column_schedule.pdf``. An existing file is left alone; pass ``--force`` to rewrite it.
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "fixtures" / "documents" / "sample_two_column_schedule.pdf"

CSS = """
body { font-family: Arial, sans-serif; font-size: 11pt; margin: 0; }
h1 { font-size: 16pt; margin: 0 0 8pt 0; }
table { border-collapse: collapse; width: 100%; }
td { padding: 3pt 4pt; vertical-align: top; }
td.label { width: 28%; }
td.value { width: 18%; text-align: right; }
td.gutter { width: 8%; }
"""

# (left label, left value, right label, right value); the right-hand labels never start a Line.
ROWS = [
    ("Customer", "Sample Customer", "Schedule type", "Fixed term"),
    ("Total lease payment", "$400.00", "Residual inc GST", "$12,000.00"),
    ("Running costs included", "$90.00", "Taxable value a year", "$7,500.00"),
    ("Pre-tax portion", "$250.00", "Pre-tax portion", "$300.00"),
]


def html() -> str:
    body = "\n".join(
        f'<tr><td class="label">{a}</td><td class="value">{b}</td><td class="gutter"></td>'
        f'<td class="label">{c}</td><td class="value">{d}</td></tr>'
        for a, b, c, d in ROWS
    )
    return (
        f'<!doctype html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>'
        f"<h1>Sample two-column schedule</h1><table>{body}</table>"
        "<p>This is an invented document for testing. Nothing here is real.</p></body></html>"
    )


def main() -> None:
    if TARGET.exists() and "--force" not in sys.argv:
        return
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_content(html())
        page.pdf(path=str(TARGET), format="A4", margin={"top": "20mm", "bottom": "20mm"})
        browser.close()
    print(f"wrote {TARGET.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
