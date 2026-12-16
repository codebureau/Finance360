"""Accepting a Lease quote, the pure rules (ADR-0038 section 8): when its dates overlap an existing
Lease on the Salary, and when it has no start date. Unit tests on in-memory dates, no database.
Invented dates only. Spans are inclusive; a missing date is an open end."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finance360.capabilities.projection import lease

D = date


def existing(start: date | None, end: date | None, lease_id: int = 7) -> list[lease.SpanOf]:
    return [lease.SpanOf(lease_id, "Current lease", start, end)]


def kinds(found: list[lease.AcceptanceWarning]) -> list[str]:
    return [w.kind for w in found]


def test_overlapping_dates_warn_and_name_the_lease_to_edit() -> None:
    found = lease.acceptance_warnings(
        D(2027, 1, 1), D(2030, 1, 1), existing(D(2024, 6, 1), D(2027, 6, 30))
    )
    assert kinds(found) == [lease.OVERLAP]
    assert found[0].lease_id == 7
    assert "Current lease" in found[0].message
    assert "1 June 2024 to 30 June 2027" in found[0].message


def test_a_quote_starting_the_day_after_the_lease_ends_is_adjacent_not_overlapping() -> None:
    assert (
        lease.acceptance_warnings(
            D(2027, 7, 1), D(2030, 1, 1), existing(D(2024, 6, 1), D(2027, 6, 30))
        )
        == []
    )


def test_sharing_a_single_day_is_an_overlap() -> None:
    found = lease.acceptance_warnings(
        D(2027, 6, 30), D(2030, 1, 1), existing(D(2024, 6, 1), D(2027, 6, 30))
    )
    assert kinds(found) == [lease.OVERLAP]


def test_a_quote_wholly_before_the_lease_does_not_overlap() -> None:
    assert (
        lease.acceptance_warnings(
            D(2020, 1, 1), D(2021, 1, 1), existing(D(2024, 6, 1), D(2027, 6, 30))
        )
        == []
    )


def test_a_lease_with_no_end_is_open_ended() -> None:
    found = lease.acceptance_warnings(D(2040, 1, 1), D(2043, 1, 1), existing(D(2024, 6, 1), None))
    assert kinds(found) == [lease.OVERLAP]
    assert "no date" in found[0].message


def test_a_quote_with_no_end_overlaps_a_later_lease() -> None:
    assert kinds(
        lease.acceptance_warnings(D(2027, 1, 1), None, existing(D(2030, 1, 1), D(2033, 1, 1)))
    ) == [lease.OVERLAP]


def test_a_quote_with_no_start_warns_for_it_and_overlaps_an_earlier_lease() -> None:
    found = lease.acceptance_warnings(None, D(2030, 1, 1), existing(D(2024, 6, 1), D(2027, 6, 30)))
    assert kinds(found) == [lease.NO_START, lease.OVERLAP]
    assert found[0].lease_id is None


def test_a_quote_with_no_start_still_clears_a_lease_that_starts_after_it_ends() -> None:
    found = lease.acceptance_warnings(None, D(2020, 1, 1), existing(D(2024, 6, 1), D(2027, 6, 30)))
    assert kinds(found) == [lease.NO_START]


def test_no_other_lease_and_a_dated_quote_warns_of_nothing() -> None:
    assert lease.acceptance_warnings(D(2027, 1, 1), D(2030, 1, 1), []) == []


def test_each_overlapping_lease_is_named() -> None:
    both = [
        lease.SpanOf(1, "One", D(2024, 1, 1), D(2027, 3, 1)),
        lease.SpanOf(2, "Two", D(2028, 1, 1), D(2029, 1, 1)),
        lease.SpanOf(3, "Three", D(2035, 1, 1), D(2036, 1, 1)),
    ]
    found = lease.acceptance_warnings(D(2027, 1, 1), D(2030, 1, 1), both)
    assert [w.lease_id for w in found] == [1, 2]


@pytest.mark.parametrize("gap", [0, 1])
def test_adjacent_spans_overlap_only_when_they_share_a_day(gap: int) -> None:
    end = D(2027, 6, 30)
    assert lease.spans_overlap(D(2024, 1, 1), end, end + timedelta(days=gap), None) is (gap == 0)


dates = st.dates(min_value=D(2000, 1, 1), max_value=D(2060, 1, 1))


@given(a=dates, a_len=st.integers(0, 4000), b=dates, b_len=st.integers(0, 4000))
def test_overlap_matches_a_day_by_day_check_and_is_symmetric(
    a: date, a_len: int, b: date, b_len: int
) -> None:
    a_end, b_end = a + timedelta(days=a_len), b + timedelta(days=b_len)
    expected = max(a, b) <= min(a_end, b_end)
    assert lease.spans_overlap(a, a_end, b, b_end) is expected
    assert lease.spans_overlap(b, b_end, a, a_end) is expected


@given(a=dates, a_len=st.integers(0, 4000), b=dates)
def test_an_open_ended_span_overlaps_whatever_starts_before_it_never_ends(
    a: date, a_len: int, b: date
) -> None:
    assert lease.spans_overlap(a, a + timedelta(days=a_len), b, None) is (
        b <= a + timedelta(days=a_len)
    )
    assert lease.spans_overlap(None, a, b, None) is (b <= a)
