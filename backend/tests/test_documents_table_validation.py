"""Validating a table definition (ADR-0034 section 1) and a target's row groups (section 3).

The profile alone is checked on load (schema, then ``_check``); the rest at registration against the
Fill target. Every message names a key or path, never a value."""

from __future__ import annotations

import copy
import json
from collections.abc import Iterator
from dataclasses import fields as dataclass_fields
from pathlib import Path
from typing import Any

import pytest

from finance360.capabilities.documents import registry
from finance360.capabilities.documents.profile import Profile, ProfileError, load_profile, to_json
from finance360.capabilities.position import super_statement_fill_target as fill
from finance360.capabilities.position.super_statements import (
    OPTION_TOLERANCE_MINOR,
    OptionLineInput,
    SuperStatementInput,
)
from finance360.core.models.super_statement import UNITS_SCALE
from finance360.core.price import PRICE_SCALE
from support import register_super_statement_target

TARGET = "position.super_statement"
SAMPLE = (
    Path(__file__).resolve().parents[2]
    / "fixtures"
    / "sample_household"
    / "documents"
    / "super_statement_sample_profile.json"
)

BASE: dict[str, Any] = {
    "key": "sample-statement",
    "version": 1,
    "title": "Sample",
    "target": TARGET,
    "claim": ["Sample statement"],
    "sections": [{"key": "opts", "start": "Your options", "end": "Important"}],
    "fields": [{"key": "closing", "type": "money", "labels": ["Closing"], "pair": "same_row"}],
    "tables": [
        {
            "key": "options",
            "section": "opts",
            "end": ["Total investment"],
            "columns": [
                {"key": "name", "type": "text", "header": ["Investment option"]},
                {"key": "value", "type": "money", "header": ["Value"]},
            ],
        }
    ],
}


def variant(change: Any) -> dict[str, Any]:
    raw = copy.deepcopy(BASE)
    change(raw)
    return raw


@pytest.fixture(autouse=True)
def target() -> Iterator[None]:
    register_super_statement_target()
    yield
    registry.unregister_target(TARGET)


def test_a_valid_table_loads_and_registers() -> None:
    registry.register(load_profile(BASE))
    registry.unregister("sample-statement")


def test_the_sample_profile_in_the_fixture_loads_registers_and_round_trips() -> None:
    profile = load_profile(json.loads(SAMPLE.read_text(encoding="utf-8")))
    registry.register(profile)
    registry.unregister(profile.key)
    assert load_profile(to_json(profile)) == profile


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (
            lambda raw: raw["tables"][0]["columns"][0].update(type="float"),
            r"tables/0/columns/0/type: enum",
        ),
        (
            lambda raw: raw["tables"][0]["columns"].append(dict(raw["tables"][0]["columns"][0])),
            "repeats a column key",
        ),
        (
            lambda raw: raw["tables"][0]["columns"][1].update(header=["Value 1234567"]),
            "run of 6 or more digits",
        ),
        (
            lambda raw: raw["tables"][0].update(end=["Total 123456"]),
            "run of 6 or more digits",
        ),
        (lambda raw: raw.update(key="sample-1234567"), "run of 6 or more digits"),
        (lambda raw: raw.update(title="Statement 7654321"), "run of 6 or more digits"),
        (lambda raw: raw["tables"][0]["columns"][1].update(header=["--"]), "no letters or digits"),
        (
            lambda raw: (raw["tables"][0].pop("section"), raw["tables"][0].pop("end")),
            "neither a section nor an end",
        ),
        (lambda raw: raw["tables"][0].update(section="nowhere"), "names a section"),
        (lambda raw: raw["tables"].append(copy.deepcopy(raw["tables"][0])), "two tables"),
        (lambda raw: raw["tables"][0]["columns"][1].update(extra=1), "tables/0/columns/1"),
        (lambda raw: raw["tables"][0].update(columns=[]), "tables/0/columns: minItems"),
        (
            lambda raw: raw["tables"][0].update(
                columns=[{"key": f"c{i}", "type": "text", "header": [f"H{i}"]} for i in range(13)]
            ),
            "maxItems",
        ),
        (
            lambda raw: raw["tables"][0]["columns"][0].update(
                map=[{"text": "A", "to": "x"}, {"text": "a.", "to": "y"}]
            ),
            "maps one wording twice",
        ),
        (
            lambda raw: raw["tables"][0]["columns"][0].update(
                map=[{"text": "Fund 1234567", "to": "x"}]
            ),
            "run of 6 or more digits",
        ),
        (
            lambda raw: raw["tables"][0]["columns"][1].update(map=[{"text": "A", "to": "x"}]),
            "maps text, not a figure",
        ),
        (
            lambda raw: raw.update(
                sums=[{"total": "closing", "plus": ["closing"], "minus": ["no"]}]
            ),
            "'no', which is not a money field",
        ),
    ],
)
def test_an_invalid_table_definition_is_refused_with_a_clear_message(
    change: Any, message: str
) -> None:
    with pytest.raises(ProfileError, match=message):
        load_profile(variant(change))


