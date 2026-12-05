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
    assert MASKER.mask_lines([words])[0] == [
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
    assert [len(w) for w in MASKER.mask_lines([words])[0]] == [len(w) for w in words]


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
    out = MASKER.mask_lines([words])[0]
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


# --- name variants, institution suffixes and numbers over a line break (issue #149) -------------

PEOPLE = Masker(people=["Sam Citizen"])
FUND = Masker(institutions=["Example Super"])
LONG_FUND = Masker(institutions=["Example Super Fund Pty Ltd"])
GENERIC_ONLY = Masker(institutions=["Super"])
TWO_WORD_FUND = Masker(institutions=["Example Trust Super"])


@pytest.mark.parametrize(
    ("said", "left"),
    [
        ("Prepared for Samuel Citizen", "Prepared for ****** *******"),  # a longer given name
        ("Prepared for Sam Citizen", "Prepared for *** *******"),
        ("Dear Citizen,", "Dear *******,"),  # a family name alone
        ("Dear SAM", "Dear ***"),
        ("Dear Sammy Citizens", "Dear Sammy Citizens"),  # a longer form needs the family name
        ("Samantha's statement", "Samantha's statement"),  # a longer given name alone stays
        (
            "Ordinary labels stay: Statement of Account",
            "Ordinary labels stay: Statement of Account",
        ),
        ("Sa is too short", "Sa is too short"),
    ],
)
def test_a_held_person_masks_by_token_and_by_a_longer_given_name(said: str, left: str) -> None:
    assert PEOPLE.mask(said) == left


def test_a_given_name_prefix_never_masks_an_ordinary_word_on_its_own() -> None:
    held = Masker(people=["Ann Citizen"])
    assert (
        held.mask("Annual statement for Annette Citizen") == "Annual statement for ******* *******"
    )
    assert held.mask("Dear Ann") == "Dear ***"
    assert Masker(people=["Sam"]).mask("Sample Samuel Sam") == "Sample Samuel ***"


def test_a_part_under_three_characters_is_not_masked_alone() -> None:
    assert (
        Masker(people=["Al Jones"]).mask("Al Albany Jones, Al Jones") == "Al Albany *****, ** *****"
    )


def test_a_held_longer_given_name_still_masks_the_family_name_of_a_shorter_printed_one() -> None:
    held = Masker(people=["Samuel Citizen"])
    assert held.mask("Sam Citizen") == "Sam *******"  # a known gap: "Sam" for a held "Samuel"
    assert held.mask("Samuel Citizen") == "****** *******"


@pytest.mark.parametrize(
    ("masker", "said", "left"),
    [
        (FUND, "Example Super", "******* *****"),
        (FUND, "Example Super Fund", "******* ***** ****"),
        (FUND, "Example Super Fund Pty Ltd", "******* ***** **** *** ***"),
        (FUND, "Example Super Pty. Ltd.", "******* ***** **** ****"),
        (FUND, "Example Superannuation Limited", "******* ************** *******"),
        (FUND, "Example Fund", "******* ****"),  # a suffix swapped
        (FUND, "Example", "Example"),  # a one-word core needs a suffix after it
        (
            Masker(institutions=["Australian Super"]),
            "Australian Government",
            "Australian Government",
        ),
        (Masker(institutions=["Example"]), "Example", "*******"),  # held as just that word
        (TWO_WORD_FUND, "Example Trust", "******* *****"),  # a core of two words masks alone
        (TWO_WORD_FUND, "Example Trust Fund", "******* ***** ****"),
        (LONG_FUND, "Example Super Fund Pty Ltd", "******* ***** **** *** ***"),
        (LONG_FUND, "Example Super Fund", "******* ***** ****"),
        (LONG_FUND, "Example Limited", "******* *******"),
        (LONG_FUND, "Example", "Example"),
        # a generic word on its own is a label, not the institution
        (FUND, "Super balance", "Super balance"),
        (FUND, "Fund details Super Fund", "Fund details Super Fund"),
        (FUND, "Example Super Account", "******* ***** Account"),
        (GENERIC_ONLY, "Super Fund balance", "***** Fund balance"),  # held as written, no expansion
    ],
)
def test_an_institution_masks_with_generic_suffixes_added_or_removed(
    masker: Masker, said: str, left: str
) -> None:
    assert masker.mask(said) == left


def test_a_digit_run_over_a_line_break_is_one_run_when_together_they_reach_six() -> None:
    lines = [["Member", "number", "1234"], ["567", "joined", "on", "31/12/2025"]]
    assert MASKER.mask_lines(lines) == [
        ["Member", "number", "####"],
        ["###", "joined", "on", "31/12/2025"],
    ]


@pytest.mark.parametrize(
    "lines",
    [
        [["Total", "123"], ["45", "units"]],  # only five digits together
        [["Paid", "$1,234.00"], ["56789", "units"]],  # money is kept, and does not join
        [["Balance", "99"], ["1,234.56"]],  # the next line starts with money
    ],
)
def test_digits_over_a_line_break_that_do_not_make_a_run_stay(lines: list[list[str]]) -> None:
    flat = [w for line in lines for w in line]
    assert [w for line in MASKER.mask_lines(lines) for w in line] == flat


def test_a_date_after_a_line_break_is_never_joined_to_a_trailing_number() -> None:
    assert MASKER.mask_lines([["Page", "12"], ["31/12/2025"]]) == [["Page", "12"], ["31/12/2025"]]


@pytest.mark.parametrize("separator", ["\n", "\t", " ", "  ", "‐", "‑", "–", "—", "−", "_"])
def test_a_digit_run_split_by_any_whitespace_dash_or_underscore_is_hidden(separator: str) -> None:
    # Invented number. A cell of a column file can hold a line break or a tab, and a statement a
    # non-breaking space or a typographic dash, inside one number (#154).
    assert Masker([], []).mask(f"12{separator}3456") == f"##{separator}####"


def test_a_digit_run_split_over_a_line_break_at_a_cells_end_is_hidden() -> None:
    assert Masker([], []).mask_lines([["12\n", "3456"]]) == [["##\n", "####"]]
