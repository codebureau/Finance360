"""The asset-class return of a line, and what it was made of (ADR-0030 section 10). Pure.

The engine never sees asset classes. Before it runs, each line (a Member in a Category) has its
return worked out here, year by year, from what the Member holds in that Category:

    rate = round_div(sum(m_class x r_class) + m_fallback x r_category, total)

with one rounding per line-year. ``m_fallback`` is every part that has no asset class return to use:
No profile, Not classified, Unallocated and Not analysed money, and any asset class with no stated
return. It takes the Category's own return, as does a line with nothing in it. The result lies
between the lowest and highest return it blends, so the exact ``Rate`` bounds always hold.

The mix is constant from the start; a glide path moves it as its owning Member ages, so the line's
return becomes a list of year spans (``input.RateSpan``) with consecutive equal years merged.

This module imports only ``core`` and the Projection input, so the look-through, the Scenario and
the database stay out of the projection's pure side. Its provenance values (``ReturnsUsed``) are
what a saved run keeps, so reproducing a run never reads a profile.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from finance360.capabilities.projection.input import RateSpan
from finance360.core.money import Money, round_div
from finance360.core.rate import PPM, Rate

#: Why money takes the Category's return (what ``FallbackItem.reason`` holds).
NO_PROFILE = "no_profile"
NOT_CLASSIFIED = "not_classified"
UNALLOCATED = "unallocated"
NOT_ANALYSED = "not_analysed"
#: An asset class with no stated return in the Scenario or the Household defaults.
NO_RETURN = "no_return"
REASONS = (NO_PROFILE, NOT_CLASSIFIED, UNALLOCATED, NOT_ANALYSED, NO_RETURN)
#: Each reason in words, for the screen.
REASON_TEXT = {
    NO_PROFILE: "No Exposure profile",
    NOT_CLASSIFIED: "Not classified by its profile",
    UNALLOCATED: "Not covered by the Account's parts (Unallocated)",
    NOT_ANALYSED: "Not analysed: no look-through for this Account",
    NO_RETURN: "No return stated for this asset class",
}


@dataclass(frozen=True)
class FallbackItem:
    """Money that takes the Category return, and why."""

    reason: str
    #: The Account it is in; empty for an asset class with no stated return.
    account: str
    #: A line's own words ("No profile: Sample fund"), or the asset class for ``no_return``.
    detail: str | None
    amount: Money


@dataclass(frozen=True)
class YearMix:
    """A line's money in one projection year: what each asset class holds, and what has no return
    to blend. Amounts are above 0."""

    classes: tuple[tuple[str, Money], ...]
    fallback: tuple[FallbackItem, ...]


def split_unrated(
    mix: YearMix, rated: Mapping[str, Rate]
) -> tuple[dict[str, Money], list[FallbackItem]]:
    """The asset classes that have a stated return, and a ``no_return`` item for each that has
    not (those are blended at the Category return)."""
    classes: dict[str, Money] = {}
    unrated: list[FallbackItem] = []
    for key, amount in mix.classes:
        if key in rated:
            classes[key] = classes[key] + amount if key in classes else amount
        else:
            unrated.append(FallbackItem(NO_RETURN, "", key, amount))
    return classes, unrated


def blended_rate(mix: YearMix, rated: Mapping[str, Rate], category_rate: Rate) -> Rate:
    """The line's return for one year: each rated asset class at its own return, everything else
    at the Category return, weighted by amount and rounded once (half to even). A line with
    nothing in it takes the Category return."""
    classes, unrated = split_unrated(mix, rated)
    fallback = sum((i.amount.amount_minor for i in (*mix.fallback, *unrated)), 0)
    total = sum((m.amount_minor for m in classes.values()), 0) + fallback
    if total <= 0:
        return category_rate
    weighted = sum(m.amount_minor * rated[k].ppm for k, m in classes.items())
    return Rate(round_div(weighted + fallback * category_rate.ppm, total))


def spans_of(rates: Sequence[Rate]) -> tuple[RateSpan, ...]:
    """One span per run of equal consecutive years, covering ``[0, len(rates))``."""
    spans: list[RateSpan] = []
    for t, rate in enumerate(rates):
        if spans and spans[-1].rate == rate:
            spans[-1] = RateSpan(spans[-1].from_year, t + 1, rate)
        else:
            spans.append(RateSpan(t, t + 1, rate))
    return tuple(spans)


def line_spans(
    mixes: Sequence[YearMix], rated: Mapping[str, Rate], category_rate: Rate
) -> tuple[RateSpan, ...]:
    """A line's return in each year (``mixes[t]`` is year ``t``'s mix), as merged spans. A mix
    that repeats from the year before is not worked out again."""
    rates: list[Rate] = []
    memo: dict[YearMix, Rate] = {}
    for mix in mixes:
        if mix not in memo:
            memo[mix] = blended_rate(mix, rated, category_rate)
        rates.append(memo[mix])
    return spans_of(rates)


def band_text(age_from: int, age_to: int | None, below_first: bool) -> str:
    """A glide-path band in words: ``age 55 to 59``, ``age 60 and over``."""
    span = f"age {age_from} and over" if age_to is None else f"age {age_from} to {age_to}"
    return f"{span} (the first band, as the age is below it)" if below_first else span


# --- what a run keeps ---------------------------------------------------------------------


@dataclass(frozen=True)
class ClassUsed:
    """An asset class blended into a line at its own return, as at the start."""

    asset_class: str
    name: str
    amount: Money
    #: Its share of the line's starting mix, in ppm (rounded once from the Money; display only).
    weight_ppm: int
    rate: Rate
    #: Which layer stated the return: ``scenario`` or ``household``.
    layer: str


@dataclass(frozen=True)
class ProfileUsed:
    account: str
    instrument: str
    as_at: date
    dated_after: bool
    #: The glide-path band chosen at the start, in words; None for an ordinary profile.
    band: str | None


@dataclass(frozen=True)
class BandChange:
    """A glide path moved to another band in projection year ``year``."""

    year: int
    age: int
    account: str
    instrument: str
    band: str


@dataclass(frozen=True)
class LineUsed:
    member_id: int
    category_key: str
    #: The Category's own return: what the fallback money took.
    category_rate: Rate
    classes: tuple[ClassUsed, ...]
    fallback: tuple[FallbackItem, ...]
    #: The fallback's share of the line's starting mix, in ppm.
    fallback_weight_ppm: int
    profiles: tuple[ProfileUsed, ...]
    band_changes: tuple[BandChange, ...]


@dataclass(frozen=True)
class ReturnsUsed:
    #: ``category`` or ``asset_class``: the basis the run used.
    basis: str
    #: Which layer stated the basis: ``scenario``, ``household`` or ``default`` (unstated).
    basis_layer: str
    #: Empty on the Category basis.
    lines: tuple[LineUsed, ...] = ()


def weight_ppm(amount: Money, total: Money) -> int:
    """``amount`` as parts per million of ``total``, rounded once; 0 for an empty total."""
    if total.amount_minor <= 0:
        return 0
    return round_div(amount.amount_minor * PPM, total.amount_minor)


def _money_out(money: Money) -> dict[str, Any]:
    return {"ccy": money.currency, "minor": money.amount_minor}


def _money_in(raw: Mapping[str, Any]) -> Money:
    return Money(raw["minor"], raw["ccy"])


def to_payload(used: ReturnsUsed) -> dict[str, Any]:
    return {
        "basis": used.basis,
        "basis_layer": used.basis_layer,
        "lines": [
            {
                "band_changes": [
                    {
                        "account": b.account,
                        "age": b.age,
                        "band": b.band,
                        "instrument": b.instrument,
                        "year": b.year,
                    }
                    for b in x.band_changes
                ],
                "category_key": x.category_key,
                "category_rate": x.category_rate.to_percent(),
                "classes": [
                    {
                        "amount": _money_out(c.amount),
                        "asset_class": c.asset_class,
                        "layer": c.layer,
                        "name": c.name,
                        "rate": c.rate.to_percent(),
                        "weight_ppm": c.weight_ppm,
                    }
                    for c in x.classes
                ],
                "fallback": [
                    {
                        "account": f.account,
                        "amount": _money_out(f.amount),
                        "detail": f.detail,
                        "reason": f.reason,
                    }
                    for f in x.fallback
                ],
                "fallback_weight_ppm": x.fallback_weight_ppm,
                "member_id": x.member_id,
                "profiles": [
                    {
                        "account": p.account,
                        "as_at": p.as_at.isoformat(),
                        "band": p.band,
                        "dated_after": p.dated_after,
                        "instrument": p.instrument,
                    }
                    for p in x.profiles
                ],
            }
            for x in used.lines
        ],
    }


def from_payload(raw: Mapping[str, Any]) -> ReturnsUsed:
    return ReturnsUsed(
        raw["basis"],
        raw["basis_layer"],
        tuple(
            LineUsed(
                x["member_id"],
                x["category_key"],
                Rate.from_percent(x["category_rate"]),
                tuple(
                    ClassUsed(
                        c["asset_class"],
                        c["name"],
                        _money_in(c["amount"]),
                        c["weight_ppm"],
                        Rate.from_percent(c["rate"]),
                        c["layer"],
                    )
                    for c in x["classes"]
                ),
                tuple(
                    FallbackItem(f["reason"], f["account"], f["detail"], _money_in(f["amount"]))
                    for f in x["fallback"]
                ),
                x["fallback_weight_ppm"],
                tuple(
                    ProfileUsed(
                        p["account"],
                        p["instrument"],
                        date.fromisoformat(p["as_at"]),
                        p["dated_after"],
                        p["band"],
                    )
                    for p in x["profiles"]
                ),
                tuple(
                    BandChange(b["year"], b["age"], b["account"], b["instrument"], b["band"])
                    for b in x["band_changes"]
                ),
            )
            for x in raw["lines"]
        ),
    )
