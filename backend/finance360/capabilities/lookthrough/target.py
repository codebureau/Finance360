"""The Household target allocation, the concentration threshold and the gap (ADR-0030 section 9).

The target is one current set for the Household, replaced as a whole in one audited write (the
audit trail is its history). Only the asset class Dimension is accepted in M4. The threshold is a
nullable Household column: null shows the labelled default. The arithmetic is ``gap.py``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from finance360.capabilities.household.service import get_household
from finance360.capabilities.lookthrough import gap, rollup
from finance360.capabilities.reference import exposure_profiles
from finance360.core import audit
from finance360.core.audit import AuditContext
from finance360.core.derived import DEFAULT_STALE_DAYS
from finance360.core.errors import FieldError, ValidationError
from finance360.core.exposure import ASSET_CLASS
from finance360.core.models.exposure import TargetAllocation
from finance360.core.models.household import HOUSEHOLD_ID
from finance360.core.money import Money
from finance360.core.rate import PERCENT_PLACES, PPM, Rate, RateError

FIXTURE_FILENAME = "household.json"
FIXTURE_CONTEXT = AuditContext("system", "fixture", "fixture")


def get_target(session: Session, dimension: str = ASSET_CLASS) -> tuple[tuple[str, int], ...]:
    """The target's ``(label_key, ppm)`` in the Dimension's seed order; empty when none is set."""
    rows = {
        r.label_key: r.weight_ppm
        for r in session.scalars(
            select(TargetAllocation).where(TargetAllocation.dimension_key == dimension)
        )
    }
    return tuple(
        (k, rows[k]) for k in exposure_profiles.label_order(session, dimension) if k in rows
    )


def _percents(target: tuple[tuple[str, int], ...]) -> dict[str, str]:
    return {k: Rate(ppm).to_percent() for k, ppm in target}


def set_target(
    session: Session,
    context: AuditContext,
    entries: list[tuple[str, str]],
    dimension: str = ASSET_CLASS,
) -> tuple[tuple[str, int], ...]:
    """Replace the target by ``entries`` (``(label_key, percent)``): all or nothing, audited.

    The set must total exactly 100% (no tolerance: it is the owner's own intent). An empty set (or
    all blank) clears the target. Only the asset class Dimension is accepted.
    """
    if dimension != ASSET_CLASS:
        raise ValidationError(
            [FieldError("dimension", "A target allocation is for asset classes only, for now.")]
        )
    known = set(exposure_profiles.label_order(session, dimension))
    new = gap.parse_target(entries, known)
    before = get_target(session, dimension)
    ordered = tuple(
        (k, ppm)
        for k in exposure_profiles.label_order(session, dimension)
        for kk, ppm in new
        if kk == k
    )
    if ordered == before:
        return before
    session.execute(delete(TargetAllocation).where(TargetAllocation.dimension_key == dimension))
    session.add_all(
        TargetAllocation(dimension_key=dimension, label_key=k, weight_ppm=p) for k, p in ordered
    )
    session.flush()
    if not ordered:
        summary, action = "Cleared the target allocation", "delete"
    elif not before:
        summary, action = "Set the target allocation", "create"
    else:
        summary, action = "Changed the target allocation", "update"
    audit.record(
        session,
        context,
        entity_type="target_allocation",
        entity_id=HOUSEHOLD_ID,
        action=action,
        before={"dimension": dimension, "percent": _percents(before)},
        after={"dimension": dimension, "percent": _percents(ordered)},
        summary=summary,
    )
    return ordered


@dataclass(frozen=True)
class Threshold:
    ppm: int
    #: No Household setting: ``ppm`` is the default.
    is_default: bool


def concentration_threshold(session: Session) -> Threshold:
    stored = get_household(session).concentration_threshold_ppm
    if stored is None:
        return Threshold(gap.DEFAULT_CONCENTRATION_PPM, True)
    return Threshold(stored, False)


def set_concentration_threshold(
    session: Session, context: AuditContext, percent: str | None
) -> Threshold:
    """Set the share above which an exposure is highlighted; blank or ``None`` resets it to the
    default. At most 4 decimal places of percent, above 0% and at most 100%. Audited."""
    ppm: int | None = None
    if percent is not None and percent.strip():
        try:
            ppm = Rate.from_percent(percent).ppm
        except (RateError, TypeError):
            raise ValidationError(
                [
                    FieldError(
                        "percent",
                        f"Enter a percentage with at most {PERCENT_PLACES} decimal places.",
                    )
                ]
            ) from None
        if not 0 < ppm <= PPM:
            raise ValidationError(
                [FieldError("percent", "Enter a percentage above 0 and up to 100.")]
            )
    household = get_household(session)
    before = household.concentration_threshold_ppm
    if before != ppm:
        household.concentration_threshold_ppm = ppm
        session.flush()

        def shown(value: int | None) -> str:
            return "the default" if value is None else f"{Rate(value).to_percent()}%"

        audit.record(
            session,
            context,
            entity_type="household",
            entity_id=household.id,
            action="update",
            before={"concentration_threshold_ppm": before},
            after={"concentration_threshold_ppm": ppm},
            summary=f"Changed the concentration threshold from {shown(before)} to {shown(ppm)}",
        )
    return concentration_threshold(session)


@dataclass(frozen=True)
class GapView:
    on: date
    #: Nothing is set: the view says so and shows nothing else.
    target_set: bool
    #: The analysed value; the explicit lines are shares of it.
    analysed: Money
    #: The part of it with an asset class: the actual mix and the target are shares of this.
    compared: Money
    rows: tuple[gap.GapRow, ...]


def gap_view(
    session: Session, on: date | None = None, stale_days: int = DEFAULT_STALE_DAYS
) -> GapView:
    """The Household's actual asset-class mix against its target, on a date."""
    found = rollup.exposure_rollup(session, on, ASSET_CLASS, stale_days)
    household = found.rollup.household
    target = get_target(session)
    compared = gap.compared_value(household.lines, household.analysed.currency)
    if not target or compared.amount_minor <= 0:
        return GapView(found.on, bool(target), household.analysed, compared, ())
    labels = [
        (label.key, label.name)
        for d in exposure_profiles.vocabulary(session)
        if d.key == ASSET_CLASS
        for label in d.labels
    ]
    return GapView(
        found.on,
        True,
        household.analysed,
        compared,
        gap.gap_rows(household.lines, household.analysed, target, labels),
    )


def load_fixture_target(session: Session, data_dir: Path) -> int:
    """Set the fixture's target allocation through the service, once, while none is set.

    Reads ``target_allocation`` from ``<data_dir>/household.json``: ``{asset class key: percent}``.
    """
    path = data_dir / FIXTURE_FILENAME
    if not path.is_file() or get_target(session):
        return 0
    given = json.loads(path.read_text(encoding="utf-8")).get("target_allocation", {})
    if not given:
        return 0
    return len(set_target(session, FIXTURE_CONTEXT, list(given.items())))
