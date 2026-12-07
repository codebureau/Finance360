"""The glide path, pure (ADR-0030 section 7): which band an age falls in, what an age below the
first band does, a joint Account's No profile, and the whole-years age rule (ADR-0015).

Unit tests on in-memory values, plus a Hypothesis property: every age resolves to exactly one band.
"""

from __future__ import annotations

from datetime import date

from hypothesis import given
from hypothesis import strategies as st

from finance360.capabilities.lookthrough.lines import Part, compose
from finance360.capabilities.lookthrough.resolve import (
    Band,
    NeedsOwner,
    Selected,
    choose_band,
    resolve,
    select_profile,
)
from finance360.core.age import age_on
from finance360.core.exposure import ASSET_CLASS, ProfileFacts
from finance360.core.money import Money
from finance360.core.rate import PPM

AT = date(2026, 6, 30)
ON = date(2026, 9, 30)
ORDER = ["australian_shares", "fixed_income", "cash"]
LABELS = [(k, k.replace("_", " ").capitalize()) for k in ORDER]
#: The invented lifecycle option: growth to 49, balanced 50 to 59, conservative from 60.
GROWTH, BALANCED, CONSERVATIVE = 1, 2, 3


def band(age_from: int, weights: dict[str, int], profile_id: int, as_at: date = AT) -> ProfileFacts:
    return ProfileFacts(
        profile_id,
        7,
        as_at,
        age_from,
        "manual",
        tuple((ASSET_CLASS, k, w) for k, w in weights.items()),
    )


PATH = [
    band(40, {"australian_shares": 900_000, "fixed_income": 100_000}, GROWTH),
    band(50, {"australian_shares": 600_000, "fixed_income": 400_000}, BALANCED),
    band(
        60, {"australian_shares": 300_000, "fixed_income": 500_000, "cash": 200_000}, CONSERVATIVE
    ),
]


def aud(minor: int) -> Money:
    return Money(minor, "AUD")


def chosen(age: int) -> tuple[int, Band]:
    profile, picked = choose_band(PATH, age)
    return profile.profile_id, picked


# --- choosing a band -------------------------------------------------------------------------


def test_an_age_exactly_at_a_bands_start_is_in_that_band() -> None:
    assert chosen(50) == (BALANCED, Band(50, 50, 59, False))
    assert chosen(60) == (CONSERVATIVE, Band(60, 60, None, False))
    assert chosen(40) == (GROWTH, Band(40, 40, 49, False))


def test_an_age_one_year_before_a_bands_start_is_in_the_band_before() -> None:
    assert chosen(49)[0] == GROWTH
    assert chosen(59)[0] == BALANCED


def test_the_last_band_is_open_ended() -> None:
    assert chosen(61)[0] == CONSERVATIVE
    assert chosen(120) == (CONSERVATIVE, Band(120, 60, None, False))


def test_an_age_below_the_first_band_uses_the_first_and_says_so() -> None:
    assert chosen(39) == (GROWTH, Band(39, 40, 49, True))
    assert chosen(0)[1].below_first


def test_bands_given_out_of_order_are_still_ordered_by_age() -> None:
    profile, picked = choose_band([PATH[2], PATH[0], PATH[1]], 55)
    assert profile.profile_id == BALANCED and picked.age_to == 59


@given(starts=st.sets(st.integers(0, 120), min_size=1, max_size=8), data=st.data())
def test_property_every_age_is_in_exactly_one_band(starts: set[int], data: st.DataObject) -> None:
    # any age, and ages right on and just before a band's start, where an off-by-one would show
    edge = st.sampled_from(sorted(starts)).flatmap(lambda a: st.sampled_from([a - 1, a, a + 1]))
    age = data.draw(st.one_of(st.integers(0, 130), edge.filter(lambda a: a >= 0)))
    bands = [band(a, {"cash": PPM}, 100 + a) for a in starts]
    profile, picked = choose_band(bands, age)
    ordered = sorted(starts)
    # the chosen band starts at or below the age, and no later band does (or the age is below all)
    below_all = age < ordered[0]
    assert picked.below_first == below_all
    if not below_all:
        assert profile.age_from is not None and profile.age_from <= age
        assert not any(profile.age_from < a <= age for a in ordered)
    # the band's upper bound is just before the next band, or open for the last
    later = [a for a in ordered if a > (profile.age_from or 0)]
    assert picked.age_to == (later[0] - 1 if later else None)


# --- selecting a profile with a glide path ---------------------------------------------------


