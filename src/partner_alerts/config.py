import os
from dataclasses import dataclass
from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    anthropic_api_key: str
    google_api_key: str
    google_cse_id: str
    resend_api_key: str
    alert_recipients: list[str]
    alert_from_email: str
    database_url: str
    poll_interval_minutes: int
    linkedin_search_daily_cap: int


def _require(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Required env var {name} is not set")
    return value


def load_config() -> Config:
    load_dotenv()
    return Config(
        anthropic_api_key=_require("ANTHROPIC_API_KEY"),
        google_api_key=_require("GOOGLE_API_KEY"),
        google_cse_id=_require("GOOGLE_CSE_ID"),
        resend_api_key=_require("RESEND_API_KEY"),
        alert_recipients=[
            e.strip() for e in _require("ALERT_RECIPIENTS").split(",") if e.strip()
        ],
        alert_from_email=_require("ALERT_FROM_EMAIL"),
        database_url=_require("DATABASE_URL"),
        poll_interval_minutes=int(os.environ.get("POLL_INTERVAL_MINUTES", "60")),
        linkedin_search_daily_cap=int(
            os.environ.get("LINKEDIN_SEARCH_DAILY_CAP", "90")
        ),
    )