"""The super returns view of one Account (ADR-0040). Thin: every rule lives in
``capabilities.position.super_returns`` and ``capabilities.projection.super_returns``.

Rates cross the API as parts per million (``ppm``, an integer) with the same figure as a canonical
percent string; amounts as plain decimal strings in the Account's currency. Never a JSON float.
A figure that cannot be worked out is ``null`` with a ``reason`` code the screen puts in words.
Nothing is stored: the view is calculated on request.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from finance360.api.household import ERRORS, SessionDep
from finance360.capabilities.position import super_returns as own
from finance360.capabilities.projection import returns as asset_returns
from finance360.capabilities.projection import super_returns as service
from finance360.core.exposure import percent_string
from finance360.core.money import Money, format_amount, round_div
from finance360.core.rate import PPM, Rate

router = APIRouter(prefix="/api", tags=["super-returns"])


class ReturnOut(BaseModel):
    ppm: int | None = Field(description="Parts per million of 1 (65000 is 6.5%); null if none.")
    percent: str | None = Field(description='The same as a percent string, e.g. "6.5".')
    reason: Literal["no_opening", "denominator_not_positive", "out_of_range"] | None = Field(
        description="Why there is no figure: a code, not prose. Null when there is one."
    )


class OwnReturnInputsOut(BaseModel):
    opening: str
    contributions_in: str
    withdrawals: str
    investment_returns: str


class OptionMixReturnOut(BaseModel):
    ppm: int | None = Field(description="Parts per million of 1; null if none.")
    percent: str | None
    reason: Literal["no_options", "no_option_value", "incomplete"] | None = Field(
        description="Why there is no figure: a code, not prose. Null when there is one."
    )
    missing: list[str] = Field(
        description="When incomplete: the valued options with no Published return."
    )


class OptionMixLineOut(BaseModel):
    name: str
    value: str = Field(description="Stated year-end value, a decimal string in the currency.")
    published_return: ReturnOut | None = Field(
        description="The fund's stated 1-year return; null when not stated (not zero)."
    )
    weight_ppm: int | None = Field(
        description="Share of the option lines' value in ppm; null for a line with no value."
    )


class ReturnGapOut(BaseModel):
    ppm: int | None = Field(description="Own return minus Option-mix return; null unless both.")
    percent: str | None
    flagged: bool = Field(description="True only when the gap is strictly beyond the tolerance.")
    tolerance_ppm: int
    causes: list[str] = Field(description="The usual causes of a flagged gap.")


class YearReturnOut(BaseModel):
    financial_year: int = Field(description="The year the financial year ends in, e.g. 2026.")
    statement_id: int = Field(description="The Super statement the four inputs came from.")
    period_start: date
    period_end: date
    currency: str
    inputs: OwnReturnInputsOut
    own_return: ReturnOut
    option_mix_return: OptionMixReturnOut
    options: list[OptionMixLineOut]
    gap: ReturnGapOut


class ClassUsedOut(BaseModel):
    asset_class: str
    name: str
    amount: str = Field(description="Decimal string in the Base currency.")
    weight_ppm: int
    rate_percent: str
    layer: Literal["scenario", "household"] = Field(description="Which layer stated the return.")


class FallbackUsedOut(BaseModel):
    reason: Literal["no_profile", "not_classified", "unallocated", "not_analysed", "no_return"]
    reason_text: str
    account: str
    detail: str | None
    amount: str = Field(description="Decimal string in the Base currency.")


class ProfileUsedOut(BaseModel):
    account: str
    instrument: str
    as_at: date
    dated_after: bool
    band: str | None


class PlanReturnOut(BaseModel):
    status: Literal["ok", "no_statement", "no_likely_scenario", "assumptions_missing"]
    rate: ReturnOut | None = Field(description="Null unless status is ok.")
    basis: Literal["category", "asset_class"] | None
    basis_layer: str | None = Field(description="scenario, household or default.")
    scenario_name: str | None
    category_rate_percent: str | None = Field(
        description="The superannuation Category's return in that Scenario."
    )
    as_at: date | None = Field(description="The Super statement date the mix was read on.")
    classes: list[ClassUsedOut]
    fallback: list[FallbackUsedOut]
    fallback_weight_ppm: int
    profiles: list[ProfileUsedOut]
    problems: list[str] = Field(description="What the Assumptions lack, when assumptions_missing.")


class SuperReturnsOut(BaseModel):
    account_id: int
    account_name: str
    years: list[YearReturnOut] = Field(description="Newest financial year first.")
    plan_return: PlanReturnOut = Field(
        description="One figure for the Account (the Likely Scenario, today), not one per year."
    )


def _rate(rate: Rate | None, reason: own.OwnReturnReason | None = None) -> ReturnOut:
    return ReturnOut(
        ppm=None if rate is None else rate.ppm,
        percent=None if rate is None else rate.to_percent(),
        reason=reason,
    )


def _mix_out(mix: own.OptionMixReturn) -> OptionMixReturnOut:
    return OptionMixReturnOut(
        ppm=None if mix.rate is None else mix.rate.ppm,
        percent=None if mix.rate is None else mix.rate.to_percent(),
        reason=mix.reason,
        missing=list(mix.missing),
    )


def _options_out(lines: tuple[own.OptionLine, ...]) -> list[OptionMixLineOut]:
    total = sum(line.value.amount_minor for line in lines)
    return [
        OptionMixLineOut(
            name=line.name,
            value=_money(line.value),
            published_return=None
            if line.published_return is None
            else _rate(line.published_return),
            weight_ppm=None
            if line.value.amount_minor == 0 or total <= 0
            else round_div(line.value.amount_minor * PPM, total),
        )
        for line in lines
    ]


def _money(money: Money) -> str:
    return format_amount(money)


def _plan_out(plan: service.PlanReturn) -> PlanReturnOut:
    return PlanReturnOut(
        status=plan.status,
        rate=None if plan.rate is None else _rate(plan.rate),
        basis=plan.basis,  # type: ignore[arg-type]
        basis_layer=plan.basis_layer,
        scenario_name=plan.scenario_name,
        category_rate_percent=None
        if plan.category_rate is None
        else plan.category_rate.to_percent(),
        as_at=plan.as_at,
        classes=[
            ClassUsedOut(
                asset_class=c.asset_class,
                name=c.name,
                amount=_money(c.amount),
                weight_ppm=c.weight_ppm,
                rate_percent=c.rate.to_percent(),
                layer=c.layer,  # type: ignore[arg-type]
            )
            for c in plan.classes
        ],
        fallback=[
            FallbackUsedOut(
                reason=f.reason,  # type: ignore[arg-type]
                reason_text=asset_returns.REASON_TEXT[f.reason],
                account=f.account,
                detail=f.detail,
                amount=_money(f.amount),
            )
            for f in plan.fallback
        ],
        fallback_weight_ppm=plan.fallback_weight_ppm,
        profiles=[
            ProfileUsedOut(
                account=p.account,
                instrument=p.instrument,
                as_at=p.as_at,
                dated_after=p.dated_after,
                band=p.band,
            )
            for p in plan.profiles
        ],
        problems=list(plan.problems),
    )


@router.get(
    "/accounts/{account_id}/super-returns",
    response_model=SuperReturnsOut,
    operation_id="getSuperReturns",
    responses=ERRORS,  # type: ignore[arg-type]
)
def get_super_returns(account_id: int, session: SessionDep) -> SuperReturnsOut:
    """A super Account's Own return and Option-mix return for each financial year with a Super
    statement (newest first, with the inputs and the gap), and the Plan return: what the Likely
    Scenario assumes for its mix."""
    result = service.account_super_returns(session, account_id)
    return SuperReturnsOut(
        account_id=result.account_id,
        account_name=result.account_name,
        years=[
            YearReturnOut(
                financial_year=y.financial_year,
                statement_id=y.statement_id,
                period_start=y.period_start,
                period_end=y.period_end,
                currency=y.inputs.opening.currency,
                inputs=OwnReturnInputsOut(
                    opening=_money(y.inputs.opening),
                    contributions_in=_money(y.inputs.contributions_in),
                    withdrawals=_money(y.inputs.withdrawals),
                    investment_returns=_money(y.inputs.investment_returns),
                ),
                own_return=_rate(y.own_return.rate, y.own_return.reason),
                option_mix_return=_mix_out(y.option_mix),
                options=_options_out(y.options),
                gap=ReturnGapOut(
                    ppm=y.gap_ppm,
                    percent=None if y.gap_ppm is None else percent_string(y.gap_ppm),
                    flagged=y.gap_flagged,
                    tolerance_ppm=own.RETURN_GAP_TOLERANCE.ppm,
                    causes=list(own.GAP_CAUSES),
                ),
            )
            for y in result.years
        ],
        plan_return=_plan_out(result.plan_return),
    )
