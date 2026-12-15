# HANDOFF — fx-pricing-agent

Handoff from Claude (planning + Claude Code) to Codex, 14 Dec 2026.
Codex: read `AGENTS.md` first, then `docs/private/CONTEXT.md` (about Max and why the project exists). Work **one block at a time**, stop at the "Done when" line, and update Status/Log below.

## Status (keep this current)
- Repo: `github.com/MaxMaXing/fx-pricing-agent`, branch `block-8-warmup`.
- Planning complete: brief, AS-IS/TO-BE, decisions (`decisions.md` locked 2026-12-14).
- Status: **Block 8 implementation complete** — moved the static UI to Cloudflare, added Render warm-up polling, restricted CORS, the Render root redirect, Cloudflare client-IP regression coverage, and Wrangler static assets configuration. Tests and lint are green.
- Next task: Max review, deploy the static site to Cloudflare, and confirm `https://fx.maxmadata.com` is live.

## Source docs
| File | What it is |
|---|---|
| `docs/brief.md` | MVP spec: goal, scope, tool contracts, tests, eval mix, definition of done |
| `docs/as-is-to-be.md` | How the real FX service works today, its pain points (P1–P12), target design |
| `docs/decisions.md` | Locked rules for data, rounding, tolerance, alignment, validator |
| `docs/private/CONTEXT.md` | About Max, why the project exists, how to work together, history of decisions. **Private.** |
| `docs/private/fx-radar_audit.md` | Audit of the original Node service. **Private — never commit or quote publicly.** |

## Session 0 — Decision review (no code)
- Walk through D1–D12 and the open topics in `docs/private/CONTEXT.md` with Max. Challenge anything that looks wrong.
- Record the outcomes in `decisions.md`, set its status to `LOCKED <date>`, and add a Log entry here.
- **Done when:** Max says the decisions are locked.

## Build plan
Each block ends with: tests green → lint clean → Max reviews → commit.

### Block 1 — Project + synthetic data (~45 min)
- `uv init`, `pyproject.toml` (python 3.12; deps: pydantic, openai, python-dotenv; dev: pytest, ruff), `.env.example` with `LLM_BASE_URL=`, `LLM_API_KEY=`, and `LLM_MODEL=gpt-5.4-mini`.
- `data/generate.py`: seeded random walk, hourly, Nov 2026, pairs per decisions D1, gaps per "Deliberate gaps". Writes `data/prices.csv` (columns: `pair,timestamp_utc,close` with close as string).
- `data/GAPS.md` listing every gap with exact timestamps.
- **Done when:** `uv run python data/generate.py` is reproducible (same output twice) and GAPS.md matches the CSV.

### Block 2 — Pricing core + tests (~2 h)
- `pricing/core.py`: `price_at(pair_or_token, dt, quote)`, `convert(amount, from_ccy, to_ccy, dt)`, inverse, alignment (D5), errors as typed results not exceptions leaking to the agent.
- `tests/test_pricing.py`: the 10 tests in brief §8, with test 10 replaced by D5 (aligned hour / `NO_ALIGNED_DATA`), plus a test for the one-leg gap.
- **Done when:** `uv run pytest` green; no `float` anywhere in `pricing/` (add a grep test).

### Block 3 — Agent (~2 h)
- `agent/tools.py`: JSON schemas + dispatch for `get_historical_price` and `convert` (contracts in brief §5).
- Tool layer must add the caveat `USDT treated as USD 1:1` whenever a USDT leg is used (D2).
- `agent/schemas.py`: Pydantic `FinalAnswer{value, currency, observed_at, source_tool, caveats, refused, refusal_reason}`.
- `agent/validator.py`: D9.
- `agent/loop.py`: hand-written tool-calling loop, max 6 steps, JSONL trace per run in `runs/`, tokens + latency recorded.
- `cli.py`: `uv run python cli.py "What was BTC in EUR at 14:00 on 3 Nov?"`
- **Done when:** a lookup, a cross-rate, and a refusal all answer correctly from the CLI.

