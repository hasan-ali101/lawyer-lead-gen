# Law Firm Partner Alerts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a single-container Flask service that hourly polls UK law firm news pages for partner promotion and lateral-arrival events, enriches them with LinkedIn URLs, writes them to SQLite, emails a digest, and exposes a read-only dashboard.

**Architecture:** Single Flask process runs both the dashboard and an in-process `apscheduler` job. Each poll run crawls every active firm (RSS where available, AI-generated CSS selectors otherwise), classifies new items via Claude Haiku, enriches partner events with Google Custom Search for LinkedIn URLs, persists to SQLite, and sends one email per run if any events were created.

**Tech Stack:** Python 3.12, Flask 3, SQLAlchemy 2, SQLite, apscheduler 3, httpx, feedparser, trafilatura, beautifulsoup4 + lxml, anthropic SDK, resend SDK, Jinja2, pytest, pytest-httpx, `uv` for dependency management.

**File layout:**

```
pyproject.toml
Dockerfile
fly.toml
.env.example
.gitignore
law-firms.tsv                          # (already exists)
docs/superpowers/specs/…                # (already exists)
src/partner_alerts/
  __init__.py
  config.py                            # env var loading
  db.py                                # SQLAlchemy engine + session
  models.py                            # 5 ORM models
  uk_filter.py                         # is_uk_office() pure function
  extractor.py                         # trafilatura wrapper + feed + selector parsing
  onboarding.py                        # feed probe + AI selector gen + validation
  crawler.py                           # per-firm crawl + dedupe
  classifier.py                        # Haiku classification
  enricher.py                          # Google CSE → LinkedIn URL
  notifier.py                          # Jinja render + Resend send
  pipeline.py                          # orchestrates one poll run
  scheduler.py                         # apscheduler wiring
  app.py                               # Flask factory + routes
  cli.py                               # click-based CLI
  templates/
    base.html
    dashboard.html
    ops.html
    email.html
    email.txt
tests/
  __init__.py
  conftest.py                          # fixtures: tmp DB, fake AI, fake Resend, fake CSE
  fixtures/
    firm_news_rss.xml
    firm_news_page.html
    partner_promotion_article.html
    non_partner_article.html
  test_config.py
  test_models.py
  test_uk_filter.py
  test_extractor.py
  test_onboarding.py
  test_crawler.py
  test_classifier.py
  test_enricher.py
  test_notifier.py
  test_pipeline.py
  test_cli.py
  test_web.py
```

Each file has a single responsibility. Tests mirror the module layout.

Where the plan shows Python/Flask/SQLAlchemy idioms that may be new to a Python-learning developer, brief inline comments are included. They're not tutorial-length — execute with the `superpowers:subagent-driven-development` skill if you want deeper explanations between tasks.

---

### Task 1: Project scaffold

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `.env.example`, `src/partner_alerts/__init__.py`, `tests/__init__.py`

- [ ] **Step 1: Verify `uv` is installed**

Run: `uv --version`
Expected: prints a version (0.4+). If not installed: `curl -LsSf https://astral.sh/uv/install.sh | sh`.

- [ ] **Step 2: Create `pyproject.toml`**

```toml
[project]
name = "partner-alerts"
version = "0.1.0"
description = "UK law firm partner alerts for lead-gen"
requires-python = ">=3.12"
dependencies = [
    "flask>=3.0",
    "sqlalchemy>=2.0",
    "apscheduler>=3.10",
    "httpx>=0.27",
    "feedparser>=6.0",
    "trafilatura>=1.12",
    "beautifulsoup4>=4.12",
    "lxml>=5.0",
    "anthropic>=0.40",
    "resend>=2.4",
    "python-dotenv>=1.0",
    "click>=8.1",
]

[dependency-groups]
dev = [
    "pytest>=8.0",
    "pytest-httpx>=0.30",
    "pytest-mock>=3.12",
]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/partner_alerts"]

[tool.pytest.ini_options]
pythonpath = ["src"]
testpaths = ["tests"]
```

- [ ] **Step 3: Create `.gitignore`**

```
.venv/
__pycache__/
*.pyc
.pytest_cache/
data/
*.db
.env
.DS_Store
dist/
*.egg-info/
```

- [ ] **Step 4: Create `.env.example`**

```
ANTHROPIC_API_KEY=
GOOGLE_API_KEY=
GOOGLE_CSE_ID=
RESEND_API_KEY=
ALERT_RECIPIENTS=hasan@novawm.com
DATABASE_URL=sqlite:///data/app.db
POLL_INTERVAL_MINUTES=60
LINKEDIN_SEARCH_DAILY_CAP=90
ALERT_FROM_EMAIL=alerts@novawm.com
```

- [ ] **Step 5: Create empty `__init__.py` files**

```bash
mkdir -p src/partner_alerts tests data
touch src/partner_alerts/__init__.py tests/__init__.py
```

- [ ] **Step 6: Sync dependencies**

Run: `uv sync`
Expected: creates `.venv/`, resolves and installs packages.

- [ ] **Step 7: Run pytest to confirm scaffold is sane**

Run: `uv run pytest`
Expected: "no tests ran" (exit code 5 or 0, not a crash).

- [ ] **Step 8: Commit**

```bash
git add pyproject.toml .gitignore .env.example src/partner_alerts/__init__.py tests/__init__.py
git commit -m "scaffold: project layout, dependencies, and test harness"
```

---

### Task 2: Config loader

**Files:**
- Create: `src/partner_alerts/config.py`
- Test: `tests/test_config.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_config.py
import pytest
from partner_alerts.config import Config, load_config


def test_load_config_reads_env(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "ak_test")
    monkeypatch.setenv("GOOGLE_API_KEY", "gk_test")
    monkeypatch.setenv("GOOGLE_CSE_ID", "cse_test")
    monkeypatch.setenv("RESEND_API_KEY", "rs_test")
    monkeypatch.setenv("ALERT_RECIPIENTS", "a@x.com,b@x.com")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    monkeypatch.setenv("POLL_INTERVAL_MINUTES", "60")
    monkeypatch.setenv("LINKEDIN_SEARCH_DAILY_CAP", "90")
    monkeypatch.setenv("ALERT_FROM_EMAIL", "from@x.com")

    cfg = load_config()
    assert cfg.anthropic_api_key == "ak_test"
    assert cfg.alert_recipients == ["a@x.com", "b@x.com"]
    assert cfg.poll_interval_minutes == 60
    assert cfg.linkedin_search_daily_cap == 90


def test_load_config_missing_required(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        load_config()
```

- [ ] **Step 2: Run the test and verify it fails**

