from datetime import datetime, date
from sqlalchemy import String, DateTime, Date, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from partner_alerts.models.base import Base
from partner_alerts.models.news_item import NewsItem


class PartnerEvent(Base):
    __tablename__ = "partner_event"

    id: Mapped[int] = mapped_column(primary_key=True)
    news_item_id: Mapped[int] = mapped_column(ForeignKey("news_item.id"))
    person_name: Mapped[str] = mapped_column(String(200))

    # 'promotion' or 'lateral_in' — we don't use a SQL ENUM because SQLite's
    # ENUM support is awkward; a plain string with app-side validation is simpler.
    event_type: Mapped[str] = mapped_column(String(50))

    practice_area: Mapped[str | None] = mapped_column(String(200), nullable=True)
    office: Mapped[str] = mapped_column(String(200))
    previous_firm: Mapped[str | None] = mapped_column(String(200), nullable=True)

    # Text vs String(N): String has a max length cap; Text is unbounded.
    # Summary length isn't predictable, so Text is the safer choice.
    summary: Mapped[str] = mapped_column(Text)

    linkedin_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # Date (just the date, no time) vs DateTime (date + time).
    # The article was published on a specific day; we don't care about the hour.
    event_date: Mapped[date] = mapped_column(Date)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    news_item: Mapped[NewsItem] = relationship(back_populates="events")
