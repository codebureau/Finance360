"""The document tools of ``/mcp`` on in-memory inputs (ADR-0027 sections 2 and 4, ADR-0034 section
8, issue #134): the page window, the output shaping of all three tools, overlap reporting and what
is never returned. No database. Every name, number and file is invented."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest

from finance360.capabilities.ai.redact import ACCOUNT, ENTITY, MEMBER, NUMBER, Vocabulary
from finance360.capabilities.documents import reading as r
from finance360.capabilities.documents.profile import ColumnSpec, Profile, TableSpec
from finance360.capabilities.library import profiles as library_profiles
from finance360.core.errors import ValidationError
from finance360.core.models.library import LibraryDocument
from finance360.core.money import Money
from finance360.mcp import tools

PLANTED = "Zanzibarquux"


def aud(minor: int) -> Money:
    return Money(minor, "AUD")


# --- the page window --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("asked", "window"),
    [([1], (1,)), ([3, 1, 3], (1, 3)), ([5, 4, 3, 2, 1], (1, 2, 3, 4, 5)), ([2, 2, 2], (2,))],
)
def test_the_page_window_is_sorted_and_counts_each_page_once(
    asked: list[int], window: tuple[int, ...]
) -> None:
    assert library_profiles.page_window(asked) == window


@pytest.mark.parametrize(
    ("asked", "words"),
    [
        ([], "at least one"),
        ([1, 2, 3, 4, 5, 6], "at most 5"),
        ([0], "numbered from 1"),
        ([-2, 1], "numbered from 1"),
    ],
)
def test_the_page_window_refuses_none_too_many_and_below_one(asked: list[int], words: str) -> None:
    with pytest.raises(ValidationError, match=words) as refused:
        library_profiles.page_window(asked)
    assert [e.field for e in refused.value.errors] == ["pages"]


# --- masking from the household's names -------------------------------------------------------


def test_the_masker_hides_names_of_every_kind_and_identifiers_with_loose_spacing() -> None:
    vocabulary = Vocabulary(
        (
            (ENTITY, "Sample Household"),
            (MEMBER, "Alex Sample"),
            (ACCOUNT, "Everyday Saver"),
            (NUMBER, "55667788"),
        )
    )
    masker = tools.masker_from(vocabulary)
    text = "Sample Household Alex Sample Everyday Saver 5566 7788"
    assert masker.mask(text) == "****** ********* **** ****** ******** ***** **** ****"


def _held() -> Any:
    vocabulary = Vocabulary(
        (
            (ENTITY, "Example Super Fund Pty Ltd"),
            (MEMBER, "Sam Citizen"),
            (MEMBER, "Sam"),
            (MEMBER, "Citizen"),
            (ACCOUNT, "Everyday Saver"),
        )
    )
    return tools.masker_from(vocabulary)


def test_the_masker_hides_a_longer_member_name_and_an_institution_without_its_suffix() -> None:
    masker = _held()
    assert masker.mask("Samuel Citizen") == "****** *******"
    assert masker.mask("Example Super") == "******* *****"
    assert masker.mask("Example Super Fund") == "******* ***** ****"


def test_the_masker_keeps_a_label_that_is_only_a_generic_word() -> None:
    masker = _held()
    text = "Super balance, Fund details and Annual Statement"
    assert masker.mask(text) == text


def test_a_listing_masks_the_file_name_and_keeps_the_stored_one_for_the_filter() -> None:
    document = LibraryDocument(
        id=7,
        sha256="a" * 64,
        file_name="Citizen_Example Super_123456.pdf",
        media_type="application/pdf",
        size_bytes=1,
        added_at=datetime(2026, 11, 5, 9, 30, tzinfo=UTC),
        text="",
        text_status="extracted",
    )
    assert (
        tools.document_entry(document, None, _held()).file_name
        == "*******_******* *****_######.pdf"
    )
    assert tools.document_entry(document, None).file_name == document.file_name


# --- list_library_documents -------------------------------------------------------------------


def test_a_listed_document_carries_no_text_and_no_links() -> None:
    document = LibraryDocument(
        id=7,
        sha256="a" * 64,
        file_name="statement.pdf",
        media_type="application/pdf",
        size_bytes=1234,
        added_at=datetime(2026, 11, 5, 9, 30, tzinfo=UTC),
        text=f"{PLANTED} words that must not be listed",
        text_status="extracted",
    )
    entry = tools.document_entry(document, "sample-profile")
    out = tools.documents_out([entry], 3)
    assert out == {
        "total": 3,
        "documents": [
            {
                "id": 7,
                "file_name": "statement.pdf",
                "media_type": "application/pdf",
                "size_bytes": 1234,
                "added_on": "2026-11-05",
                "text_status": "extracted",
                "profile_key": "sample-profile",
            }
        ],
    }
    assert PLANTED not in json.dumps(out)


# --- read_document_words ----------------------------------------------------------------------


def test_the_words_are_shaped_a_page_at_a_time_with_positions_and_the_masking_note() -> None:
    read = library_profiles.WordsRead(
        pages=(
            library_profiles.PageRead(
                2,
                595.0,
                842.0,
                (
                    library_profiles.LineRead(
                        10.5,
                        20.5,
                        (
                            library_profiles.WordRead("Opening", 72.0, 120.5),
                            library_profiles.WordRead("$1,000.00", 400.0, 460.25),
                        ),
                    ),
                ),
            ),
        ),
        page_count=3,
        word_count=2,
    )
    out = tools.words_out(9, read)
    assert out["document_id"] == 9 and out["page_count"] == 3
    assert out["word_format"] == ["text", "x0", "x1"]
    assert out["pages"] == [
        {
            "page": 2,
            "width": 595.0,
            "height": 842.0,
            "lines": [
                {
                    "top": 10.5,
                    "bottom": 20.5,
                    "words": [["Opening", 72.0, 120.5], ["$1,000.00", 400.0, 460.25]],
                }
            ],
        }
    ]
    assert "not masked" in out["masking"] and "Money" in out["masking"]


# --- test_profile -----------------------------------------------------------------------------


def cell(key: str, value: object, text: str, *, found: bool = True, reason: str | None = None):  # noqa: ANN201
    return r.Cell(key, found, text, value, reason, None)  # type: ignore[arg-type]


PROFILE = Profile(
    key="sample-layout",
    version=2,
    title="Sample layout",
    target="sample.form",
    claim=("Sample Fund Statement",),
    sections=(),
    fields=(),
    sums=(),
    tables=(
        TableSpec(
            "options",
            (
                ColumnSpec("name", "text", ("Option",)),
                ColumnSpec("kind", "text", ("Kind",), (("Shares", "equity"),)),
                ColumnSpec("units", "decimal", ("Units",)),
                ColumnSpec("weight", "percent", ("Weight",)),
                ColumnSpec("value", "money", ("Value",)),
            ),
        ),
    ),
)

ROWS = (
    r.RowRead(
        0,
        1,
        (
            cell("name", f"{PLANTED} Growth Option", f"{PLANTED} Growth Option"),
            cell("kind", "equity", "Shares"),
            cell("units", Decimal("1500.250000"), "1,500.25"),
            cell("weight", 625_000, "62.5%"),
            cell("value", aud(310_006), "$3,100.06"),
        ),
    ),
    r.RowRead(
        1,
        2,
        (
            cell("name", f"{PLANTED} Cash", f"{PLANTED} Cash"),
            cell("kind", None, "Mystery", found=False, reason=r.UNMAPPED_LABEL),
            cell("units", None, "", found=False, reason=r.EMPTY),
            cell("weight", None, "", found=False, reason=r.EMPTY),
            cell("value", aud(1_000), "$10.00"),
        ),
    ),
)

READING = r.Reading(
    r.WARNINGS,
    "sample-layout",
    2,
    (
        r.Found("period", 2026, 1, "Year ended"),
        r.Found("opening", aud(10_000_000), 1, "Opening balance"),
        r.Found("employer", f"{PLANTED} Pty Ltd", 1, "Employer"),
        r.Found("closing", aud(0), 0, "", r.ABSENT),
        r.Found("paid_on", date(2026, 7, 15), 1, "Paid"),
        r.Found(
            "leave",
            aud(300_000),
            1,
            "Leave",
            parts=(r.Part(1, aud(100_000)), r.Part(2, aud(200_000))),
        ),
    ),
    (r.NotFound("fees", r.LABEL_NOT_FOUND, False), r.NotFound("tax", r.AMBIGUOUS, True)),
    (
        r.Check("sum", r.AGREE, ("closing", "opening"), "The parts add up to the total."),
        r.Check(
            "rows",
            r.DISAGREE,
            ("closing", "options.value"),
            "The value column does not add up to closing.",
            residual=-5,
            tolerance=2,
            unit="minor",
        ),
    ),
    (r.TableRead("options", r.TABLE_READ, None, True, ROWS, 1, False),),
)


@pytest.fixture
def shaped() -> dict[str, object]:
    return tools.test_out(READING, PROFILE, ["other-layout"], acceptable=True)  # type: ignore[return-value]


def test_a_test_reports_the_outcome_counts_and_the_profiles_that_also_claim_the_document(
    shaped: dict[str, object],
) -> None:
    assert shaped["outcome"] == "warnings" and shaped["acceptable"] is True
    assert (shaped["profile_key"], shaped["profile_version"]) == ("sample-layout", 2)
    assert shaped["also_claimed_by"] == ["other-layout"]
    assert shaped["counts"] == {"found": 6, "not_found": 2, "checks": 2, "tables": 1, "rows": 2}


def test_found_figures_are_text_amounts_with_their_page_and_matched_label(
    shaped: dict[str, object],
) -> None:
    found = {f["key"]: f for f in shaped["found"]}  # type: ignore[union-attr]
    assert (found["opening"]["kind"], found["opening"]["value"]) == ("money", "100000.00")
    assert (found["opening"]["page"], found["opening"]["label"]) == (1, "Opening balance")
    assert (found["period"]["kind"], found["period"]["value"]) == ("fy", "2026")
    assert (found["paid_on"]["kind"], found["paid_on"]["value"]) == ("date", "2026-07-15")
    assert (found["closing"]["state"], found["closing"]["page"]) == ("absent", 0)
    assert [(p["page"], p["value"]) for p in found["leave"]["parts"]] == [
        (1, "1000.00"),
        (2, "2000.00"),
    ]


def test_a_text_field_reports_that_it_was_found_and_none_of_its_wording(
    shaped: dict[str, object],
) -> None:
    found = {f["key"]: f for f in shaped["found"]}  # type: ignore[union-attr]
    assert found["employer"]["kind"] == "text" and found["employer"]["value"] is None
    assert found["employer"]["state"] == "found"


def test_not_found_fields_and_every_check_are_reported_with_their_residual_and_tolerance(
    shaped: dict[str, object],
) -> None:
    assert shaped["not_found"] == [
        {"key": "fees", "reason": "label_not_found", "required": False},
        {"key": "tax", "reason": "ambiguous", "required": True},
    ]
    checks = shaped["checks"]
    assert checks[0]["status"] == "agree" and checks[0]["residual"] is None  # type: ignore[index]
    assert (checks[1]["residual"], checks[1]["tolerance"], checks[1]["unit"]) == (  # type: ignore[index]
        -5,
        2,
        "minor",
    )


def test_table_rows_report_numbers_page_and_found_state_but_no_text_cell_content(
    shaped: dict[str, object],
) -> None:
    [table] = shaped["tables"]  # type: ignore[misc]
    assert (table["key"], table["status"], table["row_count"], table["partial_rows"]) == (
        "options",
        "read",
        2,
        1,
    )
    assert table["skipped_lines"] == 1 and table["crosses_page"] is False
    first, second = table["rows"]
    assert (first["index"], first["page"], second["page"]) == (0, 1, 2)
    cells = {c["key"]: c for c in first["cells"]}
    assert (cells["units"]["kind"], cells["units"]["value"]) == ("decimal", "1500.250000")
    assert (cells["weight"]["kind"], cells["weight"]["value"]) == ("percent", "62.5")
    assert (cells["value"]["kind"], cells["value"]["value"]) == ("money", "3100.06")
    # a mapped text column reports the vocabulary key chosen, never the printed wording
    assert (cells["kind"]["kind"], cells["kind"]["value"]) == ("label", "equity")
    # an unmapped text column reports that it was found, and nothing else
    assert cells["name"] == {
        "key": "name",
        "found": True,
        "kind": "text",
        "value": None,
        "reason": None,
    }
    missed = {c["key"]: c for c in second["cells"]}
    assert (missed["kind"]["found"], missed["kind"]["reason"]) == (False, "unmapped_label")
    assert missed["kind"]["value"] is None
    assert (missed["units"]["found"], missed["units"]["reason"]) == (False, "empty")


def test_a_planted_value_in_a_text_field_or_a_text_cell_is_nowhere_in_the_output(
    shaped: dict[str, object],
) -> None:
    dumped = json.dumps(shaped)
    assert PLANTED not in dumped
    assert "Mystery" not in dumped and "Shares" not in dumped  # a mapped wording either


def test_a_document_no_profile_claims_shapes_as_unrecognised_with_nothing_found() -> None:
    nothing = r.Reading(r.UNRECOGNISED, None, None, (), (), ())
    out = tools.test_out(nothing, PROFILE, [], acceptable=False)
    assert out["outcome"] == "unrecognised" and out["acceptable"] is False
    assert out["counts"] == {"found": 0, "not_found": 0, "checks": 0, "tables": 0, "rows": 0}
    assert out["found"] == [] and out["tables"] == [] and out["also_claimed_by"] == []
