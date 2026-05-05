"""Smoke tests for app.observability.init_sentry.

We don't want to actually contact Sentry in tests — both branches of
the guard are tested with the SDK's `init` patched.
"""
from __future__ import annotations

from unittest.mock import patch

from app.config import settings


def test_no_init_when_dsn_unset(monkeypatch):
    """settings.sentry_dsn=None must short-circuit before sentry_sdk.init."""
    monkeypatch.setattr(settings, "sentry_dsn", None)

    with patch("sentry_sdk.init") as mock_init:
        from app.observability import init_sentry
        result = init_sentry(process="api")

    assert result is False
    mock_init.assert_not_called()


def test_init_called_when_dsn_set(monkeypatch):
    monkeypatch.setattr(settings, "sentry_dsn", "https://abc@sentry.io/12345")
    monkeypatch.setattr(settings, "sentry_environment", "test-env")
    monkeypatch.setattr(settings, "sentry_traces_sample_rate", 0.25)

    with patch("sentry_sdk.init") as mock_init, \
         patch("sentry_sdk.set_tag") as mock_set_tag:
        from app.observability import init_sentry
        result = init_sentry(process="api")

    assert result is True
    mock_init.assert_called_once()
    kwargs = mock_init.call_args.kwargs
    assert kwargs["dsn"] == "https://abc@sentry.io/12345"
    assert kwargs["environment"] == "test-env"
    assert kwargs["traces_sample_rate"] == 0.25
    assert kwargs["send_default_pii"] is False  # we set user explicitly
    # Process tag for filtering API vs worker
    mock_set_tag.assert_called_with("process", "api")


def test_worker_tag_distinct(monkeypatch):
    monkeypatch.setattr(settings, "sentry_dsn", "https://abc@sentry.io/12345")
    with patch("sentry_sdk.init"), patch("sentry_sdk.set_tag") as mock_set_tag:
        from app.observability import init_sentry
        init_sentry(process="worker")
    mock_set_tag.assert_called_with("process", "worker")
