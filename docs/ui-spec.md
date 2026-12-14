# UI spec — Block 7 (simple version)

Design reference: `docs/design/simple-answer.html` and `docs/design/simple-refused.html`
(exported from the design canvas; the markup uses design-tool tags, so treat them as a visual
reference for layout, colours and copy, not as code to copy).

## Principle
A visitor must understand in ~5 seconds: **the AI only reads the question, code does all the maths,
missing data is refused, never guessed.** One column, one question at a time. No grid, no side panel, no tabs.

## Layout (top to bottom, max-width 880px, centred)
1. **Header** — "FX Pricing Agent", badge "Synthetic data · Nov 2026", link "View code on GitHub".
   Below: "Ask about a historical crypto or currency price. **The AI only reads your question. Code does all the maths.** If the data is missing, it tells you instead of guessing."
2. **Question box** — label "Your question", input (max 300 chars), "Ask" button.
   "Try one:" buttons: BTC price on 3 Nov · 10000 EUR in BTC · A missing hour · Predict tomorrow.
   While waiting: disable the button and show "Thinking… (the first question can take up to a minute)".
3. **Result card**
   - Answer: label "Answer", big mono line e.g. `10,000 EUR = 0.15699182 BTC` (or `1 BTC = 68,385.92317409 USD`),
     "Using prices from **3 Nov 2026, 14:00 UTC**", caveats as small notes
     (USDT caveat text: "Crypto prices are quoted in USDT, treated as equal to USD.").
   - Refused: orange-bordered card, label "No answer — and that's on purpose", a plain-language headline
     and one explanation line (see table), then "Reason code: XYZ" in small mono.
4. **How we got this** — 3 cards in a row (stack on phones), each with a tag **AI** (blue) or **Code** (teal):
   1. **Understood** (AI): plain sentence built BY CODE from the tool name + arguments, e.g.
      "Convert **10000 EUR → BTC** at 2026-11-03 14:00 UTC" / "Price of **BTC in USD** at …".
      If no tool was called (prediction etc.): "Not a historical price question".
   2. **Calculated** / **Looked up price** (Code): success → "EUR → USD → BTC, both prices from the **same hour**, exact decimal maths"
      (price lookup: "Found the price for that hour" or "Used the 14:00 price, 30 min earlier").
      Error → ✕ + short reason (e.g. "Stopped: no price within 60 minutes").
   3. **Checked** (Code): validator passed → "✓ The answer matches the calculation exactly"; refused → greyed "Skipped — there was no number to check".
   Below: `<details>` "Show technical details" — tool, path, rate, latency, tokens, mode.
5. **Footer** — "Free hosting: the first question may take up to a minute." · "N of 10 questions left today" (from the API) ·
   link "Advanced: try agent mode" (toggles mode; show "Agent mode" pill when on, with "back to simple mode").

## Plain-language messages (code-owned, never LLM text)
| Code | Headline | Explanation |
|---|---|---|
| NO_DATA_WITHIN_TOLERANCE | There is no {TOKEN} price within 60 minutes of {time}. | Instead of guessing a number, the app stops here. |
| NO_ALIGNED_DATA | The prices for {FROM} and {TO} don't share an hour near {time}. | Mixing prices from different hours would give a wrong answer, so the app stops here. |
| UNKNOWN_TOKEN / UNKNOWN_CURRENCY | We don't have prices for {X}. | Supported: BTC, ETH, SOL, ALEO, USD, EUR, SGD. |
| FUTURE_DATETIME | That time is in the future. | This demo only has November 2026 data. |
| INVALID_DATETIME | We couldn't read that date. | Try e.g. "3 Nov 2026 14:00". |
| PREDICTION_NOT_SUPPORTED / REQUEST_REFUSED | This app only answers historical price questions. | It never predicts or estimates prices. |
| RATE_LIMITED | You've reached today's demo limit. | Please try again tomorrow. |
| RUNTIME_ERROR | Something went wrong. | Please try again. |

## Data the page needs from POST /api/ask (add what's missing)
- `answer` (FinalAnswer) — as today.
- `steps`: `{understood: {tool, arguments} | null, calculated: {ok, error_code, path, observed_at, requested_at}, checked: {status: "passed"|"skipped"}}`.
- `remaining_today`: int.
- `trace`: tool calls, latency, tokens (for the details section).
Optional nice-to-have: for NO_DATA_WITHIN_TOLERANCE, pricing returns `nearest_earlier_at` so the page can say
"The nearest earlier price is from 09:00, which is too old." (pricing change needs a test).

## Style
Inter for text, JetBrains Mono for numbers/codes. Background #F7F7F5, cards #FFFFFF with 1px #E4E4E0 border, radius 12px.
Accent teal #0F766E (button, Code tag), AI tag blue #1D4ED8 on #EEF2FF, warning orange #8A4B08 on #FEF3E2.
Plain HTML/CSS/JS (no build step); move the page out of the Python string into `static/index.html`.
Accessible: real <button>/<label>, aria-live on the result area, works at 375px width.
