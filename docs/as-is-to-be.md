# FX Pricing — AS-IS / TO-BE (v0.2)

*Copied from the Claude project "FX Pricing Agent", 14 Dec 2026. Background only — it explains why the MVP's rules exist.*

## 1. AS-IS

### 1.1 Actors
- **fx-radar** (Node/TypeScript service): collects prices hourly, serves them via REST.
- **Ops & Finance**: pull token and FX prices into Google Sheets via an Apps Script custom formula, for the **monthly finance report** (revenue in USD or EUR).
- **Staking services**: intended to consume prices for staking reward valuation — not really implemented.

### 1.2 Current workflow
```
[Hourly cron]
   Exchange 1h candles (crypto)     ─┐
   FX provider latest rates          ─┤→ resample to hour → delete+insert Price rows (Float)
                                     ┘
   Fiat (EUR, JPY, …) stored as "tokens", same hourly timestamps as crypto

[Ops/Finance, monthly]
   Sheet: =FORMULA(BTC, ...)  → BTC in USDT for hour H
   Sheet: =FORMULA(EUR, ...)  → EUR rate for the same hour H
   Sheet maths (client side): BTC_EUR = BTC_USDT × USD→EUR
     → monthly revenue report in USD / EUR
```
Design intent: token and FX are fetched on the same hour, so the client can multiply them directly.

### 1.3 Pain points
| # | Issue | Impact |
|---|---|---|
| P1 | No point-in-time lookup; caller chooses the bar | Inconsistent picks |
| P2 | Business logic (Apps Script) not version-controlled | Not reproducible |
| P3 | Floats end to end | Rounding drift in totals |
| P4 | Two definitions of "close" (candle close vs average of closes) | Same hour can differ |
| P5 | USDT treated as USD, unstated | Hidden assumption |
| P6 | Conversion done client-side | Untested, inconsistent maths |
| P7 | FX direction ambiguous (`EUR_USD` stores EUR per 1 USD) | Easy to multiply when you should divide |
| P8 | Historical FX hard to reach | — |
| P9 | Same-hour alignment not enforced | Silent mismatch if one leg missing |
| P10 | No uniqueness on (token, timestamp) | Duplicates/gaps |
| P11 | No observed-time reporting | Hard to audit a number |
| P12 | Staking valuation not implemented | Manual work |

## 2. TO-BE

Principle: **most fixes are deterministic engineering, not AI.** The agent sits on top of a correct, auditable pricing layer.

### 2.1 Layer 1 — Pricing service (deterministic)
- `price_at(token, datetime_utc, quote)` → hourly close, nearest-earlier within tolerance, returns `observed_at`, `requested_at`, `source`; refuses beyond tolerance.
- `convert(amount, from, to, datetime)` — server-side cross-rate with **enforced same-hour alignment**: pick latest hour H ≤ requested time where all legs have data, within tolerance; else refuse (`NO_ALIGNED_DATA`).
- FX direction explicit: stored `USD_XXX` = XXX per 1 USD; inverse = 1/rate with documented rounding.
- Decimal in code; one definition of close; explicit USDT/USD policy.
- Later: `value_events(file)` batch valuation for month-end, with an exceptions list.

### 2.2 Layer 2 — Agentic workflow
```
A) Ad-hoc question (MVP)
   "What was ALEO in EUR at 14:00 on 3 Nov?"
     → agent → price_at / convert (read-only)
     → validator: every number == tool output
     → answer + observed_at + caveats, or refusal

B) Month-end valuation (later)
   events file → value_events → valued rows + exceptions
     → agent explains exceptions → human approves → report + audit log
```
Guardrails: read-only tools, step limit, deterministic validator, full trace log, no write/trade actions.

### 2.3 Mapping
P1, P11 → `price_at` with observed_at · P2 → logic in repo + tests · P3 → Decimal · P4 → single close · P5 → USDT caveat · P6–P8 → server-side `convert` · P9 → alignment or refusal · P12 → `value_events` (later).
