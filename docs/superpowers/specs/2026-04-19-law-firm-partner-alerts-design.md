# Law Firm Partner Alerts — Design Spec

**Date:** 2026-04-19
**Owner:** Hasan (Nova Wealth Management)
**Status:** Design approved, ready for implementation planning

## 1. Purpose

Monitor UK law firm websites for partner-level news — internal promotions to partner and lateral partner arrivals — and surface each event as a lead for Nova's wealth management outreach. Newly-promoted and laterally-moved partners typically receive significant pay bumps, making them prospects for wealth management services; first-mover advantage in outreach is the value proposition.

## 2. Scope

### In scope (v1)

- Hourly polling of a curated list of UK law firm news pages (10 firms at launch, designed to scale to ~100).
- Detection of two event types: (a) internal partner promotion, (b) lateral partner arrival. Both at partner level and above (partner, senior partner, managing partner, practice heads). Counsel / director tier is explicitly out of scope.
- UK offices only. Events at non-UK offices are filtered out.
- AI-assisted extraction of structured fields per person: name, event type, practice area, office, previous firm (if lateral), 1-sentence summary.
- LinkedIn URL enrichment via Google Custom Search.
- One email per successful poll run when new events are found. No email when the run produces zero events.
- Read-only web dashboard showing the last 90 days of events.

### Explicit non-goals (v1)

- **No authentication** on the dashboard — data is entirely public info that was scraped; v1 accepts the risk that the URL could be discovered.
- **No lead-tracking interactivity** — no status transitions, notes, or assignment. (v2.)
- **No users table, no multi-tenancy** in v1, but the data model is shaped so v2 can add these without reshaping existing tables.
- **No third-party news sources** (Google News, Law.com, Law360, The Lawyer, RollOnFriday) — the pipeline is designed to plug these in later without rework.
- **No departure detection** — firms almost never announce partner departures. Departures will be picked up indirectly when the partner shows up at their new firm's arrivals announcement. Direct departure detection requires a third-party news source and is deferred to v2+.
- **No Celery / Redis / Postgres / job queue** — hourly polling of 100 URLs does not justify the infrastructure overhead.
- **No React frontend** — v1 dashboard is server-rendered HTML.
- **No enrichment beyond LinkedIn URL** — no email guesser, no phone lookup.

## 3. Architecture

### 3.1 Overview

Single Flask application running both the web dashboard and the hourly polling job via `apscheduler` in-process. SQLite database file on a persistent volume. Deployed as one container.

```
  ┌─────────────────────────── Flask app ────────────────────────────┐
  │                                                                   │
  │  Hourly scheduler (apscheduler)                                   │
  │      ↓                                                            │
  │  Crawler ── fetches RSS/HTML per firm ──→ new items               │
  │      ↓                                                            │
  │  Classifier ── Haiku: "is this partner news?" + extract fields    │
  │      ↓                                                            │
  │  Enricher ── Google search → LinkedIn URL per person              │
  │      ↓                                                            │
  │  DB write ── partner_event rows                                   │
  │      ↓                                                            │
  │  Notifier ── single email per poll run (if any events)            │
  │                                                                   │
  │  HTTP routes ── read-only dashboard: list of partner events       │
  │                                                                   │
  └───────────────────────────── SQLite ──────────────────────────────┘
```

### 3.2 Component responsibilities

| Component | Responsibility |
|---|---|
| **Scheduler** | Fires the polling job every 60 minutes. In-process (`apscheduler`), not an external cron. |
| **Crawler** | Per firm: fetch the news source (RSS feed or HTML + selectors), parse into item list, dedupe against `news_item.source_url`, write new rows. |
| **Classifier** | For each unclassified `news_item`: fetch the article page, extract main text via `trafilatura`, call Anthropic Haiku with a structured prompt to detect partner events and extract fields. Write `classification_result` and spawn `partner_event` rows. |
| **Enricher** | For each new `partner_event`: query Google Custom Search for the LinkedIn profile URL; write it to the row if found. |
| **Notifier** | At the end of a poll run, if ≥1 partner event was created this run, render and send a single HTML email. |
| **Web** | Flask routes serving the read-only dashboard (`/`) and ops page (`/ops`). |

