"""A Fill target as plain data: the form's fields and the row groups it takes (ADR-0026 section 4,
ADR-0034 section 3).

Pure, so the matcher's ``checks`` can read a target's column scales, required cells and row checks
without reaching the registry. The registry (``registry``) holds the registered targets and
validates them; the capability that owns a form declares the data and ``main.py`` registers it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class TargetField:
    key: str
    #: One of ``profile.TYPES``: ``money``, ``fy`` or ``text``.
    type: str


@dataclass(frozen=True)
class TargetColumn:
    key: str
    #: One of ``profile.COLUMN_TYPES``.
    type: str
    required: bool = False
    #: A ``decimal`` column's most decimal places (a cell with more is ``too_precise``).
    scale: int | None = None
    #: ``((key, name), ...)``: the closed set a text column's wording is mapped onto.
    vocabulary: tuple[tuple[str, str], ...] | None = None


@dataclass(frozen=True)
class RowCheck:
    """A check the **target** owns over a row group's column (ADR-0034 section 5). Its tolerance is
    the domain's named constant, passed in at declaration: the matcher holds none and a profile
    cannot loosen one."""

    #: ``sum_to_field`` (the column's sum equals a found field) or ``sum_to_value`` (a constant).
    kind: str
    column: str
    tolerance: int
    #: ``minor`` (money minor units) or ``ppm`` (parts per million): what the integers are in.
    unit: str
    #: The tolerance is allowed once per row read (rounding on each line), not once overall.
    per_row: bool = False
    field: str | None = None  # for ``sum_to_field``: the target field the sum is compared with
    value: int | None = None  # for ``sum_to_value``: the constant, in ``unit``


@dataclass(frozen=True)
class RowGroup:
    """The repeated rows a form takes: a profile's table of the same ``key`` fills it."""

    key: str
    title: str
    columns: tuple[TargetColumn, ...]
    checks: tuple[RowCheck, ...] = ()


#: What a target's field checks return, one per check that applies: ``(name, agrees, message,
#: fields)``. A plain tuple, so the owning Capability needs no import from here.
FieldCheckResult = tuple[str, bool, str, tuple[str, ...]]
#: ``(found amounts in minor units by field key, currency) -> results``: the checks the form itself
#: shows over its amounts (a Super statement's roll and outflow breakdown), run on a Reading.
FieldChecks = Callable[[Mapping[str, int], str], Sequence[FieldCheckResult]]


@dataclass(frozen=True)
class FillTarget:
    #: Such as ``tax.income_statement``: what a profile's ``target`` names.
    key: str
    title: str
    fields: tuple[TargetField, ...]
    #: Whether the form has a period (a financial year) that a Reading is checked against.
    has_period: bool
    #: The Link kind (``library`` registry key) the saved record gets its document under.
    link_kind: str
    #: The repeated rows the form takes (a Super statement's Investment options).
    row_groups: tuple[RowGroup, ...] = ()
    #: The form's own checks over its amounts, so a Reading is judged as the form will judge it.
    #: Owned by the target like a row check: a profile cannot loosen or skip one.
    field_checks: FieldChecks | None = None
