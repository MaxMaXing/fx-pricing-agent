from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pricing.core import convert, price_at

TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "get_historical_price",
            "description": "Get a historical token price in USD or USDT only. datetime_utc must be ISO 8601 UTC, e.g. 2026-11-01T00:00:00Z. For EUR, SGD, or any amount conversion, use convert. Never estimate missing data.",
            "parameters": {
                "type": "object",
                "properties": {
                    "token": {"type": "string"},
                    "datetime_utc": {"type": "string"},
                    "quote": {"type": "string", "default": "USD"},
                },
                "required": ["token", "datetime_utc", "quote"],
                "additionalProperties": False,
            },
            "strict": True,
        },
    },
    {
        "type": "function",
        "function": {
            "name": "convert",
            "description": "Convert an amount using historical prices and aligned FX legs. datetime_utc must be ISO 8601 UTC, e.g. 2026-11-01T00:00:00Z.",
            "parameters": {
                "type": "object",
                "properties": {
                    "amount": {"type": "string"},
                    "from_ccy": {"type": "string"},
                    "to_ccy": {"type": "string"},
                    "datetime_utc": {"type": "string"},
                },
                "required": ["amount", "from_ccy", "to_ccy", "datetime_utc"],
                "additionalProperties": False,
            },
            "strict": True,
        },
    },
]


@dataclass(frozen=True)
class ToolExecution:
    name: str
    public: dict[str, Any]
    exact: dict[str, str]


def _caveat_for_usdt_leg(*currencies: str) -> list[str]:
    return ["USDT treated as USD 1:1"] if any(currency.upper() in {"USDT", "BTC", "ETH", "SOL", "ALEO"} for currency in currencies) else []


def execute_tool(name: str, arguments: dict[str, Any]) -> ToolExecution:
    try:
        if name == "get_historical_price":
            result = price_at(arguments["token"], arguments["datetime_utc"], arguments.get("quote", "USD"))
            public = result.to_dict()
            if result.error == "INVALID_DATETIME":
                public["hint"] = "use ISO 8601 UTC, e.g. 2026-11-01T00:00:00Z"
            if result.error == "UNKNOWN_CURRENCY":
                public["hint"] = "use convert for non-USD quotes"
            if result.ok:
                public["caveats"] = _caveat_for_usdt_leg(arguments["token"])
            exact = {"price": str(result.price)} if result.ok else {}
            return ToolExecution(name, public, exact)
        if name == "convert":
            result = convert(
                arguments["amount"],
                arguments["from_ccy"],
                arguments["to_ccy"],
                arguments["datetime_utc"],
            )
            public = result.to_dict()
            if result.ok:
                public["caveats"] = _caveat_for_usdt_leg(arguments["from_ccy"], arguments["to_ccy"])
            exact = {}
            if result.ok:
                exact = {"exact_rate": str(result.exact_rate), "exact_result": str(result.exact_result)}
            return ToolExecution(name, public, exact)
    except (KeyError, TypeError, ValueError):
        return ToolExecution(name, {"error": "INVALID_ARGUMENTS"}, {})
    return ToolExecution(name, {"error": "INVALID_ARGUMENTS"}, {})


def dispatch(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Dispatch a tool and return only the rounded model-facing payload."""

    return execute_tool(name, arguments).public
