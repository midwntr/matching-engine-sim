from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from matching_engine import (  # noqa: E402
    JsonlEventLog,
    MatchingEngine,
    SyntheticOrderGenerator,
    replay,
)


def eval_cases() -> list[dict]:
    """Deterministic behavioral checks with expected outcomes."""
    cases: list[dict] = []

    def case(name: str, expected, actual) -> None:
        cases.append({"name": name, "expected": expected, "actual": actual, "passed": expected == actual})

    engine = MatchingEngine()
    engine.submit("b1", "SYN", "buy", "limit", 5, 100)
    engine.submit("b2", "SYN", "buy", "limit", 5, 100)
    result = engine.submit("s1", "SYN", "sell", "limit", 12, 100)
    case("fifo_maker_order", ["b1", "b2"], [t.maker_order_id for t in result.trades])
    case("fifo_fill_sizes", [5, 5], [t.quantity for t in result.trades])
    case("partial_remainder", 2, result.remaining)

    engine = MatchingEngine()
    engine.submit("a1", "SYN", "sell", "limit", 4, 101)
    result = engine.submit("m1", "SYN", "buy", "market", 10)
    case("market_fills_available", 4, result.filled)
    case("market_unfilled_cancelled", True, engine.book("SYN").best_bid() is None)

    engine = MatchingEngine()
    engine.submit("b1", "SYN", "buy", "limit", 5, 100)
    case("cancel_known", True, engine.cancel("SYN", "b1"))
    case("cancel_unknown", False, engine.cancel("SYN", "b1"))
    case("invalid_quantity", "invalid_quantity", engine.submit("x", "SYN", "buy", "limit", 0, 10).error.code)

    generator = SyntheticOrderGenerator(seed=11)
    engine = MatchingEngine()
    for order in generator.take(1500):
        engine.submit(**order.as_kwargs())
    import tempfile

    with tempfile.TemporaryDirectory() as directory:
        log = JsonlEventLog(Path(directory) / "events.jsonl")
        logged = MatchingEngine(event_sink=log.append)
        for order in SyntheticOrderGenerator(seed=11).take(1500):
            logged.submit(**order.as_kwargs())
        case("replay_identical", True, replay(log.events()).state_digest() == logged.state_digest())
    case("no_crossed_book", False, engine.book("SYN").is_crossed())
    return cases


def _percentiles(samples: list[float]) -> dict[str, float]:
    ordered = sorted(samples)
    if not ordered:
        return {"p50": 0.0, "p95": 0.0, "p99": 0.0}

    def pick(fraction: float) -> float:
        index = min(len(ordered) - 1, int(round(fraction * (len(ordered) - 1))))
        return ordered[index]

    return {"p50": pick(0.50), "p95": pick(0.95), "p99": pick(0.99)}


def benchmark_matching(orders: int, seed: int) -> dict:
    """Core matching throughput and per-order latency (engine only, no API)."""
    generator = SyntheticOrderGenerator(seed=seed)
    flow = generator.take(orders)
    engine = MatchingEngine()
    latencies: list[float] = []
    start = time.perf_counter()
    for order in flow:
        order_start = time.perf_counter()
        engine.submit(**order.as_kwargs())
        latencies.append((time.perf_counter() - order_start) * 1_000_000)
    elapsed = time.perf_counter() - start
    return {
        "orders": orders,
        "trades": len(engine.trades),
        "elapsed_seconds": round(elapsed, 4),
        "orders_per_second": round(orders / elapsed, 1) if elapsed else 0.0,
        "matching_latency_us": {k: round(v, 2) for k, v in _percentiles(latencies).items()},
    }


def benchmark_api(requests: int) -> dict | None:
    """HTTP request latency through the optional FastAPI app, measured separately."""
    try:
        from fastapi.testclient import TestClient

        from matching_engine.api import create_app
    except ImportError:
        return None
    client = TestClient(create_app())
    latencies: list[float] = []
    start = time.perf_counter()
    for index in range(requests):
        payload = {
            "order_id": f"api-{index}",
            "symbol": "SYN",
            "side": "buy" if index % 2 else "sell",
            "order_type": "limit",
            "quantity": 1,
            "price": 10000 + (index % 5),
        }
        request_start = time.perf_counter()
        client.post("/orders", json=payload)
        latencies.append((time.perf_counter() - request_start) * 1_000_000)
    elapsed = time.perf_counter() - start
    return {
        "requests": requests,
        "elapsed_seconds": round(elapsed, 4),
        "requests_per_second": round(requests / elapsed, 1) if elapsed else 0.0,
        "api_latency_us": {k: round(v, 2) for k, v in _percentiles(latencies).items()},
        "note": "includes HTTP routing and JSON serialization; not comparable to matching latency",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run matching-engine eval suite and benchmarks")
    parser.add_argument("--orders", type=int, default=20_000)
    parser.add_argument("--api-requests", type=int, default=2_000)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--min-pass-rate", type=float, default=1.0)
    parser.add_argument("--min-orders-per-second", type=float, default=1_000.0)
    args = parser.parse_args()

    cases = eval_cases()
    passed = sum(1 for item in cases if item["passed"])
    matching = benchmark_matching(args.orders, args.seed)
    api = benchmark_api(args.api_requests)

    report = {
        "label": "synthetic benchmark data, measured on the current machine at run time",
        "evals": {
            "cases": len(cases),
            "passed": passed,
            "pass_rate": round(passed / len(cases), 4) if cases else 0.0,
            "failures": [item["name"] for item in cases if not item["passed"]],
        },
        "matching_benchmark": matching,
        "api_benchmark": api,
    }
    print(json.dumps(report, indent=2))

    failed = (
        report["evals"]["pass_rate"] < args.min_pass_rate
        or matching["orders_per_second"] < args.min_orders_per_second
    )
    if failed:
        print("eval gate failed", file=sys.stderr)
        return 1
    print("eval gate passed", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
