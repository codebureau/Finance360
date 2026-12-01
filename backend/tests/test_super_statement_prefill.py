"""The Super statement pre-fill's rules that need no browser (issue #135, ADR-0034 sections 5, 9):
the Reading's checks agree with the form's own (ADR-0025 section 3), and the profile reads no
personal detail. Every value is invented."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finance360.capabilities.documents import checks, loader, registry, service
from finance360.capabilities.documents import reading as r
from finance360.capabilities.documents.matcher import Hit, Matches, Miss, RawCell, RawRow, TableHit
from finance360.capabilities.documents.model import lines_of
from finance360.capabilities.documents.profile import Profile, load_profile
from finance360.capabilities.documents.text import normalise
from finance360.capabilities.position import super_statement_fill_target as fill
from finance360.capabilities.position.super_statements import evaluate_checks
from finance360.core.money import Money, format_amount
from support import register_super_statement_target

DOCUMENTS = Path(__file__).resolve().parents[2] / "fixtures" / "sample_household" / "documents"
PDF = DOCUMENTS / "super_statement_sample.pdf"
PROFILE_JSON = json.loads((DOCUMENTS / "super_statement_sample_profile.json").read_text("utf-8"))
TARGET = "position.super_statement"

#: What a super fund statement prints about the member. The pre-fill must never read, match on or
#: store any of it (ADR-0034 section 10, issue #135).
PERSONAL_DETAIL_TERMS = (
    "member",
    "name",
    "address",
    "tax file number",
    "tfn",
    "beneficiar",
    "barcode",
    "date of birth",
    "email",
    "phone",
)
#: The keys of a profile that are the form's own words, not text matched in a document.
STRUCTURAL = {"key", "type", "pair", "target", "to", "version", "source"}


def _texts(node: Any, key: str = "") -> Iterator[str]:
    """Every text a profile matches on or stores: labels, claims, section and table words."""
    if isinstance(node, str):
        if key not in STRUCTURAL:
            yield node
    elif isinstance(node, list):
        for item in node:
            yield from _texts(item, key)
    elif isinstance(node, dict):
        for k, v in node.items():
            yield from _texts(v, k)


def personal_detail_labels(profile: dict[str, Any]) -> list[str]:
    """The profile's texts that start with, or contain as a word, a personal-detail term."""
    hits = []
    for text in _texts(profile):
        padded = f" {normalise(text)} "
        if any(f" {term}" in padded for term in PERSONAL_DETAIL_TERMS):
            hits.append(text)
    return hits


def test_the_sample_profile_reads_no_personal_detail() -> None:
    assert personal_detail_labels(PROFILE_JSON) == []


def test_the_guard_fails_when_a_personal_detail_label_is_added() -> None:
    for label in (
        "Member number",
        "Tax file number status",
        "Beneficiaries",
        "Address",
        "Member Sample Member",
    ):
        bad = json.loads(json.dumps(PROFILE_JSON))
        bad["fields"].append(
            {"key": "closing", "type": "money", "labels": [label], "pair": "same_row"}
        )
        assert personal_detail_labels(bad) == [label]
    claimed = json.loads(json.dumps(PROFILE_JSON))
    claimed["claim"].append("Barcode")
    assert personal_detail_labels(claimed) == ["Barcode"]


def test_the_pdf_prints_the_personal_details_and_a_read_gives_none_of_them() -> None:
    """So the guard above means something: the details are on the page, the Reading holds only
    the form's own figures."""
    words = loader.load_pdf(PDF.read_bytes())
    text = " ".join(
        w.text for page in words.pages for line in lines_of(page) for w in line.words
    ).lower()
    for printed in ("member number", "tax file number status", "beneficiaries", "address"):
        assert printed in text
    register_super_statement_target()
    registry.register(load_profile(PROFILE_JSON))
    try:
        reading = service.read_pdf(PDF.read_bytes(), TARGET)
    finally:
        registry.unregister(PROFILE_JSON["key"])
        registry.unregister_target(TARGET)
    form_keys = {key for key, _ in fill.FIELDS}
    assert {f.key for f in reading.found} | {n.key for n in reading.not_found} <= form_keys
    flat = " ".join(str(f.value) for f in reading.found).lower()
    for detail in ("sample member", "exampleville", "sample-0001", "beneficiary"):
        assert detail not in flat


