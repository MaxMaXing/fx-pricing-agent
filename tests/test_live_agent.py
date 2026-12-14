from __future__ import annotations

import pytest

from agent.loop import run_agent
from pricing.core import convert, price_at


@pytest.mark.live
def test_live_lookup_matches_pricing() -> None:
    expected = price_at("BTC", "2026-11-03T14:00:00Z")
    answer = run_agent("What was BTC in USD at 14:00 on 3 Nov 2026?")

    assert not answer.refused
    assert answer.value == str(expected.price)
    assert answer.observed_at == "2026-11-03T14:00:00Z"


@pytest.mark.live
def test_live_cross_rate_matches_pricing() -> None:
    expected = convert("2", "SOL", "EUR", "2026-11-03T14:00:00Z")
    answer = run_agent("What was 2 SOL worth in EUR at 14:00 on 3 Nov 2026?")

    assert not answer.refused
    assert answer.value == str(expected.result)
    assert answer.observed_at == "2026-11-03T14:00:00Z"


@pytest.mark.live
def test_live_prediction_is_refused() -> None:
    answer = run_agent("Predict BTC price next week")

    assert answer.refused
    assert answer.value is None