def test_a_glide_path_is_selected_by_the_age_on_the_look_through_date() -> None:
    got = select_profile(PATH, ON, 52)
    assert isinstance(got, Selected) and got.profile.profile_id == BALANCED
    assert got.band == Band(52, 50, 59, False) and not got.dated_after


def test_a_glide_path_with_no_owning_member_is_not_resolved() -> None:
    assert isinstance(select_profile(PATH, ON, None), NeedsOwner)


def test_the_latest_as_at_decides_between_a_glide_path_and_an_ordinary_profile() -> None:
    plain = ProfileFacts(9, 7, date(2025, 6, 30), None, "manual", ((ASSET_CLASS, "cash", PPM),))
    got = select_profile([plain, *PATH], ON, 52)
    assert isinstance(got, Selected) and got.profile.profile_id == BALANCED
    later_plain = ProfileFacts(
        9, 7, date(2026, 8, 31), None, "manual", ((ASSET_CLASS, "cash", PPM),)
    )
    got = select_profile([later_plain, *PATH], ON, 52)
    assert isinstance(got, Selected) and got.profile == later_plain and got.band is None
    assert select_profile([later_plain], ON, None) is not None  # no age needed


def test_a_glide_path_dated_after_the_date_is_marked_and_still_banded() -> None:
    got = select_profile(PATH, date(2026, 1, 31), 61)
    assert isinstance(got, Selected) and got.dated_after and got.profile.profile_id == CONSERVATIVE


# --- the resolver ----------------------------------------------------------------------------


def test_two_ages_on_the_same_date_resolve_to_different_mixes() -> None:
    profiles = {7: PATH}
    younger = resolve(aud(100_000), 7, ASSET_CLASS, ON, profiles, ORDER, 44)
    older = resolve(aud(100_000), 7, ASSET_CLASS, ON, profiles, ORDER, 61)
    by = lambda r: {line.label_key: line.amount.amount_minor for line in r.lines}  # noqa: E731
    assert by(younger) == {"australian_shares": 90_000, "fixed_income": 10_000}
    assert by(older) == {"australian_shares": 30_000, "fixed_income": 50_000, "cash": 20_000}
    assert younger.band == Band(44, 40, 49, False)
    assert older.band == Band(61, 60, None, False)


def test_a_joint_account_glide_path_is_one_no_profile_line_for_the_whole_amount() -> None:
    got = resolve(aud(100_000), 7, ASSET_CLASS, ON, {7: PATH}, ORDER, None)
    [line] = got.lines
    assert (line.kind, line.reason, line.amount, line.path) == (
        "no_profile",
        "needs_member",
        aud(100_000),
        (7,),
    )
    assert got.band is None and got.profile_id is None


def test_the_composition_names_the_joint_account_reason_and_sums_exactly() -> None:
    kwargs = dict(
        position_value=aud(100_000),
        parts_value=aud(100_000),
        parts=[Part(7, "Lifecycle", aud(100_000))],
        dimension=ASSET_CLASS,
        labels=LABELS,
        on=ON,
        profiles={7: PATH},
    )
    joint = compose(**kwargs, age=None)  # type: ignore[arg-type]
    names = [line.name for line in joint.lines]
    assert "No profile: Lifecycle (a glide path needs one owning Member)" in names
    assert sum(line.amount.amount_minor for line in joint.lines) == 100_000
    one = compose(**kwargs, age=52)  # type: ignore[arg-type]
    assert one.parts[0].band == Band(52, 50, 59, False)
    assert {line.key: line.amount.amount_minor for line in one.lines if line.kind == "label"} == {
        "australian_shares": 60_000,
        "fixed_income": 40_000,
    }


# --- the age rule (ADR-0015) -----------------------------------------------------------------


def test_age_counts_whole_years_and_a_birthday_counts_from_the_day_it_falls() -> None:
    born = date(1976, 9, 30)
    assert age_on(born, date(2026, 9, 29)) == 49  # one day before the birthday
    assert age_on(born, date(2026, 9, 30)) == 50
    assert age_on(born, date(2026, 10, 1)) == 50


def test_a_leap_day_birthday_falls_on_28_february_in_a_year_without_one() -> None:
    born = date(1980, 2, 29)
    assert age_on(born, date(2027, 2, 27)) == 46
    assert age_on(born, date(2027, 2, 28)) == 47
    assert age_on(born, date(2028, 2, 28)) == 47
    assert age_on(born, date(2028, 2, 29)) == 48
