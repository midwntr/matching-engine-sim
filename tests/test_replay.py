from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from matching_engine import JsonlEventLog, MatchingEngine, SyntheticOrderGenerator, replay


class ReplayTests(unittest.TestCase):
    def test_replay_reproduces_identical_state(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            log = JsonlEventLog(Path(directory) / "events.jsonl")
            engine = MatchingEngine(event_sink=log.append)
            for order in SyntheticOrderGenerator(seed=11).take(1500):
                engine.submit(**order.as_kwargs())
            events = log.events()
            replayed = replay(events)
            self.assertEqual(replayed.state_digest(), engine.state_digest())
            self.assertEqual(replayed.trades, engine.trades)

    def test_event_sequence_is_ordered_and_contiguous(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            log = JsonlEventLog(Path(directory) / "events.jsonl")
            engine = MatchingEngine(event_sink=log.append)
            for order in SyntheticOrderGenerator(seed=2).take(200):
                engine.submit(**order.as_kwargs())
            sequences = [event["seq"] for event in log.events()]
            self.assertEqual(sequences, list(range(1, len(sequences) + 1)))

    def test_jsonl_round_trip_is_stable(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "events.jsonl"
            log = JsonlEventLog(path)
            engine = MatchingEngine(event_sink=log.append)
            engine.submit("b1", "SYN", "buy", "limit", 5, 100)
            engine.submit("s1", "SYN", "sell", "limit", 5, 100)
            first = log.events()
            self.assertEqual(replay(first).state_digest(), engine.state_digest())
            self.assertEqual(JsonlEventLog(path).events(), first)

    def test_empty_log_replays_to_empty_engine(self) -> None:
        replayed = replay([])
        self.assertEqual(replayed.trades, [])
        self.assertEqual(replayed.books, {})


if __name__ == "__main__":
    unittest.main()
