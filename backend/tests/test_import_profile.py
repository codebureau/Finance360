"""The Import profile schema, loader and real-data guard, and the Import target registry (ADR-0036
sections 1 and 2): unit tests, no database."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from finance360.capabilities.imports import profile_registry, targets
from finance360.capabilities.imports.profile import ProfileError, load_profile, norm
from finance360.plugins.importers.column_file import SHIPPED_PROFILES

GOOD: dict[str, Any] = {
    "key": "t_profile",
    "version": 1,
    "title": "Test profile",
    "target": "super_transactions",
    "recognise": {"header": ["Date", "Description", "Type", "Amount"]},
    "currency": "AUD",
    "columns": {
        "date": {"header": "Date", "formats": ["YYYY-MM-DD"]},
        "type": {"header": "Type"},
        "amount": {"signed": {"header": "Amount"}},
        "description": {"header": "Description", "skip": True},
    },
    "types": {"Contribution": "concessional_contribution"},
}


def _raw(**changes: Any) -> dict[str, Any]:
    raw = copy.deepcopy(GOOD)
    for path, value in changes.items():
        node = raw
        *parents, last = path.split("__")
        for part in parents:
            node = node[part]
        if value is None:
            node.pop(last, None)
        else:
            node[last] = value
    return raw


def test_a_valid_profile_loads_into_its_parts() -> None:
    profile = load_profile(_raw())
    assert (profile.key, profile.version, profile.target) == ("t_profile", 1, "super_transactions")
    assert profile.amount.signed == "Amount" and profile.amount.debit is None
    assert profile.kind_of("  CONTRIBUTION ") == "concessional_contribution"
    assert profile.kind_of("Other") is None
    assert profile.headers() == ("Date", "Type", "Amount", "Description")


def test_the_shipped_profiles_load_and_each_names_a_real_target() -> None:
    assert {p.key for p in SHIPPED_PROFILES} == {
        "example_super_transactions",
        "example_super_activity",
    }
    for p in SHIPPED_PROFILES:
        assert targets.get(p.target) is not None
        assert {k for _, k in p.types} <= set(targets.get(p.target).kind_names())  # type: ignore[union-attr]


@pytest.mark.parametrize(
    "changes",
    [
        {"version": 0},
        {"key": "Bad Key"},
        {"currency": "aud"},
        {"extra": 1},
        {"recognise": {"header": []}},
        {"types": {}},
        {"columns__date": {"header": "Date", "formats": ["MM/DD/YYYY"]}},  # month first: not listed
        {"columns__date": {"header": "Date", "formats": []}},
        {"columns__amount": {"signed": {"header": "Amount"}, "symbol": "USD"}},
        {"columns__amount": {"signed": {"header": "Amount"}, "debit_credit": {}}},  # not one layout
        {"columns__amount": {"symbol": "$"}},  # neither layout
        {"skip": {"regex": ".*"}},
        {"columns__date": None},
    ],
)
def test_the_schema_is_closed_and_refuses_anything_it_does_not_list(
    changes: dict[str, Any],
) -> None:
    with pytest.raises(ProfileError, match="not valid"):
        load_profile(_raw(**changes))


def test_the_message_names_a_path_never_the_text() -> None:
    bad = _raw(columns__date={"header": "Invented Secret Header", "formats": ["MM/DD/YYYY"]})
    with pytest.raises(ProfileError) as caught:
        load_profile(bad)
    assert "Invented Secret Header" not in str(caught.value)
    assert "columns/date/formats" in str(caught.value)


@pytest.mark.parametrize(
    "changes",
    [
        {"types": {"Contribution 123456": "concessional_contribution"}},
        {"types": {"Ref 123 456 789": "concessional_contribution"}},
        {"types": {"Ref 123-456-789": "concessional_contribution"}},
        {"skip": {"types": ["Ref 1234 5678 9"]}},
        {"title": "Ref 123456 export"},  # the title and key are shown in Settings (#154)
        {"key": "acct_123456"},
        {
            "recognise": {"header": ["Date", "Description", "Type", "Amount", "Acct 12345678901"]},
        },
        {
            "columns__description": {"header": "Description 123456", "skip": True},
            "recognise": {"header": ["Date", "Description 123456", "Type", "Amount"]},
        },
    ],
)
def test_the_real_data_guard_refuses_a_run_of_digits_in_any_wording(
    changes: dict[str, Any],
) -> None:
    with pytest.raises(ProfileError, match="holds no values"):
        load_profile(_raw(**changes))


def test_a_date_shaped_header_is_not_mistaken_for_an_identifier() -> None:
    raw = _raw(
        columns__date={"header": "Date 31/12/2025", "formats": ["YYYY-MM-DD"]},
        recognise={"header": ["Date 31/12/2025", "Description", "Type", "Amount"]},
    )
    assert load_profile(raw).date.header == "Date 31/12/2025"


def test_a_recognise_header_must_list_every_column_the_profile_reads() -> None:
    with pytest.raises(ProfileError, match="does not list"):
        load_profile(_raw(recognise={"header": ["Date", "Type"]}))


def test_an_unknown_target_or_currency_is_refused() -> None:
    with pytest.raises(ProfileError, match="unknown target"):
        load_profile(_raw(target="no_such_target"))
    with pytest.raises(ProfileError, match="currency"):
        load_profile(_raw(currency="XXX"))


def test_a_type_may_map_only_to_a_kind_the_target_has() -> None:
    with pytest.raises(ProfileError, match="does not have"):
        load_profile(_raw(types={"Contribution": "deposit"}))  # a cash kind, but not this target's


def test_a_target_that_never_stores_a_description_makes_skip_the_only_legal_setting() -> None:
    with pytest.raises(ProfileError, match="never stores"):
        load_profile(_raw(columns__description={"header": "Description"}))
    with pytest.raises(ProfileError, match="never stores"):
        load_profile(_raw(columns__description={"header": "Description", "skip": False}))


def test_wording_is_unique_after_trimming_and_case_folding() -> None:
    with pytest.raises(ProfileError, match="twice"):
        load_profile(
            _raw(types={"Contribution": "fee", " contribution": "concessional_contribution"})
        )
    with pytest.raises(ProfileError, match="both maps and skips"):
        load_profile(_raw(skip={"types": ["CONTRIBUTION"]}))


def test_one_header_cannot_be_two_columns() -> None:
    with pytest.raises(ProfileError, match="one header as two columns"):
        load_profile(
            _raw(
                columns__type={"header": "amount"},
                recognise={"header": ["Date", "Description", "Amount"]},
            )
        )


def test_negate_belongs_to_a_signed_column_only() -> None:
    raw = _raw(
        columns__amount={
            "debit_credit": {"debit": {"header": "Out"}, "credit": {"header": "In"}},
            "negate": True,
        },
        recognise={"header": ["Date", "Description", "Type", "Out", "In"]},
    )
    with pytest.raises(ProfileError, match="negates"):
        load_profile(raw)


def test_norm_trims_folds_case_and_collapses_spaces_only() -> None:
    assert norm("  Date   Of  Birth ") == "date of birth"
    assert norm("Date-Of") != norm("Date Of")  # punctuation matters in a column header


# --- the target registry -------------------------------------------------------------------


def test_super_transactions_is_a_cash_target_that_is_not_a_balance_and_keeps_no_description() -> (
    None
):
    target = targets.get("super_transactions")
    assert target is not None
    assert (target.stream, target.balance_source, target.keeps_description) == (
        "cash",
        False,
        False,
    )
    assert target.account_categories == ("superannuation",)
    assert target.expected_sign("division_293_release") == targets.NEGATIVE
    assert target.expected_sign("concessional_contribution") == targets.POSITIVE
    assert target.expected_sign("deposit") is None
    assert targets.get("nothing") is None


def test_the_new_kinds_are_cash_stream_kinds_everywhere_they_are_declared() -> None:
    from finance360.capabilities.imports import importer
    from finance360.core import transaction as core_transaction
    from finance360.core.models import transaction as model

    for kind in targets.SUPER_TRANSACTIONS.kind_names():
        assert kind in importer.CASH_KINDS
        assert kind in core_transaction.CASH_KINDS
        assert kind in model._CASH_KINDS  # noqa: SLF001 - the model spells them out (see its note)
    assert importer.CASH_KINDS == core_transaction.CASH_KINDS == model._CASH_KINDS  # noqa: SLF001


def test_the_registry_serves_the_active_profiles_by_key() -> None:
    for profile in SHIPPED_PROFILES:
        profile_registry.register(profile)
        profile_registry.register(profile)  # the same profile again is harmless
    assert profile_registry.get("example_super_transactions") in SHIPPED_PROFILES
    assert {p.key for p in profile_registry.active()} >= {p.key for p in SHIPPED_PROFILES}
    other = load_profile(_raw(key="example_super_transactions", version=2))
    with pytest.raises(ValueError, match="already registered"):
        profile_registry.register(other)