## 4. Data model

Five tables, designed so v2 (lead tracking, multi-user) can be added without reshaping.

### `firm`

| column | type | notes |
|---|---|---|
| id | int PK | |
| name | text | e.g. "Clifford Chance" |
| website | text | homepage |
| news_url | text | specific news listing page |
| feed_url | text nullable | RSS/Atom URL if discovered at onboarding |
| extraction_config | JSON nullable | CSS selectors for title/link/date/excerpt, when no feed |
| active | bool | toggle off without deleting |
| created_at | timestamp | |

Seeded from `law-firms.tsv`.

### `news_item`

| column | type | notes |
|---|---|---|
| id | int PK | |
| firm_id | int FK → firm | |
| source_url | text unique | the article's canonical URL |
| title | text | |
| published_at | timestamp nullable | from feed or article metadata |
| first_seen_at | timestamp | when our crawler saw it |
| classification_result | JSON nullable | raw JSON returned by Haiku |
| is_partner_news | bool nullable | null = not yet classified; denormalized for query speed |
| classified_at | timestamp nullable | |

Uniqueness on `source_url` is the dedupe key.

### `partner_event`

The "lead" record. Immutable once created.

| column | type | notes |
|---|---|---|
| id | int PK | |
| news_item_id | int FK → news_item | |
| person_name | text | |
| event_type | text | `promotion` or `lateral_in` |
| practice_area | text nullable | |
| office | text | must be a UK office — non-UK events are filtered before insert |
| previous_firm | text nullable | populated for `lateral_in` |
| summary | text | 1-sentence from Haiku |
| linkedin_url | text nullable | populated by enricher; null if not found |
| event_date | date | from article or `news_item.published_at` |
| created_at | timestamp | |

### `poll_run`

Ops / debugging.

| column | type | notes |
|---|---|---|
| id | int PK | |
| started_at | timestamp | |
| finished_at | timestamp nullable | |
| firms_polled | int | |
| new_items | int | |
| new_events | int | |
| email_sent | bool | |
| errors | JSON nullable | `{firm_id: error_message}` |

### `app_setting`

Trivial key/value store.

| column | type | notes |
|---|---|---|
| key | text PK | |
| value | text | |

### v2 extensibility

Adding these two tables in v2 does not modify any v1 table:

- **`user`** — id, email, name, created_at.
- **`lead_status`** — composite PK `(partner_event_id, user_id)`, status (`new` / `contacted` / `in_progress` / `won` / `lost`), notes, updated_at.

This separation keeps `partner_event` as the immutable lead record while per-user workflow lives in its own table.

## 5. Extraction & classification pipeline

### 5.1 Firm onboarding (one-off per firm)

Run once when adding a firm; re-run on demand if extraction breaks.

1. Insert the firm row with `name`, `website`, `news_url`.
2. Probe common feed paths against the site root: `/feed`, `/feed/`, `/rss`, `/news/feed`, `/news/rss`, `/atom.xml`, `/sitemap.xml`. If any returns valid XML containing recent-looking items, save to `feed_url` and stop.
3. If no feed: fetch `news_url` HTML, send to Haiku with a prompt asking it to return JSON with CSS selectors for `item_container`, `title`, `link`, `date`, `excerpt`. Save to `extraction_config`. One-off AI cost: ~$0.02.
4. Validate: run the extractor against the live page. Require ≥3 items that look like news. If validation fails, flag the firm for manual override (a CLI command accepts hand-written selectors).

### 5.2 Hourly polling (per active firm)

