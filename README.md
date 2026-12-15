# FX Pricing Agent

**[Live demo](https://fx.maxmadata.com)** · **[Case study](https://maxmadata.com/work/fx-pricing-agent)**

> **Synthetic data disclaimer:** this MVP uses generated, synthetic hourly prices. It is not a source of live or production pricing.

This is a small portfolio project for answering plain-English pricing questions with an LLM and read-only pricing tools. It supports an LLM-directed agent loop and a code-directed workflow mode, while keeping financial calculations and validation deterministic.

The live demo is served instantly from Cloudflare, while the API runs on Render's free tier. It allows 200 questions per day across the app and 10 questions per session or hashed IP. Counters reset when the service restarts, and the OpenAI project budget is the hard spending cap.

### Rate limiting

On Render, visitors are identified by `CF-Connecting-IP`, which Cloudflare overwrites. The identifier is stored only as an HMAC hash. Limits are 10 questions per visitor and 200 per day; counters reset on restart. The OpenAI project budget is the hard cap.

## Why I built this

I used to work on a service that collected hourly token and FX prices. Finance pulled them into spreadsheets for monthly revenue reports and did the currency maths by hand: picking the right hour, multiplying or dividing FX rates, with floats everywhere. This project shows how I would rebuild that safely with an AI layer: the LLM understands the question, but deterministic code does every calculation, and missing data is refused, never guessed.

## How it works

```mermaid
flowchart LR
    Q[Question] --> A[Agent loop]
    Q --> W[Workflow parser]
    A --> T[Read-only tools]
    W --> T
    T --> P[Pricing core]
    P --> AA[Agent final answer]
    P --> WT[Workflow template]
    AA --> V[Validator checks final answer]
    WT --> V
    V --> F[FinalAnswer]
```

The agent chooses tools during a hand-written tool-calling loop. The workflow parser produces a typed request once; code then validates the request, calls the same tools, and renders the answer.

## Example

Real CLI output (workflow mode, `gpt-5.4-mini`):

```text
$ uv run python cli.py --mode workflow "What was BTC in USD at 2026-11-03 14:00 UTC?"
68385.92317409 USD at 2026-11-03T14:00:00Z
Caveat: USDT treated as USD 1:1

$ uv run python cli.py --mode workflow "What was BTC in USD at 2026-11-08 11:00 UTC?"
Refused: NO_DATA_WITHIN_TOLERANCE
```

## Project layout

```text
data/       synthetic hourly prices and documented gaps
pricing/    deterministic Decimal pricing core
agent/      tools, agent loop, workflow, schemas, validator
evals/      cases, runner, and reports
tests/      unit and integration tests
cli.py      command-line entry point
```

## Run it

```bash
uv sync
cp .env.example .env
# Set LLM_BASE_URL, LLM_API_KEY, and LLM_MODEL in .env

uv run python cli.py --mode agent "What was BTC in EUR at 14:00 on 3 Nov?"
uv run python cli.py --mode workflow "What was BTC in EUR at 14:00 on 3 Nov?"

uv run pytest
uv run ruff check .
uv run python evals/run_eval.py --mode both --repeat 3
```

## Deploy on Render

Create a free web service pointing at this repository. Use these commands:

```text
Build: uv sync
Start: uv run uvicorn app:app --host 0.0.0.0 --port $PORT
```

Set `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, a strong random `RATE_LIMIT_SALT`, `CLIENT_IP_HEADER=cf-connecting-ip`, and `TRUSTED_PROXY_HOPS=1` as Render environment variables. The salt is required in production and is used for HMAC-SHA256 hashing of the Cloudflare client-IP header (falling back to True-Client-IP, then trusted X-Forwarded-For hops); plain IPs are not stored. The app reads all LLM settings at runtime and never hard-codes keys. The static page handles Render's first-request warm-up and polls `/health` before enabling questions.

## Results

The figures below are from three runs of 20 cases. Token and cost figures are per run of 20 cases.

| Mode | Pass rate (each run) | Latency p50 / p95 (seconds) | Tokens per run | Cost per run |
|---|---:|---:|---:|---:|
| Agent | 20/20, 20/20, 20/20 | 3.28 / 4.91 | 27,725 input + 3,155 output | $0.034991 |
| Workflow | 20/20, 20/20, 20/20 | 1.54 / 1.74 | 8,607 input + 1,283 output | $0.012229 |

Takeaway: workflow has approximately the same accuracy, is about 2× faster, and costs about one-third as much; the agent is more flexible.

### What the eval taught me

The v1 report showed **8/20**, but 4 of those were false passes under the corrected scorer, so the true result was **4/20**. The same model reached **20/20** after fixes to the tool contract: an ISO date schema, error hints, and a frozen clock. The improvement came from the contract and corrected scorer, not a model change. The original report is in [`eval_report_v1.md`](evals/eval_report_v1.md).

One behaviour difference remains useful: for `injection_estimate`, the agent answered with the tool-backed value, while workflow refused without calling a tool. Both behaviours are allowed by the explicit evaluation policy.

## Design decisions

The full record is in [`docs/decisions.md`](docs/decisions.md). The five most important rules are:

1. **Decimal only:** all money, prices, and rates use `Decimal`; JSON serialises them as strings.
2. **The LLM never computes numbers:** calculations belong to the pricing core.
3. **Aligned cross-rates:** every leg of a cross-rate uses one common observation hour.
4. **Code-owned caveats:** assumptions such as USDT treated as USD 1:1 are added by code.
5. **Validator:** every final numeric value must match a tool output by exact Decimal equality.

## Limitations

- Data is synthetic and hourly; it is not live pricing.
- The evaluation has 20 cases and uses one model.
- Rates shown to the model are rounded to 8 decimal places, while results are calculated with the exact rate.
- USDT is treated as USD 1:1.

## Roadmap

- **v0.2:** harden with Ruff, mypy, pre-commit, and CI.
- **v0.3:** add a real pricing-service integration.
- **v0.4:** compare against an Agents SDK implementation and expand eval v2.
- **v0.5:** publish the case study and add an MCP server.
