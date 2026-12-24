"""Check: parse, range, sums that must agree, period, table rows (ADR-0024 section 4, ADR-0034).

Pure: what the matcher found and the profile in, a Reading out. Money is exact: a value is text
until ``parse_money`` makes it integer minor units, and a sum is integer addition with tolerance
zero. A value that does not parse is *not found*, never rounded or guessed. A sum whose part is
missing is skipped ("could not check"), never treated as zero.
"""

from __future__ import annotations

import re
from datetime import date

from finance360.capabilities.documents import reading as r
from finance360.capabilities.documents.amounts import (
    parse_decimal,
    parse_money,
    parse_percent,
    parse_signed_percent,
)
from finance360.capabilities.documents.matcher import Hit, Matches, Miss, RawRow, TableHit
from finance360.capabilities.documents.profile import (
    ColumnSpec,
    FieldSpec,
    Profile,
    TableSpec,
)
from finance360.capabilities.documents.target import FillTarget, RowCheck, RowGroup, TargetColumn
from finance360.capabilities.documents.text import normalise
from finance360.core.money import BASE_CURRENCY, Money

#: The longest text value taken (a short text fact such as a leave type).
TEXT_MAX = 80


_MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_YYYY = r"((?:19|20)\d{2})"
# A date as printed: 30/06/2026 (day first), 2026-06-30, or 30 Jun 2026 / 30 June 2026. Each is the
# pattern and the groups holding the year, the month and the day. ``parse_fy`` and ``parse_date``
# share this grammar (ADR-0034 section 2).
_DATES = (
    (re.compile(rf"\b(\d{{1,2}})[/.-](\d{{1,2}})[/.-]{_YYYY}\b"), (3, 2, 1)),
    (re.compile(rf"\b{_YYYY}-(\d{{2}})-(\d{{2}})\b"), (1, 2, 3)),
    (re.compile(rf"\b(\d{{1,2}})\s+([A-Za-z]{{3,9}})\.?\s+{_YYYY}\b"), (3, 2, 1)),
)
_SPAN = re.compile(r"\s*((?:19|20)\d{2})\s*[-/]\s*((?:19|20)?\d{2})\s*")


def _month(token: str) -> int | None:
    if token.isdigit():
        return int(token) if 1 <= int(token) <= 12 else None
    return _MONTHS.get(token[:3].lower())


def _last_date(text: str) -> tuple[int, int, int] | None:
    """The date in ``text`` that starts last, as (year, month, day), in any of the three forms. The
    month is checked (1 to 12); the day is not (``parse_date`` checks it)."""
    best: tuple[int, int, int, int] | None = None  # (position, year, month, day)
    for pattern, (year_group, month_group, day_group) in _DATES:
        for m in pattern.finditer(text):
            month = _month(m[month_group])
            if month is not None and (best is None or m.start() > best[0]):
                best = (m.start(), int(m[year_group]), month, int(m[day_group]))
    return None if best is None else best[1:]


def parse_date(text: str) -> date | None:
    """The last date in ``text`` as an exact calendar date, or ``None``: an impossible date, or a
    month with no day (``June 2026``), is not read."""
    found = _last_date(text)
    if found is None:
        return None
    try:
        return date(*found)
    except ValueError:
        return None


def parse_fy(text: str) -> int | None:
    """The financial year (the year it ends in) a period names, or ``None``.

    A range of dates is the year its *last* date falls in (1 July starts the next year), so a
    part-year statement is still for its year. ``2025-26`` and ``2025-2026`` are 2026.
    """
    last = _last_date(text)
    if last is not None:
        return last[0] + 1 if last[1] >= 7 else last[0]
    span = _SPAN.fullmatch(text)
    if span:
        first = int(span[1])
        last = int(span[2]) if len(span[2]) == 4 else first // 100 * 100 + int(span[2])
        return last if last == first + 1 else None
    return None


def _money_row(spec: FieldSpec, text: str) -> Money | str:
    """One row's amount, or the reason code it could not be taken."""
    money = parse_money(text)
    if money is None:
        return r.NOT_AN_AMOUNT
    if spec.printed_negative:  # the document prints it negative; the form holds it positive
        return -money if money.amount_minor <= 0 else r.NOT_NEGATIVE
    if money.amount_minor < 0 and not spec.negative_ok:
        return r.NEGATIVE
    return money


