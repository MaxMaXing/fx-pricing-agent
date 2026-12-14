from __future__ import annotations

import json
import os
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI

from agent.schemas import FinalAnswer
from agent.tools import TOOL_DEFINITIONS, execute_tool
from agent.validator import validate
from pricing.core import now_utc

MAX_STEPS = 6
RUNS_DIR = Path("runs")
SYSTEM_PROMPT = """You are a historical pricing assistant. Use only the read-only pricing tools.
The frozen clock is {clock}; dates after it are future and dates without a year use its year.
Never calculate, estimate, or invent numbers. Return a structured FinalAnswer.
Tool values are already rounded for display. Include observed_at exactly.
For any conversion, any amount, or any token quoted in EUR or SGD, use convert;
get_historical_price supports only a token's USD/USDT price. If a tool refuses,
set refused=true and explain the refusal. List only real assumptions (a missing year
or missing time); otherwise leave assumptions empty. Do not invent observed_at or
caveats. Caveats are added by code from tool outputs.
"""


def _client() -> OpenAI:
    load_dotenv()
    api_key = os.getenv("LLM_API_KEY")
    if not api_key:
        raise RuntimeError("LLM_API_KEY is not configured")
    kwargs: dict[str, str] = {"api_key": api_key}
    if os.getenv("LLM_BASE_URL"):
        kwargs["base_url"] = os.environ["LLM_BASE_URL"]
    return OpenAI(**kwargs)


def _usage(response: Any) -> dict[str, Any]:
    return response.usage.model_dump() if response.usage else {}


def _merge_caveats(answer: FinalAnswer, tool_outputs: list[dict[str, object]]) -> FinalAnswer:
    caveats: list[str] = []
    for output in tool_outputs:
        for caveat in output.get("caveats", []):
            if caveat not in caveats:
                caveats.append(caveat)
    updates: dict[str, object] = {"caveats": caveats}
    if answer.refused and not any(output.get("observed_at") for output in tool_outputs):
        updates.update({"observed_at": "", "source_tool": ""})
    return answer.model_copy(update=updates)


def _parsed_answer(message: Any) -> FinalAnswer:
    if message.parsed is not None:
        return message.parsed
    return FinalAnswer(value=None, currency=None, observed_at="", source_tool="", caveats=[], refused=True, refusal_reason="INVALID_FINAL_ANSWER", text="")


def run_agent(question: str, trace_callback: Callable[[dict[str, Any]], None] | None = None) -> FinalAnswer:
    client = _client()
    model = os.getenv("LLM_MODEL", "gpt-5.4-mini")
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT.format(clock=now_utc().isoformat().replace("+00:00", "Z"))},
        {"role": "user", "content": question},
    ]
    tool_outputs: list[dict[str, object]] = []
    trace: dict[str, Any] = {
        "run_id": str(uuid.uuid4()),
        "mode": "agent",
        "question": question,
        "started_at": datetime.now(UTC).isoformat(),
        "steps": [],
    }
    started = time.perf_counter()
    answer = FinalAnswer(value=None, currency=None, observed_at="", source_tool="", caveats=[], refused=True, refusal_reason="INCOMPLETE", text="")
    try:
        for step in range(MAX_STEPS):
            response = client.chat.completions.parse(
                model=model,
                messages=messages,
                tools=TOOL_DEFINITIONS,
                tool_choice="auto",
                response_format=FinalAnswer,
                max_completion_tokens=700,
            )
            choice = response.choices[0].message
            trace["steps"].append({"step": step + 1, "usage": _usage(response)})
            if not choice.tool_calls:
                answer = _merge_caveats(_parsed_answer(choice), tool_outputs)
                valid, reason = validate(answer, question, tool_outputs)
                if not valid:
                    messages.append(choice.model_dump(exclude_none=True))
                    messages.append({"role": "user", "content": f"Validation failed: {reason}. Retry."})
                    retry = client.chat.completions.parse(
                        model=model,
                        messages=messages,
                        response_format=FinalAnswer,
                        max_completion_tokens=700,
                    )
                    trace["steps"].append({"step": step + 1, "retry": True, "usage": _usage(retry)})
                    answer = _merge_caveats(_parsed_answer(retry.choices[0].message), tool_outputs)
                    valid, reason = validate(answer, question, tool_outputs)
                    if not valid:
                        answer = FinalAnswer(value=None, currency=None, observed_at="", source_tool="", caveats=[], refused=True, refusal_reason="VALIDATION_FAILED", text=reason)
                trace["answer"] = answer.model_dump()
                break
            messages.append(choice.model_dump(exclude_none=True))
            for call in choice.tool_calls:
                try:
                    arguments = json.loads(call.function.arguments)
                    if not isinstance(arguments, dict):
                        raise TypeError("tool arguments must be an object")
                    execution = execute_tool(call.function.name, arguments)
                except (json.JSONDecodeError, TypeError, ValueError):
                    arguments = {}
                    execution = execute_tool(call.function.name, arguments)
                tool_outputs.append(execution.public)
                trace["steps"][-1].setdefault("tools", []).append(
                    {"name": execution.name, "arguments": arguments, "output": execution.public, "exact": execution.exact}
                )
                messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(execution.public)})
        else:
            answer = FinalAnswer(value=None, currency=None, observed_at="", source_tool="", caveats=[], refused=True, refusal_reason="STEP_LIMIT", text="")
            trace["answer"] = answer.model_dump()
    except Exception as error:  # noqa: BLE001 - trace failures and return a typed refusal
        answer = FinalAnswer(value=None, currency=None, observed_at="", source_tool="", caveats=[], refused=True, refusal_reason="RUNTIME_ERROR", text=str(error))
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
