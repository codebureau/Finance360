"""What a Member's money in a Category is made of (ADR-0030 sections 8 and 10). Unit tests, no
database: the pure items the projection weights asset-class returns by.
"""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from finance360.capabilities.lookthrough.apportion import (
    AccountIn,
    LineIn,
    account_mix,
    member_mix,
)
from finance360.core.money import Money

AUD = "AUD"


def aud(minor: int) -> Money:
    return Money(minor, AUD)


def account(
    lines: list[LineIn] | None,
    shares: dict[int, int],
    *,
    category: str = "investments",
    reason: str | None = None,
    account_id: int = 1,
) -> AccountIn:
    total = sum(shares.values())
    return AccountIn(
        account_id,
        f"Account {account_id}",
        category,
        "joint" if len(shares) > 1 else "single",
        aud(total),
        tuple((m, aud(s)) for m, s in shares.items()),
        tuple(lines) if lines is not None else None,
        reason,
    )


def label(key: str, minor: int) -> LineIn:
    return LineIn("label", key, aud(minor), key)


def test_a_single_owners_account_gives_each_line_as_an_item() -> None:
    items = account_mix(
        account(
            [
                label("australian_shares", 600),
                LineIn("no_profile", None, aud(250), "No profile: Sample fund"),
                LineIn("unallocated", None, aud(150), "Unallocated"),
            ],
            {1: 1_000},
        )
    )
    assert [(i.kind, i.key, i.name, i.amount.amount_minor) for i in items[1]] == [
        ("label", "australian_shares", "australian_shares", 600),
        ("no_profile", None, "No profile: Sample fund", 250),
        ("unallocated", None, "Unallocated", 150),
    ]
    assert all(i.account == "Account 1" and i.account_id == 1 for i in items[1])


def test_an_over_allocated_account_contributes_its_parts_only() -> None:
    # Parts of 1,200 in an Account worth 1,000: Unallocated is -200, which is dropped, so the
    # Member's items are the parts at their stated values (ADR-0030 s10: normalised to their total).
    items = account_mix(
        account(
            [
                label("australian_shares", 800),
                label("cash", 400),
                LineIn("unallocated", None, aud(-200), "Unallocated"),
            ],
            {1: 1_000},
        )
    )
    assert [(i.kind, i.amount.amount_minor) for i in items[1]] == [("label", 800), ("label", 400)]


def test_an_account_with_no_look_through_is_one_not_analysed_item_with_its_reason() -> None:
    items = account_mix(account(None, {1: 700}, category="cash", reason="A cash account."))
    (item,) = items[1]
    assert (item.kind, item.key, item.name, item.amount) == (
        "not_analysed",
        None,
        "A cash account.",
        aud(700),
    )


def test_an_account_with_no_value_in_the_position_gives_nothing() -> None:
    nothing = AccountIn(1, "Gone", "cash", "single", None, (), None, "no value")
    assert account_mix(nothing) == {}


def test_a_joint_accounts_lines_split_so_each_owner_keeps_their_share_and_each_line_its_total() -> (
    None
):
    joint = account(
        [
            label("australian_shares", 601),
            label("cash", 399),
            LineIn("unallocated", None, aud(1), "Unallocated"),
        ],
        {1: 500, 2: 501},
    )
    items = account_mix(joint)
    assert sum(i.amount.amount_minor for i in items[1]) == 500
    assert sum(i.amount.amount_minor for i in items[2]) == 501
    for line in joint.lines or ():
        parts = [
            i.amount.amount_minor
            for owned in items.values()
            for i in owned
            if (i.kind, i.key) == (line.kind, line.key)
        ]
        assert sum(parts) == line.amount.amount_minor


@settings(max_examples=200, deadline=None)
@given(
    amounts=st.lists(st.integers(1, 10**9), min_size=1, max_size=5),
    shares=st.lists(st.integers(1, 10**9), min_size=1, max_size=3),
)
def test_every_owners_items_sum_to_their_share_of_the_account(
    amounts: list[int], shares: list[int]
) -> None:
    # Make the lines sum to the shares' total by putting the rest in Unallocated.
    total = sum(shares)
    parts = [a for a in amounts if a < total]
    rest = total - sum(parts)
    lines = [label(f"c{i}", a) for i, a in enumerate(parts)] + [
        LineIn("unallocated", None, aud(rest), "Unallocated")
    ]
    owned = dict(enumerate(shares, start=1))
    items = account_mix(account(lines, owned))
    for owner, share in owned.items():
        mine = sum(i.amount.amount_minor for i in items.get(owner, ()))
        if rest >= 0:
            assert mine == share
        else:  # over-allocated: the negative line is dropped, only the parts are kept
            assert 0 < mine <= sum(parts)
        assert all(i.amount.amount_minor > 0 for i in items.get(owner, ()))


def test_a_members_items_gather_over_their_accounts_in_the_categories_asked_for() -> None:
    accounts = [
        account(
            [label("australian_shares", 100), LineIn("unallocated", None, aud(0), "U")],
            {1: 100},
            account_id=1,
        ),
        account(None, {1: 40}, category="cash", reason="cash", account_id=2),
        account([label("property", 90)], {1: 90}, category="property", account_id=3),
        account([label("cash", 60)], {2: 60}, account_id=4),
    ]
    mixed = member_mix(accounts, ("investments", "cash"))
    assert set(mixed) == {(1, "investments"), (1, "cash"), (2, "investments")}  # not property
    assert [i.account_id for i in mixed[(1, "investments")]] == [1]
    assert [(i.kind, i.amount.amount_minor) for i in mixed[(1, "cash")]] == [("not_analysed", 40)]
