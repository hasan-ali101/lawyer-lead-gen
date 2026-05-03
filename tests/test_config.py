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