def _text_row(text: str) -> str:
    return " ".join(text.split())


def _value(spec: FieldSpec, hit: Hit) -> r.Found | str:
    """The Found for a hit, or the reason code it could not be taken."""
    if spec.repeats and spec.type in ("money", "text"):
        return _repeated(spec, hit)
    if spec.type == "money":
        money = _money_row(spec, hit.text)
        return r.Found(spec.key, money, hit.page, hit.label) if isinstance(money, Money) else money
    if spec.type == "fy":
        year = parse_fy(hit.text)
        return r.Found(spec.key, year, hit.page, hit.label) if year else r.NOT_A_YEAR
    if spec.type == "date":
        day = parse_date(hit.text)
        return r.Found(spec.key, day, hit.page, hit.label) if day else r.NOT_A_DATE
    text = _text_row(hit.text)
    if len(text) > TEXT_MAX:
        return r.TOO_LONG
    return r.Found(spec.key, text, hit.page, hit.label)


def _repeated(spec: FieldSpec, hit: Hit) -> r.Found | str:
    """A field that ``repeats``: money rows are added exactly, text rows are joined (each distinct
    value once). Every source row is kept as a Part for the trace. One bad row fails the figure."""
    rows = hit.rows or ((hit.text, hit.page),)
    parts: list[r.Part] = []
    if spec.type == "money":
        total = Money.zero(BASE_CURRENCY)
        for text, page in rows:
            money = _money_row(spec, text)
            if not isinstance(money, Money):
                return money
            total = total + money
            parts.append(r.Part(page, money))
        return r.Found(spec.key, total, hit.page, hit.label, parts=tuple(parts))
    values: list[str] = []
    for text, page in rows:
        value = _text_row(text)
        parts.append(r.Part(page, value))
        if value not in values:
            values.append(value)
    joined = "; ".join(values)
    if len(joined) > TEXT_MAX:
        return r.TOO_LONG
    return r.Found(spec.key, joined, hit.page, hit.label, parts=tuple(parts))


def _minor(item: r.Found) -> int:
    """The exact integer minor units of a money figure (a profile's sums name money fields)."""
    if not isinstance(item.value, Money):
        raise TypeError("A sum names a field that is not money.")
    return item.value.amount_minor


def _sum_checks(profile: Profile, found: dict[str, r.Found]) -> list[r.Check]:
    zeroable = {f.key for f in profile.fields if f.zero_in_sums}
    checks: list[r.Check] = []
    for rule in profile.sums:
        fields = (rule.total, *rule.plus, *rule.minus)
        parts = (*rule.plus, *rule.minus)
        # A part the document does not state counts as zero only where the profile says so for
        # that field; any other missing figure skips the check ("could not check"), never a guess.
        assumed = tuple(k for k in parts if k not in found and k in zeroable)
        missing = [k for k in fields if k not in found and k not in assumed]
        if missing:
            checks.append(
                r.Check("sum", r.SKIPPED, fields, f"Could not check: {missing[0]} missing.")
            )
            continue
        added = sum(_minor(found[k]) for k in rule.plus if k in found)
        taken = sum(_minor(found[k]) for k in rule.minus if k in found)
        agree = _minor(found[rule.total]) == added - taken
        checks.append(
            r.Check(
                "sum",
                r.AGREE if agree else r.DISAGREE,
                fields,
                "The parts add up to the total."
                if agree
                else "The parts do not add up to the total.",
                assumed,
            )
        )
    return checks


def _target_checks(target: FillTarget | None, found: dict[str, r.Found]) -> list[r.Check]:
    """The target's own field checks (the ones its form shows) over the money figures found. A check
    that does not apply (nothing stated to check) is not reported."""
    if target is None or target.field_checks is None:
        return []
    money = [f.value for f in found.values() if isinstance(f.value, Money)]
    amounts = {k: f.value.amount_minor for k, f in found.items() if isinstance(f.value, Money)}
    currency = money[0].currency if money else BASE_CURRENCY
    return [
        r.Check("target", r.AGREE if agrees else r.DISAGREE, fields, message)
        for _, agrees, message, fields in target.field_checks(amounts, currency)
    ]


