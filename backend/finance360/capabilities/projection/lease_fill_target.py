"""The ``projection.lease`` Fill target (ADR-0037 section 1, ADR-0026 section 4): what the lease
form can be filled with from a Reading, so a lease schedule or quote Document profile (#173) is
data and needs no code.

Plain data, built here beside the form it describes. Projection may not import Document intake
(ADR-0024 section 7), so ``main.py``, the composition root, turns this into a ``FillTarget`` and
registers it before the Document profiles that name it. The lease form and the Lease quote form both
read a Reading into themselves (#192): ``frequency`` is the printed word, which the form maps onto
its own pay periods (a word it does not recognise is left for the owner to choose), and the dates
are exact calendar dates.
"""

from __future__ import annotations

from finance360.capabilities.projection.lease_link_kind import KEY as LINK_KIND

KEY = "projection.lease"
TITLE = "Novated lease"
#: A lease has start and end dates, not a financial year a Reading is checked against.
HAS_PERIOD = False

#: ``(key, type)``: the form's figures. Amounts are per pay period except the residual and the
#: annual taxable value; ``frequency`` is the pay period's word, as the lessor prints it.
FIELDS: tuple[tuple[str, str], ...] = (
    ("frequency", "text"),
    ("payment", "money"),
    ("pre_tax_portion", "money"),
    ("post_tax_portion", "money"),
    ("running_costs", "money"),
    ("residual", "money"),
    ("taxable_value", "money"),
    ("start_on", "date"),
    ("end_on", "date"),
)
ROW_GROUPS: tuple[()] = ()

__all__ = ["FIELDS", "HAS_PERIOD", "KEY", "LINK_KIND", "ROW_GROUPS", "TITLE"]
