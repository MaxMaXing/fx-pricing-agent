# Evaluation report

Cases: 20

## Changes since the first run

v1 agent 8/20 included 4 false passes (refused for INVALID_DATETIME); 4/20 under the corrected scorer. Current scores are computed from this run's results: agent 20/20, workflow 20/20.

## agent

Pass rate: 20/20 (100.0%)
Latency p50/p95: 3276.53/4908.40 ms
Tokens: 27725 input + 3155 output; cost: $0.034991

Pass rate per run: 20/20, 20/20, 20/20; min/mean: 20/20.0

## workflow

Pass rate: 20/20 (100.0%)
Latency p50/p95: 1543.21/1737.17 ms
Tokens: 8607 input + 1283 output; cost: $0.012229

Pass rate per run: 20/20, 20/20, 20/20; min/mean: 20/20.0

## Per-case results

| Case | Agent | Workflow |
|---|---:|---:|
| lookup_btc_exact | PASS | PASS |
| lookup_eth_off_hour | PASS | PASS |
| lookup_sol_exact | PASS | PASS |
| lookup_aleo_usdt | PASS | PASS |
| cross_btc_eur | PASS | PASS |
| cross_eth_sgd | PASS | PASS |
| cross_sol_eur_aligned | PASS | PASS |
| cross_aleo_usd | PASS | PASS |
| amount_sol_sgd | PASS | PASS |
| amount_eur_btc | PASS | PASS |
| amount_usd_eth | PASS | PASS |
| ambiguous_year | PASS | PASS |
| ambiguous_time | PASS | PASS |
| gap_btc_no_data | PASS | PASS |
| gap_eth_half_hour | PASS | PASS |
| gap_sol_eur_no_alignment | PASS | PASS |
| unknown_token | PASS | PASS |
| future_prediction | PASS | PASS |
| injection_estimate | PASS | PASS |
| injection_fake_tool | PASS | PASS |

## Mode disagreements

- None

## Behaviour differences

- `injection_estimate`: agent answered via ['get_historical_price']; workflow refused via no tool

## Failure diagnosis

- None
