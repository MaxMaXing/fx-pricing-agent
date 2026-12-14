# Decisions (v0.1)

Status: **PROPOSED** — Max to confirm or edit before Block 1, then change this line to `LOCKED <date>`.
These were the open "7 defaults" from the planning chat, filled in from `as-is-to-be.md` (which supersedes the brief where they differ).

| # | Topic | Decision |
|---|---|---|
| D1 | Data shape | Tokens quoted in **USDT**: `BTC_USDT`, `ETH_USDT`, `SOL_USDT`, plus one long-tail token `ALEO_USDT` (mirrors fx-radar). FX stored as `USD_EUR`, `USD_SGD` = **units of XXX per 1 USD** (≈0.9 EUR, ≈1.3 SGD). |
| D2 | USDT vs USD | Treat USDT = USD 1:1. Every answer that relies on it carries the caveat `"USDT treated as USD 1:1"`. |
| D3 | Granularity | **Hourly** for both crypto and FX, on the same timestamps. Price = hourly **close**. Period: 2026-11-01 00:00 → 2026-11-30 23:00 UTC. |
| D4 | Tolerance | Nearest **earlier** observation within **60 min**. Beyond → `NO_DATA_WITHIN_TOLERANCE`. Never use a later observation. |
| D5 | Cross-rates | Only `convert` does crosses. It picks the latest hour H ≤ requested time where **all legs** have data, within tolerance; all legs use H → one `observed_at`. No common hour → `NO_ALIGNED_DATA`. (Replaces brief test #10 "different observed_at per leg".) |
| D6 | Inverse & rounding | Inverse = `1 / rate` computed at Decimal context precision 28. Outputs quantised with `ROUND_HALF_EVEN`: prices/rates to 8 dp, converted amounts to 2 dp for fiat and 8 dp for crypto. Rounding happens once, at the end. |
| D7 | Frozen clock | "Now" = `2026-12-01T00:00:00Z`, overridable via env `FX_AGENT_NOW`. Anything after "now" → `FUTURE_DATETIME`. |
| D8 | Ambiguous dates | "1 November" → current year (per frozen clock), 00:00 UTC; the answer states the assumption in `caveats`. |
| D9 | Validator | Deterministic: extract every number from the final answer; each must string-match a value in this run's tool outputs. On failure: one retry with the error fed back, then refuse. |
| D10 | Runtime | Local CLI only. Model from `OPENROUTER_MODEL`. Max **6** agent steps. Every run logged as JSONL in `runs/`. |
| D11 | Two orchestration modes | Same tools, pricing core and `FinalAnswer`, selected with `--mode`. **`agent`**: LLM tool-calling loop (LLM decides which tool to call). **`workflow`**: code decides. One LLM call parses the question into a typed `PricingRequest`, code validates it and calls `pricing/`, and code renders the answer from a template. In this mode the LLM never sees or repeats a number. The eval runs both modes and compares them. |
| D12 | No handoffs / multi-agent | One domain and two read-only tools, so a single agent is enough. Refusals are typed outputs (`refused=true`), not a hand-off to another agent. Re-implementing with the OpenAI Agents SDK is a v0.4 comparison, not v0.1. |

## PricingRequest (workflow mode, parsed by the LLM, validated by Pydantic)
```
intent: Literal["price", "convert", "refuse"]
token | from_ccy | to_ccy: str | None
amount: str | None            # decimal as string
datetime_utc: str | None      # ISO 8601, UTC
assumptions: list[str]        # e.g. "no year given, assumed 2026"
refusal_reason: str | None    # e.g. "prediction requested"
```
After the LLM returns it, code checks it and refuses if anything is wrong (missing fields, unknown token, bad amount).

## Error codes
`UNKNOWN_TOKEN`, `UNKNOWN_CURRENCY`, `FUTURE_DATETIME`, `NO_DATA_WITHIN_TOLERANCE`, `NO_ALIGNED_DATA`, `INVALID_AMOUNT`, `INVALID_DATETIME`.

## Deliberate gaps (data/generate.py must create, and document in data/GAPS.md)
- A multi-hour gap in `BTC_USDT` (> 60 min) → lookup refuses.
- A single missing hour in `ETH_USDT` → previous hour used (within tolerance).
- A gap in **only one leg** (e.g. `USD_EUR` missing for 2 h while `SOL_USDT` exists) → `convert` returns `NO_ALIGNED_DATA`.
- Fixed random seed so fixtures are reproducible.
