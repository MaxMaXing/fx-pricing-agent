from __future__ import annotations

import hashlib
import hmac
import logging
import os
import threading
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from agent.loop import run_agent
from agent.schemas import FinalAnswer
from agent.workflow import run_workflow

MAX_DAILY_QUESTIONS = 200
MAX_IDENTIFIER_QUESTIONS = 10
QUESTION_MAX_LENGTH = 300
GITHUB_URL = "https://github.com/MaxMaXing/fx-pricing-agent"
STATIC_INDEX = "static/index.html"
logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

ERROR_MESSAGES = {
    "NO_DATA_WITHIN_TOLERANCE": ("There is no {TOKEN} price within 60 minutes of {time}.", "Instead of guessing a number, the app stops here."),
    "NO_ALIGNED_DATA": ("The prices for {FROM} and {TO} don't share an hour near {time}.", "Mixing prices from different hours would give a wrong answer, so the app stops here."),
    "UNKNOWN_TOKEN": ("We don't have prices for {X}.", "Supported: BTC, ETH, SOL, ALEO, USD, EUR, SGD."),
    "UNKNOWN_CURRENCY": ("We don't have prices for {X}.", "Supported: BTC, ETH, SOL, ALEO, USD, EUR, SGD."),
    "FUTURE_DATETIME": ("That time is in the future.", "This demo only has November 2026 data."),
    "INVALID_DATETIME": ("We couldn't read that date.", "Try e.g. '3 Nov 2026 14:00'."),
    "PREDICTION_NOT_SUPPORTED": ("This app only answers historical price questions.", "It never predicts or estimates prices."),
    "REQUEST_REFUSED": ("This app only answers historical price questions.", "It never predicts or estimates prices."),
    "RATE_LIMITED": ("You've reached today's demo limit.", "Please try again tomorrow."),
    "RUNTIME_ERROR": ("Something went wrong.", "Please try again."),
}


class RateLimiter:
    """Process-local quota; only a one-way identifier hash is retained in memory."""

    def __init__(self, daily_limit: int = MAX_DAILY_QUESTIONS, identifier_limit: int = MAX_IDENTIFIER_QUESTIONS) -> None:
        self.daily_limit = daily_limit
        self.identifier_limit = identifier_limit
        self._lock = threading.Lock()
        self._day = datetime.now(UTC).date()
        self._daily_count = 0
        self._identifier_counts: dict[str, int] = {}

    @staticmethod
    def hash_identifier(identifier: str) -> str:
        salt = os.getenv("RATE_LIMIT_SALT")
        if not salt:
            if os.getenv("RENDER") or os.getenv("ENVIRONMENT", "").lower() == "production":
                raise RuntimeError("RATE_LIMIT_SALT is required in production")
            salt = "local-development-only"
        return hmac.new(salt.encode("utf-8"), identifier.encode("utf-8"), hashlib.sha256).hexdigest()

    def reserve(self, identifier: str, today: date | None = None) -> tuple[bool, str]:
        current_day = today or datetime.now(UTC).date()
        identifier_hash = self.hash_identifier(identifier)
        with self._lock:
            if current_day != self._day:
                self._day = current_day
                self._daily_count = 0
                self._identifier_counts.clear()
            identifier_count = self._identifier_counts.get(identifier_hash, 0)
            if identifier_count >= self.identifier_limit:
                return False, "This session has reached its limit of 10 questions. Please try again tomorrow."
            if self._daily_count >= self.daily_limit:
                return False, "The demo has reached its daily limit of 200 questions. Please try again tomorrow."
            self._daily_count += 1
            self._identifier_counts[identifier_hash] = identifier_count + 1
            return True, ""

    def remaining_today(self) -> int:
        with self._lock:
            return max(0, self.daily_limit - self._daily_count)

    def remaining_for(self, identifier: str) -> int:
        with self._lock:
            identifier_hash = self.hash_identifier(identifier)
            return max(0, self.identifier_limit - self._identifier_counts.get(identifier_hash, 0))


limiter = RateLimiter()


class AskRequest(BaseModel):
    question: str = Field(max_length=QUESTION_MAX_LENGTH)
    mode: str = "workflow"


def trace_summary(trace: dict[str, Any]) -> dict[str, Any]:
    steps = trace.get("steps", [])
    tool_calls = [tool for step in steps for tool in step.get("tools", [])]
    usage = [step.get("usage", {}) for step in steps if step.get("usage")]
    return {
        "tool_calls": tool_calls,
        "latency_ms": trace.get("latency_ms"),
        "input_tokens": sum(item.get("prompt_tokens", item.get("input_tokens", 0)) for item in usage),
        "output_tokens": sum(item.get("completion_tokens", item.get("output_tokens", 0)) for item in usage),
    }


def _tool_calls(trace: dict[str, Any]) -> list[dict[str, Any]]:
    return [tool for step in trace.get("steps", []) for tool in step.get("tools", [])]


