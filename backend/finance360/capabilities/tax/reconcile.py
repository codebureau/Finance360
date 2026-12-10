"""Income reconciliation: where the total package goes (ADR-0019 section 9). Pure.

From the Label totals of a Member's income statements (or the Household's: the sum of its
Members'), for one financial year:

* **Total pay before packaging** = gross pay (which is after packaging) + pre-tax packaging
  (ADR-0037 section 3). **Total package** = that + employer super. It is 100%.
* **Take-home** is the net pay the statements state. A statement that states none has it worked
  out as its remainder (its own package minus its other slices), then summed with the stated ones:
  a mixed set is exact per statement, and only a stated figure can leave Unreconciled.
* **Slices**: tax withheld (which includes the Medicare levy; a factual split is not on an income
  statement), super, pre-tax packaging (drawn only when there is some), post-tax lease costs, other
  deductions and take-home.
* **Unreconciled** = package - the slices. Always returned, signed, never netted away.

Shares come from ``core.money.allocate`` over 10**6, so the drawn shares sum to exactly 100%. The
weights are the slices, plus Unreconciled when it is positive (a gap to show on the pie). A
negative Unreconciled means the slices already exceed the package: it is **not** a slice, it is
reported as a note, and the shares then divide the slices alone. Reportable fringe benefits (a
grossed-up, notional figure) and insurance premiums paid from the super balance (not paid from pay)
are carried beside the result and take no part in it.

Shares and the Unreconciled amount are facts at gross level, not an estimate. Nothing is stored.

**The modelled take-home** (``model_pay``) is the other half of the picture, for a Member whose
Salary has an existing lease: total pay before packaging, less the pre-tax portion, less the tax the
engine works out on what is left, less the post-tax portion. It is compared with the net pay an
income statement states and with the stream's entered take-home. Each difference is signed (the
figure received less the modelled one), always given and never netted away.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from finance360.core.money import BASE_CURRENCY, Money, allocate
from finance360.core.rate import PPM, Rate

#: The slices, in the order drawn: key, name, and the label whose total is the amount. Tax withheld
#: and super are first: they are the biggest and the most stable.
SLICES: tuple[tuple[str, str, str], ...] = (
    ("tax", "Tax withheld (includes Medicare levy)", "tax_withheld"),
    ("super", "Super", "employer_super"),
    ("packaging", "Pre-tax packaging", "pre_tax_packaging"),
    ("lease", "Novated lease costs (post-tax)", "novated_lease_post_tax"),
    ("other", "Other deductions", "payroll_other_deductions"),
    ("take_home", "Take-home", "net_pay_received"),
)
UNRECONCILED = "unreconciled"
#: Drawn only when it has an amount, so a Member with no packaging sees what they always did.
OPTIONAL_SLICES = ("packaging",)


@dataclass(frozen=True)
class Slice:
    key: str
    name: str
    amount: Money
    #: Parts per million of the drawn whole, or ``None`` when it is not drawn.
    share_ppm: int | None


@dataclass(frozen=True)
class IncomeReconciliation:
    member_id: int | None
    #: Gross payments on the income statements: after packaging.
    gross_pay: Money
    employer_super: Money
    #: Gross pay plus pre-tax packaging, plus employer super.
    package: Money
    #: The slices, then Unreconciled when it is positive. In drawing order.
    slices: tuple[Slice, ...]
    #: Package minus the five slices. Signed. Always present.
    unreconciled: Money
    #: Beside the pie, not in it.
    reportable_fringe_benefits: Money
    #: A note under the pie, not in it.
    super_insurance_premiums: Money
    #: The part of Take-home that is the remainder of statements that state no net pay (worked out
    #: per statement, then summed). Zero when every statement states it.
    take_home_worked_out: Money = Money.zero(BASE_CURRENCY)
    #: The part of the package a lease took before tax (zero when none).
    pre_tax_packaging: Money = Money.zero(BASE_CURRENCY)

    @property
    def total_pay(self) -> Money:
        """Total pay before packaging: gross pay plus pre-tax packaging."""
        return self.gross_pay + self.pre_tax_packaging

    @property
    def unreconciled_share_ppm(self) -> int | None:
        for item in self.slices:
            if item.key == UNRECONCILED:
                return item.share_ppm
        return None

    @property
    def has_figures(self) -> bool:
        return bool(self.package.amount_minor) or any(s.amount.amount_minor for s in self.slices)


def _get(totals: Mapping[str, Money], label: str) -> Money:
    return totals.get(label, Money.zero(BASE_CURRENCY))


def shares_ppm(amounts: Sequence[Money]) -> list[int]:
    """The amounts as parts per million of their sum, summing to exactly ``PPM`` (or all zero when
    there is nothing to share). Largest remainder, via ``allocate``."""
    weights = {i: a.amount_minor for i, a in enumerate(amounts)}
    if sum(weights.values()) <= 0:
        return [0] * len(amounts)
    parts = allocate(Money(PPM, BASE_CURRENCY), weights)
    return [parts[i].amount_minor for i in range(len(amounts))]


def reconcile(
    totals: Mapping[str, Money],
    member_id: int | None = None,
    worked_out: Money | None = None,
) -> IncomeReconciliation:
    """The reconciliation of one set of Label totals (a Member's, or summed for the Household).

    ``worked_out`` is the take-home of the statements that state no net pay, each worked out as its
    own package minus its other slices. It is added to the stated net pay, so a statement that
    states nothing never shows as Unreconciled, and a stated one still does.
    """
    zero = Money.zero(BASE_CURRENCY)
    worked_out = worked_out or zero
    gross = _get(totals, "salary")
    employer_super = _get(totals, "employer_super")
    packaging = _get(totals, "pre_tax_packaging")
    package = gross + packaging + employer_super
    amounts = [
        (key, name, _get(totals, label) + (worked_out if key == "take_home" else zero))
        for key, name, label in SLICES
        if key not in OPTIONAL_SLICES or _get(totals, label).amount_minor
    ]
    accounted = Money.zero(BASE_CURRENCY)
    for _, _, amount in amounts:
        accounted = accounted + amount
    unreconciled = package - accounted

    drawn = list(amounts)
    if unreconciled.amount_minor > 0:
        drawn.append((UNRECONCILED, "Unreconciled", unreconciled))
    parts = shares_ppm([amount for _, _, amount in drawn])
    slices = tuple(
        Slice(key, name, amount, share)
        for (key, name, amount), share in zip(drawn, parts, strict=True)
    )
    return IncomeReconciliation(
        member_id,
        gross,
        employer_super,
        package,
        slices,
        unreconciled,
        _get(totals, "reportable_fringe_benefits"),
        _get(totals, "super_insurance_premiums"),
        worked_out,
        packaging,
    )


def reconcile_household(
    members: Sequence[Mapping[str, Money]], worked_out: Sequence[Money] = ()
) -> IncomeReconciliation:
    """The Household: its Members' Label totals and worked-out take-home summed, then reconciled
    once."""
    summed: dict[str, Money] = {}
    for totals in members:
        for label, amount in totals.items():
            summed[label] = summed.get(label, Money.zero(BASE_CURRENCY)) + amount
    worked_out_total = Money.zero(BASE_CURRENCY)
    for amount in worked_out:
        worked_out_total = worked_out_total + amount
    return reconcile(summed, None, worked_out_total)


@dataclass(frozen=True)
class ModelledPay:
    """One Member's pay worked out from their Salary and its lease, for one financial year."""

    member_id: int
    #: The Salary's gross for the year, before packaging.
    total_pay: Money
    pre_tax_packaging: Money
    #: Total pay less the pre-tax portion (never below nil).
    taxable_salary: Money
    #: Tax (income tax, Medicare levy, surcharge) the engine works out on the taxable salary alone.
    #: ``None`` when it cannot be estimated for the year (``tax_note`` says why).
    tax: Money | None
    tax_note: str
    post_tax_lease: Money
    #: Taxable salary less tax less the post-tax portion; ``None`` when ``tax`` is.
    take_home: Money | None
    #: The Salary's entered take-home for the year (``None`` when none is entered).
    entered_take_home: Money | None
    #: Net pay the year's income statements state (``None`` when none states it).
    net_pay_received: Money | None

    @property
    def unreconciled_vs_entered(self) -> Money | None:
        """Entered take-home less modelled: signed, never hidden."""
        if self.take_home is None or self.entered_take_home is None:
            return None
        return self.entered_take_home - self.take_home

    @property
    def unreconciled_vs_received(self) -> Money | None:
        """Net pay received less modelled: signed, never hidden."""
        if self.take_home is None or self.net_pay_received is None:
            return None
        return self.net_pay_received - self.take_home


def model_pay(
    member_id: int,
    total_pay: Money,
    pre_tax: Money,
    post_tax: Money,
    tax: Money | None,
    tax_note: str,
    entered_take_home: Money | None,
    net_pay_received: Money | None,
) -> ModelledPay:
    """The modelled flow: total pay less pre-tax, tax and post-tax is take-home, to the cent."""
    zero = Money.zero(BASE_CURRENCY)
    taxable = total_pay - pre_tax
    if taxable.amount_minor < 0:
        taxable = zero
    take_home = None if tax is None else taxable - tax - post_tax
    return ModelledPay(
        member_id,
        total_pay,
        pre_tax,
        taxable,
        tax,
        tax_note,
        post_tax,
        take_home,
        entered_take_home,
        net_pay_received,
    )


def percent_text(share_ppm: int) -> str:
    """A share as a percent with up to four decimals, no trailing zeros (``12.5``)."""
    return Rate(share_ppm).to_percent()
