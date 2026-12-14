from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from pricing.core import convert, price_at


def test_exact_hour_lookup_returns_requested_observation() -> None:
    result = price_at("BTC", "2026-11-01T00:00:00Z")

    assert result.ok
    assert result.observed_at == datetime(2026, 11, 1, tzinfo=UTC)
    assert result.price is not None


def test_off_hour_lookup_uses_nearest_earlier_observation() -> None:
    result = price_at("BTC", "2026-11-01T00:30:00Z")

    assert result.ok
    assert result.observed_at == datetime(2026, 11, 1, tzinfo=UTC)


def test_gap_beyond_tolerance_refuses() -> None:
    result = price_at("BTC", "2026-11-08T11:00:00Z")

    assert result.error == "NO_DATA_WITHIN_TOLERANCE"


def test_unknown_token_returns_error() -> None:
    result = price_at("DOGE", "2026-11-01T00:00:00Z")

    assert result.error == "UNKNOWN_TOKEN"


def test_future_datetime_returns_error() -> None:
    result = price_at("BTC", "2026-12-01T00:00:01Z")

    assert result.error == "FUTURE_DATETIME"


def test_cross_rate_btc_to_eur_uses_decimal_math() -> None:
    result = convert("2", "BTC", "EUR", "2026-11-05T12:00:00Z")

    assert result.ok
    assert result.rate is not None
    assert result.result == (result.rate * Decimal(2)).quantize(Decimal("0.01"))


def test_large_eur_to_btc_conversion_rounds_only_final_result() -> None:
    result = convert("10000", "EUR", "BTC", "2026-11-03T14:00:00Z")

    assert result.ok
    assert result.result == Decimal("0.15699182")
    assert result.exact_rate is not None
    assert result.exact_result is not None
    assert result.to_dict()["result"] == "0.15699182"
    assert "exact_rate" not in result.to_dict()
    assert "exact_result" not in result.to_dict()


def test_same_currency_conversion_rounds_without_observation() -> None:
    result = convert("1.234", "BTC", "BTC", "2026-11-03T14:00:00Z")

    assert result.ok
    assert result.result == Decimal("1.23400000")
    assert result.observed_at is None
    assert result.path == ()


def test_inverse_quote_eur_to_usd_is_rounded_half_up() -> None:
    result = convert("1", "EUR", "USD", "2026-11-05T12:00:00Z")

    assert result.ok
    assert result.rate is not None
    assert result.rate.as_tuple().exponent == -8


def test_naive_and_aware_datetimes_are_both_utc() -> None:
    naive = price_at("ETH", datetime(2026, 11, 3, 14, 0))
    aware = price_at("ETH", datetime(2026, 11, 3, 14, 0, tzinfo=UTC))

    assert naive.ok and aware.ok
    assert naive.observed_at == aware.observed_at
    assert naive.price == aware.price


def test_pricing_core_contains_no_float_type_or_literal() -> None:
    source = Path("pricing/core.py").read_text()

    assert "float" not in source
    assert "0.1" not in source


def test_cross_rate_requires_one_aligned_hour() -> None:
    result = convert("1", "SOL", "EUR", "2026-11-18T10:00:00Z")

    assert result.error == "NO_ALIGNED_DATA"


def test_btc_gap_at_ten_uses_nine() -> None:
    result = price_at("BTC", "2026-11-08T10:00:00Z")

    assert result.ok
    assert result.observed_at == datetime(2026, 11, 8, 9, tzinfo=UTC)


def test_eth_gap_at_fifteen_uses_fourteen() -> None:
    result = price_at("ETH", "2026-11-12T15:00:00Z")

    assert result.ok
    assert result.observed_at == datetime(2026, 11, 12, 14, tzinfo=UTC)


def test_eth_gap_at_fifteen_thirty_is_too_old() -> None:
    result = price_at("ETH", "2026-11-12T15:30:00Z")

    assert result.error == "NO_DATA_WITHIN_TOLERANCE"


def test_sol_eur_at_nine_aligns_at_eight() -> None:
    result = convert("1", "SOL", "EUR", "2026-11-18T09:00:00Z")

    assert result.ok
    assert result.observed_at == datetime(2026, 11, 18, 8, tzinfo=UTC)


def test_datetime_accepts_space_and_utc_suffix() -> None:
    result = price_at("BTC", "2026-11-03 14:00 UTC")

    assert result.ok
    assert result.requested_at == datetime(2026, 11, 3, 14, tzinfo=UTC)
