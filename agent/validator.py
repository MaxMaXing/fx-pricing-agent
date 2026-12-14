from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from agent.schemas import FinalAnswer

NUMBER = re.compile(r"(?<![A-Za-z])[-+]?\d[\d,]*(?:\.\d+)?(?:[eE][-+]?\d+)?")
ISO_DATE_OR_TIME = re.compile(r"\d{4}-\d{2}-\d{2}(?:T|\s)\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?|\b\d{2}:\d{2}(?::\d{2})?\b")


def decimal_values(tool_outputs: list[dict[str, object]]) -> set[Decimal]:
    values: set[Decimal] = set()
    for output in tool_outputs:
        for key, value in output.items():
            if key in {"price", "rate", "result", "amount_in"} and isinstance(value, str):
                try:
                    values.add(Decimal(value.replace(",", "")))
                except InvalidOperation:
                    pass
    return values


def timestamp_parts(tool_outputs: list[dict[str, object]]) -> set[Decimal]:
    parts: set[Decimal] = set()
    for output in tool_outputs:
        timestamp = output.get("observed_at")
        if not isinstance(timestamp, str) or not timestamp:
            continue
        date_part, time_part = timestamp.replace("Z", "").split("T")
        year, month, day = date_part.split("-")
        hour, minute, *_ = time_part.split(":")
        parts.update(Decimal(part) for part in (year, month, day, hour, minute))
    return parts


def _parse_number(raw: str) -> Decimal:
    return Decimal(raw.replace(",", "").replace("$", "").replace("€", "").replace("£", ""))


def validate(answer: FinalAnswer, user_question: str, tool_outputs: list[dict[str, object]]) -> tuple[bool, str]:
    allowed = decimal_values(tool_outputs)
    observed_values = {output.get("observed_at") for output in tool_outputs}
    if answer.refused:
        if answer.value is not None:
            return False, "refused answer must not contain value"
    else:
        if answer.value is None:
            return False, "non-refusal answer must contain value"
        if not answer.observed_at:
            return False, "non-refusal answer must contain observed_at"
        if answer.observed_at not in observed_values:
            return False, "observed_at does not equal a tool output"
    if answer.value is not None:
        try:
            if _parse_number(answer.value) not in allowed:
                return False, "FinalAnswer.value does not equal a tool output"
        except InvalidOperation:
            return False, "FinalAnswer.value is not a Decimal"
    question_values: set[Decimal] = set()
    for match in NUMBER.finditer(ISO_DATE_OR_TIME.sub(" ", user_question)):
        try:
            question_values.add(_parse_number(match.group()))
        except InvalidOperation:
            pass
    allowed_text_values = allowed | timestamp_parts(tool_outputs)
    answer_text = answer.text.replace("USDT treated as USD 1:1", "")
    for match in NUMBER.finditer(ISO_DATE_OR_TIME.sub(" ", answer_text)):
        try:
            value = _parse_number(match.group())
        except InvalidOperation:
            return False, f"invalid answer number: {match.group()}"
        if value not in allowed_text_values and value not in question_values:
            return False, f"answer number {match.group()} is not in tool output or question"
    return True, "ok"