Run: `uv run pytest tests/test_config.py -v`
Expected: ImportError (module doesn't exist yet).

- [ ] **Step 3: Implement `config.py`**

```python
# src/partner_alerts/config.py
import os
from dataclasses import dataclass
from dotenv import load_dotenv

# Immutable container for settings. frozen=True makes it hashable + prevents
# accidental mutation — closest Python gets to a TypeScript `Readonly<>` type.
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
    # load_dotenv is a no-op if the file doesn't exist (e.g. in production),
    # so it's safe to call unconditionally.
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
```

- [ ] **Step 4: Run tests and verify they pass**

Run: `uv run pytest tests/test_config.py -v`
Expected: both tests PASS.

- [ ] **Step 5: Commit**

```bash
git add src/partner_alerts/config.py tests/test_config.py
git commit -m "feat: config loader with required env var validation"
```

---

### Task 3: Database + ORM models

**Files:**
- Create: `src/partner_alerts/db.py`, `src/partner_alerts/models.py`, `tests/conftest.py`
- Test: `tests/test_models.py`

- [ ] **Step 1: Write `conftest.py` with a fresh-DB fixture**

```python
# tests/conftest.py
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from partner_alerts.models import Base


@pytest.fixture
def db_session(tmp_path):
    """Each test gets its own on-disk SQLite file; torn down at end of test."""
    db_path = tmp_path / "test.db"
    engine = create_engine(f"sqlite:///{db_path}", future=True)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
```

- [ ] **Step 2: Write the failing test**

```python
# tests/test_models.py
from datetime import datetime, date
from partner_alerts.models import Firm, NewsItem, PartnerEvent, PollRun, AppSetting


def test_create_firm(db_session):
    firm = Firm(
        name="Clifford Chance",
        website="https://www.cliffordchance.com",
        news_url="https://www.cliffordchance.com/news.html",
        active=True,
    )
    db_session.add(firm)
    db_session.commit()
    assert firm.id is not None
    assert firm.feed_url is None
    assert firm.extraction_config is None


def test_news_item_unique_source_url(db_session):
    firm = Firm(name="X", website="http://x.com", news_url="http://x.com/news", active=True)
    db_session.add(firm)
    db_session.commit()

    item1 = NewsItem(
        firm_id=firm.id,
        source_url="http://x.com/a",
        title="A",
        first_seen_at=datetime.utcnow(),
    )
    db_session.add(item1)
    db_session.commit()

    item2 = NewsItem(
        firm_id=firm.id,
        source_url="http://x.com/a",  # duplicate
        title="B",
        first_seen_at=datetime.utcnow(),
    )
    db_session.add(item2)
    import pytest
    from sqlalchemy.exc import IntegrityError
    with pytest.raises(IntegrityError):
        db_session.commit()


def test_partner_event_fields(db_session):
    firm = Firm(name="X", website="http://x.com", news_url="http://x.com/news", active=True)
    db_session.add(firm)
    db_session.flush()
    item = NewsItem(
        firm_id=firm.id,
        source_url="http://x.com/a",
        title="A",
        first_seen_at=datetime.utcnow(),
    )
    db_session.add(item)
    db_session.flush()

    event = PartnerEvent(
        news_item_id=item.id,
        person_name="Jane Doe",
        event_type="promotion",
        office="London",
        summary="Promoted to partner",
        event_date=date(2026, 4, 20),
    )
    db_session.add(event)
    db_session.commit()
    assert event.id is not None
    assert event.linkedin_url is None


def test_poll_run_roundtrip(db_session):
    run = PollRun(
        started_at=datetime.utcnow(),
        firms_polled=0,
        new_items=0,
        new_events=0,
        email_sent=False,
    )
    db_session.add(run)
    db_session.commit()
    assert run.id is not None


def test_app_setting(db_session):
    setting = AppSetting(key="last_run", value="2026-04-20T12:00:00")
    db_session.add(setting)
    db_session.commit()
    fetched = db_session.get(AppSetting, "last_run")
    assert fetched.value == "2026-04-20T12:00:00"
```

- [ ] **Step 3: Run — expect failure**

Run: `uv run pytest tests/test_models.py -v`
Expected: ImportError.

- [ ] **Step 4: Implement `models.py`**

```python
# src/partner_alerts/models.py
from datetime import datetime, date
from sqlalchemy import (
    String, Integer, Boolean, DateTime, Date, ForeignKey, JSON, Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


# Base class all models inherit from — SQLAlchemy 2.x style. Analogous to
# extending a base Model class in an ORM like TypeORM.
class Base(DeclarativeBase):
    pass


class Firm(Base):
    __tablename__ = "firm"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    website: Mapped[str] = mapped_column(String(500))
    news_url: Mapped[str] = mapped_column(String(500))
    feed_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    extraction_config: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    news_items: Mapped[list["NewsItem"]] = relationship(back_populates="firm")


class NewsItem(Base):
    __tablename__ = "news_item"
    __table_args__ = (UniqueConstraint("source_url", name="uq_news_item_source_url"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    firm_id: Mapped[int] = mapped_column(ForeignKey("firm.id"))
    source_url: Mapped[str] = mapped_column(String(1000))
    title: Mapped[str] = mapped_column(String(500))
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime)
    classification_result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    is_partner_news: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    classified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    firm: Mapped[Firm] = relationship(back_populates="news_items")
    events: Mapped[list["PartnerEvent"]] = relationship(back_populates="news_item")


class PartnerEvent(Base):
    __tablename__ = "partner_event"
    id: Mapped[int] = mapped_column(primary_key=True)
    news_item_id: Mapped[int] = mapped_column(ForeignKey("news_item.id"))
    person_name: Mapped[str] = mapped_column(String(200))
    event_type: Mapped[str] = mapped_column(String(50))  # 'promotion' | 'lateral_in'
    practice_area: Mapped[str | None] = mapped_column(String(200), nullable=True)
    office: Mapped[str] = mapped_column(String(200))
    previous_firm: Mapped[str | None] = mapped_column(String(200), nullable=True)
    summary: Mapped[str] = mapped_column(Text)
    linkedin_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    event_date: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    news_item: Mapped[NewsItem] = relationship(back_populates="events")


class PollRun(Base):
    __tablename__ = "poll_run"
    id: Mapped[int] = mapped_column(primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    firms_polled: Mapped[int] = mapped_column(Integer, default=0)
    new_items: Mapped[int] = mapped_column(Integer, default=0)
    new_events: Mapped[int] = mapped_column(Integer, default=0)
    email_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    errors: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class AppSetting(Base):
    __tablename__ = "app_setting"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
```

- [ ] **Step 5: Implement `db.py`**

```python
# src/partner_alerts/db.py
from contextlib import contextmanager
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from partner_alerts.config import Config
from partner_alerts.models import Base


def build_engine(config: Config):
    # future=True is the 2.x style; explicit to avoid deprecation warnings.
    return create_engine(config.database_url, future=True)


def init_db(engine) -> None:
    """Idempotent: creates tables if they don't exist."""
    Base.metadata.create_all(engine)


def make_session_factory(engine):
    return sessionmaker(bind=engine, expire_on_commit=False)


@contextmanager
def session_scope(session_factory):
    """Context manager that commits on success, rolls back on exception."""
    session = session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
```

- [ ] **Step 6: Run tests**

Run: `uv run pytest tests/test_models.py -v`
Expected: all 5 tests PASS.

- [ ] **Step 7: Commit**

```bash
git add src/partner_alerts/models.py src/partner_alerts/db.py tests/conftest.py tests/test_models.py
git commit -m "feat: SQLAlchemy models for firm, news_item, partner_event, poll_run, app_setting"
```

---

### Task 4: UK office filter

**Files:**
- Create: `src/partner_alerts/uk_filter.py`
- Test: `tests/test_uk_filter.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_uk_filter.py
import pytest
from partner_alerts.uk_filter import is_uk_office


@pytest.mark.parametrize("office,expected", [
    ("London", True),
    ("Manchester", True),
    ("Edinburgh, UK", True),
    ("United Kingdom", True),
    ("London, United Kingdom", True),
    ("Birmingham", True),
    ("Leeds", True),
    ("Glasgow", True),
    ("Cambridge, UK", True),
    ("New York", False),
    ("Dubai", False),
    ("Hong Kong", False),
    ("Paris", False),
    ("", False),
    (None, False),
    ("Frankfurt", False),
])
def test_is_uk_office(office, expected):
    assert is_uk_office(office) is expected
```

- [ ] **Step 2: Run — expect failure**

Run: `uv run pytest tests/test_uk_filter.py -v`
Expected: ImportError.

- [ ] **Step 3: Implement `uk_filter.py`**

```python
# src/partner_alerts/uk_filter.py

# Covers the offices UK law firms actually have. Conservative: if the office
# field is unrecognised, we treat it as non-UK and skip, rather than risk
# cluttering the lead list with non-UK hits.
UK_CITIES = frozenset({
    "london", "manchester", "birmingham", "leeds", "liverpool",
    "edinburgh", "glasgow", "aberdeen", "belfast", "cardiff",
    "bristol", "cambridge", "oxford", "newcastle", "sheffield",
})

UK_COUNTRY_MARKERS = ("uk", "united kingdom", "england", "scotland", "wales", "northern ireland")


def is_uk_office(office: str | None) -> bool:
    if not office:
        return False
    lowered = office.lower()
    if any(marker in lowered for marker in UK_COUNTRY_MARKERS):
        return True
    # City match must be a word, not a substring (avoid matching "Londonderry"
    # -> "london", though here Londonderry is actually in NI so would match via
    # "northern ireland" marker anyway).
    tokens = {t.strip(",. ") for t in lowered.replace("/", " ").split()}
    return bool(tokens & UK_CITIES)
```

- [ ] **Step 4: Run tests**

Run: `uv run pytest tests/test_uk_filter.py -v`
Expected: all parameterised cases PASS.

- [ ] **Step 5: Commit**

```bash
git add src/partner_alerts/uk_filter.py tests/test_uk_filter.py
git commit -m "feat: UK office filter with conservative fallback"
```

---

### Task 5: Trafilatura article text extractor

**Files:**
- Create: `src/partner_alerts/extractor.py` (partial — article text only for now)
- Test: `tests/test_extractor.py` (partial)
- Create: `tests/fixtures/partner_promotion_article.html`, `tests/fixtures/non_partner_article.html`

- [ ] **Step 1: Create fixture HTML files**

`tests/fixtures/partner_promotion_article.html`:

```html
<!DOCTYPE html>
<html><head><title>2026 Partner Promotions</title></head>
<body>
<nav>Home · News · About</nav>
<main>
<article>
<h1>Clifford Chance announces 2026 partner promotions</h1>
<p class="byline">Published 20 April 2026 · London</p>
<p>Clifford Chance is pleased to announce the promotion of five lawyers to the partnership, effective 1 May 2026.</p>
<ul>
<li>Jane Doe — M&amp;A, London</li>
<li>John Smith — Tax, London</li>
<li>Ada Lovelace — Finance, Manchester</li>
</ul>
<p>All promotions take effect from 1 May 2026.</p>
</article>
</main>
<footer>© 2026 Clifford Chance</footer>
</body></html>
```

`tests/fixtures/non_partner_article.html`:

```html
<!DOCTYPE html>
<html><head><title>Deal Announcement</title></head>
<body>
<article>
<h1>Clifford Chance advises on £2bn acquisition</h1>
<p>The firm advised long-standing client Acme Corp on its acquisition of Foo Ltd.</p>
</article>
</body></html>
```

- [ ] **Step 2: Write the failing test**

```python
# tests/test_extractor.py
from pathlib import Path
from partner_alerts.extractor import extract_article_text

FIXTURES = Path(__file__).parent / "fixtures"


def test_extract_article_text_drops_boilerplate():
    html = (FIXTURES / "partner_promotion_article.html").read_text()
    text = extract_article_text(html)
    assert "Clifford Chance announces 2026 partner promotions" in text
    assert "Jane Doe" in text
    assert "Home · News · About" not in text  # nav dropped
    assert "© 2026" not in text  # footer dropped


def test_extract_article_text_empty_on_garbage():
    assert extract_article_text("") == ""
    assert extract_article_text("<html></html>") in ("", None) or \
           extract_article_text("<html></html>") == ""
```

- [ ] **Step 3: Run — expect failure**

Run: `uv run pytest tests/test_extractor.py -v`
Expected: ImportError.

- [ ] **Step 4: Implement article text extraction in `extractor.py`**

```python
# src/partner_alerts/extractor.py
import trafilatura


def extract_article_text(html: str) -> str:
    """Return clean main-content text from article HTML, stripping nav/ads/footer."""
    if not html:
        return ""
    result = trafilatura.extract(html, include_comments=False, include_tables=False)
    return result or ""
```

- [ ] **Step 5: Run tests**

Run: `uv run pytest tests/test_extractor.py -v`
Expected: both tests PASS.

- [ ] **Step 6: Commit**

```bash
git add src/partner_alerts/extractor.py tests/test_extractor.py tests/fixtures/
git commit -m "feat: trafilatura-based article text extractor"
```

---

### Task 6: Feed-based item extractor

**Files:**
- Modify: `src/partner_alerts/extractor.py`
- Modify: `tests/test_extractor.py`
- Create: `tests/fixtures/firm_news_rss.xml`

- [ ] **Step 1: Create fixture RSS file**

`tests/fixtures/firm_news_rss.xml`:

```xml
<?xml version="1.0"?>
<rss version="2.0">
<channel>
<title>Example Law Firm News</title>
<link>https://www.example.com/news</link>
<item>
  <title>Firm announces 2026 partner promotions</title>
  <link>https://www.example.com/news/2026-promotions</link>
  <pubDate>Mon, 20 Apr 2026 09:00:00 +0000</pubDate>
  <description>Five lawyers promoted to partner.</description>
</item>
<item>
  <title>Jane Doe joins from Slaughter and May</title>
  <link>https://www.example.com/news/jane-doe-joins</link>
  <pubDate>Fri, 18 Apr 2026 10:00:00 +0000</pubDate>
  <description>Jane Doe joins the firm as a partner in the M&amp;A practice.</description>
</item>
</channel>
</rss>
```

- [ ] **Step 2: Write failing tests**

Append to `tests/test_extractor.py`:

```python
from datetime import datetime
from partner_alerts.extractor import parse_feed, FeedItem


def test_parse_feed_extracts_items():
    xml = (FIXTURES / "firm_news_rss.xml").read_text()
    items = parse_feed(xml)
    assert len(items) == 2
    first = items[0]
    assert isinstance(first, FeedItem)
    assert first.title == "Firm announces 2026 partner promotions"
    assert first.source_url == "https://www.example.com/news/2026-promotions"
    assert first.published_at == datetime(2026, 4, 20, 9, 0, 0)


def test_parse_feed_empty_on_garbage():
    assert parse_feed("not xml") == []
    assert parse_feed("") == []
```

- [ ] **Step 3: Run — expect failure**

Run: `uv run pytest tests/test_extractor.py -v`
Expected: ImportError on `parse_feed` / `FeedItem`.

- [ ] **Step 4: Extend `extractor.py`**

```python
# Append to src/partner_alerts/extractor.py
from dataclasses import dataclass
from datetime import datetime
import feedparser


@dataclass(frozen=True)
class FeedItem:
    title: str
    source_url: str
    published_at: datetime | None
    excerpt: str


def parse_feed(xml: str) -> list[FeedItem]:
    """Parse RSS or Atom feed XML into FeedItem list. feedparser handles both."""
    if not xml:
        return []
    parsed = feedparser.parse(xml)
    items: list[FeedItem] = []
    for entry in parsed.entries:
        link = entry.get("link", "")
        title = entry.get("title", "")
        if not link or not title:
            continue
        published_at = None
        # feedparser normalises the date into .published_parsed (a time.struct_time)
        if getattr(entry, "published_parsed", None):
            tp = entry.published_parsed
            published_at = datetime(*tp[:6])
        items.append(FeedItem(
            title=title,
            source_url=link,
            published_at=published_at,
            excerpt=entry.get("summary", "")[:500],
        ))
    return items
```

- [ ] **Step 5: Run tests**

Run: `uv run pytest tests/test_extractor.py -v`
Expected: all tests PASS (4 total so far).

- [ ] **Step 6: Commit**

```bash
git add src/partner_alerts/extractor.py tests/test_extractor.py tests/fixtures/firm_news_rss.xml
git commit -m "feat: RSS/Atom feed parser into FeedItem"
```

---

### Task 7: Selector-based HTML item extractor

**Files:**
- Modify: `src/partner_alerts/extractor.py`
- Modify: `tests/test_extractor.py`
- Create: `tests/fixtures/firm_news_page.html`

- [ ] **Step 1: Create fixture HTML listing page**

`tests/fixtures/firm_news_page.html`:

```html
<!DOCTYPE html>
<html><body>
<nav>Nav</nav>
<section class="news-list">
  <article class="news-card">
    <h2><a href="/news/2026-promotions">Firm announces 2026 partner promotions</a></h2>
    <time datetime="2026-04-20">20 April 2026</time>
    <p class="excerpt">Five lawyers promoted to partner.</p>
  </article>
  <article class="news-card">
    <h2><a href="/news/jane-doe-joins">Jane Doe joins from Slaughter and May</a></h2>
    <time datetime="2026-04-18">18 April 2026</time>
    <p class="excerpt">Jane Doe joins as partner in M&amp;A.</p>
  </article>
  <article class="news-card">
    <h2><a href="https://www.example.com/news/deal-advice">Firm advises on £2bn deal</a></h2>
    <time datetime="2026-04-15">15 April 2026</time>
    <p class="excerpt">Deal note.</p>
  </article>
</section>
</body></html>
```

- [ ] **Step 2: Write failing tests**

Append to `tests/test_extractor.py`:

```python
from partner_alerts.extractor import extract_items_with_selectors, ExtractionConfig


def test_extract_items_with_selectors_returns_items():
    html = (FIXTURES / "firm_news_page.html").read_text()
    cfg = ExtractionConfig(
        item="article.news-card",
        title="h2 a",
        link="h2 a",
        date="time",
        excerpt="p.excerpt",
        date_attr="datetime",
    )
    items = extract_items_with_selectors(
        html, cfg, base_url="https://www.example.com/news"
    )
    assert len(items) == 3
    assert items[0].title == "Firm announces 2026 partner promotions"
    assert items[0].source_url == "https://www.example.com/news/2026-promotions"
    assert items[0].published_at == datetime(2026, 4, 20)
    # Absolute URLs should be preserved:
    assert items[2].source_url == "https://www.example.com/news/deal-advice"


def test_extract_items_with_selectors_no_matches():
    cfg = ExtractionConfig(item="div.nonexistent", title="h1", link="a")
    items = extract_items_with_selectors(
        "<html></html>", cfg, base_url="https://x.com"
    )
    assert items == []
```

- [ ] **Step 3: Run — expect failure**

Run: `uv run pytest tests/test_extractor.py -v`
Expected: ImportError.

- [ ] **Step 4: Extend `extractor.py`**

```python
# Append to src/partner_alerts/extractor.py
from urllib.parse import urljoin
from bs4 import BeautifulSoup
from dateutil import parser as date_parser  # trafilatura installs this transitively
# Note: if dateutil isn't available, swap for datetime.fromisoformat with a
# try/except — the ISO `datetime` attribute is the primary source.


@dataclass(frozen=True)
class ExtractionConfig:
    item: str                  # CSS selector for item container
    title: str                 # relative CSS selector for title
    link: str                  # relative CSS selector for link element (href used)
    date: str | None = None    # relative CSS selector for date element
    excerpt: str | None = None
    date_attr: str | None = None  # attribute to read date from (e.g. 'datetime')


def _first_text(node, selector: str) -> str:
    if not selector:
        return ""
    found = node.select_one(selector)
    return found.get_text(strip=True) if found else ""


def _first_attr(node, selector: str, attr: str) -> str:
    if not selector:
        return ""
    found = node.select_one(selector)
    if not found:
        return ""
    return found.get(attr, "") or ""


def _parse_date(raw: str) -> datetime | None:
    if not raw:
        return None
    try:
        # Prefer ISO; fall back to fuzzy parse for human-formatted dates.
        try:
            return datetime.fromisoformat(raw)
        except ValueError:
            return date_parser.parse(raw, fuzzy=True)
    except (ValueError, TypeError):
        return None


def extract_items_with_selectors(
    html: str, cfg: ExtractionConfig, base_url: str
) -> list[FeedItem]:
    soup = BeautifulSoup(html, "lxml")
    items: list[FeedItem] = []
    for node in soup.select(cfg.item):
        title = _first_text(node, cfg.title)
        href = _first_attr(node, cfg.link, "href")
        if not title or not href:
            continue
        source_url = urljoin(base_url, href)
        published_at = None
        if cfg.date:
            if cfg.date_attr:
                published_at = _parse_date(_first_attr(node, cfg.date, cfg.date_attr))
            else:
                published_at = _parse_date(_first_text(node, cfg.date))
        excerpt = _first_text(node, cfg.excerpt) if cfg.excerpt else ""
        items.append(FeedItem(
            title=title,
            source_url=source_url,
            published_at=published_at,
            excerpt=excerpt[:500],
        ))
    return items
```

- [ ] **Step 5: Install `python-dateutil` if not already transitively present**

Run: `uv add python-dateutil` (explicit; don't rely on transitive).

- [ ] **Step 6: Run tests**

Run: `uv run pytest tests/test_extractor.py -v`
Expected: all tests PASS.

- [ ] **Step 7: Commit**

```bash
git add src/partner_alerts/extractor.py tests/test_extractor.py tests/fixtures/firm_news_page.html pyproject.toml uv.lock
git commit -m "feat: CSS-selector-based HTML item extractor"
```

---

### Task 8: Feed probing for onboarding

**Files:**
- Create: `src/partner_alerts/onboarding.py` (partial)
- Test: `tests/test_onboarding.py` (partial)

- [ ] **Step 1: Write failing test**

```python
# tests/test_onboarding.py
import pytest
from partner_alerts.onboarding import probe_feed


def test_probe_feed_finds_rss(httpx_mock):
    rss = """<?xml version="1.0"?>
<rss version="2.0"><channel><title>News</title>
<item><title>A</title><link>https://x.com/a</link></item>
<item><title>B</title><link>https://x.com/b</link></item>
<item><title>C</title><link>https://x.com/c</link></item>
</channel></rss>"""
    # First path fails, second path returns valid RSS.
    httpx_mock.add_response(url="https://x.com/feed", status_code=404)
    httpx_mock.add_response(url="https://x.com/feed/", text=rss, headers={"content-type": "application/rss+xml"})
    assert probe_feed("https://x.com") == "https://x.com/feed/"


def test_probe_feed_returns_none_when_no_feed(httpx_mock):
    for path in ["/feed", "/feed/", "/rss", "/news/feed", "/news/rss", "/atom.xml", "/sitemap.xml"]:
        httpx_mock.add_response(url=f"https://x.com{path}", status_code=404)
    assert probe_feed("https://x.com") is None


def test_probe_feed_rejects_feed_with_no_items(httpx_mock):
    empty_rss = """<?xml version="1.0"?><rss version="2.0"><channel></channel></rss>"""
    httpx_mock.add_response(url="https://x.com/feed", text=empty_rss)
    # Later paths return 404 after the empty-feed check falls through
    for path in ["/feed/", "/rss", "/news/feed", "/news/rss", "/atom.xml", "/sitemap.xml"]:
        httpx_mock.add_response(url=f"https://x.com{path}", status_code=404)
    assert probe_feed("https://x.com") is None
```

- [ ] **Step 2: Run — expect failure**

Run: `uv run pytest tests/test_onboarding.py -v`
Expected: ImportError.

- [ ] **Step 3: Implement `probe_feed` in `onboarding.py`**

```python
# src/partner_alerts/onboarding.py
from urllib.parse import urljoin
import httpx
from partner_alerts.extractor import parse_feed

FEED_PATHS = ("/feed", "/feed/", "/rss", "/news/feed", "/news/rss", "/atom.xml", "/sitemap.xml")


def probe_feed(site_root: str, timeout: float = 10.0) -> str | None:
    """Try common feed paths; return the first URL whose content parses as a
    feed with ≥1 item. Returns None if none found."""
    for path in FEED_PATHS:
        url = urljoin(site_root.rstrip("/") + "/", path.lstrip("/"))
        try:
            resp = httpx.get(url, timeout=timeout, follow_redirects=True)
        except httpx.HTTPError:
            continue
        if resp.status_code != 200:
            continue
        items = parse_feed(resp.text)
        if items:
            return url
    return None
```

- [ ] **Step 4: Run tests**

Run: `uv run pytest tests/test_onboarding.py -v`
Expected: all 3 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add src/partner_alerts/onboarding.py tests/test_onboarding.py
git commit -m "feat: feed URL probing for firm onboarding"
```

---

### Task 9: AI selector generation for onboarding

**Files:**
- Modify: `src/partner_alerts/onboarding.py`
- Modify: `tests/test_onboarding.py`
- Modify: `tests/conftest.py` (add fake Anthropic client fixture)

- [ ] **Step 1: Add fake Anthropic fixture to `conftest.py`**

```python
# Append to tests/conftest.py
from dataclasses import dataclass
from typing import Any
import json


@dataclass
class _FakeAnthropicMessage:
    content: list[Any]


@dataclass
class _FakeTextBlock:
    text: str


class FakeAnthropic:
    """Minimal stand-in for anthropic.Anthropic client — only .messages.create."""
    def __init__(self, responses: list[str]):
        self._responses = list(responses)
        self.calls: list[dict] = []
        self.messages = self  # so callers can do client.messages.create(...)

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if not self._responses:
            raise RuntimeError("FakeAnthropic: no more canned responses")
        return _FakeAnthropicMessage(content=[_FakeTextBlock(text=self._responses.pop(0))])


@pytest.fixture
def fake_anthropic():
    def _factory(responses: list[str]):
        return FakeAnthropic(responses)
    return _factory
```

- [ ] **Step 2: Write failing test**

Append to `tests/test_onboarding.py`:

```python
from partner_alerts.onboarding import generate_selectors
from partner_alerts.extractor import ExtractionConfig


def test_generate_selectors_parses_ai_response(fake_anthropic):
    html = "<html><body><div class='news-card'><h2><a href='/a'>A</a></h2></div></body></html>"
    ai_json = '''{
      "item": "div.news-card",
      "title": "h2 a",
      "link": "h2 a",
      "date": null,
      "excerpt": null,
      "date_attr": null
    }'''
    client = fake_anthropic([ai_json])
    cfg = generate_selectors(html, client)
    assert isinstance(cfg, ExtractionConfig)
    assert cfg.item == "div.news-card"
    assert cfg.title == "h2 a"
    assert cfg.link == "h2 a"


def test_generate_selectors_strips_code_fences(fake_anthropic):
    ai_response = '```json\n{"item":"div","title":"h1","link":"a"}\n```'
    client = fake_anthropic([ai_response])
    cfg = generate_selectors("<html/>", client)
    assert cfg.item == "div"
```

- [ ] **Step 3: Run — expect failure**

Run: `uv run pytest tests/test_onboarding.py -v`
Expected: ImportError on `generate_selectors`.

- [ ] **Step 4: Extend `onboarding.py`**

```python
# Append to src/partner_alerts/onboarding.py
import json
import re
from partner_alerts.extractor import ExtractionConfig

SELECTOR_PROMPT = """You are given the HTML of a news listing page from a law firm's website.
Return ONLY a JSON object (no prose, no code fences) with these keys:

{
  "item":       "CSS selector for the repeating news item container",
  "title":      "CSS selector (relative to item) for the item's title",
  "link":       "CSS selector (relative to item) for the <a> element — we will read its href",
  "date":       "CSS selector (relative to item) for the date element, or null",
  "excerpt":    "CSS selector (relative to item) for a short excerpt, or null",
  "date_attr":  "attribute name to read the date from (e.g. 'datetime'), or null to use text content"
}

Choose selectors that are specific enough to match the news items and nothing else.
Return JSON only."""

HAIKU_MODEL = "claude-haiku-4-5-20251001"


def _strip_fences(text: str) -> str:
    """Remove ```json ... ``` or ``` ... ``` wrappers the model sometimes adds."""
    match = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if match:
        return match.group(1).strip()
    return text.strip()


def generate_selectors(html: str, anthropic_client) -> ExtractionConfig:
    # Truncate HTML to keep token cost bounded — first 25k chars is plenty
    # to see the structure of a listing page.
    truncated = html[:25_000]
    response = anthropic_client.messages.create(
        model=HAIKU_MODEL,
        max_tokens=500,
        messages=[{
            "role": "user",
            "content": f"{SELECTOR_PROMPT}\n\n---\n\n{truncated}",
        }],
    )
    raw = response.content[0].text
    data = json.loads(_strip_fences(raw))
    return ExtractionConfig(
        item=data["item"],
        title=data["title"],
        link=data["link"],
        date=data.get("date"),
        excerpt=data.get("excerpt"),
        date_attr=data.get("date_attr"),
    )
```

- [ ] **Step 5: Run tests**

Run: `uv run pytest tests/test_onboarding.py -v`
Expected: all tests PASS.

- [ ] **Step 6: Commit**

```bash
git add src/partner_alerts/onboarding.py tests/test_onboarding.py tests/conftest.py
git commit -m "feat: AI-powered CSS selector generation for firm onboarding"
```

---

### Task 10: Onboarding orchestrator

**Files:**
- Modify: `src/partner_alerts/onboarding.py`
- Modify: `tests/test_onboarding.py`

- [ ] **Step 1: Write failing test**

Append to `tests/test_onboarding.py`:

```python
from partner_alerts.onboarding import onboard_firm
from partner_alerts.models import Firm


def test_onboard_firm_prefers_feed(db_session, httpx_mock, fake_anthropic):
    rss = """<?xml version='1.0'?><rss version='2.0'><channel>
    <item><title>A</title><link>https://x.com/a</link></item>
    <item><title>B</title><link>https://x.com/b</link></item>
    <item><title>C</title><link>https://x.com/c</link></item>
    </channel></rss>"""
    httpx_mock.add_response(url="https://x.com/feed", text=rss)

    firm = Firm(name="X", website="https://x.com", news_url="https://x.com/news", active=True)
    db_session.add(firm)
    db_session.commit()
    client = fake_anthropic([])  # should not be called

    onboard_firm(firm, db_session, client)
    db_session.refresh(firm)
    assert firm.feed_url == "https://x.com/feed"
    assert firm.extraction_config is None
    assert client.calls == []


def test_onboard_firm_falls_back_to_ai(db_session, httpx_mock, fake_anthropic):
    for path in ["/feed", "/feed/", "/rss", "/news/feed", "/news/rss", "/atom.xml", "/sitemap.xml"]:
        httpx_mock.add_response(url=f"https://x.com{path}", status_code=404)
    # News page returns HTML with 3+ cards
    news_html = (
        "<html><body>"
        + "".join(f"<div class='nc'><h2><a href='/p{i}'>Post {i}</a></h2></div>" for i in range(4))
        + "</body></html>"
    )
    httpx_mock.add_response(url="https://x.com/news", text=news_html)
    ai_json = '{"item":"div.nc","title":"h2 a","link":"h2 a","date":null,"excerpt":null,"date_attr":null}'
    client = fake_anthropic([ai_json])

    firm = Firm(name="X", website="https://x.com", news_url="https://x.com/news", active=True)
    db_session.add(firm)
    db_session.commit()

    onboard_firm(firm, db_session, client)
    db_session.refresh(firm)
    assert firm.feed_url is None
    assert firm.extraction_config == {
        "item": "div.nc", "title": "h2 a", "link": "h2 a",
        "date": None, "excerpt": None, "date_attr": None,
    }


def test_onboard_firm_raises_when_ai_selectors_fail_validation(db_session, httpx_mock, fake_anthropic):
    for path in ["/feed", "/feed/", "/rss", "/news/feed", "/news/rss", "/atom.xml", "/sitemap.xml"]:
        httpx_mock.add_response(url=f"https://x.com{path}", status_code=404)
    httpx_mock.add_response(url="https://x.com/news", text="<html><body>no cards</body></html>")
    ai_json = '{"item":"div.missing","title":"h2","link":"a","date":null,"excerpt":null,"date_attr":null}'
    client = fake_anthropic([ai_json])

    firm = Firm(name="X", website="https://x.com", news_url="https://x.com/news", active=True)
    db_session.add(firm)
    db_session.commit()

    import pytest
    from partner_alerts.onboarding import OnboardingError
    with pytest.raises(OnboardingError, match="validation"):
        onboard_firm(firm, db_session, client)
```

- [ ] **Step 2: Run — expect failure**

Run: `uv run pytest tests/test_onboarding.py -v`
Expected: ImportError on `onboard_firm` / `OnboardingError`.

- [ ] **Step 3: Extend `onboarding.py`**

```python
# Append to src/partner_alerts/onboarding.py
from dataclasses import asdict
from partner_alerts.extractor import extract_items_with_selectors
from partner_alerts.models import Firm

MIN_VALIDATION_ITEMS = 3


class OnboardingError(RuntimeError):
    pass


def _validate_selectors(html: str, cfg: ExtractionConfig, base_url: str) -> bool:
    items = extract_items_with_selectors(html, cfg, base_url=base_url)
    return len(items) >= MIN_VALIDATION_ITEMS


def onboard_firm(firm: Firm, db_session, anthropic_client, timeout: float = 10.0) -> None:
    """Populate firm.feed_url or firm.extraction_config. Commits the firm row."""
    feed = probe_feed(firm.website, timeout=timeout)
    if feed:
        firm.feed_url = feed
        firm.extraction_config = None
        db_session.commit()
        return

    resp = httpx.get(firm.news_url, timeout=timeout, follow_redirects=True)
    resp.raise_for_status()
    cfg = generate_selectors(resp.text, anthropic_client)
    if not _validate_selectors(resp.text, cfg, base_url=firm.news_url):
        raise OnboardingError(
            f"Generated selectors failed validation for firm {firm.name!r}: "
            f"<{MIN_VALIDATION_ITEMS} items matched"
        )
    firm.feed_url = None
    firm.extraction_config = asdict(cfg)
    db_session.commit()
```

- [ ] **Step 4: Run tests**

Run: `uv run pytest tests/test_onboarding.py -v`
Expected: all tests PASS.

- [ ] **Step 5: Commit**

```bash
git add src/partner_alerts/onboarding.py tests/test_onboarding.py
git commit -m "feat: onboarding orchestrator — feed probe then AI selectors with validation"
```

---

### Task 11: Crawler with dedupe

**Files:**
- Create: `src/partner_alerts/crawler.py`
- Test: `tests/test_crawler.py`

- [ ] **Step 1: Write failing test**

```python
# tests/test_crawler.py
from datetime import datetime
from partner_alerts.crawler import crawl_firm
from partner_alerts.models import Firm, NewsItem


def _seed_firm_with_feed(db_session, feed_url="https://x.com/feed"):
    firm = Firm(
        name="X", website="https://x.com", news_url="https://x.com/news",
        feed_url=feed_url, active=True,
    )
    db_session.add(firm)
    db_session.commit()
    return firm


def test_crawl_firm_inserts_new_items(db_session, httpx_mock):
    firm = _seed_firm_with_feed(db_session)
    rss = """<?xml version='1.0'?><rss version='2.0'><channel>
    <item><title>A</title><link>https://x.com/a</link>
      <pubDate>Mon, 20 Apr 2026 09:00:00 +0000</pubDate></item>
    <item><title>B</title><link>https://x.com/b</link></item>
    </channel></rss>"""
    httpx_mock.add_response(url="https://x.com/feed", text=rss)

    new_count = crawl_firm(firm, db_session)
    assert new_count == 2
    rows = db_session.query(NewsItem).order_by(NewsItem.source_url).all()
    assert [r.source_url for r in rows] == ["https://x.com/a", "https://x.com/b"]
    assert rows[0].is_partner_news is None
    assert rows[0].published_at == datetime(2026, 4, 20, 9, 0, 0)


def test_crawl_firm_dedupes(db_session, httpx_mock):
    firm = _seed_firm_with_feed(db_session)
    db_session.add(NewsItem(
        firm_id=firm.id, source_url="https://x.com/a",
        title="Old A", first_seen_at=datetime.utcnow(),
    ))
    db_session.commit()
    rss = """<?xml version='1.0'?><rss version='2.0'><channel>
    <item><title>A</title><link>https://x.com/a</link></item>
    <item><title>B</title><link>https://x.com/b</link></item>
    </channel></rss>"""
    httpx_mock.add_response(url="https://x.com/feed", text=rss)

    new_count = crawl_firm(firm, db_session)
    assert new_count == 1
    assert db_session.query(NewsItem).count() == 2


def test_crawl_firm_with_selectors(db_session, httpx_mock):
    firm = Firm(
        name="X", website="https://x.com", news_url="https://x.com/news",
        feed_url=None,
        extraction_config={
            "item": "div.nc", "title": "h2 a", "link": "h2 a",
            "date": None, "excerpt": None, "date_attr": None,
        },
        active=True,
    )
    db_session.add(firm)
    db_session.commit()
    html = "<html><body>" + "".join(
        f"<div class='nc'><h2><a href='/p{i}'>Post {i}</a></h2></div>"
        for i in range(2)
    ) + "</body></html>"
    httpx_mock.add_response(url="https://x.com/news", text=html)

    new_count = crawl_firm(firm, db_session)
    assert new_count == 2
    urls = {r.source_url for r in db_session.query(NewsItem).all()}
    assert urls == {"https://x.com/p0", "https://x.com/p1"}
```

- [ ] **Step 2: Run — expect failure**

Run: `uv run pytest tests/test_crawler.py -v`
Expected: ImportError.

- [ ] **Step 3: Implement `crawler.py`**

```python
# src/partner_alerts/crawler.py
from datetime import datetime
import httpx
from sqlalchemy import select
from partner_alerts.extractor import (
    parse_feed, extract_items_with_selectors, ExtractionConfig, FeedItem,
)
from partner_alerts.models import Firm, NewsItem


class CrawlError(RuntimeError):
    pass


def _fetch_items(firm: Firm, timeout: float) -> list[FeedItem]:
    if firm.feed_url:
        resp = httpx.get(firm.feed_url, timeout=timeout, follow_redirects=True)
        resp.raise_for_status()
        return parse_feed(resp.text)
    if firm.extraction_config:
        cfg = ExtractionConfig(**firm.extraction_config)
        resp = httpx.get(firm.news_url, timeout=timeout, follow_redirects=True)
        resp.raise_for_status()
        return extract_items_with_selectors(resp.text, cfg, base_url=firm.news_url)
    raise CrawlError(
        f"Firm {firm.name!r} has neither feed_url nor extraction_config — "
        "run onboarding first"
    )


def crawl_firm(firm: Firm, db_session, timeout: float = 10.0) -> int:
    """Fetch firm's news source, insert NewsItem rows for URLs we haven't seen.
    Returns count of new items inserted."""
    items = _fetch_items(firm, timeout)
    if not items:
        return 0

    # Dedupe: look up existing source_urls in one query.
    urls = [it.source_url for it in items]
    existing = set(db_session.execute(
        select(NewsItem.source_url).where(NewsItem.source_url.in_(urls))
    ).scalars().all())

    now = datetime.utcnow()
    new_count = 0
    for item in items:
        if item.source_url in existing:
            continue
        db_session.add(NewsItem(
            firm_id=firm.id,
            source_url=item.source_url,
            title=item.title,
            published_at=item.published_at,
            first_seen_at=now,
        ))
        new_count += 1
    db_session.commit()
    return new_count
```

- [ ] **Step 4: Run tests**

Run: `uv run pytest tests/test_crawler.py -v`
Expected: all tests PASS.

- [ ] **Step 5: Commit**

```bash
git add src/partner_alerts/crawler.py tests/test_crawler.py
git commit -m "feat: per-firm crawler with URL-based dedupe"
```

---

### Task 12: Classifier (Haiku partner-event extraction)

**Files:**
- Create: `src/partner_alerts/classifier.py`
- Test: `tests/test_classifier.py`

- [ ] **Step 1: Write failing test**

```python
# tests/test_classifier.py
from partner_alerts.classifier import classify_article, Classification, PartnerEventDraft


def test_classify_article_extracts_promotions(fake_anthropic):
    article_text = "Clifford Chance promotes five to partner..."
    ai_response = """{"is_partner_news": true, "events": [
      {"name": "Jane Doe", "event_type": "promotion", "practice_area": "M&A",
       "office": "London", "previous_firm": null, "summary": "Promoted to partner in M&A."},
      {"name": "John Smith", "event_type": "promotion", "practice_area": "Tax",
       "office": "London", "previous_firm": null, "summary": "Promoted to partner in Tax."}
    ]}"""
    client = fake_anthropic([ai_response])
    result = classify_article(article_text, client)
    assert isinstance(result, Classification)
    assert result.is_partner_news is True
    assert len(result.events) == 2
    assert result.events[0].name == "Jane Doe"
    assert result.events[0].event_type == "promotion"
    assert result.events[0].office == "London"


def test_classify_article_returns_empty_on_non_partner_news(fake_anthropic):
    ai_response = '{"is_partner_news": false, "events": []}'
    client = fake_anthropic([ai_response])
    result = classify_article("Firm advises on deal...", client)
    assert result.is_partner_news is False
    assert result.events == []


def test_classify_article_strips_code_fences(fake_anthropic):
    ai_response = '```json\n{"is_partner_news": false, "events": []}\n```'
    client = fake_anthropic([ai_response])
    result = classify_article("x", client)
    assert result.is_partner_news is False


def test_classify_article_includes_raw_json(fake_anthropic):
    ai_response = '{"is_partner_news": false, "events": []}'
    client = fake_anthropic([ai_response])
    result = classify_article("x", client)
    assert result.raw == {"is_partner_news": False, "events": []}
```

- [ ] **Step 2: Run — expect failure**

Run: `uv run pytest tests/test_classifier.py -v`
Expected: ImportError.

- [ ] **Step 3: Implement `classifier.py`**

```python
# src/partner_alerts/classifier.py
import json
import re
from dataclasses import dataclass, field

HAIKU_MODEL = "claude-haiku-4-5-20251001"

CLASSIFIER_PROMPT = """You are analysing a news article from a UK law firm's website.
Your job is to decide whether it announces partner-level personnel events.

An event qualifies ONLY if it's one of:
  - An internal promotion to partner (any partner role: partner, senior partner,
    managing partner, practice head, etc.). NOT counsel or director.
  - A lateral arrival of a partner (someone joining the firm as a partner).

Departures, deal news, client work, awards, training, and anything else DO NOT qualify.

Return ONLY a JSON object (no prose, no code fences):

{
  "is_partner_news": <bool>,
  "events": [
    {
      "name":          "<full name of the person>",
      "event_type":    "promotion" | "lateral_in",
      "practice_area": "<e.g. 'M&A', 'Tax', 'Finance', or null if unstated>",
      "office":        "<city or country, e.g. 'London', 'Manchester'>",
      "previous_firm": "<required for lateral_in, null for promotion>",
      "summary":       "<1-sentence summary of this person's event>"
    }
  ]
}

If the article isn't partner news, return {"is_partner_news": false, "events": []}.
Return JSON only."""


@dataclass(frozen=True)
class PartnerEventDraft:
    name: str
    event_type: str
    office: str
    summary: str
    practice_area: str | None = None
    previous_firm: str | None = None


@dataclass(frozen=True)
class Classification:
    is_partner_news: bool
    events: list[PartnerEventDraft]
    raw: dict = field(default_factory=dict)


def _strip_fences(text: str) -> str:
    match = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    return match.group(1).strip() if match else text.strip()


def classify_article(article_text: str, anthropic_client) -> Classification:
    truncated = article_text[:12_000]  # ~3k tokens
    response = anthropic_client.messages.create(
        model=HAIKU_MODEL,
        max_tokens=800,
        messages=[{
            "role": "user",
            "content": f"{CLASSIFIER_PROMPT}\n\n---\n\n{truncated}",
        }],
    )
    raw_text = response.content[0].text
    data = json.loads(_strip_fences(raw_text))
    events = [
        PartnerEventDraft(
            name=e["name"],
            event_type=e["event_type"],
            office=e.get("office") or "",
            summary=e.get("summary") or "",
            practice_area=e.get("practice_area"),
            previous_firm=e.get("previous_firm"),
        )
        for e in data.get("events", [])
    ]
    return Classification(
        is_partner_news=bool(data.get("is_partner_news")),
        events=events,
        raw=data,
    )
```

- [ ] **Step 4: Run tests**

Run: `uv run pytest tests/test_classifier.py -v`
Expected: all tests PASS.

- [ ] **Step 5: Commit**

```bash
git add src/partner_alerts/classifier.py tests/test_classifier.py
git commit -m "feat: Haiku-based article classifier with structured event extraction"
```

---

### Task 13: Classify-and-persist: write partner_event rows with UK filter

**Files:**
- Modify: `src/partner_alerts/classifier.py`
- Modify: `tests/test_classifier.py`

- [ ] **Step 1: Write failing test**

Append to `tests/test_classifier.py`:

```python
from datetime import datetime, date
from partner_alerts.classifier import classify_and_persist
from partner_alerts.models import Firm, NewsItem, PartnerEvent


def _seed_firm_and_item(db_session):
    firm = Firm(name="X", website="http://x.com", news_url="http://x.com/news", active=True)
    db_session.add(firm)
    db_session.commit()
    item = NewsItem(
        firm_id=firm.id, source_url="http://x.com/a", title="A",
        first_seen_at=datetime.utcnow(),
        published_at=datetime(2026, 4, 20, 9, 0),
    )
    db_session.add(item)
    db_session.commit()
    return firm, item


def test_classify_and_persist_writes_events(db_session, fake_anthropic):
    _, item = _seed_firm_and_item(db_session)
    ai = """{"is_partner_news": true, "events": [
      {"name": "Jane Doe", "event_type": "promotion", "practice_area": "M&A",
       "office": "London", "previous_firm": null, "summary": "Promoted."},
      {"name": "Mike Chen", "event_type": "lateral_in", "practice_area": "Tax",
       "office": "New York", "previous_firm": "Kirkland", "summary": "Joined NY."}
    ]}"""
    client = fake_anthropic([ai])
    count = classify_and_persist(item, "article text", db_session, client)
    assert count == 1  # Mike Chen (New York) filtered out
    events = db_session.query(PartnerEvent).all()
    assert len(events) == 1
    assert events[0].person_name == "Jane Doe"
    assert events[0].office == "London"
    assert events[0].event_date == date(2026, 4, 20)
    assert item.is_partner_news is True
    assert item.classified_at is not None


def test_classify_and_persist_non_partner_article(db_session, fake_anthropic):
    _, item = _seed_firm_and_item(db_session)
    client = fake_anthropic(['{"is_partner_news": false, "events": []}'])
    count = classify_and_persist(item, "text", db_session, client)
    assert count == 0
    assert db_session.query(PartnerEvent).count() == 0
    assert item.is_partner_news is False


def test_classify_and_persist_uses_today_when_no_published_date(db_session, fake_anthropic):
    firm = Firm(name="X", website="http://x.com", news_url="http://x.com/news", active=True)
    db_session.add(firm); db_session.commit()
    item = NewsItem(
        firm_id=firm.id, source_url="http://x.com/a", title="A",
        first_seen_at=datetime.utcnow(),
        published_at=None,
    )
    db_session.add(item); db_session.commit()
    ai = """{"is_partner_news": true, "events": [
      {"name": "Z", "event_type": "promotion", "practice_area": null,
       "office": "London", "previous_firm": null, "summary": "x"}
    ]}"""
    client = fake_anthropic([ai])
    count = classify_and_persist(item, "text", db_session, client)
    assert count == 1
    event = db_session.query(PartnerEvent).one()
    assert event.event_date == date.today()
```

- [ ] **Step 2: Run — expect failure**

Run: `uv run pytest tests/test_classifier.py -v`
Expected: ImportError on `classify_and_persist`.

- [ ] **Step 3: Extend `classifier.py`**

```python
# Append to src/partner_alerts/classifier.py
from datetime import datetime, date
from partner_alerts.models import NewsItem, PartnerEvent
from partner_alerts.uk_filter import is_uk_office


def classify_and_persist(
    item: NewsItem, article_text: str, db_session, anthropic_client,
) -> int:
    """Classify an article, persist classification to the news_item, create
    partner_event rows for UK-office events. Returns count of persisted events."""
    result = classify_article(article_text, anthropic_client)
    item.classification_result = result.raw
    item.is_partner_news = result.is_partner_news
    item.classified_at = datetime.utcnow()

    if not result.is_partner_news:
        db_session.commit()
        return 0

    event_date = item.published_at.date() if item.published_at else date.today()
    persisted = 0
    for draft in result.events:
        if not is_uk_office(draft.office):
            continue
        db_session.add(PartnerEvent(
            news_item_id=item.id,
            person_name=draft.name,
            event_type=draft.event_type,
            practice_area=draft.practice_area,
            office=draft.office,
            previous_firm=draft.previous_firm,
            summary=draft.summary,
            event_date=event_date,
        ))
        persisted += 1
    db_session.commit()
    return persisted
```

- [ ] **Step 4: Run tests**

Run: `uv run pytest tests/test_classifier.py -v`
Expected: all tests PASS.

- [ ] **Step 5: Commit**

```bash
git add src/partner_alerts/classifier.py tests/test_classifier.py
git commit -m "feat: classify_and_persist writes partner_event rows with UK filter"
```

---

### Task 14: LinkedIn enricher

**Files:**
- Create: `src/partner_alerts/enricher.py`
- Test: `tests/test_enricher.py`

- [ ] **Step 1: Write failing test**

```python
# tests/test_enricher.py
from datetime import date, datetime
from partner_alerts.enricher import enrich_linkedin, build_search_query
from partner_alerts.models import Firm, NewsItem, PartnerEvent, AppSetting


def _seed_event(db_session, name="Jane Doe", firm_name="Clifford Chance") -> PartnerEvent:
    firm = Firm(name=firm_name, website="http://x.com", news_url="http://x.com/news", active=True)
    db_session.add(firm)
    db_session.flush()
    item = NewsItem(firm_id=firm.id, source_url=f"http://x.com/{name}",
                    title="t", first_seen_at=datetime.utcnow())
    db_session.add(item)
    db_session.flush()
    event = PartnerEvent(
        news_item_id=item.id, person_name=name, event_type="promotion",
        office="London", summary="x", event_date=date.today(),
    )
    db_session.add(event)
    db_session.commit()
    return event


def test_build_search_query():
    q = build_search_query("Jane Doe", "Clifford Chance")
    assert q == '"Jane Doe" "Clifford Chance" site:linkedin.com/in'


def test_enrich_linkedin_sets_url(db_session, httpx_mock):
    event = _seed_event(db_session)
    httpx_mock.add_response(
        url__startswith="https://www.googleapis.com/customsearch/v1",
        json={"items": [{"link": "https://linkedin.com/in/jane-doe"}]},
    )
    ok = enrich_linkedin(event, db_session, api_key="k", cse_id="c", daily_cap=100)
    assert ok is True
    db_session.refresh(event)
    assert event.linkedin_url == "https://linkedin.com/in/jane-doe"


def test_enrich_linkedin_rejects_non_profile_result(db_session, httpx_mock):
    event = _seed_event(db_session)
    httpx_mock.add_response(
        url__startswith="https://www.googleapis.com/customsearch/v1",
        json={"items": [{"link": "https://linkedin.com/company/foo"}]},
    )
    ok = enrich_linkedin(event, db_session, api_key="k", cse_id="c", daily_cap=100)
    assert ok is False
    db_session.refresh(event)
    assert event.linkedin_url is None


def test_enrich_linkedin_no_items(db_session, httpx_mock):
    event = _seed_event(db_session)
    httpx_mock.add_response(
        url__startswith="https://www.googleapis.com/customsearch/v1",
        json={},
    )
    ok = enrich_linkedin(event, db_session, api_key="k", cse_id="c", daily_cap=100)
    assert ok is False


def test_enrich_linkedin_respects_daily_cap(db_session, httpx_mock):
    event = _seed_event(db_session)
    # Pre-set counter to cap.
    today = date.today().isoformat()
    db_session.add(AppSetting(key=f"cse_calls_{today}", value="100"))
    db_session.commit()
    ok = enrich_linkedin(event, db_session, api_key="k", cse_id="c", daily_cap=100)
    assert ok is False
    # No HTTP call should have been made (pytest_httpx fails on unused mocks, so
    # the absence of a registered mock itself confirms no call was attempted).


def test_enrich_linkedin_increments_counter(db_session, httpx_mock):
    event = _seed_event(db_session)
    httpx_mock.add_response(
        url__startswith="https://www.googleapis.com/customsearch/v1",
        json={"items": [{"link": "https://linkedin.com/in/jane-doe"}]},
    )
    enrich_linkedin(event, db_session, api_key="k", cse_id="c", daily_cap=100)
    today = date.today().isoformat()
    setting = db_session.get(AppSetting, f"cse_calls_{today}")
    assert setting.value == "1"
```

- [ ] **Step 2: Run — expect failure**

Run: `uv run pytest tests/test_enricher.py -v`
Expected: ImportError.

- [ ] **Step 3: Implement `enricher.py`**

```python
# src/partner_alerts/enricher.py
from datetime import date
import httpx
from partner_alerts.models import AppSetting, PartnerEvent

GOOGLE_CSE_URL = "https://www.googleapis.com/customsearch/v1"


def build_search_query(person_name: str, firm_name: str) -> str:
    return f'"{person_name}" "{firm_name}" site:linkedin.com/in'


def _counter_key() -> str:
    return f"cse_calls_{date.today().isoformat()}"


def _get_counter(db_session) -> int:
    row = db_session.get(AppSetting, _counter_key())
    return int(row.value) if row else 0


def _increment_counter(db_session) -> None:
    key = _counter_key()
    row = db_session.get(AppSetting, key)
    if row:
        row.value = str(int(row.value) + 1)
    else:
        db_session.add(AppSetting(key=key, value="1"))


def enrich_linkedin(
    event: PartnerEvent, db_session,
    api_key: str, cse_id: str, daily_cap: int,
    timeout: float = 10.0,
) -> bool:
    """Attempt to set event.linkedin_url via Google CSE. Returns True on success.
    Respects a per-day cap across the process — reset at UTC midnight implicitly
    (counter key rolls over)."""
    if _get_counter(db_session) >= daily_cap:
        return False

    firm_name = event.news_item.firm.name
    query = build_search_query(event.person_name, firm_name)
    try:
        resp = httpx.get(
            GOOGLE_CSE_URL,
            params={"key": api_key, "cx": cse_id, "q": query, "num": 1},
            timeout=timeout,
        )
    except httpx.HTTPError:
        _increment_counter(db_session)  # still counts against cap
        db_session.commit()
        return False

    _increment_counter(db_session)
    if resp.status_code != 200:
        db_session.commit()
        return False

    data = resp.json()
    items = data.get("items") or []
    if not items:
        db_session.commit()
        return False
    link = items[0].get("link", "")
    if "linkedin.com/in/" not in link:
        db_session.commit()
        return False
    event.linkedin_url = link
    db_session.commit()
    return True
```

- [ ] **Step 4: Run tests**

Run: `uv run pytest tests/test_enricher.py -v`
Expected: all tests PASS.

- [ ] **Step 5: Commit**

```bash
git add src/partner_alerts/enricher.py tests/test_enricher.py
git commit -m "feat: Google CSE LinkedIn enricher with daily cap"
```

---

### Task 15: Email rendering

**Files:**
- Create: `src/partner_alerts/notifier.py` (partial)
- Create: `src/partner_alerts/templates/email.html`, `templates/email.txt`
- Test: `tests/test_notifier.py` (partial)

- [ ] **Step 1: Create email templates**

`src/partner_alerts/templates/email.html`:

```html
<!DOCTYPE html>
<html><body style="font-family:Arial,sans-serif;color:#111;max-width:640px;margin:0 auto;">
<h2 style="margin-bottom:4px;">{{ events|length }} new partner lead(s)</h2>
<p style="color:#666;margin-top:0;">Generated {{ generated_at.strftime("%d %b %Y %H:%M UTC") }}</p>
{% for firm_name, firm_events in grouped.items() %}
  <h3 style="border-bottom:1px solid #ddd;padding-bottom:4px;">{{ firm_name }}</h3>
  {% for e in firm_events %}
    <div style="padding:8px 0;border-bottom:1px solid #f0f0f0;">
      <p style="margin:0 0 4px 0;">
        <strong>{{ e.person_name }}</strong> —
        {% if e.event_type == "promotion" %}Promotion to Partner{% else %}Lateral from {{ e.previous_firm or "unknown" }}{% endif %}
      </p>
      <p style="margin:0 0 4px 0;color:#555;font-size:0.9em;">
        {% if e.practice_area %}Practice: {{ e.practice_area }} · {% endif %}Office: {{ e.office }}
      </p>
      <p style="margin:0 0 4px 0;">{{ e.summary }}</p>
      <p style="margin:0;font-size:0.9em;">
        {% if e.linkedin_url %}
          <a href="{{ e.linkedin_url }}">LinkedIn</a>
        {% else %}
          <a href="https://www.google.com/search?q={{ e.linkedin_fallback_query|urlencode }}">Search LinkedIn</a>
        {% endif %}
        · <a href="{{ e.source_url }}">Source article</a>
      </p>
    </div>
  {% endfor %}
{% endfor %}
</body></html>
```

`src/partner_alerts/templates/email.txt`:

```
{{ events|length }} new partner lead(s) — {{ generated_at.strftime("%d %b %Y %H:%M UTC") }}
{% for firm_name, firm_events in grouped.items() %}
== {{ firm_name }} =={% for e in firm_events %}
- {{ e.person_name }} — {% if e.event_type == "promotion" %}Promotion{% else %}Lateral from {{ e.previous_firm or "unknown" }}{% endif %}
  {% if e.practice_area %}{{ e.practice_area }} · {% endif %}{{ e.office }}
  {{ e.summary }}
  {% if e.linkedin_url %}LinkedIn: {{ e.linkedin_url }}{% else %}Search: https://www.google.com/search?q={{ e.linkedin_fallback_query|urlencode }}{% endif %}
  Source: {{ e.source_url }}{% endfor %}
{% endfor %}
```

- [ ] **Step 2: Write failing test**

```python
# tests/test_notifier.py
from datetime import datetime, date
from partner_alerts.notifier import render_email
from partner_alerts.models import Firm, NewsItem, PartnerEvent


def _make_events(db_session):
    firm1 = Firm(name="Clifford Chance", website="http://cc.com", news_url="http://cc.com/news", active=True)
    firm2 = Firm(name="Linklaters", website="http://ll.com", news_url="http://ll.com/news", active=True)
    db_session.add_all([firm1, firm2]); db_session.flush()
    item1 = NewsItem(firm_id=firm1.id, source_url="http://cc.com/a", title="A", first_seen_at=datetime.utcnow())
    item2 = NewsItem(firm_id=firm2.id, source_url="http://ll.com/b", title="B", first_seen_at=datetime.utcnow())
    db_session.add_all([item1, item2]); db_session.flush()
    e1 = PartnerEvent(news_item_id=item1.id, person_name="Jane Doe", event_type="promotion",
                     practice_area="M&A", office="London", summary="Promoted.",
                     event_date=date(2026, 4, 20), linkedin_url="https://linkedin.com/in/jane")
    e2 = PartnerEvent(news_item_id=item2.id, person_name="John Smith", event_type="lateral_in",
                     practice_area="Tax", office="London", previous_firm="Slaughter and May",
                     summary="Joined Linklaters.", event_date=date(2026, 4, 20))
    db_session.add_all([e1, e2])
    db_session.commit()
    return [e1, e2]


def test_render_email_produces_html_and_text(db_session):
    events = _make_events(db_session)
    html, text, subject = render_email(events, datetime(2026, 4, 20, 10, 0))
    # HTML
    assert "Jane Doe" in html
    assert "John Smith" in html
    assert "Clifford Chance" in html
    assert "Linklaters" in html
    assert "https://linkedin.com/in/jane" in html
    assert "Search LinkedIn" in html  # fallback for John Smith
    assert "Slaughter and May" in html
    # Text
    assert "Jane Doe" in text
    assert "Search:" in text
    # Subject
    assert "[Partner Alerts]" in subject
    assert "2 new lead" in subject
    assert "Clifford Chance" in subject or "Linklaters" in subject


def test_render_email_subject_truncates_firm_list(db_session):
    firms = [Firm(name=f"Firm{i}", website="x", news_url="x", active=True) for i in range(5)]
    db_session.add_all(firms); db_session.flush()
    events = []
    for f in firms:
        item = NewsItem(firm_id=f.id, source_url=f"http://{f.name}/a", title="t",
                        first_seen_at=datetime.utcnow())
        db_session.add(item); db_session.flush()
        events.append(PartnerEvent(
            news_item_id=item.id, person_name="P", event_type="promotion",
            office="London", summary="x", event_date=date.today(),
        ))
    db_session.add_all(events); db_session.commit()
    _, _, subject = render_email(events, datetime(2026, 4, 20))
    assert "+2 more" in subject
```

- [ ] **Step 3: Run — expect failure**

Run: `uv run pytest tests/test_notifier.py -v`
Expected: ImportError.

- [ ] **Step 4: Implement rendering in `notifier.py`**

```python
# src/partner_alerts/notifier.py
from collections import OrderedDict
from datetime import datetime
from pathlib import Path
from jinja2 import Environment, FileSystemLoader, select_autoescape
from partner_alerts.models import PartnerEvent
from partner_alerts.enricher import build_search_query

TEMPLATE_DIR = Path(__file__).parent / "templates"

# Separate envs: autoescape on for HTML, off for plain text.
_html_env = Environment(loader=FileSystemLoader(TEMPLATE_DIR), autoescape=select_autoescape(["html"]))
_txt_env = Environment(loader=FileSystemLoader(TEMPLATE_DIR), autoescape=False)


def _group_by_firm(events: list[PartnerEvent]) -> OrderedDict:
    grouped: OrderedDict[str, list] = OrderedDict()
    for e in events:
        firm_name = e.news_item.firm.name
        grouped.setdefault(firm_name, []).append({
            "person_name": e.person_name,
            "event_type": e.event_type,
            "practice_area": e.practice_area,
            "office": e.office,
            "previous_firm": e.previous_firm,
            "summary": e.summary,
            "linkedin_url": e.linkedin_url,
            "linkedin_fallback_query": build_search_query(e.person_name, firm_name),
            "source_url": e.news_item.source_url,
        })
    return grouped


def _build_subject(events: list[PartnerEvent]) -> str:
    firm_names = list(OrderedDict.fromkeys(e.news_item.firm.name for e in events))
    if len(firm_names) <= 3:
        firms_part = ", ".join(firm_names)
    else:
        firms_part = ", ".join(firm_names[:3]) + f", +{len(firm_names) - 3} more"
    lead_word = "lead" if len(events) == 1 else "leads"
    return f"[Partner Alerts] {len(events)} new {lead_word} — {firms_part}"


def render_email(events: list[PartnerEvent], generated_at: datetime) -> tuple[str, str, str]:
    """Return (html_body, text_body, subject)."""
    grouped = _group_by_firm(events)
    ctx = {"events": events, "grouped": grouped, "generated_at": generated_at}
    html = _html_env.get_template("email.html").render(**ctx)
    text = _txt_env.get_template("email.txt").render(**ctx)
    subject = _build_subject(events)
    return html, text, subject
```

- [ ] **Step 5: Run tests**

Run: `uv run pytest tests/test_notifier.py -v`
Expected: all tests PASS.

- [ ] **Step 6: Commit**

```bash
git add src/partner_alerts/notifier.py src/partner_alerts/templates/ tests/test_notifier.py
git commit -m "feat: Jinja-rendered HTML + text email with grouping and subject"
```

---

### Task 16: Email send via Resend

**Files:**
- Modify: `src/partner_alerts/notifier.py`
- Modify: `tests/test_notifier.py`
- Modify: `tests/conftest.py`

- [ ] **Step 1: Add fake Resend fixture**

Append to `tests/conftest.py`:

```python
class FakeResend:
    def __init__(self):
        self.sent: list[dict] = []
        self.emails = self  # client.emails.send(...)

    def send(self, payload: dict) -> dict:
        self.sent.append(payload)
        return {"id": f"fake_{len(self.sent)}"}


@pytest.fixture
def fake_resend():
    return FakeResend()
```

- [ ] **Step 2: Write failing test**

Append to `tests/test_notifier.py`:

```python
from partner_alerts.notifier import send_email


def test_send_email_calls_resend(db_session, fake_resend):
    events = _make_events(db_session)
    send_email(
        events, resend_client=fake_resend,
        from_addr="alerts@x.com", to_addrs=["a@x.com", "b@x.com"],
        now=datetime(2026, 4, 20, 10, 0),
    )
    assert len(fake_resend.sent) == 1
    payload = fake_resend.sent[0]
    assert payload["from"] == "alerts@x.com"
    assert payload["to"] == ["a@x.com", "b@x.com"]
    assert "Jane Doe" in payload["html"]
    assert "Jane Doe" in payload["text"]
    assert "[Partner Alerts]" in payload["subject"]


def test_send_email_noop_on_empty_events(db_session, fake_resend):
    send_email([], resend_client=fake_resend, from_addr="x", to_addrs=["a"], now=datetime.utcnow())
    assert fake_resend.sent == []
```

- [ ] **Step 3: Run — expect failure**

Run: `uv run pytest tests/test_notifier.py -v`
Expected: ImportError on `send_email`.

- [ ] **Step 4: Extend `notifier.py`**

```python
# Append to src/partner_alerts/notifier.py
def send_email(
    events: list[PartnerEvent],
    resend_client,
    from_addr: str,
    to_addrs: list[str],
    now: datetime,
) -> None:
    """No-op if events is empty."""
    if not events:
        return
    html, text, subject = render_email(events, now)
    resend_client.emails.send({
        "from": from_addr,
        "to": to_addrs,
        "subject": subject,
        "html": html,
        "text": text,
    })
```

- [ ] **Step 5: Run tests**

Run: `uv run pytest tests/test_notifier.py -v`
Expected: all PASS.

- [ ] **Step 6: Commit**

```bash
git add src/partner_alerts/notifier.py tests/test_notifier.py tests/conftest.py
git commit -m "feat: Resend email send with no-op on empty events"
```

---

### Task 17: Pipeline orchestrator (end-to-end poll run)

**Files:**
- Create: `src/partner_alerts/pipeline.py`
- Test: `tests/test_pipeline.py`

- [ ] **Step 1: Write integration test**

```python
# tests/test_pipeline.py
from datetime import datetime
from partner_alerts.models import Firm, NewsItem, PartnerEvent, PollRun
from partner_alerts.pipeline import run_poll, PollConfig


def test_run_poll_end_to_end(db_session, httpx_mock, fake_anthropic, fake_resend):
    firm = Firm(
        name="Clifford Chance", website="https://cc.com",
        news_url="https://cc.com/news", feed_url="https://cc.com/feed",
        active=True,
    )
    db_session.add(firm); db_session.commit()

    rss = """<?xml version='1.0'?><rss version='2.0'><channel>
    <item><title>Partner promotions 2026</title><link>https://cc.com/a</link>
      <pubDate>Mon, 20 Apr 2026 09:00:00 +0000</pubDate></item>
    </channel></rss>"""
    httpx_mock.add_response(url="https://cc.com/feed", text=rss)
    article_html = "<html><body><article><h1>Promos</h1><p>Jane Doe promoted to partner in London.</p></article></body></html>"
    httpx_mock.add_response(url="https://cc.com/a", text=article_html)
    ai_json = """{"is_partner_news": true, "events": [
      {"name": "Jane Doe", "event_type": "promotion", "practice_area": "M&A",
       "office": "London", "previous_firm": null, "summary": "Promoted to partner."}
    ]}"""
    httpx_mock.add_response(
        url__startswith="https://www.googleapis.com/customsearch/v1",
        json={"items": [{"link": "https://linkedin.com/in/jane-doe"}]},
    )
    anthropic_client = fake_anthropic([ai_json])

    cfg = PollConfig(
        anthropic_client=anthropic_client,
        resend_client=fake_resend,
        google_api_key="gk", google_cse_id="cx",
        linkedin_daily_cap=100,
        alert_from="alerts@x.com", alert_to=["hasan@x.com"],
    )
    run = run_poll(db_session, cfg)

    assert run.firms_polled == 1
    assert run.new_items == 1
    assert run.new_events == 1
    assert run.email_sent is True
    assert run.errors in (None, {})
    assert run.finished_at is not None

    events = db_session.query(PartnerEvent).all()
    assert len(events) == 1
    assert events[0].linkedin_url == "https://linkedin.com/in/jane-doe"

    assert len(fake_resend.sent) == 1
    assert "Jane Doe" in fake_resend.sent[0]["html"]


def test_run_poll_no_new_items_sends_no_email(db_session, httpx_mock, fake_anthropic, fake_resend):
    firm = Firm(name="X", website="https://x.com", news_url="https://x.com/news",
                feed_url="https://x.com/feed", active=True)
    db_session.add(firm)
    db_session.add(NewsItem(
        firm_id=1, source_url="https://x.com/a", title="A",
        first_seen_at=datetime.utcnow(), is_partner_news=False,
    ))
    db_session.commit()

    rss = """<?xml version='1.0'?><rss version='2.0'><channel>
    <item><title>A</title><link>https://x.com/a</link></item>
    </channel></rss>"""
    httpx_mock.add_response(url="https://x.com/feed", text=rss)
    cfg = PollConfig(
        anthropic_client=fake_anthropic([]),
        resend_client=fake_resend,
        google_api_key="k", google_cse_id="c", linkedin_daily_cap=100,
        alert_from="x", alert_to=["y"],
    )
    run = run_poll(db_session, cfg)
    assert run.new_items == 0
    assert run.new_events == 0
    assert run.email_sent is False
    assert fake_resend.sent == []


def test_run_poll_captures_per_firm_errors(db_session, httpx_mock, fake_anthropic, fake_resend):
    firm1 = Firm(name="OK", website="https://ok.com", news_url="https://ok.com/news",
                 feed_url="https://ok.com/feed", active=True)
    firm2 = Firm(name="Broken", website="https://broken.com", news_url="https://broken.com/news",
                 feed_url="https://broken.com/feed", active=True)
    db_session.add_all([firm1, firm2]); db_session.commit()

    rss_empty = """<?xml version='1.0'?><rss version='2.0'><channel></channel></rss>"""
    httpx_mock.add_response(url="https://ok.com/feed", text=rss_empty)
    httpx_mock.add_response(url="https://broken.com/feed", status_code=500)

    cfg = PollConfig(
        anthropic_client=fake_anthropic([]),
        resend_client=fake_resend,
        google_api_key="k", google_cse_id="c", linkedin_daily_cap=100,
        alert_from="x", alert_to=["y"],
    )
    run = run_poll(db_session, cfg)
    assert run.firms_polled == 2
    assert run.errors and "Broken" in str(run.errors)
```

- [ ] **Step 2: Run — expect failure**

Run: `uv run pytest tests/test_pipeline.py -v`
Expected: ImportError.

- [ ] **Step 3: Implement `pipeline.py`**

```python
# src/partner_alerts/pipeline.py
from dataclasses import dataclass
from datetime import datetime
import logging
import httpx
from sqlalchemy import select
from partner_alerts.crawler import crawl_firm
from partner_alerts.classifier import classify_and_persist
from partner_alerts.enricher import enrich_linkedin
from partner_alerts.extractor import extract_article_text
from partner_alerts.models import Firm, NewsItem, PartnerEvent, PollRun
from partner_alerts.notifier import send_email

log = logging.getLogger(__name__)


@dataclass
class PollConfig:
    anthropic_client: object
    resend_client: object
    google_api_key: str
    google_cse_id: str
    linkedin_daily_cap: int
    alert_from: str
    alert_to: list[str]
    article_fetch_timeout: float = 10.0


def _fetch_article_text(url: str, timeout: float) -> str:
    resp = httpx.get(url, timeout=timeout, follow_redirects=True)
    resp.raise_for_status()
    return extract_article_text(resp.text)


def run_poll(db_session, config: PollConfig) -> PollRun:
    run = PollRun(started_at=datetime.utcnow())
    db_session.add(run)
    db_session.commit()

    errors: dict[str, str] = {}
    firms = db_session.execute(select(Firm).where(Firm.active == True)).scalars().all()  # noqa: E712
    run.firms_polled = len(firms)

    # Step 1: crawl new items, per firm, with error isolation.
    for firm in firms:
        try:
            new_count = crawl_firm(firm, db_session)
            run.new_items += new_count
        except Exception as exc:  # isolate firm failures
            log.exception("Crawl failed for firm %s", firm.name)
            errors[firm.name] = f"crawl: {exc!r}"

    # Step 2: classify every unclassified news_item across all firms.
    unclassified = db_session.execute(
        select(NewsItem).where(NewsItem.is_partner_news.is_(None))
    ).scalars().all()
    new_event_ids: list[int] = []
    for item in unclassified:
        try:
            text = _fetch_article_text(item.source_url, config.article_fetch_timeout)
            before_count = db_session.query(PartnerEvent).count()
            classify_and_persist(item, text, db_session, config.anthropic_client)
            after_count = db_session.query(PartnerEvent).count()
            # Track which events were created in this run.
            new_ids = [e.id for e in db_session.query(PartnerEvent)
                       .filter(PartnerEvent.news_item_id == item.id).all()]
            new_event_ids.extend(new_ids[-max(after_count - before_count, 0):])
        except Exception as exc:
            log.exception("Classify failed for item %s", item.source_url)
            errors[f"item:{item.id}"] = f"classify: {exc!r}"

    run.new_events = len(new_event_ids)

    # Step 3: enrich newly-created events with LinkedIn.
    for event_id in new_event_ids:
        event = db_session.get(PartnerEvent, event_id)
        if not event:
            continue
        try:
            enrich_linkedin(
                event, db_session,
                api_key=config.google_api_key, cse_id=config.google_cse_id,
                daily_cap=config.linkedin_daily_cap,
            )
        except Exception as exc:
            log.exception("Enrich failed for event %s", event_id)
            errors[f"event:{event_id}"] = f"enrich: {exc!r}"

    # Step 4: email digest if any events were created.
    if run.new_events > 0:
        events = [db_session.get(PartnerEvent, eid) for eid in new_event_ids]
        events = [e for e in events if e is not None]
        try:
            send_email(
                events, config.resend_client,
                from_addr=config.alert_from, to_addrs=config.alert_to,
                now=datetime.utcnow(),
            )
            run.email_sent = True
        except Exception as exc:
            log.exception("Email send failed")
            errors["email"] = f"send: {exc!r}"

    run.finished_at = datetime.utcnow()
    run.errors = errors or None
    db_session.commit()
    return run
```

- [ ] **Step 4: Run tests**

Run: `uv run pytest tests/test_pipeline.py -v`
Expected: all tests PASS.

- [ ] **Step 5: Run full test suite**

Run: `uv run pytest -v`
Expected: everything green.

- [ ] **Step 6: Commit**

```bash
git add src/partner_alerts/pipeline.py tests/test_pipeline.py
git commit -m "feat: end-to-end pipeline orchestrator with per-firm error isolation"
```

---

### Task 18: Scheduler (apscheduler wiring)

**Files:**
- Create: `src/partner_alerts/scheduler.py`
- Test: `tests/test_scheduler.py`

- [ ] **Step 1: Write failing test**

```python
# tests/test_scheduler.py
from partner_alerts.scheduler import build_scheduler


def test_build_scheduler_schedules_job_at_interval():
    """Verify the scheduler is wired with the right interval."""
    calls = []
    def fake_run():
        calls.append("ran")

    scheduler = build_scheduler(interval_minutes=60, poll_fn=fake_run, start=False)
    jobs = scheduler.get_jobs()
    assert len(jobs) == 1
    assert jobs[0].trigger.interval.total_seconds() == 3600
```

- [ ] **Step 2: Run — expect failure**

Run: `uv run pytest tests/test_scheduler.py -v`
Expected: ImportError.

- [ ] **Step 3: Implement `scheduler.py`**

```python
# src/partner_alerts/scheduler.py
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger


def build_scheduler(interval_minutes: int, poll_fn, start: bool = True) -> BackgroundScheduler:
    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(
        poll_fn,
        trigger=IntervalTrigger(minutes=interval_minutes),
        id="poll_job",
        max_instances=1,  # never overlap with a still-running poll
        coalesce=True,    # if missed while process was down, run once on recovery
    )
    if start:
        scheduler.start()
    return scheduler
```

- [ ] **Step 4: Run test**

Run: `uv run pytest tests/test_scheduler.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/partner_alerts/scheduler.py tests/test_scheduler.py
git commit -m "feat: apscheduler BackgroundScheduler wiring"
```

---

### Task 19: Flask app + dashboard + ops routes

**Files:**
- Create: `src/partner_alerts/app.py`
- Create: `src/partner_alerts/templates/base.html`, `dashboard.html`, `ops.html`
- Test: `tests/test_web.py`

- [ ] **Step 1: Create templates**

`src/partner_alerts/templates/base.html`:

```html
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>{% block title %}Partner Alerts{% endblock %}</title>
<style>
body{font-family:Arial,sans-serif;max-width:1000px;margin:2em auto;padding:0 1em;color:#111;}
table{border-collapse:collapse;width:100%;margin:1em 0;}
th,td{border-bottom:1px solid #ddd;padding:8px;text-align:left;font-size:0.9em;vertical-align:top;}
th{background:#f7f7f7;}
form.filters{margin:1em 0;padding:1em;background:#f7f7f7;border-radius:4px;}
form.filters label{margin-right:1em;}
nav a{margin-right:1em;}
.pill{display:inline-block;padding:2px 6px;border-radius:3px;font-size:0.8em;}
.pill.promotion{background:#e0f2fe;color:#075985;}
.pill.lateral_in{background:#fef3c7;color:#92400e;}
</style>
</head>
<body>
<nav><a href="/">Dashboard</a><a href="/ops">Ops</a></nav>
{% block body %}{% endblock %}
</body>
</html>
```

`src/partner_alerts/templates/dashboard.html`:

```html
{% extends "base.html" %}
{% block body %}
<h1>Partner Leads</h1>
<form class="filters" method="get">
  <label>Firm: <input name="firm" value="{{ filters.firm or '' }}"></label>
  <label>Type:
    <select name="event_type">
      <option value="">Any</option>
      <option value="promotion" {% if filters.event_type == "promotion" %}selected{% endif %}>Promotion</option>
      <option value="lateral_in" {% if filters.event_type == "lateral_in" %}selected{% endif %}>Lateral</option>
    </select>
  </label>
  <label>Since: <input name="since" type="date" value="{{ filters.since or '' }}"></label>
  <button type="submit">Filter</button>
</form>
<p>Showing {{ events|length }} events in the last 90 days.</p>
<table>
  <tr><th>Date</th><th>Name</th><th>Firm</th><th>Event</th><th>Practice</th><th>Office</th><th>Links</th></tr>
  {% for e in events %}
  <tr>
    <td>{{ e.event_date }}</td>
    <td>{{ e.person_name }}</td>
    <td>{{ e.firm_name }}</td>
    <td>
      <span class="pill {{ e.event_type }}">
        {% if e.event_type == "promotion" %}Promotion{% else %}Lateral{% endif %}
      </span>
      {% if e.previous_firm %}from {{ e.previous_firm }}{% endif %}
    </td>
    <td>{{ e.practice_area or "—" }}</td>
    <td>{{ e.office }}</td>
    <td>
      {% if e.linkedin_url %}<a href="{{ e.linkedin_url }}">LinkedIn</a>
      {% else %}<a href="https://www.google.com/search?q={{ e.linkedin_fallback_query|urlencode }}">Search</a>{% endif %}
      · <a href="{{ e.source_url }}">Article</a>
    </td>
  </tr>
  {% endfor %}
</table>
{% endblock %}
```

`src/partner_alerts/templates/ops.html`:

```html
{% extends "base.html" %}
{% block body %}
<h1>Poll runs (last 20)</h1>
<table>
  <tr><th>Started</th><th>Finished</th><th>Firms</th><th>New items</th><th>Events</th><th>Emailed</th><th>Errors</th></tr>
  {% for r in runs %}
  <tr>
    <td>{{ r.started_at.strftime("%Y-%m-%d %H:%M") }}</td>
    <td>{% if r.finished_at %}{{ r.finished_at.strftime("%H:%M") }}{% else %}—{% endif %}</td>
    <td>{{ r.firms_polled }}</td>
    <td>{{ r.new_items }}</td>
    <td>{{ r.new_events }}</td>
    <td>{{ "✓" if r.email_sent else "—" }}</td>
    <td>{% if r.errors %}<pre>{{ r.errors|tojson(indent=2) }}</pre>{% else %}—{% endif %}</td>
  </tr>
  {% endfor %}
</table>
{% endblock %}
```

- [ ] **Step 2: Write failing test**

```python
# tests/test_web.py
from datetime import datetime, date, timedelta
from partner_alerts.app import create_app
from partner_alerts.models import Firm, NewsItem, PartnerEvent, PollRun


def _seed_event(db_session, firm_name="Clifford Chance", event_type="promotion",
                office="London", days_ago=0):
    firm = db_session.query(Firm).filter_by(name=firm_name).first()
    if not firm:
        firm = Firm(name=firm_name, website="http://x.com", news_url="http://x.com/news", active=True)
        db_session.add(firm); db_session.flush()
    item = NewsItem(firm_id=firm.id, source_url=f"http://x.com/{firm_name}-{event_type}",
                    title="t", first_seen_at=datetime.utcnow())
    db_session.add(item); db_session.flush()
    event = PartnerEvent(
        news_item_id=item.id, person_name="Jane Doe",
        event_type=event_type, office=office, summary="x",
        event_date=date.today() - timedelta(days=days_ago),
    )
    db_session.add(event); db_session.commit()
    return event


def test_dashboard_lists_recent_events(db_session):
    _seed_event(db_session)
    app = create_app(session_factory=lambda: db_session)
    client = app.test_client()
    resp = client.get("/")
    assert resp.status_code == 200
    assert b"Jane Doe" in resp.data
    assert b"Clifford Chance" in resp.data


def test_dashboard_filters_by_firm(db_session):
    _seed_event(db_session, firm_name="Clifford Chance")
    _seed_event(db_session, firm_name="Linklaters")
    app = create_app(session_factory=lambda: db_session)
    client = app.test_client()
    resp = client.get("/?firm=Clifford")
    assert b"Clifford Chance" in resp.data
    assert b"Linklaters" not in resp.data


def test_dashboard_filters_by_event_type(db_session):
    _seed_event(db_session, event_type="promotion")
    _seed_event(db_session, event_type="lateral_in")
    app = create_app(session_factory=lambda: db_session)
    client = app.test_client()
    resp = client.get("/?event_type=lateral_in")
    body = resp.data.decode()
    assert body.count("<tr>") == 2  # header + 1 event


def test_dashboard_excludes_events_older_than_90_days(db_session):
    _seed_event(db_session, days_ago=100)
    _seed_event(db_session, firm_name="Linklaters", days_ago=30)
    app = create_app(session_factory=lambda: db_session)
    client = app.test_client()
    resp = client.get("/")
    body = resp.data.decode()
    assert "Linklaters" in body
    # The older event is excluded; we expect 1 event row + header
    assert body.count("<tr>") == 2


def test_ops_page_lists_recent_runs(db_session):
    db_session.add(PollRun(
        started_at=datetime.utcnow(), finished_at=datetime.utcnow(),
        firms_polled=3, new_items=2, new_events=1, email_sent=True,
    ))
    db_session.commit()
    app = create_app(session_factory=lambda: db_session)
    client = app.test_client()
    resp = client.get("/ops")
    assert resp.status_code == 200
    assert b"Poll runs" in resp.data
```

- [ ] **Step 3: Run — expect failure**

Run: `uv run pytest tests/test_web.py -v`
Expected: ImportError.

- [ ] **Step 4: Implement `app.py`**

```python
# src/partner_alerts/app.py
from datetime import date, timedelta, datetime
from pathlib import Path
from flask import Flask, render_template, request
from sqlalchemy import select
from partner_alerts.enricher import build_search_query
from partner_alerts.models import Firm, NewsItem, PartnerEvent, PollRun


def create_app(session_factory) -> Flask:
    """Flask factory — accepts a session_factory() callable that yields a DB session.
    In production this is `make_session_factory(engine)`; in tests it's a lambda
    returning the test's db_session fixture."""
    app = Flask(__name__, template_folder=str(Path(__file__).parent / "templates"))

    @app.get("/")
    def dashboard():
        session = session_factory()
        since_str = request.args.get("since")
        firm_filter = request.args.get("firm", "").strip()
        event_type = request.args.get("event_type", "").strip()

        since = (
            date.fromisoformat(since_str) if since_str
            else date.today() - timedelta(days=90)
        )
        q = (
            select(PartnerEvent, Firm.name, NewsItem.source_url)
            .join(NewsItem, PartnerEvent.news_item_id == NewsItem.id)
            .join(Firm, NewsItem.firm_id == Firm.id)
            .where(PartnerEvent.event_date >= since)
            .order_by(PartnerEvent.event_date.desc(), PartnerEvent.id.desc())
        )
        if firm_filter:
            q = q.where(Firm.name.ilike(f"%{firm_filter}%"))
        if event_type in ("promotion", "lateral_in"):
            q = q.where(PartnerEvent.event_type == event_type)

        rows = session.execute(q).all()
        events = [{
            "event_date": e.event_date,
            "person_name": e.person_name,
            "firm_name": firm_name,
            "event_type": e.event_type,
            "previous_firm": e.previous_firm,
            "practice_area": e.practice_area,
            "office": e.office,
            "linkedin_url": e.linkedin_url,
            "linkedin_fallback_query": build_search_query(e.person_name, firm_name),
            "source_url": src,
        } for (e, firm_name, src) in rows]
        return render_template("dashboard.html", events=events, filters={
            "firm": firm_filter, "event_type": event_type, "since": since_str,
        })

    @app.get("/ops")
    def ops():
        session = session_factory()
        runs = session.execute(
            select(PollRun).order_by(PollRun.started_at.desc()).limit(20)
        ).scalars().all()
        return render_template("ops.html", runs=runs)

    return app
```

- [ ] **Step 5: Run tests**

Run: `uv run pytest tests/test_web.py -v`
Expected: all 5 tests PASS.

- [ ] **Step 6: Commit**

```bash
git add src/partner_alerts/app.py src/partner_alerts/templates/base.html src/partner_alerts/templates/dashboard.html src/partner_alerts/templates/ops.html tests/test_web.py
git commit -m "feat: Flask dashboard and ops routes with filters"
```

---

### Task 20: CLI commands

**Files:**
- Create: `src/partner_alerts/cli.py`
- Test: `tests/test_cli.py`

- [ ] **Step 1: Write failing test**

```python
# tests/test_cli.py
import csv
from pathlib import Path
from click.testing import CliRunner
from partner_alerts.cli import cli
from partner_alerts.models import Firm


def test_seed_firms_from_tsv(db_session, tmp_path):
    tsv = tmp_path / "firms.tsv"
    tsv.write_text("Firm Name\tWebsite\n"
                   "Clifford Chance\thttps://www.cliffordchance.com\n"
                   "Linklaters\thttps://www.linklaters.com\n")

    runner = CliRunner()
    result = runner.invoke(cli, ["seed-firms", str(tsv)], obj={"session_factory": lambda: db_session})
    assert result.exit_code == 0, result.output
    assert db_session.query(Firm).count() == 2


def test_seed_firms_idempotent(db_session, tmp_path):
    tsv = tmp_path / "firms.tsv"
    tsv.write_text("Firm Name\tWebsite\nX\thttps://x.com\n")
    runner = CliRunner()
    ctx = {"session_factory": lambda: db_session}
    runner.invoke(cli, ["seed-firms", str(tsv)], obj=ctx)
    runner.invoke(cli, ["seed-firms", str(tsv)], obj=ctx)
    assert db_session.query(Firm).count() == 1


def test_deactivate_firm(db_session):
    firm = Firm(name="X", website="http://x.com", news_url="http://x.com/news", active=True)
    db_session.add(firm); db_session.commit()
    runner = CliRunner()
    result = runner.invoke(cli, ["deactivate-firm", str(firm.id)],
                           obj={"session_factory": lambda: db_session})
    assert result.exit_code == 0
    db_session.refresh(firm)
    assert firm.active is False


def test_set_selectors(db_session):
    firm = Firm(name="X", website="http://x.com", news_url="http://x.com/news", active=True)
    db_session.add(firm); db_session.commit()
    runner = CliRunner()
    sel_json = '{"item":"div.c","title":"h2 a","link":"h2 a","date":null,"excerpt":null,"date_attr":null}'
    result = runner.invoke(cli, ["set-selectors", str(firm.id), sel_json],
                           obj={"session_factory": lambda: db_session})
    assert result.exit_code == 0, result.output
    db_session.refresh(firm)
    assert firm.extraction_config["item"] == "div.c"
    assert firm.feed_url is None
```

- [ ] **Step 2: Run — expect failure**

Run: `uv run pytest tests/test_cli.py -v`
Expected: ImportError.

- [ ] **Step 3: Implement `cli.py`**

```python
# src/partner_alerts/cli.py
import csv
import json
from urllib.parse import urlparse
import click
from sqlalchemy import select
from partner_alerts.models import Firm

# Click's pattern: `ctx.obj` is a dict threaded through all commands. In tests
# we pass an obj with a session_factory. In production, the `cli()` entrypoint
# initialises it from env config.


@click.group()
@click.pass_context
def cli(ctx):
    """Partner-alerts CLI."""
    if ctx.obj is None:
        ctx.obj = _build_production_context()


def _build_production_context() -> dict:
    from partner_alerts.config import load_config
    from partner_alerts.db import build_engine, init_db, make_session_factory
    cfg = load_config()
    engine = build_engine(cfg)
    init_db(engine)
    factory = make_session_factory(engine)
    return {"session_factory": factory, "config": cfg}


@cli.command("seed-firms")
@click.argument("tsv_path", type=click.Path(exists=True))
@click.pass_context
def seed_firms(ctx, tsv_path):
    """Insert firms from TSV (columns: Firm Name, Website). Idempotent on name."""
    session = ctx.obj["session_factory"]()
    with open(tsv_path, newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        added = 0
        for row in reader:
            name = row["Firm Name"].strip()
            website = row["Website"].strip()
            if not name or not website:
                continue
            exists = session.execute(select(Firm).where(Firm.name == name)).scalar_one_or_none()
            if exists:
                continue
            # Heuristic: news page often lives at /news. If wrong, override via
            # `set-selectors` or re-set news_url later.
            news_url = website.rstrip("/") + "/news"
            session.add(Firm(name=name, website=website, news_url=news_url, active=True))
            added += 1
        session.commit()
        click.echo(f"Seeded {added} new firm(s).")


@cli.command("deactivate-firm")
@click.argument("firm_id", type=int)
@click.pass_context
def deactivate_firm(ctx, firm_id):
    session = ctx.obj["session_factory"]()
    firm = session.get(Firm, firm_id)
    if not firm:
        raise click.ClickException(f"Firm {firm_id} not found")
    firm.active = False
    session.commit()
    click.echo(f"Deactivated {firm.name}")


@cli.command("set-selectors")
@click.argument("firm_id", type=int)
@click.argument("selectors_json")
@click.pass_context
def set_selectors(ctx, firm_id, selectors_json):
    """Manually override a firm's extraction_config (useful when AI gen failed)."""
    session = ctx.obj["session_factory"]()
    firm = session.get(Firm, firm_id)
    if not firm:
        raise click.ClickException(f"Firm {firm_id} not found")
    cfg = json.loads(selectors_json)
    firm.extraction_config = cfg
    firm.feed_url = None
    session.commit()
    click.echo(f"Set selectors for {firm.name}")


@cli.command("reonboard-firm")
@click.argument("firm_id", type=int)
@click.pass_context
def reonboard_firm(ctx, firm_id):
    from anthropic import Anthropic
    from partner_alerts.onboarding import onboard_firm
    session = ctx.obj["session_factory"]()
    firm = session.get(Firm, firm_id)
    if not firm:
        raise click.ClickException(f"Firm {firm_id} not found")
    client = Anthropic(api_key=ctx.obj["config"].anthropic_api_key)
    onboard_firm(firm, session, client)
    click.echo(f"Onboarded {firm.name}: feed={firm.feed_url or 'none'}, "
               f"selectors={'set' if firm.extraction_config else 'none'}")


@cli.command("poll")
@click.option("--dry-run", is_flag=True, help="Skip DB writes and email.")
@click.pass_context
def poll(ctx, dry_run):
    from anthropic import Anthropic
    import resend
    from partner_alerts.pipeline import run_poll, PollConfig
    session = ctx.obj["session_factory"]()
    cfg = ctx.obj["config"]
    if dry_run:
        # Dry-run currently prints firms that would be polled and exits.
        firms = session.execute(select(Firm).where(Firm.active == True)).scalars().all()  # noqa: E712
        click.echo(f"Would poll {len(firms)} active firm(s):")
        for f in firms:
            click.echo(f"  - {f.name} ({f.feed_url or f.news_url})")
        return
    resend.api_key = cfg.resend_api_key
    client = Anthropic(api_key=cfg.anthropic_api_key)
    run = run_poll(session, PollConfig(
        anthropic_client=client, resend_client=resend,
        google_api_key=cfg.google_api_key, google_cse_id=cfg.google_cse_id,
        linkedin_daily_cap=cfg.linkedin_search_daily_cap,
        alert_from=cfg.alert_from_email, alert_to=cfg.alert_recipients,
    ))
    click.echo(f"Poll complete: {run.new_items} new items, {run.new_events} new events, "
               f"email={'sent' if run.email_sent else 'none'}")


if __name__ == "__main__":
    cli()
```

- [ ] **Step 4: Run tests**

Run: `uv run pytest tests/test_cli.py -v`
Expected: all PASS.

- [ ] **Step 5: Wire up module entrypoint**

Modify `pyproject.toml` to add a script entrypoint:

```toml
[project.scripts]
partner-alerts = "partner_alerts.cli:cli"
```

Run: `uv sync` to install the entrypoint. Then `uv run partner-alerts --help` should work.

- [ ] **Step 6: Commit**

```bash
git add src/partner_alerts/cli.py tests/test_cli.py pyproject.toml uv.lock
git commit -m "feat: CLI (seed-firms, deactivate, set-selectors, reonboard, poll)"
```

---

### Task 21: Production entrypoint — wire scheduler + Flask

**Files:**
- Modify: `src/partner_alerts/app.py` (add `run_production()` function)
- Test: `tests/test_web.py` (add one integration smoke test)

- [ ] **Step 1: Write failing test**

Append to `tests/test_web.py`:

```python
def test_create_app_with_env_builds(monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("GOOGLE_API_KEY", "x")
    monkeypatch.setenv("GOOGLE_CSE_ID", "x")
    monkeypatch.setenv("RESEND_API_KEY", "x")
    monkeypatch.setenv("ALERT_RECIPIENTS", "a@x.com")
    monkeypatch.setenv("ALERT_FROM_EMAIL", "from@x.com")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/app.db")
    from partner_alerts.app import build_production_app
    app, scheduler = build_production_app(start_scheduler=False)
    client = app.test_client()
    resp = client.get("/")
    assert resp.status_code == 200
    assert len(scheduler.get_jobs()) == 1
```

- [ ] **Step 2: Run — expect failure**

Run: `uv run pytest tests/test_web.py -v`
Expected: ImportError on `build_production_app`.

- [ ] **Step 3: Extend `app.py`**

```python
# Append to src/partner_alerts/app.py
def build_production_app(start_scheduler: bool = True):
    """Build Flask app + scheduler wired together. Returns (app, scheduler)."""
    from anthropic import Anthropic
    import resend
    from partner_alerts.config import load_config
    from partner_alerts.db import build_engine, init_db, make_session_factory, session_scope
    from partner_alerts.scheduler import build_scheduler
    from partner_alerts.pipeline import run_poll, PollConfig

    cfg = load_config()
    engine = build_engine(cfg)
    init_db(engine)
    factory = make_session_factory(engine)

    resend.api_key = cfg.resend_api_key
    anthropic_client = Anthropic(api_key=cfg.anthropic_api_key)

    def _scheduled_poll():
        with session_scope(factory) as session:
            run_poll(session, PollConfig(
                anthropic_client=anthropic_client, resend_client=resend,
                google_api_key=cfg.google_api_key, google_cse_id=cfg.google_cse_id,
                linkedin_daily_cap=cfg.linkedin_search_daily_cap,
                alert_from=cfg.alert_from_email, alert_to=cfg.alert_recipients,
            ))

    scheduler = build_scheduler(
        interval_minutes=cfg.poll_interval_minutes,
        poll_fn=_scheduled_poll,
        start=start_scheduler,
    )
    app = create_app(session_factory=factory)
    return app, scheduler
```

- [ ] **Step 4: Run tests**

Run: `uv run pytest tests/test_web.py -v`
Expected: all tests PASS.

- [ ] **Step 5: Create a `wsgi.py` module for gunicorn to target**

```python
# wsgi.py  (repo root)
from partner_alerts.app import build_production_app

app, _scheduler = build_production_app(start_scheduler=True)
```

- [ ] **Step 6: Commit**

```bash
git add src/partner_alerts/app.py tests/test_web.py wsgi.py
git commit -m "feat: production entrypoint wiring Flask + scheduler + config"
```

---

### Task 22: Docker + Fly.io deployment config

**Files:**
- Create: `Dockerfile`, `fly.toml`

- [ ] **Step 1: Create `Dockerfile`**

```dockerfile
FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    libxml2 libxslt1.1 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install uv for fast dependency resolution
COPY --from=ghcr.io/astral-sh/uv:0.5 /uv /bin/uv

# Copy dependency files first for layer caching
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

# Copy source
COPY src/ ./src/
COPY wsgi.py law-firms.tsv ./

# Persistent volume mount point
RUN mkdir -p /data
ENV DATABASE_URL=sqlite:///data/app.db

EXPOSE 8080

# Gunicorn as the WSGI server; scheduler runs in-process on the single worker.
# --workers 1 is mandatory: apscheduler doesn't coordinate across workers.
CMD ["uv", "run", "gunicorn", "--bind", "0.0.0.0:8080", "--workers", "1", "--timeout", "120", "wsgi:app"]
```

- [ ] **Step 2: Add gunicorn as a dependency**

Run: `uv add gunicorn`

- [ ] **Step 3: Create `fly.toml`**

```toml
app = "partner-alerts"
primary_region = "lhr"  # London

[build]

[env]
  POLL_INTERVAL_MINUTES = "60"
  LINKEDIN_SEARCH_DAILY_CAP = "90"
  DATABASE_URL = "sqlite:///data/app.db"

[http_service]
  internal_port = 8080
  force_https = true
  auto_stop_machines = false  # CRITICAL: don't stop the VM or the scheduler dies
  auto_start_machines = true
  min_machines_running = 1    # always at least one instance

[[mounts]]
  source = "partner_alerts_data"
  destination = "/data"

[[vm]]
  cpu_kind = "shared"
  cpus = 1
  memory_mb = 256
```

- [ ] **Step 4: Smoke-build the Docker image locally**

Run: `docker build -t partner-alerts:local .`
Expected: builds successfully.

- [ ] **Step 5: Run full test suite one last time**

Run: `uv run pytest -v`
Expected: every test PASSes.

- [ ] **Step 6: Commit**

```bash
git add Dockerfile fly.toml pyproject.toml uv.lock
git commit -m "chore: Docker + Fly.io deployment config"
```

---

### Task 23: Deploy and smoke test

**Files:** none created.

This task is manual (Hasan runs these commands); no TDD cycle applies.

- [ ] **Step 1: Install flyctl if not present**

Run: `curl -L https://fly.io/install.sh | sh` — follow instructions.

- [ ] **Step 2: Login and create app**

Run: `fly auth login` (opens browser)
Run: `fly apps create partner-alerts` (or pick another unique name; update `fly.toml`)

- [ ] **Step 3: Create persistent volume**

Run: `fly volumes create partner_alerts_data --region lhr --size 1`

- [ ] **Step 4: Set secrets**

```bash
fly secrets set \
  ANTHROPIC_API_KEY=sk-ant-... \
  GOOGLE_API_KEY=... \
  GOOGLE_CSE_ID=... \
  RESEND_API_KEY=re_... \
  ALERT_RECIPIENTS=hasan@novawm.com,colleague@novawm.com \
  ALERT_FROM_EMAIL=alerts@yourdomain.com
```

- [ ] **Step 5: Deploy**

Run: `fly deploy`
Expected: builds, pushes, deploys. `fly status` shows the machine running.

- [ ] **Step 6: Seed firms**

Run: `fly ssh console -C "uv run partner-alerts seed-firms /app/law-firms.tsv"`

- [ ] **Step 7: Onboard each firm one by one**

```bash
fly ssh console -C "uv run partner-alerts reonboard-firm 1"
# repeat for each firm_id
```

- [ ] **Step 8: Dry-run a poll**

Run: `fly ssh console -C "uv run partner-alerts poll --dry-run"`
Expected: lists active firms with their feed_url or news_url.

- [ ] **Step 9: Trigger a real poll**

Run: `fly ssh console -C "uv run partner-alerts poll"`
Expected: prints "Poll complete: N new items, M new events, email=..." — check email inbox.

- [ ] **Step 10: Visit dashboard**

Visit the app's public URL (shown in `fly status`). Confirm `/` renders and `/ops` shows the recent poll run.

- [ ] **Step 11: Final commit (if anything changed)**

```bash
git status   # likely nothing
# If `fly.toml` was tweaked:
git add fly.toml && git commit -m "chore: post-deploy config tweaks"
```

---

## Self-review

**Spec coverage** — mapped each spec section to tasks:

- §3 Architecture → Tasks 3, 17, 18, 19, 21
- §4 Data model → Task 3
- §5.1 Firm onboarding → Tasks 8, 9, 10
- §5.2 Hourly polling → Tasks 11, 12, 13, 17
- §5.3 Cost discipline → Tasks 12, 14 (daily cap), 17 (only unclassified items classified)
- §5.4 Failure handling → Task 17 (per-firm error capture)
- §6 LinkedIn enrichment → Task 14
- §7.1 Email → Tasks 15, 16
- §7.2 Dashboard + Ops → Task 19
- §8 Configuration → Task 2
- §9 Hosting → Task 22
- §10 Testing → covered throughout (conftest, real SQLite, mocks)
- §11 Operational model → Task 20
- §12 Cost summary → non-code, informational only in spec

**Placeholder scan:** no TBDs, no "implement later", all code steps show full code. All method/type names referenced in later tasks are defined in earlier ones:
- `Firm`, `NewsItem`, `PartnerEvent`, `PollRun`, `AppSetting` — Task 3
- `is_uk_office` — Task 4
- `extract_article_text`, `parse_feed`, `FeedItem`, `extract_items_with_selectors`, `ExtractionConfig` — Tasks 5, 6, 7
- `probe_feed`, `generate_selectors`, `onboard_firm`, `OnboardingError` — Tasks 8, 9, 10
- `crawl_firm` — Task 11
- `classify_article`, `Classification`, `PartnerEventDraft`, `classify_and_persist` — Tasks 12, 13
- `enrich_linkedin`, `build_search_query` — Task 14
- `render_email`, `send_email` — Tasks 15, 16
- `run_poll`, `PollConfig` — Task 17
- `build_scheduler` — Task 18
- `create_app`, `build_production_app` — Tasks 19, 21

**Type consistency:** Verified — `ExtractionConfig` fields match across extractor (Task 7), onboarding (Tasks 9-10), and crawler (Task 11). `PartnerEventDraft` field names match what `classify_and_persist` maps onto `PartnerEvent`. `PollConfig` fields used by `run_poll` (Task 17) match those passed from the CLI (Task 20) and `build_production_app` (Task 21).

**Scope check:** 23 tasks, each producing a testable increment. Single coherent system, fits one plan.

No gaps found. No inline fixes needed.

---

## Execution handoff

**Plan complete and saved to `docs/superpowers/plans/2026-04-20-law-firm-partner-alerts-implementation.md`. Two execution options:**

**1. Subagent-Driven (recommended)** — I dispatch a fresh subagent per task, review between tasks, fast iteration. Best when you want to step through the work with me watching progress.

**2. Inline Execution** — Execute tasks in this session using `executing-plans`, batch execution with checkpoints for review. Best when you want it all done in one push.

Which approach?