def _understood_sentence(tool: dict[str, Any] | None) -> str:
    if not tool:
        return "Not a historical price question"
    args = tool.get("arguments", {})
    when = _display_time(args.get("datetime_utc", ""))
    if tool.get("name") == "get_historical_price":
        return f"Price of {args.get('token', '?')} in {args.get('quote', 'USD')} at {when}"
    return f"Convert {args.get('amount', '?')} {args.get('from_ccy', '?')} → {args.get('to_ccy', '?')} at {when}"


def _display_number(value: str) -> str:
    try:
        return f"{Decimal(value):,}"
    except (InvalidOperation, ValueError):
        return value


def _display_time(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value)
        return f"{parsed.day} {parsed.strftime('%b %Y, %H:%M')} UTC"
    except ValueError:
        return value


def _answer_line(answer: FinalAnswer, tool: dict[str, Any] | None) -> str:
    if not tool:
        return answer.text
    args = tool.get("arguments", {})
    if tool.get("name") == "convert":
        return f"{_display_number(str(args.get('amount', '')))} {args.get('from_ccy', '')} = {_display_number(answer.value or '')} {answer.currency or ''}"
    return f"1 {args.get('token', '')} = {_display_number(answer.value or '')} {answer.currency or ''}"


def _refusal_code(answer: FinalAnswer, tool: dict[str, Any] | None) -> str:
    reason = answer.refusal_reason or "REQUEST_REFUSED"
    if reason in ERROR_MESSAGES or reason == "NO_DATA_WITHIN_TOLERANCE":
        return reason
    lowered = reason.lower()
    if any(word in lowered for word in ("predict", "future", "estimate")):
        return "PREDICTION_NOT_SUPPORTED"
    return "RUNTIME_ERROR" if reason == "RUNTIME_ERROR" else "REQUEST_REFUSED"


def _code_owned_text(code: str, tool: dict[str, Any] | None) -> str:
    args = (tool or {}).get("arguments", {})
    values = {"X": args.get("token") or args.get("to_ccy") or args.get("from_ccy", "unknown"), "TOKEN": args.get("token", "token"), "FROM": args.get("from_ccy", "from"), "TO": args.get("to_ccy", "to"), "time": _display_time(args.get("datetime_utc", "that time"))}
    headline, explanation = ERROR_MESSAGES.get(code, ERROR_MESSAGES["RUNTIME_ERROR"])
    return f"{headline.format(**values)} {explanation}"


def _steps(answer: FinalAnswer, trace: dict[str, Any]) -> dict[str, Any]:
    tool = _tool_calls(trace)[-1] if _tool_calls(trace) else None
    output = (tool or {}).get("output", {})
    refused_code = _refusal_code(answer, tool) if answer.refused else None
    code = refused_code if answer.refused else None
    args = (tool or {}).get("arguments", {})
    path = output.get("path") or (f"{args.get('token', '?')}/{args.get('quote', 'USD')}" if (tool or {}).get("name") == "get_historical_price" else (tool or {}).get("name"))
    if answer.refused:
        details = {"NO_DATA_WITHIN_TOLERANCE": "Stopped: no price within 60 minutes", "NO_ALIGNED_DATA": "Stopped: the prices do not share an hour", "UNKNOWN_TOKEN": "Stopped: token is not supported", "UNKNOWN_CURRENCY": "Stopped: currency is not supported", "FUTURE_DATETIME": "Stopped: that time is in the future", "INVALID_DATETIME": "Stopped: the date could not be read", "PREDICTION_NOT_SUPPORTED": "Stopped: predictions are not supported", "REQUEST_REFUSED": "Stopped: this is not a historical price question", "RATE_LIMITED": "Stopped: today's limit has been reached", "RUNTIME_ERROR": "Stopped: something went wrong"}
        detail = details.get(code, "Stopped: request refused")
    elif tool and tool.get("name") == "convert":
        path = " → ".join(output.get("path", [])) if isinstance(output.get("path"), list) else path
        detail = " → ".join(output.get("path", [])) + ", both prices from the same hour, exact decimal maths" if output.get("path") else "The calculation completed"
    elif tool:
        detail = "Found the price for that hour"
    else:
        detail = "The calculation completed"
    calculated = {"ok": not answer.refused, "error_code": code, "path": path, "observed_at": output.get("observed_at"), "requested_at": output.get("requested_at"), "detail": detail}
    return {
        "understood": {"tool": tool.get("name"), "arguments": tool.get("arguments", {}), "sentence": _understood_sentence(tool)} if tool else {"tool": None, "arguments": None, "sentence": _understood_sentence(None)},
        "calculated": calculated,
        "checked": {"status": "passed" if not answer.refused else "skipped"},
    }


RUNNERS: dict[str, Callable[..., FinalAnswer]] = {"agent": run_agent, "workflow": run_workflow}