### Block 3b — Workflow mode (~45 min, decisions D11)
- `agent/schemas.py`: add `PricingRequest` (see decisions.md).
- `agent/workflow.py`: 1 LLM call with structured output → `PricingRequest`; then code validates it, dispatches to the same tool functions, and renders `FinalAnswer` from a template (no second LLM call).
- `cli.py --mode agent|workflow` (default `agent`). Both modes write the same JSONL trace format, with a `mode` field.
- **Done when:** the same 3 CLI questions give identical numbers in both modes.

### Block 4 — Eval (~1.5 h)
- `evals/cases.jsonl`: 15–20 cases per brief §9. **Expected values are computed by calling `pricing/`, not typed by hand.**
- `evals/run_eval.py --mode agent|workflow|both` → `evals/eval_report.md`: pass rate, per-case table, p50/p95 latency, total tokens + cost, **one column per mode**, plus a summary of where the modes disagree.
- Workflow cases also check the parsed `PricingRequest` against the expected arguments.
- **Done when:** report committed. Failures are diagnosed (agent wrong vs case wrong), not hidden.

### Block 5 — Ship (~1.5 h)
- README: diagram, how to run, results table from the report, limitations, "synthetic data" disclaimer.
- Final check: `git log -p | grep -i -E "sk-|api_key"` finds nothing; `.env` and `docs/private/` not tracked.

If behind schedule: cut the demo video, then CLI polish, then Block 3b. **Never cut tests or the eval.**

## After v0.1 (not now)
v0.2 harden (ruff, mypy, pre-commit, CI) → v0.3 real fx-radar integration → v0.4 eval v2 → v0.5 case study → MCP server.

## Open questions (for Max, not Codex)
- None from Session 0. Workflow mode remains Block 3b and is the third cut after the video and CLI polish if the schedule slips.

## Log

