"""The ``position.super_statement`` Fill target (ADR-0026 section 4, ADR-0034 sections 3, 5): what
the Super statement form can be filled with from a Reading.

Plain data, built here beside the form it describes. Position may not import Document intake
(ADR-0024 section 7), so ``main.py``, the composition root, turns this into a ``FillTarget`` and
registers it before the Document profiles that name it. A test pins these keys to the form's.

The row group's check is **owned here**, not by a profile: the tolerance is
``OPTION_TOLERANCE_MINOR``, passed in at declaration, so a profile (which an AI or a conversation
may write) cannot loosen it. This slice declares the target so a profile can read it; filling the
form from a Reading is a later slice.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import NamedTuple

from finance360.capabilities.position.link_kinds import STATEMENT_KEY as LINK_KIND
from finance360.capabilities.position.super_statements import (
    OPTION_TOLERANCE_MINOR,
    OUTFLOW_PARTS,
    evaluate_checks,
    outflow_parts_total,
)
from finance360.core.models.super_statement import AMOUNTS, UNITS_SCALE
from finance360.core.price import PRICE_SCALE

KEY = "position.super_statement"
TITLE = "Super statement"
#: A statement carries the financial year it covers, which a Reading is checked against.
HAS_PERIOD = True

#: ``(key, type)``: the period a Reading can give (the year it ends in) and every amount of the
#: form (the balance roll, the outflow breakdown, contributions received), all money.
FIELDS: tuple[tuple[str, str], ...] = (("period", "fy"), *((name, "money") for name in AMOUNTS))


class Column(NamedTuple):
    """A row group column, in the shape of the Document registry's ``TargetColumn``."""

    key: str
    type: str
    required: bool
    scale: int | None = None


class Check(NamedTuple):
    """A row check, in the shape of the Document registry's ``RowCheck``."""

    kind: str
    column: str
    tolerance: int
    unit: str
    per_row: bool = False
    field: str | None = None
    value: int | None = None


class RowGroup(NamedTuple):
    key: str
    title: str
    columns: tuple[Column, ...]
    checks: tuple[Check, ...]


#: The Investment options, a row group: the columns are those of ``OptionLineInput``.
ROW_GROUPS = (
    RowGroup(
        "options",
        "Investment options",
        (
            Column("name", "text", True),
            Column("units", "decimal", False, UNITS_SCALE),
            Column("unit_price", "decimal", False, PRICE_SCALE),
            Column("value", "money", True),
            # The fund's stated 1-year return for the option; can be negative (ADR-0040).
            Column("published_return", "signed_percent", False),
        ),
        # The lines add up to the closing balance, a cent allowed on each line (funds round).
        (Check("sum_to_field", "value", OPTION_TOLERANCE_MINOR, "minor", True, "closing"),),
    ),
)

_ROLL = ("opening", "contributions_in", "investment_returns", "withdrawals", "closing")
_OUTFLOWS = ("withdrawals", *OUTFLOW_PARTS)


def field_checks(
    amounts: Mapping[str, int], currency: str
) -> list[tuple[str, bool, str, tuple[str, ...]]]:
    """The form's own checks over the amounts a Reading found: the balance roll (when all five of
    its amounts are stated) and the outflow breakdown (withdrawals and a part stated).
    The same code the form runs on save (``evaluate_checks``), so a profile that would leave the
    form showing a warning says so when tested. Each is ``(name, agrees, message, fields)``."""
    named = {name: amounts.get(name) for name in AMOUNTS}
    by_name = {c.name: c for c in evaluate_checks(named, (), currency)}
    wanted: list[tuple[str, tuple[str, ...]]] = []
    if all(k in amounts for k in _ROLL):
        wanted.append(("roll", _ROLL))
    if "withdrawals" in amounts and outflow_parts_total(named) is not None:
        wanted.append(("outflows", ("withdrawals", *(k for k in OUTFLOW_PARTS if k in amounts))))
    return [(n, by_name[n].status == "ok", by_name[n].message, fields) for n, fields in wanted]


FIELD_CHECKS = field_checks

__all__ = [
    "FIELDS",
    "FIELD_CHECKS",
    "HAS_PERIOD",
    "KEY",
    "LINK_KIND",
    "ROW_GROUPS",
    "TITLE",
]
