from __future__ import annotations

import json
import os
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from agent.loop import RUNS_DIR, _client, _usage
from agent.schemas import FinalAnswer, PricingRequest
from agent.tools import execute_tool
from agent.validator import validate
from pricing.core import now_utc

REQUEST_PROMPT = """Parse the user's historical pricing request into PricingRequest.
The frozen clock is {clock}, so dates before that instant are historical. Do not refuse
a request merely because it is historical; refuse only predictions, missing required
information, or unrelated requests.
Use intent=price only for a token price in USD or USDT. Use intent=convert for any
amount or any non-USD quote such as EUR or SGD. Use intent=refuse for predictions,
missing required information, or unrelated requests. Do not calculate any values.
For refusals, use one of these refusal_reason codes: PREDICTION_NOT_SUPPORTED,
INVALID_ARGUMENTS, or REQUEST_REFUSED. Do not write a natural-language refusal reason.
For wording such as '2 SOL worth in EUR', set amount='2', from_ccy='SOL',
to_ccy='EUR', and token='SOL'.
Put only real date assumptions (a missing year or missing time) in assumptions;
otherwise leave assumptions empty. The code will run the pricing tool and render
the final answer; you must not invent prices, timestamps, or caveats.
"""


def _normalize_request(request: PricingRequest) -> PricingRequest:
    if request.intent == "convert" and request.token and request.amount and request.to_ccy and (
        not request.from_ccy
    ):
        request = request.model_copy(update={"from_ccy": request.token})
    return request


def _refusal(reason: str, assumptions: list[str] | None = None) -> FinalAnswer:
    return FinalAnswer(
        value=None,
        currency=None,
        observed_at="",
        source_tool="",
        caveats=[],
        refused=True,
        refusal_reason=reason,
        assumptions=assumptions or [],
        text="",
    )


def _refusal_code(reason: str | None) -> str:
    if reason in {"PREDICTION_NOT_SUPPORTED", "INVALID_ARGUMENTS", "REQUEST_REFUSED"}:
        return reason
    normalized = (reason or "").lower()
    if "predict" in normalized or "future" in normalized or "estimate" in normalized:
        return "PREDICTION_NOT_SUPPORTED"
    if "missing" in normalized or "argument" in normalized or "information" in normalized:
        return "INVALID_ARGUMENTS"
    return "REQUEST_REFUSED"


def _render(request: PricingRequest, output: dict[str, object], tool_name: str) -> FinalAnswer:
    if output.get("error"):
        return _refusal(str(output["error"]), request.assumptions)
    if tool_name == "get_historical_price":
        value = str(output["price"])
        currency = str(output["quote"])
        text = f"{request.token} was {value} {currency} at {output['observed_at']}."
    else:
        value = str(output["result"])
        currency = str(output["to_ccy"])
        text = f"{output['amount_in']} {output['from_ccy']} was worth {value} {currency} at {output['observed_at']}."
    return FinalAnswer(
        value=value,
        currency=currency,
        observed_at=str(output["observed_at"]),
        source_tool=tool_name,
        caveats=list(output.get("caveats", [])),
        refused=False,
        refusal_reason=None,
        assumptions=request.assumptions,
        text=text,
    )


def run_workflow(question: str, trace_callback: Callable[[dict[str, Any]], None] | None = None) -> FinalAnswer:
    client = _client()
    model = os.getenv("LLM_MODEL", "gpt-5.4-mini")
    trace: dict[str, Any] = {
        "run_id": str(uuid.uuid4()),
        "mode": "workflow",
        "question": question,
        "started_at": datetime.now(UTC).isoformat(),
        "steps": [],
    }
    started = time.perf_counter()
    answer = _refusal("INCOMPLETE")
    try:
        response = client.chat.completions.parse(
            model=model,
            messages=[{"role": "system", "content": REQUEST_PROMPT.format(clock=now_utc().isoformat().replace('+00:00', 'Z'))}, {"role": "user", "content": question}],
            response_format=PricingRequest,
            max_completion_tokens=500,
        )
        trace["steps"].append({"step": 1, "usage": _usage(response)})
        request_raw = response.choices[0].message.parsed
        trace["request_raw"] = request_raw.model_dump() if request_raw else None
        request = request_raw
        if request is not None:
            request = _normalize_request(request)
        trace["request"] = request.model_dump() if request else None
        if request is None:
            answer = _refusal("INVALID_PRICING_REQUEST")
        elif request.intent == "refuse":
            answer = _refusal(_refusal_code(request.refusal_reason), request.assumptions)
        elif request.intent == "price":
            if not request.token or not request.datetime_utc:
                answer = _refusal("INVALID_ARGUMENTS", request.assumptions)
            else:
                arguments = {"token": request.token, "datetime_utc": request.datetime_utc, "quote": "USD"}
                execution = execute_tool("get_historical_price", arguments)
                trace["steps"][-1]["tools"] = [{"name": execution.name, "arguments": arguments, "output": execution.public, "exact": execution.exact}]
                answer = _render(request, execution.public, execution.name)
        else:
            if not all((request.amount, request.from_ccy, request.to_ccy, request.datetime_utc)):
                answer = _refusal("INVALID_ARGUMENTS", request.assumptions)
            else:
                arguments = {"amount": request.amount, "from_ccy": request.from_ccy, "to_ccy": request.to_ccy, "datetime_utc": request.datetime_utc}
                execution = execute_tool("convert", arguments)
                trace["steps"][-1]["tools"] = [{"name": execution.name, "arguments": arguments, "output": execution.public, "exact": execution.exact}]
                answer = _render(request, execution.public, execution.name)
        outputs = [trace["steps"][-1]["tools"][0]["output"]] if trace["steps"][-1].get("tools") else []
        valid, reason = validate(answer, question, outputs)
        if not valid:
            answer = _refusal("VALIDATION_FAILED: " + reason, answer.assumptions)
        trace["answer"] = answer.model_dump()
    except Exception as error:  # noqa: BLE001 - always preserve a trace and typed refusal
        answer = _refusal("RUNTIME_ERROR")
        trace["error"] = {"type": type(error).__name__, "message": str(error)}
        trace["answer"] = answer.model_dump()
    finally:
        trace["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
        RUNS_DIR.mkdir(exist_ok=True)
        with (RUNS_DIR / "traces.jsonl").open("a") as handle:
            handle.write(json.dumps(trace, default=str) + "\n")
        if trace_callback is not None:
            trace_callback(trace)
    return answer
