"""Settings come from PA_ variables; the LLM provider falls back to offline without a key."""

from __future__ import annotations

import pytest

from policy_advisor.settings import Settings


def test_environment_overrides_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PA_DATABASE_URL", "sqlite:///./var/other.db")
    monkeypatch.setenv("PA_LOG_LEVEL", "DEBUG")
    settings = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]
    assert settings.database_url == "sqlite:///./var/other.db"
    assert settings.log_level == "DEBUG"


def test_auto_provider_is_offline_without_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("PA_LLM_PROVIDER", raising=False)
    assert Settings(_env_file=None).resolved_llm_provider() == "offline"  # pyright: ignore[reportCallIssue]
    monkeypatch.setenv("OPENAI_API_KEY", "set-for-this-test-only")
    assert Settings(_env_file=None).resolved_llm_provider() == "openai"  # pyright: ignore[reportCallIssue]
    assert Settings(_env_file=None, llm_provider="offline").resolved_llm_provider() == "offline"  # pyright: ignore[reportCallIssue]