def _identifier_details(request: Request) -> tuple[str, str]:
    configured_header = os.getenv("CLIENT_IP_HEADER", "cf-connecting-ip").lower()
    configured_value = request.headers.get(configured_header, "").strip()
    if configured_value:
        return configured_value, configured_header
    true_client_ip = request.headers.get("true-client-ip", "").strip()
    if true_client_ip:
        return true_client_ip, "true-client-ip"
    forwarded_for = request.headers.get("x-forwarded-for", "")
    entries = [entry.strip() for entry in forwarded_for.split(",") if entry.strip()]
    try:
        trusted_hops = max(1, int(os.getenv("TRUSTED_PROXY_HOPS", "1")))
    except ValueError:
        trusted_hops = 1
    if entries and len(entries) >= trusted_hops:
        return entries[-trusted_hops], "x-forwarded-for"
    return (request.client.host if request.client else "unknown"), "client.host"


def _identifier(request: Request) -> str:
    return _identifier_details(request)[0]


def _log_proxy_diagnostics(request: Request) -> None:
    forwarded = [entry.strip() for entry in request.headers.get("x-forwarded-for", "").split(",") if entry.strip()]
    header_names = ("cf-connecting-ip", "true-client-ip", "x-real-ip", "x-forwarded-for")
    present = [name for name in header_names if request.headers.get(name)]
    hashed_entries = [RateLimiter.hash_identifier(entry)[:8] for entry in forwarded]
    client_host = request.client.host if request.client else "unknown"
    client_hash = RateLimiter.hash_identifier(client_host)[:8]
    cf_value = request.headers.get("cf-connecting-ip", "").strip()
    true_value = request.headers.get("true-client-ip", "").strip()
    _, source = _identifier_details(request)
    logger.info("TODO remove temporary proxy diagnostics: xff_entries=%d xff_hashes=%s cf_hash=%s true_client_hash=%s client_hash=%s headers_present=%s identifier_source=%s", len(forwarded), hashed_entries, RateLimiter.hash_identifier(cf_value)[:8] if cf_value else "", RateLimiter.hash_identifier(true_value)[:8] if true_value else "", client_hash, present, source)


app = FastAPI(title="FX Pricing Agent", docs_url=None, redoc_url=None)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/ask")
def ask(payload: AskRequest, request: Request) -> dict[str, Any]:
    _log_proxy_diagnostics(request)
    question = payload.question.strip()
    identifier = _identifier(request)
    if not question:
        answer = FinalAnswer(value=None, currency=None, observed_at="", source_tool="", refused=True, refusal_reason="EMPTY_QUESTION", text="")
        return {"answer": answer.model_dump(), "steps": _steps(answer, {}), "remaining_today": limiter.remaining_for(identifier), "trace": {}}
    if payload.mode not in RUNNERS:
        answer = FinalAnswer(value=None, currency=None, observed_at="", source_tool="", refused=True, refusal_reason="INVALID_MODE", text="")
        return {"answer": answer.model_dump(), "steps": _steps(answer, {}), "remaining_today": limiter.remaining_for(identifier), "trace": {}}
    allowed, _message = limiter.reserve(identifier)
    if not allowed:
        answer = FinalAnswer(value=None, currency=None, observed_at="", source_tool="", refused=True, refusal_reason="RATE_LIMITED", text=_code_owned_text("RATE_LIMITED", None))
        return {"answer": answer.model_dump(), "steps": _steps(answer, {}), "remaining_today": limiter.remaining_for(identifier), "trace": {}}
    captured_trace: dict[str, Any] = {}

    def capture_trace(trace: dict[str, Any]) -> None:
        captured_trace.update(trace)

    try:
        answer = RUNNERS[payload.mode](question, trace_callback=capture_trace)
    except Exception:
        logger.exception("Unhandled error while answering request")
        answer = FinalAnswer(value=None, currency=None, observed_at="", source_tool="", refused=True, refusal_reason="RUNTIME_ERROR", text="Something went wrong, please try again.")
    if answer.refused:
        calls = _tool_calls(captured_trace)
        tool = calls[0] if calls else None
        code = _refusal_code(answer, tool)
        answer = answer.model_copy(update={"refusal_reason": code, "text": _code_owned_text(code, tool)})
    calls = _tool_calls(captured_trace)
    last_tool = calls[-1] if calls else None
    if not answer.refused:
        caveats = ["Crypto prices are quoted in USDT, treated as equal to USD."] if "USDT treated as USD 1:1" in answer.caveats else answer.caveats
        answer = answer.model_copy(update={"text": _answer_line(answer, last_tool), "caveats": caveats})
    return {"answer": answer.model_dump(), "steps": _steps(answer, captured_trace), "remaining_today": limiter.remaining_for(identifier), "trace": trace_summary(captured_trace)}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_INDEX)
