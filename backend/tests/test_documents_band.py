"""Column bands (ADR-0039): a field's ``band`` restricts matching to one strip of the page.

Unit, on in-memory two-column Documents (no database), plus a golden read of one synthetic
two-column PDF. Every value is invented.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from finance360.capabilities.documents import loader, matcher
from finance360.capabilities.documents import reading as r
from finance360.capabilities.documents.model import Document, Page, Word
from finance360.capabilities.documents.profile import ProfileError, load_profile, to_json

WIDTH = 600.0
PDF = (
    Path(__file__).resolve().parents[2]
    / "fixtures"
    / "documents"
    / "sample_two_column_schedule.pdf"
)

#: (word text, x0) pairs; the left column sits in 0-300, the right column from 300.
Row = list[tuple[str, float]]


def document(*pages: list[Row], positional: bool = True) -> Document:
    built: list[Page] = []
    for number, rows in enumerate(pages, start=1):
        words = [
            Word(text, x0, x0 + 10 * len(text), top, top + 10)
            for index, row in enumerate(rows)
            for text, x0 in row
            for top in (20.0 * index,)
        ]
        built.append(Page(number, WIDTH, 800.0, tuple(words)))
    return Document(tuple(built), positional)


def profile(*fields: dict[str, Any], sections: list[dict[str, str]] | None = None) -> Any:
    raw: dict[str, Any] = {
        "key": "sample",
        "version": 1,
        "title": "Sample",
        "target": "sample.target",
        "claim": ["Sample"],
        "fields": list(fields),
    }
    if sections:
        raw["sections"] = sections
    return load_profile(raw)


def field(key: str, label: str, **extra: Any) -> dict[str, Any]:
    return {"key": key, "type": "money", "labels": [label], "pair": "same_row", **extra}


TWO_COLUMNS = document(
    [
        [("Total", 10), ("$400.00", 240), ("Residual", 320), ("$12,000.00", 500)],
        [("Running", 10), ("$90.00", 240), ("Taxable", 320), ("$7,500.00", 500)],
    ]
)


def read(doc: Document, *fields: dict[str, Any]) -> matcher.Matches:
    return matcher.match(doc, profile(*fields))


def test_a_band_reads_the_label_that_starts_the_right_hand_column() -> None:
    plain = read(TWO_COLUMNS, field("residual", "Residual"))
    banded = read(TWO_COLUMNS, field("residual", "Residual", band={"from": 0.5}))
    assert plain.misses["residual"].reason == r.LABEL_NOT_FOUND  # not at the start of its Line
    assert banded.hits["residual"].text == "$12,000.00"
    assert banded.hits["residual"].label == "Residual"


def test_same_row_stops_at_the_band_edge() -> None:
    both = document([[("Total", 10), ("$400.00", 240), ("Other", 320), ("$12,000.00", 500)]])
    left = read(both, field("total", "Total", band={"to": 0.5}, nth=2))
    assert left.misses["total"].reason == r.TOO_FEW_FIGURES  # the right-hand figure is not seen
    plain = read(both, field("total", "Total", nth=2))
    assert plain.hits["total"].text == "$12,000.00"


def test_nth_counts_figures_within_the_band_only() -> None:
    doc = document([[("Cost", 10), ("$1.00", 100), ("Cost", 320), ("$5.00", 400), ("$6.00", 500)]])
    second = read(doc, field("cost", "Cost", band={"from": 0.5}, nth=2))
    assert second.hits["cost"].text == "$6.00"


def test_the_same_label_in_both_columns_is_chosen_by_the_band() -> None:
    doc = document([[("Portion", 10), ("$1.00", 240), ("Portion", 320), ("$2.00", 500)]])
    left = read(doc, field("p", "Portion", band={"to": 0.5}))
    right = read(doc, field("p", "Portion", band={"from": 0.5}))
    assert (left.hits["p"].text, right.hits["p"].text) == ("$1.00", "$2.00")
    assert read(doc, field("p", "Portion")).hits["p"].text == "$1.00"  # no band: the left one


def test_two_matches_in_one_band_are_ambiguous() -> None:
    doc = document(
        [[("Portion", 320), ("$2.00", 500)], [("Portion", 320), ("$3.00", 500)]],
    )
    assert read(doc, field("p", "Portion", band={"from": 0.5})).misses["p"].reason == r.AMBIGUOUS


def test_next_line_and_in_sentence_use_the_next_banded_line() -> None:
    doc = document(
        [
            [("Held", 320), ("note", 400)],
            [("Left", 10), ("$9.00", 240)],  # the left column's row: not in the band
            [("$7.00", 320), ("more", 500)],
        ]
    )
    below = read(doc, field("held", "Held", band={"from": 0.5}, pair="next_line"))
    assert below.hits["held"].text == "$7.00"
    sentence = read(doc, field("held", "Held", band={"from": 0.5}, pair="in_sentence"))
    assert sentence.hits["held"].text == "$7.00"


def test_the_word_on_the_boundary_belongs_to_the_band_it_starts_in() -> None:
    doc = document([[("Zed", 10), ("$1.00", 100), ("Mid", 300), ("$2.00", 400)]])
    assert read(doc, field("m", "Mid", band={"from": 0.5})).hits["m"].text == "$2.00"
    assert read(doc, field("m", "Mid", band={"to": 0.5})).misses["m"].reason == r.LABEL_NOT_FOUND


def test_an_empty_band_finds_no_label() -> None:
    out = read(TWO_COLUMNS, field("residual", "Residual", band={"from": 0.9}))
    assert out.misses["residual"].reason == r.LABEL_NOT_FOUND


def test_a_section_still_bounds_a_banded_field_by_whole_lines() -> None:
    doc = document(
        [
            [("Costs", 10)],
            [("Cost", 10), ("$1.00", 240), ("Cost", 320), ("$2.00", 500)],
            [("Other", 10)],
            [("Cost", 10), ("$3.00", 240), ("Cost", 320), ("$4.00", 500)],
        ]
    )
    prof = profile(
        field("cost", "Cost", band={"from": 0.5}, section="costs"),
        sections=[{"key": "costs", "start": "Costs", "end": "Other"}],
    )
    assert matcher.match(doc, prof).hits["cost"].text == "$2.00"


def test_a_banded_field_on_pasted_text_has_no_positions() -> None:
    pasted = loader.load_text("Residual $12,000.00\n")
    out = read(pasted, field("residual", "Residual", band={"from": 0.5}))
    assert out.misses["residual"].reason == r.NO_POSITIONS
    assert read(pasted, field("residual", "Residual")).hits["residual"].text == "$12,000.00"


def test_a_field_without_a_band_matches_exactly_as_before() -> None:
    banded_whole = read(TWO_COLUMNS, field("total", "Total", band={"from": 0, "to": 1}))
    plain = read(TWO_COLUMNS, field("total", "Total"))
    assert banded_whole.hits["total"] == plain.hits["total"]


def test_a_band_across_two_pages_keeps_the_page_of_the_value() -> None:
    doc = document(
        [[("Left", 10), ("$1.00", 240)]],
        [[("Residual", 320)], [("$8.00", 320), ("more", 500)]],
    )
    out = read(doc, field("residual", "Residual", band={"from": 0.5}, pair="next_line"))
    assert (out.hits["residual"].text, out.hits["residual"].page) == ("$8.00", 2)


@pytest.mark.parametrize(
    "band",
    [
        {"from": 0.5, "to": 0.5},
        {"from": 0.6, "to": 0.4},
        {"from": 0.1234},
        {"from": -0.1},
        {"to": 1.5},
        {"from": "half"},
        {"width": 0.5},
    ],
)
def test_a_bad_band_is_a_profile_error(band: dict[str, Any]) -> None:
    with pytest.raises(ProfileError):
        profile(field("a", "Alpha", band=band))


def test_a_band_round_trips_through_json() -> None:
    loaded = profile(field("a", "Alpha", band={"from": 0.5}), field("b", "Beta"))
    assert loaded.fields[0].band == (0.5, 1.0)
    assert loaded.fields[1].band is None
    assert load_profile(to_json(loaded)) == loaded


def test_the_band_is_in_the_published_schema() -> None:
    from finance360.capabilities.documents import service

    band = service.profile_schema()["schema"]["properties"]["fields"]["items"]["properties"]["band"]
    assert set(band["properties"]) == {"from", "to"}


def test_the_two_column_pdf_reads_each_column_by_its_own_label() -> None:
    doc = loader.load_pdf(PDF.read_bytes())
    prof = profile(
        field("residual", "Residual inc GST", band={"from": 0.5}),
        field("taxable", "Taxable value a year", band={"from": 0.5}),
        field("right_portion", "Pre-tax portion", band={"from": 0.5}),
        field("left_portion", "Pre-tax portion", band={"to": 0.5}),
        field("payment", "Total lease payment", band={"to": 0.5}),
        field("unbanded_residual", "Residual inc GST"),
    )
    out = matcher.match(doc, prof)
    assert {k: h.text for k, h in out.hits.items()} == {
        "residual": "$12,000.00",
        "taxable": "$7,500.00",
        "right_portion": "$300.00",
        "left_portion": "$250.00",
        "payment": "$400.00",
    }
    assert out.misses["unbanded_residual"].reason == r.LABEL_NOT_FOUND


def test_test_profile_echoes_the_band_of_a_field_that_sets_one() -> None:
    from finance360.core.money import BASE_CURRENCY, Money
    from finance360.mcp import tools

    prof = profile(field("a", "Alpha", band={"from": 0.5}), field("b", "Beta", band={"to": 0.25}))
    reading = r.Reading(
        r.WARNINGS,
        "sample",
        1,
        (r.Found("a", Money(100, BASE_CURRENCY), 1, "Alpha"),),
        (r.NotFound("b", r.LABEL_NOT_FOUND, False),),
        (),
    )
    out = tools.test_out(reading, prof, [], acceptable=True)
    assert out["found"][0]["band"] == {"from": 0.5, "to": 1.0}
    assert out["not_found"][0]["band"] == {"from": 0.0, "to": 0.25}
    plain = profile(field("a", "Alpha"))
    assert "band" not in tools.test_out(reading, plain, [], acceptable=True)["found"][0]
