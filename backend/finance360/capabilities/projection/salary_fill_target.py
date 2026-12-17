"""The ``projection.salary`` Fill target (ADR-0026 section 4, issue #173): what the Salary form can
be filled with from a payslip Reading, so a payslip Document profile is data and needs no code.

Plain data, built here beside the form it describes. Projection may not import Document intake
(ADR-0024 section 7), so ``main.py``, the composition root, turns this into a ``FillTarget`` and
registers it before the Document profiles that name it.

A payslip covers one pay period plus year-to-date totals, so it fills only the Salary's **gross
pay**, annualised from the period's pay and its frequency (the Salary's gross is before packaging,
ADR-0037 section 2). It is never a Tax record: the year-to-date figures are for information, and a
Tax record wins over the Salary for its Member and year (ADR-0037 section 3).
"""

from __future__ import annotations

from finance360.capabilities.projection.income_stream_link_kind import KEY as LINK_KIND

KEY = "projection.salary"
TITLE = "Salary"
#: A payslip is one pay period, not a financial year a Reading is checked against.
HAS_PERIOD = False

#: ``(key, type)``. Amounts are for one pay period, except the two year-to-date figures.
#: ``frequency`` is the pay period's word as the payslip prints it. ``gross_pay`` is the pay
#: before packaging; ``taxable_pay`` (after pre-tax packaging) lets a profile check that.
FIELDS: tuple[tuple[str, str], ...] = (
    ("frequency", "text"),
    ("gross_pay", "money"),
    ("pre_tax_packaging", "money"),
    ("taxable_pay", "money"),
    ("post_tax_lease", "money"),
    ("ytd_gross", "money"),
    ("ytd_tax_withheld", "money"),
)
ROW_GROUPS: tuple[()] = ()

__all__ = ["FIELDS", "HAS_PERIOD", "KEY", "LINK_KIND", "ROW_GROUPS", "TITLE"]
