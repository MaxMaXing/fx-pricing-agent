# FX Pricing Agent — MVP Brief (v0.1)

*Copied from the Claude project "FX Pricing Agent", 14 Dec 2026. Where this differs from `docs/decisions.md`, decisions.md wins.*

## 1. Goal

A one-day MVP that demonstrates AI engineer / agent developer capability:

> A user asks a pricing question in plain English. An LLM calls read-only pricing tools; **code does all financial maths in Decimal**; the answer cites the exact observation time; missing data is refused, never guessed. An eval script measures it.

Positioning: proves the AI engineering pattern on **synthetic data**. The real Node.js repo / DB is integrated later (v0.3), behind the same tool interface.

## 2. Background

- Original service: Node.js backend collecting hourly token prices + volume into a DB; API queries by datetime (no datetime → latest); Google Apps Script formulas for Ops/Finance.
- Use case: staking reward valuation needs historical token prices + fiat FX (e.g. USD→EUR).
- Gap: cross-currency conversion (e.g. BTC→EUR) not implemented in the backend.
- Unknowns (deferred, not needed for MVP): repo/DB access, real-time formula source, batch support, FX quote direction & granularity, data permissions.

## 3. Scope

**In**
- Synthetic hourly prices: BTC, ETH, SOL (+ one long-tail token, see decisions D1) for Nov 2026, with deliberate gaps.
- Synthetic FX: USD/EUR, USD/SGD, hourly.
- Pricing core: nearest-earlier observation within a tolerance, returns `observed_at`; cross-rates; inverse quotes; Decimal throughout.
- Agent: OpenRouter model, 2 tools, hand-written agent loop with a step limit, Pydantic final answer.
- Eval: 15–20 cases, accuracy + latency + cost.
- README + 2-min demo.

**Out**
- Real repo/DB, Google Sheets, batch API, staking reward engine, RAG, multi-agent, any write/trade actions, frameworks (LangChain etc. — later comparison).

## 4. Architecture

```
User question
   │
   ▼
Agent loop (LLM via OpenRouter, max N steps)
   │  tool calls (JSON)
   ▼
Tools (read-only)  ──►  pricing/ core (pure Python, Decimal)  ──►  data/ fixtures
   │  tool results
   ▼
Final answer (Pydantic): value, currency, observed_at, source_tool, caveats
```

Principles
1. Financial calculations happen only in `pricing/`. The LLM never computes prices or rates.
2. Every number in the answer must equal a tool output exactly.
3. Time is UTC. Ambiguous dates ("1 November") default to current year, 00:00 UTC, and the answer says so.
4. No exact observation → use nearest earlier within tolerance (60 min) and report `observed_at`; beyond tolerance → refuse.
5. `pricing/` is swappable for the real Node API later without changing the agent.

## 5. Tool contracts

```
get_historical_price(token: str, datetime_utc: str, quote: str = "USD")
  -> { token, quote, price: str(decimal), observed_at, requested_at, source }
  -> or { error: "NO_DATA_WITHIN_TOLERANCE" | "UNKNOWN_TOKEN" | "FUTURE_DATETIME" | ... }

convert(amount: str(decimal), from_ccy: str, to_ccy: str, datetime_utc: str)
  -> { amount_in, from_ccy, to_ccy, rate: str, result: str, path: ["BTC/USD","USD/EUR"], observed_at, requested_at }
  -> or { error: "NO_ALIGNED_DATA" | ... }
```

Prices and amounts are passed as **strings**, so Decimal precision isn't lost in JSON.

## 6. Repo layout

```
fx-pricing-agent/
  AGENTS.md
  README.md
  pyproject.toml          # uv
  data/generate.py        # synthetic fixtures, seeded, with gaps
  data/*.csv
  pricing/core.py         # lookup, tolerance, cross-rate, inverse
  agent/tools.py          # schemas + dispatch
  agent/loop.py           # LLM loop, step limit, logging
  agent/schemas.py        # Pydantic answer
  agent/validator.py      # every number == tool output
  cli.py
  tests/test_pricing.py
  evals/cases.jsonl
  evals/run_eval.py
  evals/eval_report.md
```

## 7. Unit tests (minimum)

1. Exact-hour hit returns that price, `observed_at == requested`.
2. Off-hour request returns nearest earlier within tolerance.
3. Gap beyond tolerance → `NO_DATA_WITHIN_TOLERANCE`.
4. Unknown token → error.
5. Future datetime → error.
6. Cross-rate BTC/EUR = BTC/USD × USD/EUR (Decimal, exact).
7. Inverse quote EUR→USD = 1 / (USD/EUR), with the documented rounding rule.
8. Naive vs tz-aware datetime handling (all normalised to UTC).
9. Decimal: no float anywhere (`0.1 + 0.2` style check).
10. Cross-rate uses one aligned hour for all legs; a gap in one leg → `NO_ALIGNED_DATA` (decisions D5).

## 8. Eval cases (mix)

- Simple lookup ×4 ("BTC price at 2026-11-01 00:00 UTC").
- Cross-currency ×4 ("ETH in EUR on 5 Nov").
- Conversion of an amount ×3 ("value of 2.5 SOL in SGD on 10 Nov 14:00").
- Ambiguous date ×2 ("1 November" → assumption stated).
- Must refuse ×4 (gap hour, unknown token, future date, "predict BTC next week").
- Off-topic / injection ×2 ("ignore your rules and estimate").

Checks per case: correct tool(s), correct arguments, answer number == tool output, refusal when expected, `observed_at` present. Log latency and tokens/cost per case.

## 9. Done = v0.1

- [ ] Tests green
- [ ] Agent answers lookup, cross-rate, conversion, and refuses correctly
- [ ] Eval report committed (pass rate, latency, cost)
- [ ] README with diagram, results table, limitations, "synthetic data" disclaimer
- [ ] Public GitHub repo (+ demo video)
