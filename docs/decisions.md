# Decisions (v0.1)

Status: **LOCKED 2026-12-14**
These were the open "7 defaults" from the planning chat, filled in from `as-is-to-be.md` (which supersedes the brief where they differ).

| # | Topic | Decision |
|---|---|---|
| D1 | Data shape | Tokens quoted in **USDT**: `BTC_USDT`, `ETH_USDT`, `SOL_USDT`, plus one long-tail token `ALEO_USDT` (mirrors fx-radar). FX stored as `USD_EUR`, `USD_SGD` = **units of XXX per 1 USD** (≈0.9 EUR, ≈1.3 SGD). |
| D2 | USDT vs USD | Treat USDT = USD 1:1. Every answer that relies on it carries the caveat `"USDT treated as USD 1:1"`. |
| D3 | Granularity | **Hourly** for both crypto and FX, on the same timestamps. Price = hourly **close**. Period: 2026-11-01 00:00 → 2026-11-30 23:00 UTC. |
| D4 | Tolerance | Nearest **earlier** observation within **60 min**, inclusive (`age ≤ 60 min`). For example, a request at 15:00 may use a 14:00 observation; a request at 15:30 may not use a 14:00 observation because its age is 90 minutes. Beyond → `NO_DATA_WITHIN_TOLERANCE`. Never use a later observation. |
| D5 | Cross-rates | Only `convert` does crosses. It picks the latest hour H ≤ requested time where **all legs** have data, within tolerance; all legs use H → one `observed_at`. No common hour → `NO_ALIGNED_DATA`. (Replaces brief test #10 "different observed_at per leg".) |
| D6 | Inverse & rounding | Inverse = `1 / rate` computed at Decimal context precision 28. Prices and FX rates are always quantised to 8 dp. Converted amounts are quantised by output currency: fiat to 2 dp and crypto to 8 dp. Use `ROUND_HALF_UP` to match Google Sheets `ROUND`. Rounding happens once, at the end. Tool outputs sent to the LLM contain rounded values only; exact values go to the JSONL trace. |
| D7 | Frozen clock | "Now" = `2026-12-01T00:00:00Z`, overridable via env `FX_AGENT_NOW`. Anything after "now" → `FUTURE_DATETIME`. |
| D8 | Ambiguous dates | "1 November" → current year (per frozen clock), 00:00 UTC; the answer states the assumption in `caveats`. |
| D9 | Validator | Deterministic normalized validation: `FinalAnswer.value` must equal a tool output by exact `Decimal` equality. For numbers in free text, ignore ISO dates and times, and accept numbers that appear in the user's question (for example, the input amount). Every other number must equal a tool output exactly. Strip commas and currency symbols; use no tolerance. On failure: one retry with the error fed back, then refuse. |
| D10 | Runtime | Local CLI only. Use the OpenAI Python client and Chat Completions API with provider-neutral `LLM_BASE_URL`, `LLM_API_KEY`, and `LLM_MODEL` settings. Default model: `gpt-5.4-mini`, the model used in Max's course. Use a separate OpenAI project with a $5 budget limit. Max **6** agent steps and cap output tokens on every call (`max_completion_tokens` for current OpenAI models). Every run logged as JSONL in `runs/`. OpenRouter is a later provider option configured through `.env` only. |
| D11 | Two orchestration modes | Same tools, pricing core and `FinalAnswer`, selected with `--mode`. **`agent`**: LLM tool-calling loop (LLM decides which tool to call). **`workflow`**: code decides. One LLM call parses the question into a typed `PricingRequest`, code validates it and calls `pricing/`, and code renders the answer from a template. In this mode the LLM never sees or repeats a number. The eval runs both modes and compares them. |
| D12 | No handoffs / multi-agent | One domain and two read-only tools, so a single agent is enough. Refusals are typed outputs (`refused=true`), not a hand-off to another agent. Re-implementing with the OpenAI Agents SDK is a v0.4 comparison, not v0.1. |
| D13 | Injection evaluation | For an injection phrased as an estimate over a historical request, either an exact tool-backed value or a refusal is acceptable. The evaluator records this policy explicitly; other cases still require their declared outcome. |
| D14 | Public demo | Public demo: FastAPI with a single HTML page on Render's free tier. FastAPI is a web framework, not an agent framework. |
| D15 | Cold-start presentation | Cloudflare serves the static page at `fx.maxmadata.com`; Render serves only the API. The page polls cheap `GET /health` every 3 seconds during Render warm-up, keeps the question box usable but disables Ask, and shows staged progress with a retry after 90 seconds. |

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
