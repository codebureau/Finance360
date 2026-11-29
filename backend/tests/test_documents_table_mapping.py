"""Percent columns, vocabulary mapping and the ``sum_to_value`` check (ADR-0034 sections 5 and 6),
on an invented target. Nothing here is Exposure-specific: the construct is shared, and a later slice
declares the real target."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from finance360.capabilities.documents import matcher, registry
from finance360.capabilities.documents import reading as r
from finance360.capabilities.documents.checks import evaluate
from finance360.capabilities.documents.model import Document, Page, Word
from finance360.capabilities.documents.profile import ProfileError, load_profile

TARGET = "test.factsheet"
VOCABULARY = (("shares", "Shares"), ("property", "Property"), ("other", "Other"))
HUNDRED = 1_000_000
TOLERANCE = 10_000  # invented here: the real target passes the Exposure constant


def target() -> registry.FillTarget:
    return registry.FillTarget(
        TARGET,
        "An invented factsheet",
        (registry.TargetField("as_at", "date"),),
        False,
        "tax_record",
        (
            registry.RowGroup(
                "asset_class",
                "Asset class",
                (
                    registry.TargetColumn("label", "text", True, vocabulary=VOCABULARY),
                    registry.TargetColumn("weight", "percent", True),
                ),
                (registry.RowCheck("sum_to_value", "weight", TOLERANCE, "ppm", value=HUNDRED),),
            ),
        ),
    )


def spec(mapping: list[dict[str, str]] | None = None) -> dict[str, Any]:
    return {
        "key": "sample-factsheet",
        "version": 1,
        "title": "Sample",
        "target": TARGET,
        "claim": ["Sample factsheet"],
        "fields": [
            {"key": "as_at", "type": "date", "labels": ["Prices as at"], "pair": "same_row"}
        ],
        "tables": [
            {
                "key": "asset_class",
                "end": ["Regions"],
                "section": "alloc",
                "columns": [
                    {
                        "key": "label",
                        "type": "text",
                        "header": ["Asset class"],
                        "map": mapping
                        if mapping is not None
                        else [
                            {"text": "Australian shares", "to": "shares"},
                            {"text": "Global shares", "to": "shares"},
                            {"text": "Listed property", "to": "property"},
                            {"text": "Other", "to": "other"},
                        ],
                    },
                    {"key": "weight", "type": "percent", "header": ["Weight"]},
                ],
            }
        ],
        "sections": [{"key": "alloc", "start": "Allocation", "end": "Regions"}],
    }


@pytest.fixture(autouse=True)
def registered() -> Iterator[None]:
    registry.register_target(target())
    yield
    registry.unregister_target(TARGET)


def doc(rows: list[tuple[str, str]]) -> Document:
    lines = [("Sample factsheet", "")]
    lines += [("Prices as at", "30 June 2026"), ("Allocation", ""), ("Asset class", "Weight")]
    lines += rows
    lines += [("Regions", "")]
    words: list[Word] = []
    for i, (left, right) in enumerate(lines):
        top = 20.0 * i
        for j, part in enumerate(left.split()):
            words.append(Word(part, 10 + 40 * j, 45 + 40 * j, top, top + 10))
        for j, part in enumerate(right.split()):
            words.append(Word(part, 300 + 40 * j, 335 + 40 * j, top, top + 10))
    return Document((Page(1, 600.0, 800.0, tuple(words)),), positional=True)


def read(rows: list[tuple[str, str]], mapping: list[dict[str, str]] | None = None) -> r.Reading:
    profile = load_profile(spec(mapping))
    registry.register(profile)
    try:
        document = doc(rows)
        return evaluate(profile, matcher.match(document, profile), target=target())
    finally:
        registry.unregister(profile.key)


def values(reading: r.Reading) -> list[tuple[object, object]]:
    return [(row.cells[0].value, row.cells[1].value) for row in reading.tables[0].rows]


def test_mapped_rows_carry_the_vocabulary_key_and_exact_parts_per_million() -> None:
    reading = read([("Australian shares", "62.5%"), ("Listed property", "17.5 %"), ("Other", "20")])
    assert values(reading) == [("shares", 625_000), ("property", 175_000), ("other", 200_000)]
    [check] = [c for c in reading.checks if c.kind == "rows"]
    assert (check.status, check.residual, check.tolerance, check.unit) == (
        r.AGREE,
        0,
        TOLERANCE,
        "ppm",
    )
    assert reading.outcome == r.OK
    assert [f.key for f in reading.found] == ["as_at"]
    assert reading.found[0].value.isoformat() == "2026-06-30"  # type: ignore[union-attr]


def test_the_mapping_is_the_whole_cell_exact_never_fuzzy_or_a_prefix() -> None:
    reading = read(
        [
            ("australian  SHARES", "50"),  # case and spacing do not matter
            ("Australian shares and cash", "30"),  # a longer wording is not a prefix match
            ("Listed prop", "20"),  # nor is a shorter one
        ]
    )
    cells = [row.cells[0] for row in reading.tables[0].rows]
    assert [(c.found, c.value, c.reason) for c in cells] == [
        (True, "shares", None),
        (False, None, r.UNMAPPED_LABEL),
        (False, None, r.UNMAPPED_LABEL),
    ]
    assert cells[1].text == "Australian shares and cash"  # shown as printed for "left to type"
    # The weight of an unmapped row is still read, and the check still counts it.
    assert [row.cells[1].value for row in reading.tables[0].rows] == [500_000, 300_000, 200_000]
    [check] = [c for c in reading.checks if c.kind == "rows"]
    assert (check.status, check.residual) == (r.AGREE, 0)
    assert reading.outcome == r.WARNINGS  # unmapped rows are left to type, not a repair


def test_two_wordings_for_one_label_are_each_kept_as_their_own_row() -> None:
    reading = read([("Australian shares", "40"), ("Global shares", "35"), ("Other", "25")])
    assert [row.cells[0].value for row in reading.tables[0].rows] == ["shares", "shares", "other"]


def test_a_shortfall_within_tolerance_agrees_and_is_not_added_to_a_row() -> None:
    reading = read([("Australian shares", "60"), ("Listed property", "39.5")])
    [check] = [c for c in reading.checks if c.kind == "rows"]
    assert (check.status, check.residual) == (r.AGREE, -5_000)
    assert values(reading)[1] == ("property", 395_000)  # as printed
    assert reading.outcome == r.OK


def test_a_total_beyond_tolerance_disagrees_with_the_residual_on_its_own_line() -> None:
    reading = read([("Australian shares", "60"), ("Listed property", "38")])
    [check] = [c for c in reading.checks if c.kind == "rows"]
    assert (check.status, check.residual, check.tolerance) == (r.DISAGREE, -20_000, TOLERANCE)
    assert reading.outcome == r.WARNINGS


@pytest.mark.parametrize(
    ("cell", "reason"),
    [
        ("12.34567", r.TOO_PRECISE),
        ("101", r.OUT_OF_RANGE),
        ("-1", r.NEGATIVE),
        ("many", r.NOT_A_PERCENT),
    ],
)
def test_a_weight_that_does_not_parse_is_not_found_and_the_check_is_skipped(
    cell: str, reason: str
) -> None:
    reading = read([("Australian shares", cell), ("Other", "50")])
    weight = reading.tables[0].rows[0].cells[1]
    assert (weight.found, weight.value, weight.reason) == (False, None, reason)
    assert [c.status for c in reading.checks if c.kind == "rows"] == [r.SKIPPED]
    assert reading.outcome == r.NEEDS_REPAIR  # the target requires the weight


def test_a_zero_percent_is_a_found_cell_of_zero() -> None:
    reading = read([("Australian shares", "100%"), ("Listed property", "0%")])
    assert values(reading)[1] == ("property", 0)
    assert reading.outcome == r.OK


def test_the_date_field_reads_an_exact_calendar_date_or_is_not_found() -> None:
    profile = load_profile(spec())
    bad = Document(
        (
            Page(
                1,
                600.0,
                800.0,
                (
                    Word("Prices", 0, 10, 0, 10),
                    Word("as", 12, 20, 0, 10),
                    Word("at", 22, 30, 0, 10),
                    Word("June", 32, 50, 0, 10),
                    Word("2026", 52, 70, 0, 10),
                ),
            ),
        ),
        positional=True,
    )
    reading = evaluate(profile, matcher.match(bad, profile), target=target())
    assert [(n.key, n.reason) for n in reading.not_found] == [("as_at", r.NOT_A_DATE)]


# --- the vocabulary, checked at registration -----


def test_a_column_with_a_vocabulary_needs_a_map() -> None:
    raw = spec()
    del raw["tables"][0]["columns"][0]["map"]
    with pytest.raises(ProfileError, match="needs a map"):
        registry.register(load_profile(raw))


def test_a_map_to_a_label_outside_the_vocabulary_is_refused_naming_keys_only() -> None:
    profile = load_profile(spec([{"text": "Secret wording", "to": "bonds"}]))
    with pytest.raises(ProfileError, match="maps to 'bonds', which is not in the vocabulary") as e:
        registry.register(profile)
    assert "Secret" not in str(e.value)
