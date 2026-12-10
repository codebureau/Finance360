"""Obligation and its lease terms (ADR-0037 section 1). Services live in
``capabilities/projection/obligations.py``.

An **Obligation** is a stated commitment that is not a loan, owned by a Member, with a ``kind_key``
from a code registry (``capabilities/projection/lease.py``; only ``novated_lease`` is registered).
Rows are edited in place; the Audit trail is the history. A Lease quote is the same row with
``status = 'quote'``: nothing here builds it yet, but the column exists so #174 needs no migration.

The lease terms are a 1:1 child table. Another kind adds its own child table. Money is integer
minor units plus a currency code; the optional amounts follow ``income_stream.take_home_annual``
(a nullable pair with a CHECK that both are set or neither).
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import BigInteger, CheckConstraint, Date, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from finance360.core.columns import money_columns, money_composite
from finance360.core.db import Base
from finance360.core.models.household import Member
from finance360.core.models.income_stream import IncomeStream
from finance360.core.money import Money

STATUSES = ("existing", "quote")
FREQUENCIES = ("weekly", "fortnightly", "monthly")


class Obligation(Base):
    __tablename__ = "obligation"
    __table_args__ = (
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint("status IN ('existing', 'quote')", name="status_known"),
        CheckConstraint(
            "start_on IS NULL OR end_on IS NULL OR end_on > start_on", name="end_after"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(Text)
    #: A key of the kind registry (``lease.KINDS``); ADR-0037 registers ``novated_lease`` only.
    kind_key: Mapped[str] = mapped_column(String(30))
    member_id: Mapped[int] = mapped_column(ForeignKey("member.id"))
    #: ``existing`` or ``quote``. A quote is excluded from every household figure.
    status: Mapped[str] = mapped_column(String(10), default="existing", server_default="existing")
    start_on: Mapped[date | None] = mapped_column(Date)
    end_on: Mapped[date | None] = mapped_column(Date)

    member: Mapped[Member] = relationship()
    lease: Mapped[ObligationLease | None] = relationship(
        back_populates="obligation", cascade="all, delete-orphan", uselist=False
    )


class ObligationLease(Base):
    __tablename__ = "obligation_lease"
    __table_args__ = (
        CheckConstraint(
            "frequency IN ('weekly', 'fortnightly', 'monthly')", name="frequency_known"
        ),
        CheckConstraint("payment_minor > 0", name="payment_positive"),
        CheckConstraint("pre_tax_portion_minor >= 0", name="pre_tax_not_negative"),
        CheckConstraint("post_tax_portion_minor >= 0", name="post_tax_not_negative"),
        CheckConstraint("residual_minor >= 0", name="residual_not_negative"),
        CheckConstraint(
            "(running_costs_minor IS NULL) = (running_costs_ccy IS NULL)", name="running_costs_pair"
        ),
        CheckConstraint(
            "running_costs_ccy IS NULL OR length(running_costs_ccy) = 3",
            name="running_costs_ccy_len",
        ),
        CheckConstraint(
            "running_costs_minor IS NULL OR running_costs_minor >= 0",
            name="running_costs_not_negative",
        ),
        CheckConstraint(
            "(taxable_value_minor IS NULL) = (taxable_value_ccy IS NULL)", name="taxable_value_pair"
        ),
        CheckConstraint(
            "taxable_value_ccy IS NULL OR length(taxable_value_ccy) = 3",
            name="taxable_value_ccy_len",
        ),
        CheckConstraint(
            "taxable_value_minor IS NULL OR taxable_value_minor >= 0",
            name="taxable_value_not_negative",
        ),
    )

    obligation_id: Mapped[int] = mapped_column(ForeignKey("obligation.id"), primary_key=True)
    #: The Salary the lease is packaged from.
    income_stream_id: Mapped[int] = mapped_column(ForeignKey("income_stream.id"))
    #: The pay period the lease is deducted in: ``weekly``, ``fortnightly`` or ``monthly``.
    frequency: Mapped[str] = mapped_column(String(12))
    payment_minor, payment_ccy = money_columns("payment")
    payment: Mapped[Money] = money_composite(payment_minor, payment_ccy)
    pre_tax_portion_minor, pre_tax_portion_ccy = money_columns("pre_tax_portion")
    pre_tax_portion: Mapped[Money] = money_composite(pre_tax_portion_minor, pre_tax_portion_ccy)
    post_tax_portion_minor, post_tax_portion_ccy = money_columns("post_tax_portion")
    post_tax_portion: Mapped[Money] = money_composite(post_tax_portion_minor, post_tax_portion_ccy)
    #: Per period and **included in** ``payment`` (informational, never added twice).
    running_costs_minor: Mapped[int | None] = mapped_column(BigInteger)
    running_costs_ccy: Mapped[str | None] = mapped_column(String(3))
    #: Due at the obligation's ``end_on``; not part of ``payment``.
    residual_minor, residual_ccy = money_columns("residual")
    residual: Mapped[Money] = money_composite(residual_minor, residual_ccy)
    #: Annual taxable value of the car fringe benefit, entered (ADR-0037 section 4).
    taxable_value_minor: Mapped[int | None] = mapped_column(BigInteger)
    taxable_value_ccy: Mapped[str | None] = mapped_column(String(3))

    obligation: Mapped[Obligation] = relationship(back_populates="lease")
    income_stream: Mapped[IncomeStream] = relationship()

    @property
    def running_costs(self) -> Money | None:
        if self.running_costs_minor is None or self.running_costs_ccy is None:
            return None
        return Money(self.running_costs_minor, self.running_costs_ccy)

    @property
    def taxable_value(self) -> Money | None:
        if self.taxable_value_minor is None or self.taxable_value_ccy is None:
            return None
        return Money(self.taxable_value_minor, self.taxable_value_ccy)