- 2026-12-15 — Block 8: added the Cloudflare-served static UI with a staged, reduced-motion-aware Render warm-up flow; made the API base configurable; restricted CORS; kept `/health` cheap and outside rate limiting; redirected Render `/` unless `SERVE_UI=true`; added Wrangler assets configuration and tests for CORS, health, redirect, and client-IP behavior. Next: Max deploys Cloudflare and confirms the custom domain.
- 2026-12-14 — Added D11 (agent vs workflow modes) and D12 (no handoffs), Block 3b, and two-mode eval. Lesson from the OpenAI Agents SDK orchestration lab: let code orchestrate known flows; use the LLM only for judgement.
- 2026-12-14 — Handoff docs created (AGENTS.md, HANDOFF.md, decisions.md, docs copied from the Claude project). No code yet.
- 2026-12-14 — Session 0 completed with Max. Locked D1–D12: kept ALEO, made the 60-minute tolerance inclusive, documented 15:00/15:30 examples, chose output-currency rounding with `ROUND_HALF_UP`, separated rounded tool values from exact traces, specified normalized Decimal validation, kept workflow mode in Block 3b, and switched v0.1 to provider-neutral OpenAI settings with `gpt-5.4-mini` and a $5 project budget.
- 2026-12-14 — Updated D9 to validate `FinalAnswer.value` by exact Decimal equality, while ignoring ISO dates/times and allowing question numbers in free text. Updated D10 to use course model `gpt-5.4-mini` and `max_completion_tokens`-style output caps.
- 2026-12-14 — Block 1 complete: initialized the `uv` project and dependencies, added `.env.example`, built seeded Decimal-based hourly fixtures for all locked pairs, documented the three deliberate gaps in `data/GAPS.md`, and added generation tests. Reproducibility check passed; `uv run pytest` passed (3 tests); `uv run ruff check .` passed. Next: Block 2 pricing core.
- 2026-12-14 — Pre-commit Block 1 refinements: closes are quantized to 8 dp with `ROUND_HALF_UP` during the random walk, the unused `uv init` package scaffold was removed, and generated `GAPS.md` now includes the six expected-behaviour cases. Added coverage for the 8-decimal-place limit; final `uv run pytest` passed (4 tests) and `uv run ruff check .` passed.
- 2026-12-14 — Block 2 complete: added the Decimal pricing core with earlier-observation tolerance, UTC normalization, inverse rates, aligned cross-rates, typed errors, cached CSV loading, and 16 pricing/gap tests. Fixed conversion rounding to calculate from the exact rate at precision 28 and round only the final result; exact rate/result are retained for traces but excluded from tool output. Final `uv run pytest` passed (20 tests) and `uv run ruff check .` passed. Next: Block 3 agent and tool layer.
- 2026-12-14 — Block 3 agent mode complete: added read-only tool schemas and dispatch, D2 USDT caveats, rounded model-facing outputs with exact trace values, Pydantic `FinalAnswer`, D9 validation, six-step Chat Completions loop with one retry, JSONL traces, and the CLI. Final `uv run pytest` passed (24 tests), `uv run ruff check .` passed, and CLI smoke checks passed for lookup, SOL→EUR cross-rate, and future-prediction refusal. Next: Block 3b workflow mode.
- 2026-12-14 — Block 3 agent correction: switched the main and retry calls to `chat.completions.parse` with `FinalAnswer`, merged tool caveats in code, tightened value/observed_at/refusal validation, allowed timestamp component numbers, converted bad tool arguments to `INVALID_ARGUMENTS`, moved trace writes to `finally`, and logged retry usage. Added three `live` API tests (skipped by default); `uv run pytest -m live` passed all 3, and the final default `uv run pytest` passed 24 tests with Ruff clean. New traces confirmed rounded model outputs plus exact conversion fields (`exact_rate`, `exact_result`).
- 2026-12-14 — Hardened Block 3 after reviewing 12 traces: restricted lookup descriptions to USD/USDT and added the `use convert for non-USD quotes` hint, made caveats code-owned, added structured `assumptions`, blanked invented refusal timestamps, and recorded runtime exception type/message. Ran `uv run pytest -m live` three times: 9/9 passed. Default `uv run pytest` passed 24 tests and Ruff passed.
- 2026-12-14 — Block 3b complete: added structured `PricingRequest` parsing, code-side request normalization/validation, shared tool dispatch and validator usage, template-rendered `FinalAnswer`, `--mode agent|workflow`, and matching workflow JSONL traces. Agent live tests passed 9/9 across three runs; workflow live tests passed 9/9 across three runs. Final `uv run pytest` passed 24 tests with 6 live tests deselected; Ruff passed. Next: Block 4 eval.
- 2026-12-14 — Block 3b pre-merge hardening: removed keyword-based refusal overrides, preserved explicit `from_ccy`, added the explicit-currency unit test, recorded both raw and normalized requests, built the prompt clock from `now_utc()`, and replaced dynamic `os` import. Workflow live tests passed 9/9 across three runs; default `uv run pytest` passed 25 tests with 6 live tests deselected; Ruff passed. Next: Block 4 eval.
- 2026-12-14 — Block 4 complete: added 20 eval cases covering lookups, cross-currency, amount conversions, ambiguous dates, all six GAPS.md behaviours, refusals, and injections; expectations are computed through `pricing/`. Added `evals/run_eval.py` with agent/workflow/both modes, exact value/time/tool scoring, latency, tokens, official GPT-5.4 mini pricing, disagreements, and failure diagnosis. Combined run: agent 8/20, workflow 19/20. Final default `uv run pytest` passed 25 tests with 6 live tests deselected; Ruff passed. Next: Block 5 ship.
- 2026-12-14 — Block 4 correction: added ISO-8601 datetime schema guidance and hints, accepted the legacy space/`UTC` form in `parse_datetime`, added the agent frozen-clock prompt, required expected error codes for refusal cases, allowed either valid ALEO/USD tool, and locked D13 for injection-estimate refusal/value policy. Corrected combined run: agent 20/20 and workflow 20/20. Final `uv run pytest` passed 26 tests with 6 live tests deselected; Ruff passed. Next: Block 5 ship.
- 2026-12-14 — Block 4 pre-merge eval refinement: made the first-run comparison dynamic while preserving v1 constants, added behavior-difference reporting, and added `--repeat N` with per-run and min/mean pass rates. Ran `--mode both --repeat 3`: agent 20/20 on all three runs and workflow 20/20 on all three runs; `injection_estimate` differed only in behavior (agent answered with the tool, workflow refused). Final `uv run pytest` passed 26 tests with 6 live tests deselected; Ruff passed. Next: Block 5 ship.
- 2026-12-14 — Block 5 complete: wrote README.md with the synthetic-data disclaimer, Mermaid architecture diagram, run commands, three-run results, eval lessons, behaviour difference, design summary, limitations, and v0.2–v0.5 roadmap. Final git-history secret check, tracking checks, pytest, and Ruff passed. Next: Max review and commit.
- 2026-12-14 — README pre-merge edits: added project motivation, generated examples for a successful lookup and BTC gap refusal, seconds-based result takeaway, corrected v1 scorer explanation, final-answer validator diagram, and project layout. CLI LLM calls returned `RUNTIME_ERROR` in this environment; deterministic repository output supplied the example values. Next: Max review and commit.
- 2026-12-14 — Block 6 revised: replaced the Gradio design with D14's FastAPI single-page Render demo, added `/health` and `/api/ask`, hashed session/IP quotas (200 daily / 10 per identifier), fake-agent API tests, and Render build/start instructions. No deployment performed. Next: Max review and deploy manually.
- 2026-12-14 — Block 6 hardening: quotas now use HMAC-SHA256 of the first forwarded IP with required production salt, ignoring client session headers; runtime errors are logged server-side and returned generically; API traces arrive through runner callbacks instead of reading the shared JSONL file. Added forwarded-IP and secret-leak tests. Next: Max review and deploy manually.
- 2026-12-14 — Block 6 proxy fix: select the rightmost trusted `X-Forwarded-For` entry using configurable `TRUSTED_PROXY_HOPS=1`, so client-supplied fake first entries cannot bypass limits. Added separate-real-IP and hop-selection tests, and normalized workflow refusals to stable codes such as `PREDICTION_NOT_SUPPORTED`. Next: Max review and deploy manually.
- 2026-12-14 — Block 7 UI redesign: moved the page to `static/index.html`, added code-owned `steps`, refusal messages, and `remaining_today` API fields, plus success/no-data/prediction/message-table tests. Local Uvicorn smoke check served `/` and `/health`; pytest and Ruff are green. Not merged.
- 2026-12-14 — Block 7 review fixes: made `remaining_today` visitor-specific, selected the last tool call for steps, added code-owned success/refusal detail and formatted answer lines/times, moved the mode toggle to the footer, removed the incomplete nearest-earlier branch, and added regression tests. Pytest and Ruff are green. Not merged.
- 2026-12-14 — Block 7b live-test fixes: created `block-7b-fixes`, added temporary privacy-preserving proxy diagnostics, normalized all code-owned times and USDT caveat copy, and matched the orange refusal-card hierarchy. Pytest and Ruff are green. Not merged.
- 2026-12-14 — Block 7b review fixes: enabled INFO logging for temporary proxy diagnostics including the client-host HMAC prefix, added caplog coverage, and replaced page `innerHTML` use with DOM `textContent` rendering plus an XSS regression test. Pytest and Ruff are green. Not merged.
- 2026-12-14 — Block 7c: created `block-7c-client-ip`, made the configurable Cloudflare client-IP header win over True-Client-IP, trusted XFF, and local client fallback, extended temporary HMAC-only diagnostics, and added precedence/fallback tests. Updated README and `.env.example`; pytest and Ruff are green. Not merged.
- 2026-12-14 — Block 7d cleanup: removed temporary proxy-diagnostics logging and its test. Live Render test confirmed `CF-Connecting-IP` works: fake XFF and True-Client-IP count toward the real visitor, fake CF-Connecting-IP is blocked by Cloudflare (403), and the 11th request returns `RATE_LIMITED`. Added the README rate-limiting note; pytest and Ruff are green. Not merged.
- 2026-12-15 — Block 7d: CF-Connecting-IP client IP verified live; diagnostics removed (PR #10). Block 7e: README links to live demo + portfolio case study; `src/` was checked and left in place because it contains `src/fx_pricing_agent`. GitHub About remains open.
