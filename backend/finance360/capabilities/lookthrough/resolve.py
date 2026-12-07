"""The pure Exposure resolver (ADR-0030 sections 3 and 5): one amount, one Dimension, a split.

No database, audit, service or other Capability (import-linter): ``profiles`` is a plain mapping,
preloaded by the service. Every split uses ``core.money.allocate`` (largest remainder), so the
lines sum exactly to the amount and none is negative. A profile's fund-of-funds references are
followed recursively: at each level the amount is split across the references and the direct
share, then the direct share across its labels, so every level sums exactly. A cycle met at read,
a chain deeper than ``MAX_DEPTH`` and an underlying Instrument without a profile each become a No
profile line, so the total is never broken.

A glide path (ADR-0030 section 7) is a set of profiles at one ``as_at``, each with an ``age_from``:
the band is chosen by the owning Member's age in whole years (``age``). An age below the first band
uses the first band and says so; with no single owning Member (``age`` is ``None``) the glide path
becomes a No profile line, "a glide path needs one owning Member".
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from finance360.core.exposure import (
    MAX_DEPTH as MAX_DEPTH,
)
from finance360.core.exposure import (
    WEIGHT_TOLERANCE_PPM as WEIGHT_TOLERANCE_PPM,
)
from finance360.core.exposure import (
    OutsideTolerance,
    ProfileFacts,
    effective_weights,
)
from finance360.core.money import Money, allocate
from finance360.core.rate import PPM

LineKind = Literal["label", "not_classified", "no_profile"]
#: Why a No profile line is not simply "the Instrument has no profile".
NoProfileReason = Literal["cycle", "too_deep", "needs_member"]


@dataclass(frozen=True)
class Band:
    """The glide-path band a profile was chosen as, for the line that says so."""

    #: The owning Member's age in whole years on the look-through date.
    age: int
    age_from: int
    #: The last age in the band, or ``None`` for the open-ended last band.
    age_to: int | None
    #: The age is below the first band, which is used instead.
    below_first: bool


@dataclass(frozen=True)
class Selected:
    profile: ProfileFacts
    #: There was no profile on or before the date: this is the earliest later one.
    dated_after: bool
    #: Set when the profile is one band of a glide path.
    band: Band | None = None


@dataclass(frozen=True)
class NeedsOwner:
    """The profile is a glide path but the Account has no single owning Member to age it by."""


def choose_band(bands: Sequence[ProfileFacts], age: int) -> tuple[ProfileFacts, Band]:
    """The band of a glide path that ``age`` falls in: the last whose ``age_from`` is at or below
    it (a band runs to the next band's start; the last is open-ended). An age below the first band
    uses the first. Exactly one band is chosen for every age."""
    ordered = sorted(bands, key=lambda p: p.age_from or 0)
    chosen = max((i for i, p in enumerate(ordered) if (p.age_from or 0) <= age), default=0)
    profile = ordered[chosen]
    upper = ordered[chosen + 1].age_from if chosen + 1 < len(ordered) else None
    return profile, Band(
        age,
        profile.age_from or 0,
        None if upper is None else upper - 1,
        age < (ordered[0].age_from or 0),
    )


def select_profile(
    profiles: Sequence[ProfileFacts], on: date, age: int | None = None
) -> Selected | NeedsOwner | None:
    """The latest profile whose ``as_at`` is on or before ``on``; with none, the earliest later
    one, marked ``dated_after`` (a fund's mix changes slowly), rather than No profile.

    A glide path (several profiles at one ``as_at``, each with an ``age_from``) is chosen by
    ``age`` through ``choose_band``; with no age it is ``NeedsOwner``. An ordinary profile at the
    same ``as_at`` wins (the write path never lets the two coexist)."""
    before = [p for p in profiles if p.as_at <= on]
    after = [p for p in profiles if p.as_at > on]
    if before:
        as_at, dated_after = max(p.as_at for p in before), False
    elif after:
        as_at, dated_after = min(p.as_at for p in after), True
    else:
        return None
    group = [p for p in profiles if p.as_at == as_at]
    plain = [p for p in group if p.age_from is None]
    if plain:
        return Selected(max(plain, key=lambda p: p.profile_id), dated_after)
    if age is None:
        return NeedsOwner()
    profile, band = choose_band(group, age)
    return Selected(profile, dated_after, band)


@dataclass(frozen=True)
class ExposureLine:
    kind: LineKind
    #: The label key for a ``label`` line.
    label_key: str | None
    amount: Money
    #: The Instruments this came through: the held Instrument first, then each fund-of-funds
    #: reference followed. For a No profile line the last one is the Instrument without a profile.
    path: tuple[int, ...]
    #: A No profile line: ``cycle`` (the Instrument was already on the path) or ``too_deep``
    #: (beyond ``MAX_DEPTH`` references); ``None`` when there is simply no profile.
    reason: NoProfileReason | None = None


@dataclass(frozen=True)
class Visit:
    """One underlying profile a fund-of-funds resolved through (not the held Instrument's own)."""

    path: tuple[int, ...]
    #: What reached this Instrument, in the amount's currency.
    amount: Money
    as_at: date
    dated_after: bool
    shortfall_ppm: int
    trimmed: tuple[tuple[str, int], ...]
    #: ``(instrument_id, ppm)`` trimmed from the largest reference.
    trimmed_references: tuple[tuple[int, int], ...]
    omitted: bool
    band: Band | None = None


@dataclass(frozen=True)
class Resolution:
    lines: tuple[ExposureLine, ...]
    #: The profile used, its date, and whether it is dated after the look-through date.
    profile_id: int | None
    as_at: date | None
    dated_after: bool
    #: A within-tolerance shortfall (ppm), already in a Not classified line.
    shortfall_ppm: int
    #: ``(label_key, ppm)`` trimmed from the largest weight when the profile totals over 100%.
    trimmed: tuple[tuple[str, int], ...]
    #: The profile exists but gives this Dimension no weights (a bond fund with no sectors): all
    #: of the amount is Not classified.
    omitted: bool = False
    #: The underlying profiles reached through references, in the order visited.
    visits: tuple[Visit, ...] = ()
    #: ``(instrument_id, ppm)`` trimmed from the largest reference of this profile.
    trimmed_references: tuple[tuple[int, int], ...] = ()
    #: The glide-path band used, when the profile is one.
    band: Band | None = None


def resolve(
    amount: Money,
    instrument_id: int,
    dimension: str,
    on: date,
    profiles: Mapping[int, Sequence[ProfileFacts]],
    order: Sequence[str],
    age: int | None = None,
) -> Resolution:
    """Split ``amount`` of one Instrument across a Dimension's labels, through its references.

    No profile on the date: one No profile line. Otherwise the weights resolve through
    ``effective_weights`` (a within-tolerance shortfall and any weightless remainder go to Not
    classified; an excess is trimmed from the largest weight, else the largest reference) and
    ``amount`` is allocated across the references and the direct share, then the direct share
    across its labels. Each reference resolves the same way on its own Instrument's profile.
    A Dimension the profile omits is all Not classified. ``age`` is the owning Member's age in
    whole years on ``on`` (``None`` when the Account has no single owning Member): a glide path
    is resolved by it.
    """
    visits: list[Visit] = []
    root = _resolve(amount, (instrument_id,), dimension, on, profiles, order, age, visits)
    return Resolution(
        tuple(line for line in root.lines if line.amount.amount_minor),
        root.profile_id,
        root.as_at,
        root.dated_after,
        root.shortfall_ppm,
        root.trimmed,
        root.omitted,
        tuple(visits),
        root.trimmed_references,
        root.band,
    )


def _resolve(
    amount: Money,
    path: tuple[int, ...],
    dimension: str,
    on: date,
    profiles: Mapping[int, Sequence[ProfileFacts]],
    order: Sequence[str],
    age: int | None,
    visits: list[Visit],
) -> Resolution:
    instrument_id = path[-1]
    selected = select_profile(profiles.get(instrument_id, ()), on, age)
    if selected is None:
        line = ExposureLine("no_profile", None, amount, path)
        return Resolution((line,), None, None, False, 0, ())
    if isinstance(selected, NeedsOwner):
        line = ExposureLine("no_profile", None, amount, path, "needs_member")
        return Resolution((line,), None, None, False, 0, ())
    profile = selected.profile
    try:
        effective = effective_weights(profile.for_dimension(dimension), order, profile.references)
    except OutsideTolerance:  # cannot happen for a profile the write path accepted
        line = ExposureLine("not_classified", None, amount, path)
        return Resolution((line,), profile.profile_id, profile.as_at, False, 0, (), True)

    references = effective.references
    keys = [key for key, _ in effective.weights]
    # Stage one: the references and the direct share (the labels and any Not classified).
    direct_ppm = PPM - sum(ppm for _, ppm in references)
    buckets = {i: ppm for i, (_, ppm) in enumerate(references)}
    buckets[len(references)] = direct_ppm
    stage = allocate(amount, buckets)
    lines: list[ExposureLine] = []
    for i, (ref_id, _) in enumerate(references):
        ref_amount = stage[i]
        ref_path = (*path, ref_id)
        if ref_id in path:
            lines.append(ExposureLine("no_profile", None, ref_amount, ref_path, "cycle"))
        elif len(path) > MAX_DEPTH:
            lines.append(ExposureLine("no_profile", None, ref_amount, ref_path, "too_deep"))
        else:
            under = _resolve(ref_amount, ref_path, dimension, on, profiles, order, age, visits)
            lines.extend(under.lines)
            if under.as_at is not None:
                visits.append(
                    Visit(
                        ref_path,
                        ref_amount,
                        under.as_at,
                        under.dated_after,
                        under.shortfall_ppm,
                        under.trimmed,
                        under.trimmed_references,
                        under.omitted,
                        under.band,
                    )
                )
    # Stage two: the direct share across its labels.
    direct_amount = stage[len(references)]
    if direct_amount.amount_minor:
        weights = {i: ppm for i, (_, ppm) in enumerate(effective.weights)}
        if effective.not_classified_ppm:
            weights[len(keys)] = effective.not_classified_ppm
        split = allocate(direct_amount, weights)
        lines.extend(ExposureLine("label", key, split[i], path) for i, key in enumerate(keys))
        if effective.not_classified_ppm:
            lines.append(ExposureLine("not_classified", None, split[len(keys)], path))
    shortfall = effective.not_classified_ppm if effective.weights or references else 0
    return Resolution(
        tuple(line for line in lines if line.amount.amount_minor),
        profile.profile_id,
        profile.as_at,
        selected.dated_after,
        shortfall,
        effective.trimmed,
        not effective.weights and not references,
        (),
        effective.trimmed_references,
        selected.band,
    )