1. Fetch feed URL (or news HTML + selectors).
2. Parse into `(source_url, title, published_at, excerpt)` tuples.
3. For each item whose `source_url` is not in `news_item`, insert a row with `is_partner_news = null`.
4. For each unclassified row:
   - Fetch the article page HTML.
   - Extract main content via `trafilatura` (deterministic, no AI tokens).
   - Truncate to ~3k tokens.
   - Call Haiku with a structured prompt asking: "Is this article announcing UK partner promotions or lateral partner arrivals? If yes, return `{events: [...]}` with `name`, `event_type`, `practice_area`, `office`, `previous_firm` (if lateral), `summary` for each. If no, return `{events: []}`."
   - Write `classification_result`, set `is_partner_news`, stamp `classified_at`.
   - For each event with a UK office (`office` contains a UK city / "UK" / "United Kingdom"), insert a `partner_event` row. Non-UK and ambiguous events are skipped.

### 5.3 Cost discipline

Invariants that keep costs bounded:

- **AI only runs on previously-unseen URLs.** Dedupe happens before classification.
- **Article fetches only happen on unclassified rows.**
- **`trafilatura` does HTML→text deterministically** — no AI tokens on boilerplate.
- **Haiku input:** ~2k tokens article + ~200 tokens prompt. **Output:** <200 tokens for "no events", ~500 tokens when events present.
- **Expected cost:** ~$0.002 per classification × ~100 items/firm/year × 100 firms ≈ **$20/year in classification AI**.
- **Onboarding AI:** ~$0.02 × 100 firms = $2 one-off.

### 5.4 Failure handling

- Per-firm errors are caught and logged into `poll_run.errors`. One bad firm cannot break the rest of the run.
- If a firm's extractor returns zero items for three consecutive polls (after previously returning >0), the firm is auto-flagged in the dashboard as "probably redesigned — re-onboard required."
- Anthropic API errors: retry once with exponential backoff. If still failing, the item stays unclassified and is retried next poll.
- Google Search API errors: retry once; if still failing, leave `linkedin_url` null. Email shows the fallback "Search LinkedIn" link.

## 6. LinkedIn enrichment

For each newly-created `partner_event`:

1. Build query: `"{person_name}" "{firm_name}" site:linkedin.com/in`.
2. Call Google Custom Search JSON API.
3. Take the first result if it matches the shape `linkedin.com/in/<slug>`. Save to `partner_event.linkedin_url`.
4. On miss or error: leave `linkedin_url` null; UI renders a fallback "Search LinkedIn" link with the same query pre-built.

### Setup

- Google Cloud project with Custom Search API enabled.
- Programmable Search Engine configured to search the whole web.
- `GOOGLE_API_KEY` and `GOOGLE_CSE_ID` in env.

### Cost

- First 100 queries/day free; $5/1,000 after, max 10k/day.
- Expected volume: 7–10 new leads/day average, peak ~40/day during promotion rounds (typically early May and occasionally January for UK firms).
- **Rate limiter caps searches at 90/day** to avoid any paid overage. Events beyond the cap are enriched on the next day's poll.
- **Expected cost: $0/month.**

### Edge cases

- Name ambiguity (multiple "James Smith" at a firm): first Google result is reliably the partner in almost all cases since partners have the strongest LinkedIn presence. Occasional misses are acceptable for v1 — the human reviewing the email will notice.

## 7. Delivery

### 7.1 Email (per poll run)

- Triggered only when a run creates ≥1 `partner_event`.
- One email to recipients configured in `ALERT_RECIPIENTS` env var (comma-separated).
- **Provider: Resend.** Free tier covers 100/day, 3k/month. Trivial Python SDK.
- **Subject:** `[Partner Alerts] {N} new lead(s) — {firm_1}, {firm_2}, …` (truncate firm list past 3 with "+N more").
- **Body (HTML):** grouped by firm, one card per person containing:
  - **Name** — *event type* (Promotion / Lateral from {previous_firm})
  - Practice: {practice_area} · Office: {office}
  - {summary}
  - [LinkedIn] link · [Source article] link
- Plain-text fallback mirrors the same content for deliverability.

### 7.2 Dashboard (read-only)

