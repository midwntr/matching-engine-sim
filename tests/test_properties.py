from __future__ import annotations

import unittest
from collections import Counter

from matching_engine import MatchingEngine, SyntheticOrderGenerator


def run_flow(seed: int, count: int) -> MatchingEngine:
    engine = MatchingEngine()
    generator = SyntheticOrderGenerator(seed=seed)
    for order in generator.take(count):
        engine.submit(**order.as_kwargs())
    return engine


class PropertyTests(unittest.TestCase):
    """Randomized invariants over deterministic synthetic flows."""

    def test_quantity_conservation(self) -> None:
        for seed in range(5):
            with self.subTest(seed=seed):
                engine = run_flow(seed, 800)
                submitted: dict[str, int] = {}
                generator = SyntheticOrderGenerator(seed=seed)
                for order in generator.take(800):
                    submitted[order.order_id] = order.quantity
                traded: Counter[str] = Counter()
                for trade in engine.trades:
                    traded[trade.maker_order_id] += trade.quantity
                    traded[trade.taker_order_id] += trade.quantity
                resting: dict[str, int] = {}
                for book in engine.books.values():
                    for order in book.to_state()["orders"]:
                        resting[order["order_id"]] = order["quantity"] - order["filled"]
                self.assertGreater(sum(traded.values()), 0)
                for order_id, quantity in submitted.items():
                    maker_fills = traded[order_id]
                    leftover = resting.get(order_id, 0)
                    if leftover > 0:
                        self.assertEqual(maker_fills + leftover, quantity)
                    else:
                        self.assertLessEqual(maker_fills, quantity)

    def test_no_crossed_book_after_matching(self) -> None:
        for seed in range(5):
            with self.subTest(seed=seed):
                engine = run_flow(seed, 800)
                for symbol, book in engine.books.items():
                    self.assertFalse(book.is_crossed(), f"{symbol} crossed after seed {seed}")

    def test_each_order_never_overfills(self) -> None:
        engine = run_flow(3, 600)
        filled: Counter[str] = Counter()
        for trade in engine.trades:
            filled[trade.maker_order_id] += trade.quantity
        for order in engine.books["SYN"].to_state()["orders"]:
            self.assertLessEqual(order["filled"], order["quantity"])


if __name__ == "__main__":
    unittest.main()
