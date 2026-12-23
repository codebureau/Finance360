"""What each Member's projected money is made of, year by year (ADR-0030 section 10). Read-only.

The projection's lines are Member x Category. For each, this supplies the Member's apportioned
look-through items in the asset-class Dimension (section 8's roll-up logic, kept per Category), so
the projection can weight each asset class's return by what the Member holds. It also says which
profiles were used and where a glide path changes band as the owning Member ages.

The mix is constant from the start (each Account's share of a line and each part's share of its
Account stay as at the start, rebalanced yearly); only a glide path moves, by the owning Member's
age in each projection year. Nothing here depends on the Scenario.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import date

from sqlalchemy.orm import Session

from finance360.capabilities.lookthrough import service
from finance360.capabilities.lookthrough.apportion import (
    AccountIn,
    LineIn,
    MixItem,
    account_mix,
)
from finance360.capabilities.lookthrough.lines import Composition
from finance360.capabilities.lookthrough.resolve import Band
from finance360.capabilities.position.calculation import Position
from finance360.core.derived import DEFAULT_STALE_DAYS
from finance360.core.exposure import ASSET_CLASS

MixKey = tuple[int, str]  # (member id, category key)


@dataclass(frozen=True)
class BandFact:
    """The glide-path band a profile was chosen as."""

    age_from: int
    #: The last age in the band, or ``None`` for the open-ended last band.
    age_to: int | None
    #: The owning Member's age was below the first band, which was used instead.
    below_first: bool


@dataclass(frozen=True)
class ProfileFact:
    """One profile a Member's money in a Category was resolved through."""

    account_name: str
    #: The Instruments' names from the held one down, joined by " > " for a fund-of-funds.
    instrument: str
    as_at: date
    dated_after: bool
    band: BandFact | None


@dataclass(frozen=True)
class BandChange:
    """A glide path moved to another band in projection year ``year`` (the Member's ``age``)."""

    year: int
    age: int
    account_name: str
    instrument: str
    band: BandFact


@dataclass(frozen=True)
class ProjectionMix:
    #: One entry per projection year: each ``(member id, category key)``'s items. Only a glide
    #: path makes one year differ from the one before.
    years: tuple[Mapping[MixKey, tuple[MixItem, ...]], ...]
    profiles: Mapping[MixKey, tuple[ProfileFact, ...]]
    band_changes: Mapping[MixKey, tuple[BandChange, ...]]


def _band_fact(band: Band) -> BandFact:
    return BandFact(band.age_from, band.age_to, band.below_first)


def _band(band: Band | None) -> BandFact | None:
    return None if band is None else _band_fact(band)


def _bands(composition: Composition) -> dict[str, Band]:
    """Each glide-path band in use, by the Instrument (or route through funds) it belongs to."""
    out: dict[str, Band] = {}
    for part in composition.parts:
        if part.band is not None:
            out[part.instrument_name or part.name] = part.band
        for under in part.underlying:
            if under.band is not None:
                out[" > ".join(under.path)] = under.band
    return out


def profile_facts(account_name: str, composition: Composition) -> tuple[ProfileFact, ...]:
    facts: list[ProfileFact] = []
    for part in composition.parts:
        if part.profile_as_at is not None:
            facts.append(
                ProfileFact(
                    account_name,
                    part.instrument_name or part.name,
                    part.profile_as_at,
                    part.dated_after,
                    _band(part.band),
                )
            )
        facts.extend(
            ProfileFact(
                account_name,
                " > ".join(under.path),
                under.profile_as_at,
                under.dated_after,
                _band(under.band),
            )
            for under in part.underlying
        )
    return tuple(facts)


def projection_mix(
    session: Session,
    position: Position,
    on: date,
    years: int,
    categories: Collection[str],
    stale_days: int = DEFAULT_STALE_DAYS,
) -> ProjectionMix:
    """The Members' asset-class mix in each of ``categories`` for each of ``years`` projection
    years, from the ``position`` already held for ``on``."""
    by_year: list[dict[MixKey, list[MixItem]]] = [{} for _ in range(years)]
    profiles: dict[MixKey, list[ProfileFact]] = {}
    changes: dict[MixKey, list[BandChange]] = {}
    shifts = tuple(range(years))
    for class_ in position.classes:
        for category in class_.categories:
            if category.key not in categories:
                continue
            for line in category.accounts:
                if line.value is None:
                    continue
                value = line.value
                found = service.account_look_through_over(
                    session, line.account_id, on, ASSET_CLASS, stale_days, position, shifts
                )
                owners = [member for member, _ in line.shares]
                #: A look-through the service reused for several years is worked out once.
                made: dict[int, dict[int, tuple[MixItem, ...]]] = {}
                before: dict[str, Band] = {}
                for t, look in enumerate(found):
                    composition = look.composition
                    mix = made.get(id(look))
                    if mix is None:
                        mix = account_mix(
                            AccountIn(
                                line.account_id,
                                line.name,
                                category.key,
                                line.ownership,
                                value,
                                line.shares,
                                tuple(
                                    LineIn(x.kind, x.key, x.amount, x.name)
                                    for x in composition.lines
                                )
                                if composition is not None
                                else None,
                                look.reason if look.applies else None,
                            )
                        )
                        made[id(look)] = mix
                    for owner, items in mix.items():
                        by_year[t].setdefault((owner, category.key), []).extend(items)
                    now = _bands(composition) if composition is not None else {}
                    if t == 0 and composition is not None:
                        facts = profile_facts(line.name, composition)
                        for owner in owners:
                            profiles.setdefault((owner, category.key), []).extend(facts)
                    for name, band in now.items():
                        was = before.get(name)
                        if t > 0 and was is not None and was.age_from != band.age_from:
                            change = BandChange(t, band.age, line.name, name, _band_fact(band))
                            for owner in owners:
                                changes.setdefault((owner, category.key), []).append(change)
                    before = now
    return ProjectionMix(
        tuple({k: tuple(v) for k, v in year.items()} for year in by_year),
        {k: tuple(v) for k, v in profiles.items()},
        {k: tuple(v) for k, v in changes.items()},
    )