- Route `/` — last 90 days of `partner_event` rows, newest first.
- Server-rendered HTML via Jinja templates. No React, no JS build step.
- Filter controls: plain `<form>` with GET params — `?firm=...`, `?event_type=promotion`, `?since=2026-04-01`.
- Each row mirrors the email card's fields, plus an explicit link to the source article.
- Route `/ops` — last 20 poll runs: started_at, finished_at, firms_polled, new_items, new_events, email_sent, error summary. For debugging.
- **No auth in v1** — accepted risk given the data is entirely public.

## 8. Configuration

All via environment variables, loaded by `python-dotenv` in dev:

```
ANTHROPIC_API_KEY=…
GOOGLE_API_KEY=…
GOOGLE_CSE_ID=…
RESEND_API_KEY=…
ALERT_RECIPIENTS=hasan@novawm.com,colleague@novawm.com
DATABASE_URL=sqlite:///data/app.db
POLL_INTERVAL_MINUTES=60
LINKEDIN_SEARCH_DAILY_CAP=90
```

## 9. Hosting

**Fly.io, single region.**

- One shared-cpu-1x VM (256MB RAM) + 1GB persistent volume mounted at `/data` for the SQLite file.
- Fits within Fly's free tier at launch; expected cost $2–5/month if we grow past free limits.
- Deployment: `fly deploy` from a local machine. A `fly.toml` and `Dockerfile` live in the repo.
- Auto-restart on crash via Fly's default policy.
- Persistent disk is the binding constraint — it's why we're not on Cloudflare Workers / Vercel / Railway free tiers.

## 10. Testing

- **Unit tests** — deterministic bits: RSS/Atom parsing, HTML extraction with saved selectors, `trafilatura` integration, email HTML rendering, dedupe logic, UK-office filter. Run on every commit.
- **Integration tests** — end-to-end pipeline against saved HTML fixtures in `tests/fixtures/`. One fixture per extraction pattern. Asserts we extract the expected events.
- **AI calls are mocked** in CI using a fake that returns canned JSON. Do not hit the real Anthropic API from tests.
- **Database is real** — fresh SQLite file per test via pytest's `tmp_path`. No DB mocking; the ORM is exercised for real. (Aligns with Hasan's global preference for real DBs in tests.)
- **Manual smoke test** — `python -m partner_alerts.cli poll --dry-run` runs the pipeline across all active firms, skips DB writes and email send, prints a summary. For production sanity checks.

## 11. Operational model

- **Adding a firm:** run `python -m partner_alerts.cli add-firm <name> <news_url>` — triggers onboarding (feed probe → AI selector generation → validation).
- **Re-onboarding a firm:** `python -m partner_alerts.cli reonboard-firm <firm_id>` — re-runs selector generation; useful after a site redesign.
- **Overriding selectors manually:** `python -m partner_alerts.cli set-selectors <firm_id> <json>`.
- **Pause a firm:** `python -m partner_alerts.cli deactivate-firm <firm_id>` — sets `active=false`; polling skips it.
- **Force a poll now:** `python -m partner_alerts.cli poll` (respects dedupe, so safe to run ad hoc).

## 12. Cost summary

| Item | v1 cost |
|---|---|
| Anthropic Haiku classification | ~$20/year at 100 firms |
| Anthropic Haiku onboarding | ~$2 one-off for 100 firms |
| Google Custom Search | $0/month (within free tier) |
| Resend email | $0/month (within free tier) |
| Fly.io hosting | $0–5/month |
| **Total** | **< $10/month** |

## 13. Future (v2 pointers, not built now)

- **Auth + users table + per-user lead status** — slots in via new `user` and `lead_status` tables without touching v1 tables.
- **Interactive dashboard** — React frontend consuming a Flask JSON API; lead status transitions, notes.
- **Third-party news sources** — Google News RSS per firm as a secondary source; pipeline already generic enough to accept a new source type.
- **Departure detection** — once third-party sources are wired in.
- **Celery + Redis** — introduce if polling grows long-running or we add heavy enrichment jobs.
- **Postgres migration** — when we outgrow single-writer SQLite or want multi-region.
