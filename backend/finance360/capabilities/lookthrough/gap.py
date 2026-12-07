"""Concentration and the gap against a target allocation (ADR-0030 section 9). Pure: no I/O.

* **Top exposures:** the Dimension's label lines ranked by value, each judged against the
  concentration threshold in integers (``amount * PPM > threshold * analysed``), so a figure exactly
  on the threshold is not above it and no float decides.
* **Target:** typed by the owner, so it totals exactly 100%: no tolerance (the weight tolerance is
  for rounded published data). A zero or blank entry is no entry.
* **Gap, over the compared value:** the compared value is the sum of the label lines, the
  part of the analysed value that has an asset class. Target money is
  ``allocate(compared, target weights)``, and the gap is actual minus target per label, exactly in
  Money, so the gaps sum to zero. A label's share and its gap in points are of the compared value,
  so value with no profile does not pull every class below its target. The points are display
  only, rounded once from the exact figures. No profile, Not classified and Unallocated are listed
  with no target and their share of the analysed value, so the actual column still reconciles to
  the analysed total.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from finance360.capabilities.lookthrough.apportion import RolledLine
from finance360.core.errors import FieldError, ValidationError
from finance360.core.exposure import percent_string
from finance360.core.money import Money, allocate, round_div
from finance360.core.rate import PERCENT_PLACES, PPM, Rate, RateError

#: Above this share of the analysed value, one exposure is highlighted, unless the Household sets
#: its own (25%).
DEFAULT_CONCENTRATION_PPM = 250_000
#: How many exposures are listed, largest first.
TOP_EXPOSURES = 5


# --- Concentration --------------------------------------------------------------------------


@dataclass(frozen=True)
class Exposure:
    key: str
    name: str
    amount: Money
    #: Percent of the analysed value, two decimal places; display only.
    percent: str | None
    #: Strictly above the threshold, decided in integers.
    above: bool


def is_above(amount: Money, analysed: Money, threshold_ppm: int) -> bool:
    """``amount`` is a share of ``analysed`` strictly above ``threshold_ppm``, in integers."""
    return (
        analysed.amount_minor > 0
        and amount.amount_minor * PPM > threshold_ppm * analysed.amount_minor
    )


def top_exposures(
    lines: Sequence[RolledLine],
    analysed: Money,
    threshold_ppm: int,
    limit: int = TOP_EXPOSURES,
) -> tuple[Exposure, ...]:
    """The label lines (not No profile, Not classified or Unallocated) largest first, at most
    ``limit``; ties keep the vocabulary order. A line with no value is not an exposure."""
    labels = [
        x for x in lines if x.kind == "label" and x.key is not None and x.amount.amount_minor > 0
    ]
    ranked = sorted(labels, key=lambda x: -x.amount.amount_minor)  # stable: ties keep seed order
    return tuple(
        Exposure(
            x.key or "",
            x.name,
            x.amount,
            x.percent,
            is_above(x.amount, analysed, threshold_ppm),
        )
        for x in ranked[:limit]
    )


# --- The target -----------------------------------------------------------------------------


def parse_target(
    entries: Sequence[tuple[str, str]], known: Collection[str]
) -> tuple[tuple[str, int], ...]:
    """The typed ``(label_key, percent)`` entries as ``(label_key, ppm)``, in the order given.

    A blank or zero percent is no entry. An unknown or repeated label, a negative or too fine
    percent, or a set that does not total exactly 100% raises ``ValidationError``. An empty set is
    valid: it clears the target.
    """
    errors: list[FieldError] = []
    out: list[tuple[str, int]] = []
    seen: set[str] = set()
    for key, text in entries:
        field = f"weights.{key}"
        if key not in known:
            errors.append(FieldError(field, f"Unknown asset class {key!r}."))
            continue
        if key in seen:
            errors.append(FieldError(field, "Each asset class may appear once."))
            continue
        seen.add(key)
        if not text.strip():
            continue
        try:
            ppm = Rate.from_percent(text).ppm
        except (RateError, TypeError):
            errors.append(
                FieldError(
                    field, f"Enter a percentage with at most {PERCENT_PLACES} decimal places."
                )
            )
            continue
        if ppm < 0 or ppm > PPM:
            errors.append(FieldError(field, "Enter a percentage from 0 to 100."))
        elif ppm > 0:
            out.append((key, ppm))
    if errors:
        raise ValidationError(errors)
    total = sum(ppm for _, ppm in out)
    if out and total != PPM:
        difference = total - PPM
        side = "over" if difference > 0 else "short of"
        raise ValidationError(
            [
                FieldError(
                    "weights",
                    f"The target totals {percent_string(total)}%, "
                    f"{percent_string(abs(difference))}% {side} 100%. It must total exactly 100%.",
                )
            ]
        )
    return tuple(out)


# --- The gap --------------------------------------------------------------------------------


@dataclass(frozen=True)
class GapRow:
    kind: str
    key: str | None
    name: str
    actual: Money
    #: Two decimal places, display only: a label's share of the compared value; an explicit line's
    #: share of the analysed value.
    actual_percent: str | None
    #: ``None`` on an explicit line (No profile, Not classified, Unallocated): it has no target.
    target_ppm: int | None
    target: Money | None
    #: Actual minus target, exactly.
    gap: Money | None
    #: The gap in percentage points, two decimal places, signed; display only.
    gap_points: str | None


def points_text(actual: Money, analysed: Money, target_ppm: int) -> str | None:
    """Actual's share of ``analysed`` minus ``target_ppm``, in percentage points to two decimal
    places, rounded once from the exact fraction. ``None`` when nothing is analysed."""
    if analysed.amount_minor <= 0:
        return None
    # one hundredth of a point is 100 ppm
    hundredths = round_div(
        actual.amount_minor * PPM - target_ppm * analysed.amount_minor, analysed.amount_minor * 100
    )
    sign = "-" if hundredths < 0 else ""
    whole, frac = divmod(abs(hundredths), 100)
    return f"{sign}{whole}.{frac:02d}"


def compared_value(lines: Sequence[RolledLine], currency: str) -> Money:
    """The part of the analysed value that has an asset class: the sum of the label lines."""
    total = Money.zero(currency)
    for x in lines:
        if x.kind == "label":
            total = total + x.amount
    return total


def gap_rows(
    lines: Sequence[RolledLine],
    analysed: Money,
    target: Sequence[tuple[str, int]],
    labels: Sequence[tuple[str, str]],
) -> tuple[GapRow, ...]:
    """The actual mix against ``target``, per label in vocabulary order, then the explicit lines.

    A label with value or with a target is listed (no target means 0%). Labels are compared over
    the compared value (``compared_value``), not the analysed total. ``target`` must be non-empty
    and total 100%, and the compared value positive.
    """
    compared = compared_value(lines, analysed.currency)
    weights = dict(target)
    keys = list(weights)
    money: Mapping[int, Money] = allocate(compared, {i: weights[k] for i, k in enumerate(keys)})
    target_money = {k: money[i] for i, k in enumerate(keys)}
    actual = {x.key: x for x in lines if x.kind == "label" and x.key is not None}
    zero = Money.zero(analysed.currency)
    rows: list[GapRow] = []
    for key, name in labels:
        if key not in actual and key not in weights:
            continue
        got = actual[key].amount if key in actual else zero
        want = target_money.get(key, zero)
        ppm = weights.get(key, 0)
        rows.append(
            GapRow(
                "label",
                key,
                name,
                got,
                points_text(got, compared, 0),
                ppm,
                want,
                got - want,
                points_text(got, compared, ppm),
            )
        )
    rows.extend(
        GapRow(x.kind, x.key, x.name, x.amount, x.percent, None, None, None, None)
        for x in lines
        if x.kind != "label"
    )
    return tuple(rows)
