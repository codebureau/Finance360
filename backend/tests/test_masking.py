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

_SAFE = st.text(alphabet="0123456789 -abcAB", max_size=60)  # no $ , . : nothing here is money
_ANY = st.text(alphabet="0123456789 -$,.abcAB@", max_size=60)


@given(_SAFE)
def test_no_run_of_six_digits_survives_in_text_that_holds_no_money(text: str) -> None:
    masked = MASKER.mask(text)
    assert len(masked) == len(text)
    assert not re.search(r"\d{6}", masked)
    # Digits split by single spaces or dashes are one run as well (a date or year apart).
    for run in re.finditer(r"\d(?:[ -]?\d){5,}", masked):
        assert re.fullmatch(r"(?:19|20)\d{2}-\d{2}(?:-\d{2})?", run.group(0)), run.group(0)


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
