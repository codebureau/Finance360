"""The ``reference.exposure_profile`` Fill target (ADR-0034 sections 3, 5, 7): what an Instrument's
Exposure profile form can be filled with from a fund factsheet Reading.

Plain data, built here beside the form it describes. Reference may not import Document intake
(ADR-0024 section 7), so ``main.py``, the composition root, turns this into a ``FillTarget`` and
registers it before the Document profiles that name it.

**One row group per Dimension**, built from the seeded vocabulary (``core.exposure_vocab``), so a
seeded Dimension is a group with no further code. Each group has a ``label`` column (text, with the
Dimension's labels as its vocabulary: a profile maps factsheet wording onto them) and a ``weight``
column (percent). The group's check is **owned here**, not by a profile: the weights add up to 100%
within ``WEIGHT_TOLERANCE_PPM``, passed in at declaration so a profile (which an AI or a
conversation may write) cannot loosen it. The instrument is the page's, never read from the
document, so the only field is the as-at date.
"""

from __future__ import annotations

from typing import NamedTuple

from finance360.capabilities.reference.link_kinds import EXPOSURE_PROFILE_KEY as LINK_KIND
from finance360.core.exposure import WEIGHT_TOLERANCE_PPM
from finance360.core.exposure_vocab import DIMENSIONS
from finance360.core.rate import PPM

KEY = "reference.exposure_profile"
TITLE = "Exposure profile"
#: A profile has an as-at date, not a financial year to check a Reading against.
HAS_PERIOD = False

#: ``(key, type)``: the as-at date of the factsheet (a printed date; never today).
FIELDS: tuple[tuple[str, str], ...] = (("as_at", "date"),)


class Column(NamedTuple):
    """A row group column, in the shape of the Document registry's ``TargetColumn``."""

    key: str
    type: str
    required: bool
    scale: int | None = None
    vocabulary: tuple[tuple[str, str], ...] | None = None


class Check(NamedTuple):
    """A row check, in the shape of the Document registry's ``RowCheck``."""

    kind: str
    column: str
    tolerance: int
    unit: str
    per_row: bool = False
    field: str | None = None
    value: int | None = None


class RowGroup(NamedTuple):
    key: str
    title: str
    columns: tuple[Column, ...]
    checks: tuple[Check, ...]


def _group(key: str, name: str, labels: tuple[tuple[str, str], ...]) -> RowGroup:
    return RowGroup(
        key,
        f"{name} weights",
        (Column("label", "text", True, None, labels), Column("weight", "percent", True)),
        # Each Dimension adds up to 100%, a point either way allowed (published figures round).
        (Check("sum_to_value", "weight", WEIGHT_TOLERANCE_PPM, "ppm", False, None, PPM),),
    )


ROW_GROUPS: tuple[RowGroup, ...] = tuple(_group(d.key, d.name, d.labels) for d in DIMENSIONS)

__all__ = ["FIELDS", "HAS_PERIOD", "KEY", "LINK_KIND", "ROW_GROUPS", "TITLE"]
