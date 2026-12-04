"""Generate the synthetic super statement PDFs (ADR-0034 section 10, issues #106 and #135).

Every name, number and amount here is INVENTED. The layout (a heading, personal details, a period,
a balance roll, an outflow breakdown, contributions received, then a table of Investment options
with units, a unit price and a value, and a total line) follows a super fund annual statement.
Chromium "prints" an HTML page to PDF, as a browser does, so the result is the same kind of file:
a PDF with a text layer.

The tests never run this: they read the committed PDFs, so CI needs no browser. Run it only to
change a fixture, then commit the PDFs and update the golden tests:

    uv run python scripts/make_super_statement_fixtures.py

One-time: ``uv run playwright install chromium``. Writes, in
``fixtures/sample_household/documents``:

* ``super_statement_sample.pdf``: the household's file. Everything adds up.
* ``super_statement_sample_sum_differs.pdf``: the same statement with one figure changed so the
  outflow breakdown no longer equals Withdrawals (insurance premiums 150.00 instead of 120.00, so
  the parts are 30.00 over). It is for the tick flow: the roll and the options still agree.

The figures of the first: Opening 100,000.00 + Contributions in 12,000.00 + Investment returns
6,702.50 - Withdrawals 1,402.50 = Closing balance 117,300.00. Withdrawals are Contributions tax
900.00 + Fees before the tax rebate 450.00 + Insurance premiums 120.00 - Tax rebate on fees 67.50
(Investment fees of 520.00 are taken inside the investment, so they are not part of that sum).
Contributions received are 6,000.00 concessional and 6,000.00 non-concessional. The four Investment
options (each units x unit price, rounded to the cent) add up to 117,300.00 exactly.

The layout has the shapes of ADR-0035, each read by a profile key:

* Withdrawals and Insurance premiums print negative (``printed_negative``).
* "Fees summary" carries fee / rebate / net, and "Concessional contributions" carries gross / tax /
  net: the 1st and 2nd figures are read (``nth``).
* Non-concessional contributions sit in a sentence wrapped onto a second line, with a date (1 July
  2025 to 30 June 2026) before the amount and a trailing full stop (``in_sentence``; a date's
  numbers are not figures, so no ``nth`` is needed).
* The options table has a trailing "Future strategy %" column (``skip``) and a wrapped note under
  its rows, which has no figure and so is not a row.

The personal details block (name, address, member number, tax file number status, beneficiary,
barcode line) is invented too: it is there so that a test can prove the profile reads none of it.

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
td, th { padding: 3pt 4pt; vertical-align: top; }
th { text-align: right; border-bottom: 1px solid #888; }
th.name, td.name { text-align: left; width: 40%; }
td.value, td.label { text-align: right; }
table.options th { white-space: nowrap; }
table.options th.name, table.options td.name { width: 28%; }
td.note { text-align: left; font-style: italic; }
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
#: The "Future strategy %" column of the options table: read past, never filled.
FUTURE_STRATEGY = ["20%", "40%", "30%", "10%"]
ROLL = [
    ("Opening balance", "$100,000.00"),
    ("Contributions in", "$12,000.00"),
    ("Investment returns", "$6,702.50"),
    ("Withdrawals", "-$1,402.50"),
    ("Closing balance", "$117,300.00"),
]
#: ``(label, amount)``; the second statement changes the insurance premiums (30.00 more). The
#: fees line carries fee / rebate / net, so it is a row of three amounts (``_rows`` handles both).
OUTFLOWS = [
    ("Fees summary", ["$450.00", "$67.50", "$382.50"]),
    ("Insurance premiums", ["-$120.00"]),
    ("Investment fees taken from returns", ["$520.00"]),
]
#: Concessional contributions: gross / tax / net. Non-concessional sit in a wrapped sentence.
RECEIVED = [("Concessional contributions", ["$6,000.00", "-$900.00", "$5,100.00"])]
SENTENCE = (
    "The total non-concessional contributions received from 1 July 2025 to 30 June 2026 were",
    "a total of $6,000.00. Keep this for your records.",
)
#: Invented personal details: never read by the profile (a test pins that).
DETAILS = [
    ("Member", "Sample Member"),
    ("Address", "1 Sample Street, Exampleville"),
    ("Member number", "SAMPLE-0001"),
    ("Tax file number status", "Provided"),
    ("Beneficiaries", "Sample Beneficiary 100%"),
]


def _rows(pairs: list[tuple[str, str]] | list[tuple[str, list[str]]]) -> str:
    """One row per pair: its label, then one or more amounts."""
    out = ""
    for label, amounts in pairs:
        cells = "".join(
            f'<td class="value">{a}</td>'
            for a in ([amounts] if isinstance(amounts, str) else amounts)
        )
        out += f'<tr><td class="label">{label}</td>{cells}</tr>'
    return out


def statement_html(*, insurance: str = "-$120.00") -> str:
    outflows = [(a, [insurance] if a == "Insurance premiums" else b) for a, b in OUTFLOWS]
    options = "".join(
        f'<tr><td class="name">{n}</td><td class="value">{u}</td>'
        f'<td class="value">{p}</td><td class="value">{v}</td><td class="value">{f}</td></tr>'
        for (n, u, p, v), f in zip(OPTIONS, FUTURE_STRATEGY, strict=True)
    )
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>
<h1>Sample Super Fund Annual Statement</h1>
<table>
{_rows(DETAILS)}
<tr><td class="label">Year ended</td><td class="value">30 June 2026</td></tr>
</table>
<h2>Your account balance</h2>
<table>{_rows(ROLL)}</table>
<h2>Your withdrawals</h2>
<table>{_rows(outflows)}</table>
<h2>Your contributions</h2>
<table>{_rows(RECEIVED)}</table>
<p>{SENTENCE[0]}<br>{SENTENCE[1]}</p>
<h2>Your investment options</h2>
<table class="options">
<tr><th class="name">Investment option</th><th>Units</th><th>Unit price</th><th>Value</th>
<th>Future strategy %</th></tr>
{options}
<tr><td class="note" colspan="5">Unit prices are the exit prices after allowing for the buy-sell
spread, as set out in the notes at the end of this statement, so that every option is shown
on one basis.</td></tr>
<tr class="total"><td class="name">Total investment</td><td></td><td></td>
<td class="value">$117,300.00</td><td></td></tr>
</table>
<h2>Important information</h2>
<p>This is an invented statement for testing. Nothing here is real.</p>
<p>||| 0000 0000 0000 (invented barcode line) |||</p>
</body></html>"""


FILES = {
    "super_statement_sample.pdf": "-$120.00",
    "super_statement_sample_sum_differs.pdf": "-$150.00",
}


def main() -> None:
    force = "--force" in sys.argv
    HOUSEHOLD.mkdir(parents=True, exist_ok=True)
    todo = [(n, i) for n, i in FILES.items() if force or not (HOUSEHOLD / n).exists()]
    if not todo:
        return
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        for name, insurance in todo:
            page.set_content(statement_html(insurance=insurance))
            path = HOUSEHOLD / name
            page.pdf(path=str(path), format="A4", margin={"top": "20mm", "bottom": "20mm"})
            print(f"wrote {path.relative_to(ROOT)}")
        browser.close()


if __name__ == "__main__":
    main()
