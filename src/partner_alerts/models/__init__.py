"""Re-export models so callers can write `from partner_alerts.models import Firm`
instead of `from partner_alerts.models.firm import Firm`. Same pattern as NS's
service packages."""

from partner_alerts.models.base import Base
from partner_alerts.models.firm import Firm
from partner_alerts.models.news_item import NewsItem
from partner_alerts.models.partner_event import PartnerEvent
from partner_alerts.models.poll_run import PollRun
from partner_alerts.models.app_setting import AppSetting

__all__ = [
    "Base",
    "Firm",
    "NewsItem",
    "PartnerEvent",
    "PollRun",
    "AppSetting",
]