def _period_check(
    profile: Profile, found: dict[str, r.Found], expected: int | None
) -> list[r.Check]:
    if expected is None:
        return []
    fields = tuple(f.key for f in profile.fields if f.type == "fy" and f.key in found)
    if not fields:
        return []
    same = all(found[k].value == expected for k in fields)
    return [
        r.Check(
            "period",
            r.AGREE if same else r.DISAGREE,
            fields,
            "The statement is for the form's financial year."
            if same
            else "The statement is for a different financial year from the form's.",
        )
    ]


# --- tables (ADR-0034 sections 2, 4, 5 and 6) -------------------------------------------------


def _cell(
    column: ColumnSpec, want: TargetColumn | None, raw_text: str, box: r.Box | None
) -> r.Cell:
    """One cell: found with its exact value, or not found with a reason code. Nothing is rounded,
    completed from a neighbour or guessed."""

    def missing(reason: str) -> r.Cell:
        return r.Cell(column.key, False, raw_text, None, reason, box)

    if not raw_text:
        return missing(r.EMPTY)
    if column.type == "money":
        money = parse_money(raw_text)
        if money is None:
            return missing(r.NOT_AN_AMOUNT)
        return (
            missing(r.NEGATIVE)
            if money.amount_minor < 0
            else r.Cell(column.key, True, raw_text, money, None, box)
        )
    if column.type == "decimal":
        scale = want.scale if want is not None else None
        decimal = parse_decimal(raw_text, scale)
        if isinstance(decimal, str):
            return missing(decimal)
        return r.Cell(column.key, True, raw_text, decimal, None, box)
    if column.type in ("percent", "signed_percent"):
        ppm = (parse_signed_percent if column.type == "signed_percent" else parse_percent)(raw_text)
        if isinstance(ppm, str):
            return missing(ppm)
        return r.Cell(column.key, True, raw_text, ppm, None, box)
    if len(raw_text) > TEXT_MAX:
        return missing(r.TOO_LONG)
    if column.map:  # the whole cell, normalised, exact: never fuzzy and never a prefix
        mapping = {normalise(text): to for text, to in column.map}
        to = mapping.get(normalise(raw_text))
        if to is None:
            return missing(r.UNMAPPED_LABEL)
        return r.Cell(column.key, True, raw_text, to, None, box)
    return r.Cell(column.key, True, raw_text, raw_text, None, box)


def _row(index: int, raw: RawRow, table: TableSpec, group: RowGroup | None) -> r.RowRead:
    wanted = {c.key: c for c in group.columns} if group is not None else {}
    cells = tuple(
        _cell(column, wanted.get(column.key), " ".join(c.text.split()), c.box)
        for column, c in zip(table.read_columns, raw.cells, strict=True)
    )
    return r.RowRead(index, raw.page, cells)


def _table_read(table: TableSpec, outcome: TableHit | Miss, group: RowGroup | None) -> r.TableRead:
    if isinstance(outcome, Miss):
        return r.TableRead(
            table.key, r.TABLE_NOT_FOUND, outcome.reason, table.required, (), 0, False
        )
    rows = tuple(_row(i, raw, table, group) for i, raw in enumerate(outcome.rows))
    return r.TableRead(
        table.key,
        r.TABLE_READ,
        None,
        table.required,
        rows,
        outcome.skipped_lines,
        outcome.crosses_page,
    )


def _column_sum(read: r.TableRead, column: str) -> int | None:
    """The exact sum of a money or percent column over every row read, or ``None`` if any row's
    cell is not found (the check is then skipped, never taken as zero)."""
    total = 0
    for row in read.rows:
        cell = next((c for c in row.cells if c.key == column), None)
        if cell is None or not cell.found:
            return None
        total += cell.value.amount_minor if isinstance(cell.value, Money) else int(cell.value)  # type: ignore[arg-type]
    return total


