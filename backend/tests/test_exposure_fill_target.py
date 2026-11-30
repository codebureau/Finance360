"""The ``reference.exposure_profile`` Fill target and the synthetic factsheet (issue #136, ADR-0034
sections 3, 5, 6, 7): the target is built from the seeded vocabulary, a profile's ``map`` is
validated against it at registration, the committed PDF reads to its exact Reading, and the row
check judges each Dimension against 100% within ``WEIGHT_TOLERANCE_PPM``. Unit: in-memory
Documents and the committed PDF, no database. Every value is invented."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from finance360.api.documents import reading_out
from finance360.capabilities.documents import reading as r
from finance360.capabilities.documents import registry, service
from finance360.capabilities.documents.checks import evaluate
from finance360.capabilities.documents.matcher import match
from finance360.capabilities.documents.model import Document, Page, Word
from finance360.capabilities.documents.profile import Profile, ProfileError, load_profile
from finance360.capabilities.reference import exposure_fill_target as fill
from finance360.core.exposure import WEIGHT_TOLERANCE_PPM
from finance360.core.exposure_vocab import DIMENSIONS
from finance360.core.rate import PPM
from support import register_exposure_target

DOCUMENTS = Path(__file__).resolve().parents[2] / "fixtures" / "sample_household" / "documents"
PDF = DOCUMENTS / "factsheet_sample_high_growth.pdf"
PROFILE_JSON = json.loads((DOCUMENTS / "factsheet_sample_profile.json").read_text("utf-8"))
GOLDEN = json.loads((DOCUMENTS / "factsheet_sample_reading.json").read_text("utf-8"))


@pytest.fixture
def profile() -> Iterator[Profile]:
    register_exposure_target()
    loaded = load_profile(PROFILE_JSON)
    registry.register(loaded)
    yield loaded
    registry.unregister(loaded.key)
    registry.unregister_target(fill.KEY)


# --- the target is built from the seeded vocabulary ------------------------------------------


def test_one_row_group_per_seeded_dimension_with_its_labels_as_the_vocabulary() -> None:
    assert [g.key for g in fill.ROW_GROUPS] == [d.key for d in DIMENSIONS]
    assert [g.key for g in fill.ROW_GROUPS] == [
        "asset_class",
        "region",
        "sector",
        "exposure_currency",
    ]
    for group, dimension in zip(fill.ROW_GROUPS, DIMENSIONS, strict=True):
        label, weight = group.columns
        assert (label.key, label.type, label.required) == ("label", "text", True)
        assert label.vocabulary == dimension.labels
        assert (weight.key, weight.type, weight.required) == ("weight", "percent", True)


def test_each_dimension_adds_to_a_hundred_percent_within_the_named_tolerance() -> None:
    for group in fill.ROW_GROUPS:
        [check] = group.checks
        assert (check.kind, check.column, check.unit) == ("sum_to_value", "weight", "ppm")
        assert (check.tolerance, check.value, check.per_row) == (WEIGHT_TOLERANCE_PPM, PPM, False)


def test_the_target_has_the_as_at_date_and_no_period_and_links_as_exposure_profile() -> None:
    assert fill.FIELDS == (("as_at", "date"),)
    assert (fill.KEY, fill.HAS_PERIOD, fill.LINK_KIND) == (
        "reference.exposure_profile",
        False,
        "exposure_profile",
    )


# --- the profile's map is validated at registration ------------------------------------------


def test_the_fixture_profile_registers_and_a_map_to_another_dimensions_label_is_refused(
    profile: Profile,
) -> None:
    bad = json.loads(json.dumps(PROFILE_JSON))
    bad["key"] = "factsheet-bad-map"
    bad["tables"][0]["columns"][0]["map"].append({"text": "Japanese equities", "to": "japan"})
    with pytest.raises(ProfileError, match="maps to 'japan', which is not in the vocabulary"):
        registry.register(load_profile(bad))


def test_a_table_for_a_dimension_with_no_map_is_refused(profile: Profile) -> None:
    bad = json.loads(json.dumps(PROFILE_JSON))
    bad["key"] = "factsheet-no-map"
    del bad["tables"][1]["columns"][0]["map"]
    with pytest.raises(ProfileError, match="needs a map"):
        registry.register(load_profile(bad))


def test_a_table_for_a_dimension_the_target_does_not_have_is_refused(profile: Profile) -> None:
    bad = json.loads(json.dumps(PROFILE_JSON))
    bad["key"] = "factsheet-no-group"
    bad["tables"][0]["key"] = "credit_rating"
    with pytest.raises(ProfileError):
        registry.register(load_profile(bad))


# --- golden: the committed factsheet reads to its exact Reading ------------------------------


def test_the_synthetic_factsheet_reads_to_the_exact_golden_reading(profile: Profile) -> None:
    reading = service.read_pdf(PDF.read_bytes(), fill.KEY)
    assert json.loads(reading_out(reading).model_dump_json()) == GOLDEN


def test_the_unmapped_row_is_read_and_shown_but_not_mapped_and_nothing_is_guessed(
    profile: Profile,
) -> None:
    reading = service.read_pdf(PDF.read_bytes(), fill.KEY)
    asset = next(t for t in reading.tables if t.key == "asset_class")
    [row] = [row for row in asset.rows if row.partial]
    label, weight = row.cells
    assert (label.found, label.reason, label.text) == (False, r.UNMAPPED_LABEL, "Private credit")
    assert (weight.found, weight.value) == (True, 6_000)  # 0.6% as exact parts per million
    mapped = [c.value for t in reading.tables for rw in t.rows for c in rw.cells[:1] if c.found]
    assert "other" not in mapped and "fixed_income" not in mapped
    assert [t.key for t in reading.tables] == ["asset_class", "region"]  # no sector table


def test_the_printed_totals_are_within_tolerance_with_their_signed_residuals(
    profile: Profile,
) -> None:
    reading = service.read_pdf(PDF.read_bytes(), fill.KEY)
    got = [(c.fields, c.status, c.residual, c.tolerance, c.unit) for c in reading.checks]
    assert got == [
        (("asset_class.weight",), r.AGREE, -2_000, WEIGHT_TOLERANCE_PPM, "ppm"),  # 99.8%
        (("region.weight",), r.AGREE, 2_000, WEIGHT_TOLERANCE_PPM, "ppm"),  # 100.2%
    ]
    assert reading.outcome == r.WARNINGS  # an unmapped row is left to type, not a repair


# --- the row check, on in-memory Documents ---------------------------------------------------


def factsheet(rows: list[tuple[str, str]]) -> Document:
    lines = [
        ("Sample factsheet", ""),
        ("Portfolio as at", "30 June 2026"),
        ("Asset allocation", ""),
    ]
    lines += [("Asset class", "Weight")] + rows + [("Total", "100%"), ("Regional allocation", "")]
    words: list[Word] = []
    for i, (left, right) in enumerate(lines):
        top = 20.0 * i
        for j, part in enumerate(left.split()):
            words.append(Word(part, 10 + 40 * j, 45 + 40 * j, top, top + 10))
        for j, part in enumerate(right.split()):
            words.append(Word(part, 300 + 40 * j, 335 + 40 * j, top, top + 10))
    return Document((Page(1, 600.0, 800.0, tuple(words)),), positional=True)


def read_rows(rows: list[tuple[str, str]], profile: Profile) -> r.Reading:
    document = factsheet(rows)
    target = registry.get_target(fill.KEY)
    return evaluate(profile, match(document, profile), target=target)


def asset_check(reading: r.Reading) -> r.Check:
    [check] = [c for c in reading.checks if c.fields == ("asset_class.weight",)]
    return check


@pytest.mark.parametrize(
    ("second", "residual", "status"),
    [
        ("50%", 0, r.AGREE),
        ("51%", 10_000, r.AGREE),  # exactly one point over: still in
        ("51.0001%", 10_001, r.DISAGREE),  # one part per million beyond
        ("49%", -10_000, r.AGREE),  # exactly one point short: still in
        ("48.9999%", -10_001, r.DISAGREE),
    ],
)
def test_the_total_is_judged_against_a_hundred_percent_at_the_tolerance_edge(
    profile: Profile, second: str, residual: int, status: str
) -> None:
    reading = read_rows(
        [("Australian equities", "50%"), ("International equities", second)], profile
    )
    check = asset_check(reading)
    assert (check.residual, check.tolerance, check.status) == (residual, 10_000, status)


def test_a_total_beyond_tolerance_still_fills_the_weights_as_printed_and_shows_the_difference(
    profile: Profile,
) -> None:
    reading = read_rows(
        [
            ("Australian equities", "40%"),
            ("International equities", "50%"),
            ("Listed property", "5.5%"),
        ],
        profile,
    )
    check = asset_check(reading)
    assert (check.status, check.residual, check.tolerance) == (r.DISAGREE, -45_000, 10_000)
    [asset] = [t for t in reading.tables if t.key == "asset_class"]
    values: list[Any] = [row.cells[1].value for row in asset.rows]
    assert values == [400_000, 500_000, 55_000]  # as printed: nothing normalised
