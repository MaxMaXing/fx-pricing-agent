# AGENTS.md — fx-pricing-agent

Read this first, then `docs/private/CONTEXT.md` (who Max is, how he works), `docs/HANDOFF.md` (status + next task) and `docs/decisions.md` (design rules — PROPOSED until Max locks them).

## What this project is
A one-day MVP portfolio project showing AI-engineer / agent-developer skills:
a user asks a pricing question in plain English → an LLM calls **read-only** pricing tools →
**code does all financial maths in Decimal** → the answer cites the exact `observed_at` time →
missing data is **refused, never guessed** → an eval script measures accuracy, latency and cost.
Runs on **synthetic data** now; a real Node.js price service (fx-radar) may sit behind the same tool interface later.
Full spec: `docs/brief.md`. Background on the real system: `docs/as-is-to-be.md`.

## Stack & commands
- Python 3.12, `uv`. Install: `uv sync`. Tests: `uv run pytest`. Lint: `uv run ruff check .`
- LLM via the OpenAI Python client and Chat Completions API. Configure `LLM_BASE_URL`, `LLM_API_KEY`, and `LLM_MODEL` in `.env`; the default MVP model is `gpt-5.4-mini`. OpenRouter remains a later provider option and must work by changing `.env` only.
- No agent frameworks (no LangChain/LlamaIndex/Agents SDK). The agent loop is hand-written on purpose.
- Two modes share one pricing core and one tool layer: `agent` (LLM picks tools) and `workflow` (code picks, LLM only parses). Don't fork logic between them.

## Hard rules
- All money/price/rate values use `decimal.Decimal`; **never float**. Serialise as strings in JSON.
- All datetimes are timezone-aware UTC. Naive input is treated as UTC.
- `pricing/` is pure and deterministic: no network, no LLM, no I/O except reading `data/`.
- The LLM never computes a number. Every number in a final answer must equal a tool output exactly (enforced by a validator).
- Agent tools are read-only. Never add write, trade or external side-effect tools.
- Every change to `pricing/` needs a test. Don't change eval cases just to make them pass — report the failure.
- Never commit `.env`, API keys, or anything in `docs/private/`.
- Keep changes small. Ask before adding a dependency.
- Git: one branch per block (e.g. `block-3-agent`). Never commit directly to `main`; Max merges via pull request.

## Layout (target)
```
data/generate.py  data/*.csv  data/GAPS.md
pricing/core.py               # lookup, tolerance, alignment, cross-rate, inverse
agent/tools.py agent/loop.py agent/workflow.py agent/schemas.py agent/validator.py
cli.py
tests/test_pricing.py
evals/cases.jsonl evals/run_eval.py evals/eval_report.md
runs/                         # JSONL traces (gitignored)
```

## When done with a task
Run tests + lint, then update the "Status" and "Log" sections of `docs/HANDOFF.md` (what changed, what's next, open questions).