def test_the_message_never_contains_the_wording_it_refused() -> None:
    raw = variant(lambda r: r["tables"][0]["columns"][1].update(header=["Secret 1234567"]))
    with pytest.raises(ProfileError) as caught:
        load_profile(raw)
    assert "Secret" not in str(caught.value) and "1234567" not in str(caught.value)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda raw: raw["tables"][0].update(key="elsewhere"), "no row group for"),
        (
            lambda raw: raw["tables"][0]["columns"].append(
                {"key": "surprise", "type": "money", "header": ["Surprise"]}
            ),
            "'surprise', which row group 'options' does not have",
        ),
        (
            lambda raw: raw["tables"][0]["columns"][1].update(type="percent"),
            "reads column 'value' as percent, but row group 'options' declares it as money",
        ),
        (
            lambda raw: raw["tables"][0].update(columns=raw["tables"][0]["columns"][:1]),
            "lacks column 'value'",
        ),
        (
            lambda raw: raw["tables"][0]["columns"][0].update(map=[{"text": "A", "to": "b"}]),
            "has a map, but the target gives it no vocabulary",
        ),
    ],
)
def test_a_table_the_target_does_not_take_is_refused_at_registration(
    change: Any, message: str
) -> None:
    profile = load_profile(variant(change))  # valid on its own
    with pytest.raises(ProfileError, match=message):
        registry.register(profile)


# --- a target's row groups -----

COLUMN = registry.TargetColumn
GROUP = registry.RowGroup


def invented(*groups: registry.RowGroup) -> registry.FillTarget:
    return registry.FillTarget(
        "test.invented_rows",
        "Invented",
        (registry.TargetField("total", "money"),),
        False,
        "tax_record",
        groups,
    )


@pytest.mark.parametrize(
    ("group", "message"),
    [
        (GROUP("g", "G", (COLUMN("a", "float"),)), "unknown type"),
        (GROUP("g", "G", (COLUMN("a", "text"), COLUMN("a", "money"))), "repeats a column key"),
        (GROUP("g", "G", (COLUMN("a", "money", vocabulary=(("k", "K"),)),)), "not text"),
        (GROUP("g", "G", (COLUMN("a", "decimal"),)), "has no scale"),
        (
            GROUP(
                "g",
                "G",
                (COLUMN("a", "money"),),
                (registry.RowCheck("sum_to_field", "zzz", 0, "minor", field="total"),),
            ),
            "missing column 'zzz'",
        ),
        (
            GROUP(
                "g",
                "G",
                (COLUMN("a", "money"),),
                (registry.RowCheck("sum_to_field", "a", 0, "minor", field="nope"),),
            ),
            "missing money field",
        ),
        (
            GROUP(
                "g",
                "G",
                (COLUMN("a", "text"),),
                (registry.RowCheck("sum_to_value", "a", 0, "ppm", value=1),),
            ),
            "cannot add up",
        ),
        (
            GROUP(
                "g",
                "G",
                (COLUMN("a", "percent"),),
                (registry.RowCheck("sum_to_value", "a", 0, "ppm"),),
            ),
            "no value",
        ),
    ],
)
def test_register_target_rejects_a_bad_row_group(group: registry.RowGroup, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        registry.register_target(invented(group))
    assert registry.get_target("test.invented_rows") is None


def test_register_target_rejects_a_repeated_group_key() -> None:
    g = GROUP("g", "G", (COLUMN("a", "text"),))
    with pytest.raises(ValueError, match="repeats a row group key"):
        registry.register_target(invented(g, g))


# --- the Super statement target is pinned to the form (ADR-0034 section 9) -----


def test_the_super_statement_target_matches_the_form() -> None:
    """Pinned to the form's own inputs, so a new statement figure cannot be forgotten here."""
    target = registry.get_target(fill.KEY)
    assert target is not None
    assert target.key == "position.super_statement"
    assert target.has_period is True and target.link_kind == "super_statement"
    form = {f.name for f in dataclass_fields(SuperStatementInput)}
    figures = form - {"period_start", "period_end", "options", "ticked_checks"}
    assert {f.key for f in target.fields} == {"period", *figures}
    assert {f.key for f in target.fields if f.type == "money"} == figures
    [group] = target.row_groups
    assert group.key == "options"
    option_inputs = {f.name for f in dataclass_fields(OptionLineInput)}
    assert {c.key for c in group.columns} == option_inputs
    by_key = {c.key: c for c in group.columns}
    assert by_key["name"].type == "text" and by_key["name"].required
    assert by_key["value"].type == "money" and by_key["value"].required
    assert (by_key["units"].type, by_key["units"].scale) == ("decimal", UNITS_SCALE)
    assert (by_key["unit_price"].type, by_key["unit_price"].scale) == ("decimal", PRICE_SCALE)
    assert not by_key["units"].required and not by_key["unit_price"].required


def test_the_options_check_is_the_forms_own_tolerance_passed_in() -> None:
    [group] = registry.get_target(fill.KEY).row_groups  # type: ignore[union-attr]
    [check] = group.checks
    assert (check.kind, check.column, check.field) == ("sum_to_field", "value", "closing")
    assert (check.tolerance, check.unit, check.per_row) == (OPTION_TOLERANCE_MINOR, "minor", True)


def test_the_sample_profile_only_names_fields_the_target_has() -> None:
    profile: Profile = load_profile(json.loads(SAMPLE.read_text(encoding="utf-8")))
    target = registry.get_target(fill.KEY)
    assert target is not None
    assert {f.key for f in profile.fields} <= {f.key for f in target.fields}
