"""Checks of the operating values an admin may change: the same rules as at the start (0046)."""

from decimal import Decimal

import pytest

from app.config.interface import CONFIG_KEYS, InvalidConfigValueError, normalize, start_text
from app.config.keys import typed
from app.core.settings import Settings

SCRIPTED = Settings(app_env="test", agent_model_mode="scripted")
BEDROCK = Settings(app_env="test", agent_model_mode="live", agent_daily_cost_limit_usd=Decimal("2"))


@pytest.mark.parametrize(
    ("key", "raw", "stored"),
    [
        ("ticket_system", " jira ", "jira"),
        ("ticket_system", "mock-tickets", "mock-tickets"),
        ("ticket_system", "zammad", "zammad"),
        ("ticket_assignees", "Anna = a-1 , Ben=b-2", "Anna=a-1,Ben=b-2"),
        ("ticket_assignees", "", ""),
        ("ticket_assignees_jira", " Team Support = 5b10a:8-x ", "Team Support=5b10a:8-x"),
        ("ticket_assignees_zammad", "support-1 = 3, support-2=4", "support-1=3,support-2=4"),
        ("agent_daily_cost_limit_usd", "2.50", "2.50"),
        ("agent_daily_cost_limit_usd", "2,5", "2.5"),
        ("agent_daily_cost_limit_usd", "", ""),
        ("chat_history_messages", "0", "0"),
        ("chat_history_messages", "007", "7"),
        ("chat_history_chars", "8000", "8000"),
        # Euro for one US dollar (11.12.2026); empty: costs only in dollars.
        ("eur_per_usd", "0,9258", "0.9258"),
        ("eur_per_usd", " 0.930 ", "0.93"),
        ("eur_per_usd", "1", "1"),
        ("eur_per_usd", "", ""),
    ],
)
def test_valid_values_are_stored_normalized(key: str, raw: str, stored: str) -> None:
    config_key = next(k for k in CONFIG_KEYS if k == key)
    assert normalize(config_key, raw, SCRIPTED) == stored


@pytest.mark.parametrize(
    ("key", "raw"),
    [
        ("ticket_system", "servicenow"),
        ("ticket_assignees", "Anna"),
        ("ticket_assignees", "Anna=a-1,Anna=b-2"),
        ("ticket_assignees", "Anna=a-1,Ben=a-1"),
        # Zammad knows its people by number, from 2.
        ("ticket_assignees_zammad", "Anna=a-1"),
        ("ticket_assignees_zammad", "Anna=1"),
        ("agent_daily_cost_limit_usd", "-1"),
        ("agent_daily_cost_limit_usd", "zwei"),
        ("agent_daily_cost_limit_usd", "NaN"),
        ("agent_daily_cost_limit_usd", "Infinity"),
        ("chat_history_messages", "-1"),
        ("chat_history_messages", "1.5"),
        ("chat_history_messages", "١٢"),
        ("chat_history_chars", "1234567890"),
        ("eur_per_usd", "0"),
        ("eur_per_usd", "-0.9"),
        ("eur_per_usd", "neunzig"),
        ("eur_per_usd", "NaN"),
        ("eur_per_usd", "1000"),
        ("eur_per_usd", "0.1234567"),
    ],
)
def test_invalid_values_are_refused(key: str, raw: str) -> None:
    config_key = next(k for k in CONFIG_KEYS if k == key)
    with pytest.raises(InvalidConfigValueError):
        normalize(config_key, raw, SCRIPTED)


def test_real_models_need_a_daily_limit_above_zero() -> None:
    """As at the start (check_cost_limit): without a limit, bedrock mode does not run."""
    for raw in ("", "0"):
        with pytest.raises(InvalidConfigValueError, match="über 0 USD"):
            normalize("agent_daily_cost_limit_usd", raw, BEDROCK)
    assert normalize("agent_daily_cost_limit_usd", "0.5", BEDROCK) == "0.5"
    # Without real models, no limit is fine.
    assert normalize("agent_daily_cost_limit_usd", "", SCRIPTED) == ""


def test_start_values_and_types_match_the_settings() -> None:
    assert start_text("agent_daily_cost_limit_usd", SCRIPTED) == ""
    assert start_text("agent_daily_cost_limit_usd", BEDROCK) == "2"
    assert start_text("chat_history_messages", SCRIPTED) == str(SCRIPTED.chat_history_messages)
    assert typed("agent_daily_cost_limit_usd", "2.50") == Decimal("2.50")
    assert typed("agent_daily_cost_limit_usd", "") is None
    assert typed("chat_history_chars", "100") == 100
    assert typed("ticket_system", "jira") == "jira"
