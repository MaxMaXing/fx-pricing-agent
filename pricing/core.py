"""Pure, deterministic pricing operations over the synthetic CSV fixture."""

from __future__ import annotations

import csv
import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext
from functools import lru_cache
from pathlib import Path

DATA_PATH = Path(__file__).parents[1] / "data" / "prices.csv"
MAX_AGE = timedelta(minutes=60)
PRICE_QUANT = Decimal("0.00000001")
FIAT_CURRENCIES = {"USD", "EUR", "SGD"}
TOKENS = {"BTC", "ETH", "SOL", "ALEO"}
PAIRS = {f"{token}_USDT" for token in TOKENS} | {"USD_EUR", "USD_SGD"}


@dataclass(frozen=True)
class PriceResult:
    token: str | None = None
    quote: str | None = None
    price: Decimal | None = None
    observed_at: datetime | None = None
    requested_at: datetime | None = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None

    def to_dict(self) -> dict[str, str]:
        if self.error:
            return {"error": self.error}
        return {
            "token": self.token or "",
            "quote": self.quote or "",
            "price": str(self.price),
            "observed_at": format_datetime(self.observed_at),
            "requested_at": format_datetime(self.requested_at),
            "source": "synthetic_csv",
        }


@dataclass(frozen=True)
class ConversionResult:
    amount_in: Decimal | None = None
    from_ccy: str | None = None
    to_ccy: str | None = None
    rate: Decimal | None = None
    result: Decimal | None = None
    exact_rate: Decimal | None = None
    exact_result: Decimal | None = None
    path: tuple[str, ...] = ()
    observed_at: datetime | None = None
    requested_at: datetime | None = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None

    def to_dict(self) -> dict[str, object]:
        if self.error:
            return {"error": self.error}
        return {
            "amount_in": str(self.amount_in),
            "from_ccy": self.from_ccy,
            "to_ccy": self.to_ccy,
            "rate": str(self.rate),
            "result": str(self.result),
            "path": list(self.path),
            "observed_at": format_datetime(self.observed_at),
            "requested_at": format_datetime(self.requested_at),
        }


def format_datetime(value: datetime | None) -> str:
    if value is None:
        return ""
    return value.isoformat().replace("+00:00", "Z")


def parse_datetime(value: datetime | str) -> datetime | None:
    if isinstance(value, str) and value.endswith(" UTC"):
        value = value[:-4].replace(" ", "T", 1) + "Z"
    try:
        parsed = datetime.fromisoformat(value) if isinstance(value, str) else value
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def now_utc() -> datetime:
    configured = os.getenv("FX_AGENT_NOW", "2026-12-01T00:00:00Z")
    parsed = parse_datetime(configured)
    return parsed if parsed is not None else datetime(2026, 12, 1, tzinfo=UTC)


@lru_cache(maxsize=1)
def load_prices() -> dict[str, dict[datetime, Decimal]]:
    prices: dict[str, dict[datetime, Decimal]] = {pair: {} for pair in PAIRS}
    with DATA_PATH.open(newline="") as handle:
        for row in csv.DictReader(handle):
            timestamp = parse_datetime(row["timestamp_utc"])
            if timestamp is not None:
                prices[row["pair"]][timestamp] = Decimal(row["close"])
    return prices


def validate_datetime(value: datetime | str) -> tuple[datetime | None, str | None]:
    parsed = parse_datetime(value)
    if parsed is None:
        return None, "INVALID_DATETIME"
    if parsed > now_utc():
        return parsed, "FUTURE_DATETIME"
    return parsed, None


def nearest_at_or_before(
    observations: dict[datetime, Decimal], requested_at: datetime
) -> tuple[datetime, Decimal] | None:
    candidates = [timestamp for timestamp in observations if timestamp <= requested_at]
    if not candidates:
        return None
    observed_at = max(candidates)
    if requested_at - observed_at > MAX_AGE:
        return None
    return observed_at, observations[observed_at]


def price_at(token: str, dt: datetime | str, quote: str = "USD") -> PriceResult:
    token = token.upper()
    quote = quote.upper()
    requested_at, error = validate_datetime(dt)
    if error:
        return PriceResult(token=token, quote=quote, requested_at=requested_at, error=error)
    if token not in TOKENS:
        return PriceResult(token=token, quote=quote, requested_at=requested_at, error="UNKNOWN_TOKEN")
    if quote not in {"USD", "USDT"}:
        return PriceResult(token=token, quote=quote, requested_at=requested_at, error="UNKNOWN_CURRENCY")

    observations = load_prices()[f"{token}_USDT"]
    match = nearest_at_or_before(observations, requested_at)
    if match is None:
        return PriceResult(token=token, quote=quote, requested_at=requested_at, error="NO_DATA_WITHIN_TOLERANCE")
    observed_at, price = match
    return PriceResult(token, quote, price.quantize(PRICE_QUANT, rounding=ROUND_HALF_UP), observed_at, requested_at)


