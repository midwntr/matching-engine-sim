from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .engine import MatchingEngine, replay
from .events import JsonlEventLog
from .generator import SyntheticOrderGenerator


def _engine_with_log(path: Path) -> tuple[MatchingEngine, JsonlEventLog]:
    log = JsonlEventLog(path)
    engine = MatchingEngine(event_sink=log.append)
    return engine, log


def cmd_simulate(args: argparse.Namespace) -> int:
    engine, log = _engine_with_log(Path(args.log))
    generator = SyntheticOrderGenerator(symbol=args.symbol, seed=args.seed)
    for order in generator.take(args.orders):
        engine.submit(**order.as_kwargs())
    summary = {
        "orders": args.orders,
        "trades": len(engine.trades),
        "events": len(log.events()),
        "book": engine.snapshot(args.symbol),
        "log": args.log,
    }
    print(json.dumps(summary, indent=2))
    return 0


def cmd_replay(args: argparse.Namespace) -> int:
    events = JsonlEventLog(Path(args.log)).events()
    engine = replay(events)
    print(json.dumps({"events": len(events), "trades": len(engine.trades), "state": engine.state()}, indent=2))
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    try:
        import uvicorn
    except ImportError:
        print("uvicorn and fastapi are optional; install them from requirements.txt", file=sys.stderr)
        return 1
    from .api import create_app

    uvicorn.run(create_app(args.log), host=args.host, port=args.port)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="matching_engine", description="Simulated limit order book")
    sub = parser.add_subparsers(dest="command", required=True)

    simulate = sub.add_parser("simulate", help="run synthetic orders through the engine")
    simulate.add_argument("--orders", type=int, default=1000)
    simulate.add_argument("--symbol", default="SYN")
    simulate.add_argument("--seed", type=int, default=7)
    simulate.add_argument("--log", default="data/events.jsonl")
    simulate.set_defaults(func=cmd_simulate)

    replay_cmd = sub.add_parser("replay", help="rebuild state from a JSONL event log")
    replay_cmd.add_argument("--log", default="data/events.jsonl")
    replay_cmd.set_defaults(func=cmd_replay)

    serve = sub.add_parser("serve", help="serve the optional FastAPI + WebSocket API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--log", default=None)
    serve.set_defaults(func=cmd_serve)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
