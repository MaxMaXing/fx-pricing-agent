from __future__ import annotations

from agent.schemas import FinalAnswer, PricingRequest
from agent.tools import dispatch, execute_tool
from agent.validator import validate
from agent.workflow import _normalize_request


def test_price_tool_returns_rounded_value_and_usdt_caveat() -> None:
    output = dispatch("get_historical_price", {"token": "BTC", "datetime_utc": "2026-11-03T14:00:00Z"})

    assert output["price"]
    assert output["caveats"] == ["USDT treated as USD 1:1"]


def test_exact_conversion_fields_are_trace_only() -> None:
    execution = execute_tool(
        "convert",
        {"amount": "10000", "from_ccy": "EUR", "to_ccy": "BTC", "datetime_utc": "2026-11-03T14:00:00Z"},
    )

    assert execution.public["result"] == "0.15699182"
    assert "exact_result" not in execution.public
    assert execution.exact["exact_result"]


def test_validator_ignores_iso_date_and_accepts_input_amount() -> None:
    answer = FinalAnswer(value="0.15699182", currency="BTC", observed_at="2026-11-03T14:00:00Z", source_tool="convert", refused=False, refusal_reason=None, assumptions=[], text="10000 EUR became 0.15699182 BTC at 2026-11-03T14:00:00Z.")
    outputs = [{"amount_in": "10000", "result": "0.15699182", "observed_at": "2026-11-03T14:00:00Z"}]

    assert validate(answer, "Convert 10000 EUR to BTC at 2026-11-03T14:00:00Z", outputs) == (True, "ok")


def test_validator_rejects_unverified_free_text_number() -> None:
    answer = FinalAnswer(value="0.15699182", currency="BTC", observed_at="2026-11-03T14:00:00Z", source_tool="convert", refused=False, refusal_reason=None, assumptions=[], text="The rate was 1.23456789.")
    outputs = [{"result": "0.15699182", "observed_at": "2026-11-03T14:00:00Z"}]

    valid, reason = validate(answer, "Convert EUR to BTC", outputs)

    assert not valid
    assert "not in tool output" in reason


def test_workflow_does_not_overwrite_explicit_from_currency() -> None:
    request = PricingRequest(
        intent="convert",
        token="BTC",
        from_ccy="USD",
        to_ccy="BTC",
        amount="1000",
        datetime_utc="2026-11-03T14:00:00Z",
        assumptions=[],
        refusal_reason=None,
    )

    normalized = _normalize_request(request)

    assert normalized.from_ccy == "USD"