def currency_kind(currency: str) -> str | None:
    if currency in FIAT_CURRENCIES:
        return "fiat"
    if currency in TOKENS:
        return "crypto"
    if currency == "USDT":
        return "fiat"
    return None


def conversion_legs(from_ccy: str, to_ccy: str) -> tuple[tuple[tuple[str, bool], ...], tuple[str, ...]] | None:
    if from_ccy == to_ccy:
        return (), ()
    if from_ccy in TOKENS:
        source = ((f"{from_ccy}_USDT", False),)
        source_path = (f"{from_ccy}/USD",)
    elif from_ccy in {"USD", "USDT"}:
        source = ()
        source_path = ()
    elif from_ccy in {"EUR", "SGD"}:
        source = ((f"USD_{from_ccy}", True),)
        source_path = (f"{from_ccy}/USD",)
    else:
        return None

    if to_ccy in {"USD", "USDT"}:
        target = ()
        target_path = ()
    elif to_ccy in TOKENS:
        target = ((f"{to_ccy}_USDT", True),)
        target_path = (f"USD/{to_ccy}",)
    elif to_ccy in {"EUR", "SGD"}:
        target = ((f"USD_{to_ccy}", False),)
        target_path = (f"USD/{to_ccy}",)
    else:
        return None

    legs = source + target
    if len(legs) == 2 and legs[0][0] == legs[1][0]:
        return None
    return legs, source_path + target_path


def convert(amount: str | Decimal, from_ccy: str, to_ccy: str, dt: datetime | str) -> ConversionResult:
    from_ccy = from_ccy.upper()
    to_ccy = to_ccy.upper()
    requested_at, error = validate_datetime(dt)
    if error:
        return ConversionResult(from_ccy=from_ccy, to_ccy=to_ccy, requested_at=requested_at, error=error)
    try:
        amount_decimal = Decimal(amount)
    except (InvalidOperation, ValueError):
        return ConversionResult(from_ccy=from_ccy, to_ccy=to_ccy, requested_at=requested_at, error="INVALID_AMOUNT")
    if not amount_decimal.is_finite() or amount_decimal < 0:
        return ConversionResult(from_ccy=from_ccy, to_ccy=to_ccy, requested_at=requested_at, error="INVALID_AMOUNT")
    if currency_kind(from_ccy) is None or currency_kind(to_ccy) is None:
        return ConversionResult(amount_decimal, from_ccy, to_ccy, requested_at=requested_at, error="UNKNOWN_CURRENCY")
    leg_info = conversion_legs(from_ccy, to_ccy)
    if leg_info is None:
        return ConversionResult(amount_decimal, from_ccy, to_ccy, requested_at=requested_at, error="UNKNOWN_CURRENCY")
    legs, path = leg_info
    if not legs:
        quant = Decimal("0.01") if currency_kind(to_ccy) == "fiat" else PRICE_QUANT
        rounded_amount = amount_decimal.quantize(quant, rounding=ROUND_HALF_UP)
        return ConversionResult(
            amount_decimal,
            from_ccy,
            to_ccy,
            Decimal(1),
            rounded_amount,
            Decimal(1),
            amount_decimal,
            path,
            None,
            requested_at,
        )

    prices = load_prices()
    common_hours = set(prices[legs[0][0]])
    for leg, _ in legs[1:]:
        common_hours &= set(prices[leg])
    aligned = nearest_at_or_before({hour: Decimal(1) for hour in common_hours}, requested_at)
    if aligned is None:
        return ConversionResult(amount_decimal, from_ccy, to_ccy, path=path, requested_at=requested_at, error="NO_ALIGNED_DATA")
    observed_at = aligned[0]
    with localcontext() as context:
        context.prec = 28
        rate = Decimal(1)
        for leg, inverse in legs:
            leg_rate = prices[leg][observed_at]
            rate *= Decimal(1) / leg_rate if inverse else leg_rate
        exact_rate = rate
        exact_result = exact_rate * amount_decimal
        quant = Decimal("0.01") if currency_kind(to_ccy) == "fiat" else PRICE_QUANT
        rate = exact_rate.quantize(PRICE_QUANT, rounding=ROUND_HALF_UP)
        result = exact_result.quantize(quant, rounding=ROUND_HALF_UP)
    return ConversionResult(
        amount_decimal,
        from_ccy,
        to_ccy,
        rate,
        result,
        exact_rate,
        exact_result,
        path,
        observed_at,
        requested_at,
    )
