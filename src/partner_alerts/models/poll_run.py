from datetime import datetime
from sqlalchemy import Integer, Boolean, DateTime, JSON
from sqlalchemy.orm import Mapped, mapped_column

from partner_alerts.models.base import Base


class PollRun(Base):
    """One row per scheduled poll execution. Powers the /ops dashboard
    so we can see whether the scheduler is actually running."""

    __tablename__ = "poll_run"

    id: Mapped[int] = mapped_column(primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    firms_polled: Mapped[int] = mapped_column(Integer, default=0)
    new_items: Mapped[int] = mapped_column(Integer, default=0)
    new_events: Mapped[int] = mapped_column(Integer, default=0)
    email_sent: Mapped[bool] = mapped_column(Boolean, default=False)

    # Per-firm errors captured during the run, e.g. {"Clifford Chance": "HTTP 503 ..."}.
    # NULL when everything succeeded.
    errors: Mapped[dict | None] = mapped_column(JSON, nullable=True)
