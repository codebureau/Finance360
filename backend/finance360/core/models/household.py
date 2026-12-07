"""Household (exactly one row) and Member (ADR-0009 section 2). Services live in capabilities."""

from __future__ import annotations

from datetime import date

from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from finance360.core.db import Base
from finance360.core.due import DEFAULT_LEVEL, LEVELS
from finance360.core.localtime import DEFAULT_TIME_ZONE

#: The one Household row always has this id; a CHECK constraint keeps it that way.
HOUSEHOLD_ID = 1

#: The values of the ``couple_status`` Household fact (ADR-0029 section 1).
COUPLE_STATUSES = ("single", "couple")


class Household(Base):
    __tablename__ = "household"
    __table_args__ = (
        CheckConstraint(f"id = {HOUSEHOLD_ID}", name="single_row"),
        CheckConstraint(
            f"couple_status IN ({', '.join(repr(v) for v in COUPLE_STATUSES)})",
            name="couple_status_known",
        ),
        CheckConstraint(
            f"effort_level IN ({', '.join(repr(v) for v in LEVELS)})", name="effort_level_known"
        ),
        CheckConstraint(
            "concentration_threshold_ppm IS NULL OR "
            "(concentration_threshold_ppm > 0 AND concentration_threshold_ppm <= 1000000)",
            name="concentration_threshold_range",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    #: IANA name. "Today" for the Household is the local date in this zone.
    time_zone: Mapped[str] = mapped_column(
        String(64), default=DEFAULT_TIME_ZONE, server_default=DEFAULT_TIME_ZONE
    )
    #: How much What's due asks (ADR-0020 section 3): light, steady or thorough.
    effort_level: Mapped[str] = mapped_column(String(10), server_default=DEFAULT_LEVEL)
    #: Household facts (ADR-0029 section 1). Null means "not entered": the service resolves a
    #: labelled default. Stored and audited; never an Assumption.
    couple_status: Mapped[str | None] = mapped_column(String(10))
    homeowner: Mapped[bool | None] = mapped_column(Boolean)
    principal_home_account_id: Mapped[int | None] = mapped_column(ForeignKey("account.id"))
    #: The share of the analysed value above which one exposure is highlighted (ADR-0030 section 9),
    #: in parts per million. Null means "not entered": the service shows the labelled default.
    concentration_threshold_ppm: Mapped[int | None] = mapped_column(Integer)


class Member(Base):
    __tablename__ = "member"
    __table_args__ = (CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("household.id"))
    name: Mapped[str] = mapped_column(String(200))
    date_of_birth: Mapped[date] = mapped_column(Date)
