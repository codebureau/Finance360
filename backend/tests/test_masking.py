"""Masking a document's words before they leave the host (ADR-0027 section 4): a golden test on
in-memory text, and Hypothesis properties. Pure: no database. Every name and number is invented."""

from __future__ import annotations

import re

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finance360.core.masking import Masker

NAMES = ["Alex Sample", "Sample Fund", "Riverbend Bank"]
IDENTIFIERS = ["55667788"]
MASKER = Masker(NAMES, IDENTIFIERS)

# (what the document says, what leaves the host)
GOLDEN = [
    # digit runs of six or more that are not money become # of the same length
    ("Member 1234567", "Member #######"),
    ("Ref 123456", "Ref ######"),
    ("Five digits 12345 stay", "Five digits 12345 stay"),
    ("Ref REF123456X", "Ref REF######X"),  # a run inside a word
    ("BSB 123-456", "BSB ###-###"),  # a BSB-style number is a run split by a dash
    ("Acct 8765 4321", "Acct #### ####"),  # split by a single space
    ("ABN 12 345 678 901", "ABN ## ### ### ###"),
    ("TFN 123 456 789", "TFN ### ### ###"),
    ("ABN 12  345   678 901", "ABN ##  ###   ### ###"),  # looser spacing
    ("Negative -123456", "Negative -######"),  # a negative number that is not money
    # money is kept: with and without $, with and without thousands separators
    ("Total $1,234.56", "Total $1,234.56"),
    ("Total $1234567", "Total $1234567"),
    ("Total $ 1,234,567", "Total $ 1,234,567"),
    ("Total 1,234,567", "Total 1,234,567"),
    ("Total 1234567.00", "Total 1234567.00"),
    ("Total 12.50", "Total 12.50"),
    ("Negative -$1,234.56 and (1,234.56)", "Negative -$1,234.56 and (1,234.56)"),
    # a date and a financial year are kept
    ("On 2026-11-06 for 2026-27", "On 2026-11-06 for 2026-27"),
    ("On 06/11/2026", "On 06/11/2026"),
    # digits split by slashes are a run like any other ...
    ("Member 123/456/789", "Member ###/###/###"),
    ("Ref 12345/6789", "Ref #####/####"),
    ("Ref 1234/56", "Ref ####/##"),
    ("Ref 12/345/678/9", "Ref ##/###/###/#"),
    ("Five digits 12/345 stay", "Five digits 12/345 stay"),
    # ... but a slash date (one or two digit day and month, two or four digit year) is kept
    ("Paid 31/12/2025", "Paid 31/12/2025"),
    ("Paid 31/12/25", "Paid 31/12/25"),
    ("Paid 1/2/2026", "Paid 1/2/2026"),
    ("From 01/07/2025 to 30/06/2026.", "From 01/07/2025 to 30/06/2026."),
    ("Ref 123/456/789 on 31/12/2025", "Ref ###/###/### on 31/12/2025"),
    # a date-shaped run that is part of a longer one is not a date
    ("Ref 5/31/12/2025", "Ref #/##/##/####"),
    # "." and "," are money, not separators of a run
    ("Rate 123.456.789", "Rate 123.456.789"),
    # a number beside money: the money stays whole, the run is masked
    ("987654 then $1,234.00", "###### then $1,234.00"),
    ("12345 1,234.00", "12345 1,234.00"),
    # names, identifiers and e-mail
    ("Prepared for Alex Sample", "Prepared for **** ******"),  # spaces are kept
    ("prepared for ALEX  SAMPLE", "prepared for ****  ******"),
    ("Riverbend Bank Ltd", "********* **** Ltd"),
    ("Contact alex.sample+bills@example.com now", f"Contact {'*' * 29} now"),
    ("Samples and Albany are not names", "Samples and Albany are not names"),
    # a vocabulary identifier is masked whatever its spacing
    ("Account 5566 7788", "Account **** ****"),
]


