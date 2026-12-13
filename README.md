# matching-engine-sim

A simulated limit order book and matching engine with price-time priority, JSONL event storage and replay, and an optional WebSocket API. It is a learning and testing tool: there is no brokerage integration and no real money.

## Problem

Matching engines are the core of every exchange, and their correctness properties (FIFO priority, no crossed book, quantity conservation) are easy to state but easy to break. This project makes them explicit, testable, and replayable.

## Why

- **Deterministic core:** integer ticks and lots, no floating point, no hidden state.
- **Event-sourced:** every state change is an ordered JSONL event, so a log can rebuild identical state.
- **Single-writer per symbol:** one matching loop per book keeps ordering simple.
- **Measurable:** matching latency and throughput are benchmarked separately from API latency.

## Architecture

```text
        submit / cancel
              |
              v
     MatchingEngine (single writer)
              |
      +-------+--------+
      |                |
      v                v
  OrderBook        ordered events (seq)
  price-time           |
  priority heaps       +--> JSONL event log (append)
      |                |
      v                +--> WebSocket hub (optional)
   trades                  |
                           v
                      static UI (optional)

  replay(events.jsonl) --> MatchingEngine (identical state)
```

- `matching_engine/book.py`: per-symbol book with two heaps; bids descend, asks ascend, ties break on arrival sequence.
- `matching_engine/engine.py`: matching loop, partial fills, market orders, cancellation, validation, event emission, `replay`.
- `matching_engine/events.py`: append-only JSONL log.
- `matching_engine/generator.py`: deterministic synthetic order flow (labeled synthetic).
- `matching_engine/api.py`: optional FastAPI + WebSocket surface and static UI.
- `matching_engine/cli.py`: `simulate`, `replay`, `serve`.

## Quickstart

No third-party packages are required for the core and tests.

```bash
python3 -m unittest discover -s tests -v
python3 evals/run_evals.py
python3 -m matching_engine.cli simulate --orders 2000 --log data/events.jsonl
python3 -m matching_engine.cli replay --log data/events.jsonl
```

Optional WebSocket API and UI:

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python3 -m matching_engine.cli serve --port 8000 --log data/events.jsonl
# open http://127.0.0.1:8000/
```

## Results

Synthetic benchmark data, measured at run time on the current machine. Your numbers will differ; regenerate them with `python3 evals/run_evals.py`.

```text
evals: 10 cases, 10 passed (100%)

matching (20,000 synthetic orders, engine only):
  trades:            16,514
  throughput:        ~115,000 orders/sec
  matching latency:  p50 6.7us  p95 17.7us  p99 32.9us

API (2,000 HTTP order submissions, FastAPI TestClient):
  throughput:        ~253 requests/sec
  API latency:       p50 3.7ms  p95 5.1ms  p99 6.2ms
```

Matching latency and API latency are reported separately on purpose. The API number includes HTTP routing, JSON parsing and serialization, and the synchronous test client, so it is two to three orders of magnitude slower than matching itself.

The eval gate fails the build if any behavioral case regresses or matching throughput drops below the configured floor.

## Tests

`unittest` (stdlib) covers:

- deterministic FIFO matching by price then time
- partial fills for taker and maker (maker keeps priority)
- market order sweep and cancellation of the remainder
- cancellation of resting and unknown orders
- invalid orders: side, type, quantity, price, duplicate id, market with price
- property tests: quantity conservation, no crossed book after matching, no overfill
- replay produces identical state and stable JSONL round trips
- optional API tests (skipped when FastAPI is not installed)

## Design decisions

- **Heaps with lazy deletion:** a partially filled maker keeps its sequence, so it keeps priority.
- **Taker pays maker price:** a trade executes at the resting maker's price.
- **Market orders never rest:** any unfilled remainder is cancelled.
- **Replay from events, not snapshots:** fewer states to keep consistent; the log is the source of truth.
- **Optional API:** FastAPI is isolated in `api.py`, so the core stays dependency-free.

## Limitations and next steps

- Single process, single writer; no network ordering between symbols beyond the global event sequence.
- No stop orders, icebergs, self-trade prevention, or auction uncross.
- No snapshot/compaction, so replay time grows with log size.
- API benchmarks use the synchronous test client, not a real socket; add load testing against uvicorn.
- Not a compliance or risk system; no pre-trade risk checks.

## License

MIT