# --- the Reading's checks agree with the form's (ADR-0025 section 3, ADR-0034 section 5) --------


@pytest.fixture(scope="module")
def profile() -> Iterator[Profile]:
    register_super_statement_target()
    yield load_profile(PROFILE_JSON)
    registry.unregister_target(TARGET)


def _money(minor: int) -> str:
    return format_amount(Money(minor, "AUD"))


def _reading(profile: Profile, amounts: dict[str, int], option_values: list[int]) -> r.Reading:
    """What the matcher would hand ``checks.evaluate`` for a statement printing these amounts."""
    printed_negative = {f.key for f in profile.fields if f.printed_negative}
    # A field the profile reads with ``printed_negative`` is printed with a minus, held positive.
    hits = {k: Hit(_money(-v if k in printed_negative else v), 1, k) for k, v in amounts.items()}
    hits["period"] = Hit("30 June 2026", 1, "Year ended")
    misses = {f.key: Miss(r.LABEL_NOT_FOUND) for f in profile.fields if f.key not in hits}
    rows = tuple(
        RawRow(
            1,
            tuple(
                RawCell(column, text, None)
                for column, text in zip(
                    ("name", "units", "unit_price", "value"),
                    (f"Option {i}", "1.000000", "$1.000000", _money(value)),
                    strict=True,
                )
            ),
        )
        for i, value in enumerate(option_values)
    )
    return checks.evaluate(
        profile,
        Matches(hits, misses, {"options": TableHit(rows, 0, False)}),
        target=registry.get_target(TARGET),
    )


PARTS = ("contributions_tax", "fees_before_rebate", "rebate", "insurance_premiums")
CENTS = st.integers(min_value=0, max_value=10**9)


@given(
    opening=CENTS,
    contributions_in=CENTS,
    investment_returns=CENTS,
    parts=st.fixed_dictionaries({k: CENTS for k in PARTS}),
    roll_gap=st.sampled_from([0, 0, 0, 1, -1, 5_000]),
    outflow_gap=st.sampled_from([0, 0, 0, 1, -1, 3_000]),
    split=st.lists(st.integers(min_value=0, max_value=10**8), min_size=1, max_size=6),
    option_gap=st.integers(min_value=-8, max_value=8),
)
def test_property_the_readings_checks_agree_with_the_forms_own(
    profile: Profile,
    opening: int,
    contributions_in: int,
    investment_returns: int,
    parts: dict[str, int],
    roll_gap: int,
    outflow_gap: int,
    split: list[int],
    option_gap: int,
) -> None:
    breakdown = (
        parts["contributions_tax"]
        + parts["fees_before_rebate"]
        + parts["insurance_premiums"]
        - parts["rebate"]
    )
    withdrawals = max(breakdown + outflow_gap, 0)
    closing = max(opening + contributions_in + investment_returns - withdrawals + roll_gap, 0)
    option_values = [*split[:-1], max(closing - sum(split[:-1]) + option_gap, 0)]
    amounts = {
        "opening": opening,
        "contributions_in": contributions_in,
        "investment_returns": investment_returns,
        "withdrawals": withdrawals,
        "closing": closing,
        **parts,
    }
    reading = _reading(profile, amounts, option_values)
    sums = {c.fields[0]: c for c in reading.checks if c.kind == "sum"}
    options = next(c for c in reading.checks if c.kind == "rows")
    form = {c.name: c.status == "ok" for c in evaluate_checks(dict(amounts), option_values, "AUD")}
    for check in (*sums.values(), options):
        assert check.status in {r.AGREE, r.DISAGREE}  # every figure is stated: never skipped
    assert (sums["closing"].status == r.AGREE) == form["roll"]
    assert (sums["withdrawals"].status == r.AGREE) == form["outflows"]
    assert (options.status == r.AGREE) == form["options"]
    # The residual is the exact difference from closing, and never absorbed into a row.
    assert options.residual == sum(option_values) - closing