@pytest.mark.parametrize(("said", "left"), GOLDEN)
def test_golden_masking(said: str, left: str) -> None:
    masked = MASKER.mask(said)
    assert masked == left
    assert len(masked) == len(said)


def test_a_name_over_two_words_and_a_number_split_over_words_are_both_masked() -> None:
    words = ["ABN", "12", "345", "678", "901", "for", "Alex", "Sample", "$1,200.00"]
    assert MASKER.mask_words(words) == [
        "ABN",
        "##",
        "###",
        "###",
        "###",
        "for",
        "****",
        "******",
        "$1,200.00",
    ]


def test_every_word_keeps_its_length_so_positions_still_line_up() -> None:
    words = ["Alex", "Sample", "987654321", "$5.00"]
    assert [len(w) for w in MASKER.mask_words(words)] == [len(w) for w in words]


def test_an_empty_vocabulary_still_masks_numbers_and_email() -> None:
    bare = Masker()
    assert bare.mask("a@b.example 9876543") == "*********** #######"[: len("a@b.example 9876543")]
    assert bare.mask("Alex Sample") == "Alex Sample"  # no names given: none known


def test_a_one_letter_or_blank_name_is_ignored_not_a_pattern_that_matches_everything() -> None:
    assert Masker([" ", ""]).mask("anything at all") == "anything at all"


# --- properties -------------------------------------------------------------------------------

_SAFE = st.text(alphabet="0123456789 /-abcAB", max_size=60)  # no $ , . : nothing here is money
_ANY = st.text(alphabet="0123456789 /-$,.abcAB@", max_size=60)


_DATES = re.compile(
    r"(?<![\d-])\d{4}-\d{2}(?:-\d{2})?(?!\d)|(?<![\d/])\d{1,2}/\d{1,2}/(?:\d{4}|\d{2})(?![\d/])"
)


@given(_SAFE)
def test_no_run_of_six_digits_survives_in_text_that_holds_no_money(text: str) -> None:
    masked = MASKER.mask(text)
    assert len(masked) == len(text)
    assert not re.search(r"\d{6}", masked)
    # Digits split by single spaces, dashes or slashes are one run as well, except a date: take the
    # dates out and none is left.
    without_dates = _DATES.sub("|", masked)
    assert not re.search(r"\d(?:[ /-]?\d){5,}", without_dates), masked


@given(_ANY)
def test_masking_keeps_the_length_changes_only_digits_and_letters_and_is_idempotent(
    text: str,
) -> None:
    masked = MASKER.mask(text)
    assert len(masked) == len(text)
    for before, after in zip(text, masked, strict=True):
        assert after == before or after in "#*"
        if after == "#":
            assert before.isdigit()
    assert MASKER.mask(masked) == masked


@given(st.lists(st.text(alphabet="0123456789abc$,.", min_size=1, max_size=8), max_size=8))
def test_words_keep_their_lengths_whatever_they_hold(words: list[str]) -> None:
    out = MASKER.mask_words(words)
    assert [len(w) for w in out] == [len(w) for w in words]


_DAY_MONTH = st.integers(1, 31).map(str)
_SLASH_DATES = st.builds(
    lambda d, m, y: f"{d}/{m}/{y}",
    _DAY_MONTH,
    st.integers(1, 12).map(str),
    st.one_of(st.integers(2000, 2099).map(str), st.integers(0, 99).map(lambda y: f"{y:02d}")),
)


@given(
    st.lists(_SLASH_DATES, min_size=1, max_size=4), st.sampled_from([" and ", ", ", " to ", "; "])
)
def test_a_slash_date_is_kept_whatever_its_digits_and_whatever_surrounds_it(
    dates: list[str], joiner: str
) -> None:
    text = "Period " + joiner.join(dates) + "."
    assert MASKER.mask(text) == text


@given(st.integers(100, 999), st.integers(100, 999), st.integers(100, 999))
def test_three_groups_of_three_digits_split_by_slashes_are_always_masked(
    a: int, b: int, c: int
) -> None:
    assert MASKER.mask(f"Ref {a}/{b}/{c}") == "Ref ###/###/###"
