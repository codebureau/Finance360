"""A super Account's returns: its Own return per financial year and the Plan return (ADR-0040).

The Own return is worked in ``position.super_returns`` from each Super statement's balance roll.
The **Plan return** is the return the Projection would use for this Account's money today: the
Account's asset-class look-through on its latest Super statement date, grouped as the projection
groups a line's mix (``service.year_mix``) and blended by the engine's own function
(``returns.blended_rate``) at the **Likely** Scenario's asset-class returns, with the
superannuation Category return for money that has none. No new maths, so this cannot disagree with
the projection about the same mix. On the Category basis the Plan return is the Category return.

It is one figure for the Account, not one per year: Assumptions are not versioned by date, so what
the plan "assumed" in a past year is not recoverable. Nothing here is stored.

``derive_plan_return`` is the pure part (in-memory inputs); ``account_super_returns`` loads.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from finance360.capabilities.lookthrough import mix as lookthrough_mix
from finance360.capabilities.lookthrough import service as lookthrough
from finance360.capabilities.lookthrough.apportion import MixItem
from finance360.capabilities.position import super_returns as own
from finance360.capabilities.position import super_statements
from finance360.capabilities.projection import assumptions, scenarios
from finance360.capabilities.projection import returns as asset_returns
from finance360.capabilities.projection.service import year_mix
from finance360.capabilities.reference import exposure_profiles
from finance360.core.errors import ValidationError
from finance360.core.exposure import ASSET_CLASS
from finance360.core.models.scenario import Scenario
from finance360.core.money import BASE_CURRENCY, Money
from finance360.core.rate import Rate

#: The seeded Scenario whose values are the Plan return (it states no overrides, so it is the
#: Household default).
LIKELY_KEY = "likely"
SUPERANNUATION = "superannuation"

#: Why there is no Plan return to show.
NO_STATEMENT = "no_statement"
NO_LIKELY_SCENARIO = "no_likely_scenario"
ASSUMPTIONS_MISSING = "assumptions_missing"
PlanStatus = Literal["ok", "no_statement", "no_likely_scenario", "assumptions_missing"]


@dataclass(frozen=True)
class DerivedReturn:
    """A blended return and the parts it was made of (the provenance a saved run lists)."""

    rate: Rate
    classes: tuple[asset_returns.ClassUsed, ...]
    fallback: tuple[asset_returns.FallbackItem, ...]
    #: The fallback money's share of the mix, in ppm.
    fallback_weight_ppm: int


def derive_plan_return(
    items: Sequence[MixItem],
    rated: Mapping[str, assumptions.Source],
    category_rate: Rate,
    names: Mapping[str, str],
) -> DerivedReturn:
    """The blended return of one Account's mix at ``rated`` (each asset class's stated return and
    the layer that stated it); money with no asset-class return takes ``category_rate``."""
    mix = year_mix(items)
    rates = {k: s.value for k, s in rated.items() if isinstance(s.value, Rate)}
    rate = asset_returns.blended_rate(mix, rates, category_rate)
    classes, unrated = asset_returns.split_unrated(mix, rates)
    fallback = (*mix.fallback, *(_named(u, names) for u in unrated))
    zero = Money.zero(BASE_CURRENCY)
    total = sum((m for m in classes.values()), zero) + sum((f.amount for f in fallback), zero)
    return DerivedReturn(
        rate,
        tuple(
            asset_returns.ClassUsed(
                k,
                names.get(k, k),
                amount,
                asset_returns.weight_ppm(amount, total),
                rates[k],
                rated[k].layer,
            )
            for k, amount in classes.items()
        ),
        fallback,
        asset_returns.weight_ppm(sum((f.amount for f in fallback), zero), total),
    )


def _named(
    item: asset_returns.FallbackItem, names: Mapping[str, str]
) -> asset_returns.FallbackItem:
    """A ``no_return`` item names its asset class in words."""
    return asset_returns.FallbackItem(
        item.reason, item.account, names.get(item.detail or "", item.detail), item.amount
    )


# --- the result -----------------------------------------------------------------------------


@dataclass(frozen=True)
class YearReturn:
    """One financial year: its Own return (or why not) and the four inputs it came from."""

    financial_year: int
    statement_id: int
    period_start: date
    period_end: date
    inputs: own.OwnReturnInputs
    own_return: own.OwnReturn
    #: The statement's option lines, the Option-mix return from them, and the gap (ADR-0040).
    options: tuple[own.OptionLine, ...] = ()
    option_mix: own.OptionMixReturn = own.OptionMixReturn(None, own.NO_OPTIONS)
    #: Own minus Option-mix in ppm, or ``None`` unless both exist.
    gap_ppm: int | None = None
    gap_flagged: bool = False


@dataclass(frozen=True)
class PlanReturn:
    status: PlanStatus
    #: ``None`` unless ``status`` is ``ok``.
    rate: Rate | None = None
    #: ``category`` or ``asset_class``, and the layer that stated it.
    basis: str | None = None
    basis_layer: str | None = None
    scenario_name: str | None = None
    #: The superannuation Category's return in that Scenario (what the fallback money took).
    category_rate: Rate | None = None
    #: The Super statement date the mix was read on.
    as_at: date | None = None
    classes: tuple[asset_returns.ClassUsed, ...] = ()
    fallback: tuple[asset_returns.FallbackItem, ...] = ()
    fallback_weight_ppm: int = 0
    profiles: tuple[asset_returns.ProfileUsed, ...] = ()
    #: What the Assumptions lack, when ``status`` is ``assumptions_missing``.
    problems: tuple[str, ...] = ()


@dataclass(frozen=True)
class SuperReturns:
    account_id: int
    account_name: str
    #: Newest financial year first.
    years: tuple[YearReturn, ...]
    plan_return: PlanReturn


def _items(
    session: Session, account_id: int, account_name: str, as_at: date
) -> tuple[tuple[MixItem, ...], tuple[asset_returns.ProfileUsed, ...]]:
    """The Account's mix on ``as_at`` as the projection reads it: every look-through line above 0,
    or the whole value as Not analysed when it has no look-through."""
    found = lookthrough.account_look_through(session, account_id, as_at, ASSET_CLASS)
    composition = found.composition
    if composition is None:
        return (), ()
    items = tuple(
        MixItem(
            line.kind,
            line.key if line.kind == "label" else None,
            account_id,
            account_name,
            line.name,
            line.amount,
        )
        for line in composition.lines
        if line.amount.amount_minor > 0
    )
    profiles = tuple(
        asset_returns.ProfileUsed(
            p.account_name,
            p.instrument,
            p.as_at,
            p.dated_after,
            None
            if p.band is None
            else asset_returns.band_text(p.band.age_from, p.band.age_to, p.band.below_first),
        )
        for p in lookthrough_mix.profile_facts(account_name, composition)
    )
    return items, profiles


def plan_return(
    session: Session, account_id: int, account_name: str, closing: Money, as_at: date
) -> PlanReturn:
    """The Plan return for the Account on its latest Super statement date ``as_at``."""
    likely = session.scalar(select(Scenario).where(Scenario.key == LIKELY_KEY))
    if likely is None:
        return PlanReturn(NO_LIKELY_SCENARIO)
    try:
        scenario, resolved = scenarios.resolve_for(session, likely.id)
    except ValidationError as error:
        return PlanReturn(ASSUMPTIONS_MISSING, problems=tuple(e.message for e in error.errors))
    category_rate = resolved.returns[SUPERANNUATION]
    base = PlanReturn(
        "ok",
        category_rate,
        resolved.return_basis,
        resolved.return_basis_layer,
        scenario.name,
        category_rate,
        as_at,
    )
    if resolved.return_basis != assumptions.BASIS_ASSET_CLASS:
        return base
    items, profiles = _items(session, account_id, account_name, as_at)
    if not items and closing.amount_minor > 0:
        # No look-through: the whole value is Not analysed and takes the Category return.
        items = (
            MixItem("not_analysed", None, account_id, account_name, "No look-through", closing),
        )
    names = {
        label.key: label.name
        for dimension in exposure_profiles.vocabulary(session)
        if dimension.key == ASSET_CLASS
        for label in dimension.labels
    }
    derived = derive_plan_return(items, resolved.asset_class_returns, category_rate, names)
    return PlanReturn(
        "ok",
        derived.rate,
        resolved.return_basis,
        resolved.return_basis_layer,
        scenario.name,
        category_rate,
        as_at,
        derived.classes,
        derived.fallback,
        derived.fallback_weight_ppm,
        profiles,
    )


def account_super_returns(session: Session, account_id: int) -> SuperReturns:
    """Each financial year's Own return for a super Account, newest first, and its Plan return.
    ``NotFoundError`` for an unknown Account; ``ValidationError`` for one that is not super."""
    account = super_statements.require_super_account(session, account_id)
    statements = super_statements.list_super_years(session, account_id=account_id)
    years: list[YearReturn] = []
    for y in reversed(statements):
        inputs = own.OwnReturnInputs(
            y.opening, y.contributions_in, y.withdrawals, y.investment_returns
        )
        worked = own.own_return(inputs)
        lines = tuple(own.OptionLine(o.name, o.value, o.published_return) for o in y.options)
        mix = own.option_mix_return(lines)
        gap = own.return_gap(worked.rate, mix.rate)
        years.append(
            YearReturn(
                y.financial_year,
                y.statement_id,
                y.period_start,
                y.period_end,
                inputs,
                worked,
                lines,
                mix,
                gap,
                own.gap_flagged(gap),
            )
        )
    if not statements:
        return SuperReturns(account.id, account.name, tuple(years), PlanReturn(NO_STATEMENT))
    latest = statements[-1]
    return SuperReturns(
        account.id,
        account.name,
        tuple(years),
        plan_return(session, account.id, account.name, latest.closing, latest.period_end),
    )
