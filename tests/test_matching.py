from __future__ import annotations

import unittest

from matching_engine import MatchingEngine, OrderStatus, Side


class FifoMatchingTests(unittest.TestCase):
    def test_price_time_priority(self) -> None:
        engine = MatchingEngine()
        engine.submit("b1", "SYN", "buy", "limit", 5, 100)
        engine.submit("b2", "SYN", "buy", "limit", 5, 101)
        engine.submit("b3", "SYN", "buy", "limit", 5, 100)
        result = engine.submit("s1", "SYN", "sell", "limit", 12, 100)
        self.assertEqual(
            [t.maker_order_id for t in result.trades], ["b2", "b1", "b3"]
        )
        self.assertEqual([t.price for t in result.trades], [101, 100, 100])
        self.assertEqual(result.status, OrderStatus.FILLED)

    def test_same_price_same_time_is_fifo(self) -> None:
        engine = MatchingEngine()
        engine.submit("b1", "SYN", "buy", "limit", 3, 50)
        engine.submit("b2", "SYN", "buy", "limit", 3, 50)
        result = engine.submit("s1", "SYN", "sell", "limit", 4, 50)
        self.assertEqual([t.maker_order_id for t in result.trades], ["b1", "b2"])
        self.assertEqual([t.quantity for t in result.trades], [3, 1])

    def test_limit_does_not_cross(self) -> None:
        engine = MatchingEngine()
        engine.submit("a1", "SYN", "sell", "limit", 5, 105)
        result = engine.submit("b1", "SYN", "buy", "limit", 5, 104)
        self.assertEqual(result.trades, [])
        self.assertEqual(result.status, OrderStatus.NEW)
        self.assertFalse(engine.book("SYN").is_crossed())


class PartialFillTests(unittest.TestCase):
    def test_taker_partial_then_rest(self) -> None:
        engine = MatchingEngine()
        engine.submit("a1", "SYN", "sell", "limit", 4, 100)
        result = engine.submit("b1", "SYN", "buy", "limit", 10, 100)
        self.assertEqual(result.filled, 4)
        self.assertEqual(result.remaining, 6)
        self.assertEqual(result.status, OrderStatus.PARTIALLY_FILLED)
        self.assertEqual(engine.book("SYN").best_bid().remaining, 6)

    def test_maker_partial_keeps_priority(self) -> None:
        engine = MatchingEngine()
        engine.submit("a1", "SYN", "sell", "limit", 10, 100)
        engine.submit("a2", "SYN", "sell", "limit", 10, 100)
        engine.submit("b1", "SYN", "buy", "limit", 4, 100)
        result = engine.submit("b2", "SYN", "buy", "limit", 8, 100)
        self.assertEqual([t.maker_order_id for t in result.trades], ["a1", "a2"])
        self.assertEqual([t.quantity for t in result.trades], [6, 2])
        self.assertEqual(engine.book("SYN").best_ask().order_id, "a2")

    def test_market_order_sweeps_then_cancels(self) -> None:
        engine = MatchingEngine()
        engine.submit("a1", "SYN", "sell", "limit", 3, 100)
        engine.submit("a2", "SYN", "sell", "limit", 3, 101)
        result = engine.submit("m1", "SYN", "buy", "market", 10)
        self.assertEqual(result.filled, 6)
        self.assertEqual(result.status, OrderStatus.PARTIALLY_FILLED)
        self.assertIsNone(engine.book("SYN").best_bid())


class CancellationTests(unittest.TestCase):
    def test_cancel_removes_order(self) -> None:
        engine = MatchingEngine()
        engine.submit("b1", "SYN", "buy", "limit", 5, 100)
        self.assertTrue(engine.cancel("SYN", "b1"))
        self.assertIsNone(engine.book("SYN").best_bid())
        self.assertEqual(len(engine.book("SYN")), 0)

    def test_cancel_unknown_order_rejected(self) -> None:
        engine = MatchingEngine()
        self.assertFalse(engine.cancel("SYN", "missing"))

    def test_cancel_does_not_affect_other_orders(self) -> None:
        engine = MatchingEngine()
        engine.submit("b1", "SYN", "buy", "limit", 5, 100)
        engine.submit("b2", "SYN", "buy", "limit", 5, 99)
        engine.cancel("SYN", "b1")
        self.assertEqual(engine.book("SYN").best_bid().order_id, "b2")


class ValidationTests(unittest.TestCase):
    def test_invalid_orders_are_rejected(self) -> None:
        engine = MatchingEngine()
        cases = [
            dict(order_id="", symbol="SYN", side="buy", order_type="limit", quantity=1, price=10),
            dict(order_id="x1", symbol="SYN", side="hold", order_type="limit", quantity=1, price=10),
            dict(order_id="x2", symbol="SYN", side="buy", order_type="stop", quantity=1, price=10),
            dict(order_id="x3", symbol="SYN", side="buy", order_type="limit", quantity=0, price=10),
            dict(order_id="x4", symbol="SYN", side="buy", order_type="limit", quantity=1, price=0),
            dict(order_id="x5", symbol="SYN", side="buy", order_type="market", quantity=1, price=10),
        ]
        for case in cases:
            with self.subTest(case=case):
                result = engine.submit(**case)
                self.assertEqual(result.status, OrderStatus.REJECTED)
                self.assertIsNotNone(result.error)

    def test_duplicate_resting_order_id_rejected(self) -> None:
        engine = MatchingEngine()
        engine.submit("b1", "SYN", "buy", "limit", 5, 100)
        result = engine.submit("b1", "SYN", "buy", "limit", 5, 99)
        self.assertEqual(result.error.code, "duplicate_order_id")
        self.assertEqual(len(engine.book("SYN")), 1)

    def test_symbols_are_isolated(self) -> None:
        engine = MatchingEngine()
        engine.submit("b1", "AAA", "buy", "limit", 5, 100)
        engine.submit("s1", "BBB", "sell", "limit", 5, 100)
        self.assertIsNone(engine.book("AAA").best_ask())
        self.assertIsNone(engine.book("BBB").best_bid())
        self.assertEqual(engine.trades, [])


class SideEnumTests(unittest.TestCase):
    def test_side_values(self) -> None:
        self.assertEqual(Side.BUY.value, "buy")
        self.assertEqual(Side.SELL.value, "sell")


if __name__ == "__main__":
    unittest.main()
