from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column

from partner_alerts.models.base import Base


class AppSetting(Base):
    """Generic key/value store. Used today for the daily Google CSE call counter
    (key like 'cse_calls_2026-05-04', value the count as a string).

    Avoids creating bespoke single-row tables for tiny pieces of state."""

    __tablename__ = "app_setting"

    # No `id` column — the key itself is the primary key.
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
