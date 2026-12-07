"""The Household target allocation, the concentration threshold and the gap. Thin: every rule
lives in ``capabilities.lookthrough`` (ADR-0030 section 9).

Weights and the threshold cross the API as exact percent strings (``"62.5"``), never as JSON
floats. Amounts are Money.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from finance360.api.household import ERRORS, ContextDep, SessionDep
from finance360.api.transactions import MoneyOut, money_out
from finance360.capabilities.lookthrough import gap, target
from finance360.core.exposure import ASSET_CLASS
from finance360.core.rate import Rate

router = APIRouter(prefix="/api", tags=["look-through"])


class TargetWeightOut(BaseModel):
    label_key: str
    percent: str = Field(description="Exact percent string, e.g. 62.5.")


class ThresholdOut(BaseModel):
    percent: str = Field(
        description="The share of the analysed value above which one exposure is highlighted."
    )
    is_default: bool = Field(description="The Household has not set its own: this is the default.")


class TargetAllocationOut(BaseModel):
    dimension_key: str
    weights: list[TargetWeightOut] = Field(
        description="The target, in the Dimension's order; empty when none is set."
    )
    threshold: ThresholdOut


class TargetWeightIn(BaseModel):
    label_key: str
    percent: str = Field(
        default="", description="Percent, at most 4 decimal places; blank is none."
    )


class TargetAllocationIn(BaseModel):
    weights: list[TargetWeightIn] = Field(
        description="The whole target. It must total exactly 100%; an empty set clears it."
    )


class ThresholdIn(BaseModel):
    percent: str = Field(
        default="", description="Percent above 0 and up to 100; blank resets to the default."
    )


def _threshold_out(t: target.Threshold) -> ThresholdOut:
    return ThresholdOut(percent=Rate(t.ppm).to_percent(), is_default=t.is_default)


def _target_out(session: SessionDep) -> TargetAllocationOut:
    return TargetAllocationOut(
        dimension_key=ASSET_CLASS,
        weights=[
            TargetWeightOut(label_key=k, percent=Rate(ppm).to_percent())
            for k, ppm in target.get_target(session)
        ],
        threshold=_threshold_out(target.concentration_threshold(session)),
    )


@router.get(
    "/target-allocation",
    response_model=TargetAllocationOut,
    operation_id="getTargetAllocation",
)
def get_target_allocation(session: SessionDep) -> TargetAllocationOut:
    """The Household's target allocation by asset class (empty when none is set) and its
    concentration threshold."""
    return _target_out(session)


@router.put(
    "/target-allocation",
    response_model=TargetAllocationOut,
    operation_id="setTargetAllocation",
    responses=ERRORS,  # type: ignore[arg-type]
)
def set_target_allocation(
    body: TargetAllocationIn, session: SessionDep, ctx: ContextDep
) -> TargetAllocationOut:
    """Replace the target as a whole, audited. It must total exactly 100% (no tolerance: it is
    typed, not published); a blank or zero entry is none, and an empty set clears the target."""
    target.set_target(session, ctx, [(w.label_key, w.percent) for w in body.weights])
    return _target_out(session)


@router.put(
    "/concentration-threshold",
    response_model=ThresholdOut,
    operation_id="setConcentrationThreshold",
    responses=ERRORS,  # type: ignore[arg-type]
)
def set_concentration_threshold(
    body: ThresholdIn, session: SessionDep, ctx: ContextDep
) -> ThresholdOut:
    """Set the share above which one exposure is highlighted; blank resets it to the default."""
    return _threshold_out(target.set_concentration_threshold(session, ctx, body.percent))


class GapRowOut(BaseModel):
    kind: Literal["label", "no_profile", "not_classified", "unallocated"]
    key: str | None
    name: str
    actual: MoneyOut
    actual_percent: str | None = Field(
        description="Two decimal places, display only: an asset class's share of the compared "
        "value; an explicit line's share of the analysed value."
    )
    target_percent: str | None = Field(description="Null on a line that has no target.")
    target: MoneyOut | None
    gap: MoneyOut | None = Field(description="Actual minus target, exactly.")
    gap_points: str | None = Field(
        description="The gap in percentage points, signed, two decimal places; display only."
    )


class GapOut(BaseModel):
    as_at: date
    target_set: bool = Field(description="False: nothing else is shown.")
    analysed: MoneyOut = Field(
        description="The analysed value; the explicit lines are shares of it."
    )
    compared: MoneyOut = Field(
        description="The part of the analysed value with an asset class. The actual mix and the "
        "target are shares of it, so value with no profile does not pull every class below target."
    )
    left_out_percent: str | None = Field(
        description="The analysed value not compared (no profile, not classified, unallocated), as "
        "a percent of the analysed value, two decimal places; null when nothing is analysed."
    )
    rows: list[GapRowOut] = Field(
        description="Each asset class with value or a target, then the explicit lines (No profile, "
        "Not classified, Unallocated), which have no target. Empty when no target is set or "
        "nothing is analysed."
    )


@router.get(
    "/look-through/gap",
    response_model=GapOut,
    operation_id="getTargetGap",
    responses=ERRORS,  # type: ignore[arg-type]
)
def get_target_gap(request: Request, session: SessionDep, on: date | None = None) -> GapOut:
    """The Household's asset-class mix on a date against its target: actual minus target per asset
    class, in percentage points and in Money, exactly. With no target the view says so and holds
    nothing else. ``on`` defaults as the roll-up's does."""
    view = target.gap_view(session, on, request.app.state.settings.price_stale_days)
    return GapOut(
        as_at=view.on,
        target_set=view.target_set,
        analysed=money_out(view.analysed),  # type: ignore[arg-type]
        compared=money_out(view.compared),  # type: ignore[arg-type]
        left_out_percent=gap.points_text(view.analysed - view.compared, view.analysed, 0),
        rows=[_row(r) for r in view.rows],
    )


def _row(r: gap.GapRow) -> GapRowOut:
    return GapRowOut(
        kind=r.kind,  # type: ignore[arg-type]
        key=r.key,
        name=r.name,
        actual=money_out(r.actual),  # type: ignore[arg-type]
        actual_percent=r.actual_percent,
        target_percent=None if r.target_ppm is None else Rate(r.target_ppm).to_percent(),
        target=money_out(r.target) if r.target is not None else None,
        gap=money_out(r.gap) if r.gap is not None else None,
        gap_points=r.gap_points,
    )
