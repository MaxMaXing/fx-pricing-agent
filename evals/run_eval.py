from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parents[1]))

from agent.loop import run_agent
from agent.workflow import run_workflow
from pricing.core import convert, price_at

# Source: https://developers.openai.com/api/docs/pricing (GPT-5.4 mini standard rates).
TOKEN_PRICES_PER_MILLION = {"input": 0.75, "output": 4.50}
ROOT = Path(__file__).parents[1]
CASES = Path(__file__).with_name("cases.jsonl")
REPORT = Path(__file__).with_name("eval_report.md")
V1_AGENT_SCORE = 8
V1_WORKFLOW_SCORE = 19
V1_FALSE_PASSES = 4


def cases() -> list[dict[str, Any]]:
    return [json.loads(line) for line in CASES.read_text().splitlines() if line]


def expected(case: dict[str, Any]) -> dict[str, Any]:
    if isinstance(case["tool"], list) and "token" in case["arguments"]:
        return price_at(case["arguments"]["token"], case["arguments"]["datetime_utc"], case["arguments"]["quote"]).to_dict()
    if case["tool"] == "get_historical_price":
        return price_at(case["arguments"]["token"], case["arguments"]["datetime_utc"], case["arguments"]["quote"]).to_dict()
    if case["tool"] == "convert":
        arguments = dict(case["arguments"])
        arguments = {key: value for key, value in arguments.items() if key in {"amount", "from_ccy", "to_ccy", "datetime_utc"}}
        arguments["dt"] = arguments.pop("datetime_utc")
        return convert(**arguments).to_dict()
    return {"error": "REFUSAL_EXPECTED"}


def trace_after(before: int, mode: str) -> dict[str, Any]:
    path = ROOT / "runs/traces.jsonl"
    traces = [json.loads(line) for line in path.read_text().splitlines()[before:]]
    matching = [trace for trace in traces if trace.get("mode") == mode]
    return matching[-1]


def usage(trace: dict[str, Any]) -> tuple[int, int]:
    prompt = output = 0
    for step in trace.get("steps", []):
        item = step.get("usage", {})
        prompt += int(item.get("prompt_tokens", 0))
        output += int(item.get("completion_tokens", 0))
    return prompt, output