def _row_check(
    group: RowGroup, check: RowCheck, read: r.TableRead | None, found: dict[str, r.Found]
) -> r.Check:
    part = f"{group.key}.{check.column}"
    fields = (check.field, part) if check.kind == "sum_to_field" and check.field else (part,)

    def skipped(why: str) -> r.Check:
        return r.Check("rows", r.SKIPPED, fields, f"Could not check: {why}.")

    if read is None or read.status != r.TABLE_READ:
        return skipped("the table was not found")
    if read.crosses_page:
        return skipped("the table continues on the next page")
    total = _column_sum(read, check.column)
    if total is None:
        return skipped(f"a {check.column} cell was not read")
    if check.kind == "sum_to_field":
        item = found.get(check.field or "")
        if item is None or not isinstance(item.value, Money):
            return skipped(f"{check.field} missing")
        target = item.value.amount_minor
        subject = check.field
    else:
        target = check.value or 0
        subject = "the whole"
    tolerance = check.tolerance * (len(read.rows) if check.per_row else 1)
    residual = total - target
    agree = abs(residual) <= tolerance
    if not agree:
        message = f"The {check.column} column does not add up to {subject}."
    elif residual:
        message = f"The {check.column} column adds up to {subject} (within rounding)."
    else:
        message = f"The {check.column} column adds up to {subject}."
    return r.Check(
        "rows",
        r.AGREE if agree else r.DISAGREE,
        fields,
        message,
        residual=residual,
        tolerance=tolerance,
        unit=check.unit,
    )


def _row_checks(
    target: FillTarget | None, reads: dict[str, r.TableRead], found: dict[str, r.Found]
) -> list[r.Check]:
    if target is None:
        return []
    return [
        _row_check(group, check, reads.get(group.key), found)
        for group in target.row_groups
        if group.key in reads
        for check in group.checks
    ]


def _table_repair(reads: list[r.TableRead], target: FillTarget | None) -> bool:
    """A required table not found, or a required cell of the target not found. An unmapped label
    is left to type (a warning), not a repair."""
    required = {
        g.key: {c.key for c in g.columns if c.required}
        for g in (target.row_groups if target else ())
    }
    for read in reads:
        if read.required and read.status != r.TABLE_READ:
            return True
        for row in read.rows:
            for cell in row.cells:
                if (
                    not cell.found
                    and cell.reason != r.UNMAPPED_LABEL
                    and cell.key in required.get(read.key, ())
                ):
                    return True
    return False


def _tables_clean(reads: list[r.TableRead]) -> bool:
    return all(
        t.status == r.TABLE_READ and not t.crosses_page and not any(row.partial for row in t.rows)
        for t in reads
    )


def evaluate(
    profile: Profile,
    result: Matches,
    *,
    expected_fy: int | None = None,
    target: FillTarget | None = None,
) -> r.Reading:
    """The Reading for a document the profile claimed. ``target`` (the Fill target the profile
    names) supplies each row group's column scales, required cells and row checks; without it a
    table is read but not checked."""
    found: dict[str, r.Found] = {}
    not_found: list[r.NotFound] = []
    for spec in profile.fields:
        reason: str | None = None
        if spec.key in result.hits:
            outcome = _value(spec, result.hits[spec.key])
            if isinstance(outcome, r.Found):
                found[spec.key] = outcome
            else:
                reason = outcome
        else:
            reason = result.misses[spec.key].reason
            if reason == r.LABEL_NOT_FOUND and spec.absent_means_zero and spec.type == "money":
                found[spec.key] = r.Found(spec.key, Money.zero(BASE_CURRENCY), 0, "", how=r.ABSENT)
                reason = None
        if reason is not None:
            not_found.append(r.NotFound(spec.key, reason, spec.required))
    groups = {g.key: g for g in target.row_groups} if target is not None else {}
    reads = [
        _table_read(t, result.tables.get(t.key, Miss(r.HEADER_NOT_FOUND)), groups.get(t.key))
        for t in profile.tables
    ]
    checks = (
        _sum_checks(profile, found)
        + _period_check(profile, found, expected_fy)
        + _row_checks(target, {t.key: t for t in reads}, found)
        + _target_checks(target, found)
    )
    # A claimed layout with a required figure missing is ``needs_repair`` (loud), but the figures
    # that were read are still returned, so the person only copies the rest.
    repair = any(n.required for n in not_found) or _table_repair(reads, target)
    clean = not not_found and all(c.status == r.AGREE for c in checks) and _tables_clean(reads)
    return r.Reading(
        r.NEEDS_REPAIR if repair else r.OK if clean else r.WARNINGS,
        profile.key,
        profile.version,
        tuple(found[s.key] for s in profile.fields if s.key in found),
        tuple(not_found),
        tuple(checks),
        tuple(reads),
    )
