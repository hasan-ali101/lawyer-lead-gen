from datetime import datetime
from sqlalchemy import String, Boolean, DateTime, ForeignKey, JSON, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from partner_alerts.models.base import Base
from partner_alerts.models.firm import Firm


class NewsItem(Base):
    __tablename__ = "news_item"

    # Table-level constraint: source_url must be unique across all rows.
    # If our crawler tries to insert a duplicate, the database itself rejects it
    # with IntegrityError. Deduplication enforced at the DB layer, not in app code.
    __table_args__ = (
        UniqueConstraint("source_url", name="uq_news_item_source_url"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    firm_id: Mapped[int] = mapped_column(ForeignKey("firm.id"))
    source_url: Mapped[str] = mapped_column(String(1000))
    title: Mapped[str] = mapped_column(String(500))

    # `published_at` may be missing — some firms' RSS feeds don't include dates.
    # `first_seen_at` is when WE first saw it, so it's always populated.
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime)

    # The raw JSON the AI returned. Stored as-is for debugging and future re-analysis
    # (if we improve the prompt later, we can re-classify without re-fetching articles).
    classification_result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    is_partner_news: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    classified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # The other side of the Firm.news_items relationship.
    # `back_populates="news_items"` matches the attribute name on Firm.
    firm: Mapped[Firm] = relationship(back_populates="news_items")

    # Forward reference (in quotes) because PartnerEvent isn't defined yet.
    events: Mapped[list["PartnerEvent"]] = relationship(back_populates="news_item")