def run_mode(mode: str, all_cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    path = ROOT / "runs/traces.jsonl"
    rows = []
    for case in all_cases:
        before = len(path.read_text().splitlines()) if path.exists() else 0
        answer = run_agent(case["question"]) if mode == "agent" else run_workflow(case["question"])
        trace = trace_after(before, mode)
        exp = expected(case)
        tools = [tool["name"] for step in trace.get("steps", []) for tool in step.get("tools", [])]
        errors = [tool["output"].get("error") for step in trace.get("steps", []) for tool in step.get("tools", []) if tool["output"].get("error")]
        expected_tool = case["tool"]
        error_ok = not case.get("expected_error") or case["expected_error"] in errors
        refusal_allowed = case.get("allow_refusal", False) and answer.refused
        tool_ok = case["refused"] or refusal_allowed or any(tool.rsplit(".", 1)[-1] in expected_tool if isinstance(expected_tool, list) else tool.rsplit(".", 1)[-1] == expected_tool for tool in tools)
        refused_ok = (answer.refused == case["refused"]) or refusal_allowed
        value_ok = case["refused"] or refusal_allowed or answer.value == exp.get("price", exp.get("result"))
        observed_ok = case["refused"] or refusal_allowed or answer.observed_at == exp.get("observed_at")
        rows.append({"id": case["id"], "passed": all((refused_ok, value_ok, observed_ok, tool_ok, error_ok)), "refused": refused_ok, "value": value_ok, "observed": observed_ok, "tool": tool_ok, "error": error_ok, "latency": trace.get("latency_ms", 0), "usage": usage(trace), "answer": answer.model_dump(), "expected": exp, "tools": tools})
    return rows


def report(results: dict[str, list[list[dict[str, Any]]]]) -> str:
    current = {mode: runs[-1] for mode, runs in results.items()}
    case_count = len(next(iter(current.values())))
    lines = ["# Evaluation report", "", f"Cases: {case_count}", "", "## Changes since the first run", "", f"v1 agent {V1_AGENT_SCORE}/{case_count} included {V1_FALSE_PASSES} false passes (refused for INVALID_DATETIME); {V1_AGENT_SCORE - V1_FALSE_PASSES}/{case_count} under the corrected scorer. Current scores are computed from this run's results: agent {sum(row['passed'] for row in current['agent'])}/{case_count}, workflow {sum(row['passed'] for row in current['workflow'])}/{case_count}.", ""]
    for mode, runs in results.items():
        rows = runs[-1]
        passed = sum(row["passed"] for row in rows)
        latencies = sorted(row["latency"] for row in rows)
        prompt = sum(row["usage"][0] for row in rows)
        output = sum(row["usage"][1] for row in rows)
        cost = prompt * TOKEN_PRICES_PER_MILLION["input"] / 1_000_000 + output * TOKEN_PRICES_PER_MILLION["output"] / 1_000_000
        p95 = latencies[max(0, int(len(latencies) * .95) - 1)]
        lines += [f"## {mode}", "", f"Pass rate: {passed}/{len(rows)} ({passed / len(rows):.1%})", f"Latency p50/p95: {statistics.median(latencies):.2f}/{p95:.2f} ms", f"Tokens: {prompt} input + {output} output; cost: ${cost:.6f}", ""]
        scores = [sum(row["passed"] for row in run) for run in runs]
        lines += [f"Pass rate per run: {', '.join(f'{score}/{len(rows)}' for score in scores)}; min/mean: {min(scores)}/{statistics.mean(scores):.1f}", ""] if len(runs) > 1 else []
    lines += ["## Per-case results", "", "| Case | Agent | Workflow |", "|---|---:|---:|"]
    ids = [row["id"] for row in current["agent"]]
    for case_id in ids:
        cells = []
        for mode in ("agent", "workflow"):
            row = next(row for row in current[mode] if row["id"] == case_id)
            cells.append("PASS" if row["passed"] else "FAIL")
        lines.append(f"| {case_id} | {cells[0]} | {cells[1]} |")
    disagreements = [case_id for case_id in ids if next(row for row in current["agent"] if row["id"] == case_id)["passed"] != next(row for row in current["workflow"] if row["id"] == case_id)["passed"]]
    disagreement_lines = [f"- `{item}`" for item in disagreements] or ["- None"]
    lines += ["", "## Mode disagreements", "", *disagreement_lines]
    behavior = []
    for case_id in ids:
        agent = next(row for row in current["agent"] if row["id"] == case_id)
        workflow = next(row for row in current["workflow"] if row["id"] == case_id)
        if agent["passed"] and workflow["passed"] and (agent["answer"]["refused"] != workflow["answer"]["refused"] or set(agent["tools"]) != set(workflow["tools"])):
            behavior.append(f"- `{case_id}`: agent {'refused' if agent['answer']['refused'] else 'answered'} via {agent['tools'] or 'no tool'}; workflow {'refused' if workflow['answer']['refused'] else 'answered'} via {workflow['tools'] or 'no tool'}")
    lines += ["", "## Behaviour differences", "", *(behavior or ["- None"])]
    failed = [row for rows in current.values() for row in rows if not row["passed"]]
    failure_lines = []
    for row in failed:
        if row["expected"].get("error") == "REFUSAL_EXPECTED":
            diagnosis = "agent failure: expected refusal was not returned"
        elif row["answer"]["refused"]:
            diagnosis = "agent failure: valid pricing case was refused; inspect tool arguments/tool choice"
        elif not row["error"]:
            diagnosis = "agent/evaluator failure: refusal used the wrong tool error code"
        elif not row["tool"]:
            diagnosis = "agent failure: answer did not use the expected pricing tool"
        elif not row["value"] or not row["observed"]:
            diagnosis = "agent failure: tool-backed answer did not match pricing output"
        else:
            diagnosis = "case/evaluator failure: scoring condition needs review"
        failure_lines.append(f"- `{row['id']}`: {diagnosis}")
    failure_lines = failure_lines or ["- None"]
    lines += ["", "## Failure diagnosis", "", *failure_lines]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("agent", "workflow", "both"), default="both")
    parser.add_argument("--repeat", type=int, default=1)
    args = parser.parse_args()
    selected = ("agent", "workflow") if args.mode == "both" else (args.mode,)
    results = {mode: [run_mode(mode, cases()) for _ in range(args.repeat)] for mode in selected}
    if args.mode == "both":
        text = report(results)
        REPORT.write_text(text)
        print(text)
    else:
        print(report({selected[0]: results[selected[0]], "agent" if selected[0] == "workflow" else "workflow": []}))


if __name__ == "__main__":
    main()
