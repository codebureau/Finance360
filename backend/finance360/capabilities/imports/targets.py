"""The Import target registry (ADR-0036 section 2).

An **Import target** is what an Import profile maps a column file onto: which Stream, which
**closed kinds** a row may take and the **expected sign** of each, which fields a profile must map,
whether Transactions from it may derive a balance (``balance_source``) and whether a mapped
Description is stored (``keeps_description``). Declared once here, as a plain list, like the Fill
targets: a second target is one more entry, and nothing else changes. No framework.

Pure data and two pure helpers: no database and no I/O.
"""

from __future__ import annotations

from dataclasses import dataclass

POSITIVE, NEGATIVE = "positive", "negative"

#: The fields every target maps. ``description`` is a located column whose handling the target
#: decides (``keeps_description``); the others must be mapped.
REQUIRED_FIELDS = ("date", "type", "amount")
OPTIONAL_FIELDS = ("description",)


@dataclass(frozen=True)
class ImportTarget:
    key: str
    title: str
    #: The Stream its rows go to (ADR-0013 section 2).
    stream: str
    #: ``(kind, expected sign)``: the kinds a profile may map a Type to.
    kinds: tuple[tuple[str, str], ...]
    #: Whether Transactions from it may derive an Account's balance. ``False``: the balance comes
    #: from a statement, and the staged view says the file is not a balance.
    balance_source: bool
    #: Whether a mapped Description is stored on the Transaction.
    keeps_description: bool
    #: The Category keys of the Accounts it suits (``Account.category.key``).
    account_categories: tuple[str, ...]

    def kind_names(self) -> tuple[str, ...]:
        return tuple(k for k, _ in self.kinds)

    def expected_sign(self, kind: str) -> str | None:
        return dict(self.kinds).get(kind)


SUPER_TRANSACTIONS = ImportTarget(
    key="super_transactions",
    title="Super transactions",
    stream="cash",
    kinds=(
        ("concessional_contribution", POSITIVE),
        ("non_concessional_contribution", POSITIVE),
        ("division_293_release", NEGATIVE),
        ("roll_in", POSITIVE),
        ("roll_out", NEGATIVE),
        ("fee", NEGATIVE),
    ),
    balance_source=False,
    keeps_description=False,
    account_categories=("superannuation",),
)

TARGETS: tuple[ImportTarget, ...] = (SUPER_TRANSACTIONS,)

#: Said wherever a file from a target with ``balance_source=False`` is shown.
NOT_A_BALANCE = "Contributions and movements, not a balance."


def get(key: str) -> ImportTarget | None:
    return next((t for t in TARGETS if t.key == key), None)


def sign_matches(expected: str, minor: int) -> bool:
    """Whether a non-zero amount has the sign a kind expects. Zero never reaches here (a zero row
    is a marker and is skipped), so it matches neither."""
    return (expected == POSITIVE and minor > 0) or (expected == NEGATIVE and minor < 0)
