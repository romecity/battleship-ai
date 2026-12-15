# Verification and Test Outputs

CS664 Final Project — Battleship AI
Jerome Mack

This document records the tests and verification runs that confirm the project
works as intended. Raw captured outputs are in the `results/` folder.

## 1. Benchmark: strategy comparison (1000 games each)

Every strategy was run on the same 1000 random board layouts (seeds 5049 to
6048) so the comparison is fair. Lower mean shots is better.

| Strategy | Mean | Median | Min | Max | Std |
|----------|------|--------|-----|-----|-----|
| Random | 95.18 | 97.0 | 69 | 100 | 4.86 |
| Hunt/Target | 51.39 | 53.0 | 21 | 68 | 8.66 |
| Probability | 45.99 | 45.0 | 25 | 70 | 9.02 |

Interpretation:
- Random needs almost the whole board (100 cells) because it has no strategy.
- Hunt/Target nearly halves that by chasing adjacent cells after a hit.
- Probability targeting is the best, about 2x more efficient than Random and
  a further ~5.4 shots better than Hunt/Target on average.

Ordering invariant (Probability < Hunt/Target < Random) holds.
Raw output: `results/benchmark_1000.txt`
Plots: `benchmark/plots/mean_shots_bar.png`, `benchmark/plots/shots_histogram.png`

> Note on single-game variance: the AIs break ties with an unseeded RNG, so a
> single game is noisy (one game can favor either strategy). The 1000-game mean
> is the meaningful measure, and there the ordering is stable and clear.

## 2. Unit and integration tests

`pytest tests/` — **34 passed**. Coverage:
- `test_engine.py` — board, ship placement, firing, hit/miss/sunk logic,
  all-different placement, seeded-layout reproducibility (pins the seed-5049
  fleet so the engine's RNG draw order can never silently change).
- `test_session.py` — session eviction by capacity and idle time, high-entropy
  unique IDs, per-session locks.
- `test_salvo_completion.py` — full Salvo games run to completion for all three
  AIs and across 20 seeds, asserting the shot quota never exceeds the number of
  legal targets (no late-game stall).

Raw output: `results/test_results.txt`

## 3. Smoke test (all three AIs finish a game)

`python -m tests.smoke_test` — each AI plays a full solitaire game to
completion. Raw output: `results/smoke_test.txt`

## 4. Salvo completion

`python -m tests.test_salvo_completion` — Salvo games finish for all three AIs.
Raw output: `results/salvo_completion.txt`

## 5. HTTP / API integration

`python tests/run_http_check.py` starts the server in-process and verifies:
- `GET /health` returns `{status: ok}`
- `POST /api/new` returns a game id
- placement, confirm, fire, salvo, heatmap, and spectator flows return valid JSON
- invalid game id returns 404 (not a crash)
- out-of-range / negative / non-integer coordinates return 422
- Classic and Salvo modes stay distinct (cross-mode calls return 400)
- an AI-vs-AI spectator game can be stepped to a winner

Result: ALL HTTP CHECKS PASSED, with no server process left running.

## How to reproduce

From the project root (with the virtual environment active):

```
python -m benchmark.compare_strategies --games 1000
python -m pytest tests/
python -m tests.smoke_test
python -m tests.test_salvo_completion
python tests/run_http_check.py
```
