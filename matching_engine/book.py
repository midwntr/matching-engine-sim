from __future__ import annotations

import heapq
from dataclasses import dataclass

from .orders import Order, Side


@dataclass
class _Resting:
    sort_price: int
    sequence: int
    order: Order

    def __lt__(self, other: "_Resting") -> bool:
        return (self.sort_price, self.sequence) < (other.sort_price, other.sequence)


class OrderBook:
    """Price-time priority book for one symbol.

    Bids sort by descending price, asks by ascending price, and ties break on
    arrival sequence, so the best order is always first. A partially filled
    maker keeps its original sequence and therefore its priority.
    """

    def __init__(self, symbol: str):
        self.symbol = symbol
        self._bids: list[_Resting] = []
        self._asks: list[_Resting] = []
        self._orders: dict[str, Order] = {}
        self._sequences: dict[str, int] = {}
        self._sequence = 0

    def __len__(self) -> int:
        return len(self._orders)

    def next_sequence(self) -> int:
        self._sequence += 1
        return self._sequence

    def set_sequence(self, sequence: int) -> None:
        self._sequence = max(self._sequence, sequence)

    def sequence_of(self, order_id: str) -> int | None:
        return self._sequences.get(order_id)

    def add(self, order: Order, sequence: int | None = None) -> None:
        if sequence is None:
            sequence = self.next_sequence()
        self.set_sequence(sequence)
        self._orders[order.order_id] = order
        self._sequences[order.order_id] = sequence
        if order.side is Side.BUY:
            heapq.heappush(self._bids, _Resting(-order.price, sequence, order))
        else:
            heapq.heappush(self._asks, _Resting(order.price, sequence, order))

    def _peek(self, heap: list[_Resting]) -> _Resting | None:
        while heap and heap[0].order.order_id not in self._orders:
            heapq.heappop(heap)
        return heap[0] if heap else None

    def best_bid(self) -> Order | None:
        entry = self._peek(self._bids)
        return entry.order if entry else None

    def best_ask(self) -> Order | None:
        entry = self._peek(self._asks)
        return entry.order if entry else None

    def pop_best(self, side: Side) -> tuple[Order, int] | None:
        heap = self._bids if side is Side.BUY else self._asks
        entry = self._peek(heap)
        if entry is None:
            return None
        heapq.heappop(heap)
        return entry.order, entry.sequence

    def get(self, order_id: str) -> Order | None:
        return self._orders.get(order_id)

    def remove(self, order_id: str) -> Order | None:
        self._sequences.pop(order_id, None)
        return self._orders.pop(order_id, None)

    def is_crossed(self) -> bool:
        bid = self.best_bid()
        ask = self.best_ask()
        return bid is not None and ask is not None and bid.price >= ask.price

    def depth(self, side: Side, levels: int = 10) -> list[tuple[int, int]]:
        heap = self._bids if side is Side.BUY else self._asks
        aggregated: dict[int, int] = {}
        for entry in sorted(heap):
            order = entry.order
            if order.order_id not in self._orders:
                continue
            aggregated[order.price] = aggregated.get(order.price, 0) + order.remaining
        prices = sorted(aggregated, reverse=(side is Side.BUY))
        return [(price, aggregated[price]) for price in prices[:levels]]

    def snapshot(self, levels: int = 10) -> dict:
        return {
            "symbol": self.symbol,
            "bids": self.depth(Side.BUY, levels),
            "asks": self.depth(Side.SELL, levels),
            "open_orders": len(self._orders),
        }

    def to_state(self) -> dict:
        return {
            "symbol": self.symbol,
            "sequence": self._sequence,
            "orders": [
                {
                    "order_id": order.order_id,
                    "side": order.side.value,
                    "order_type": order.order_type.value,
                    "quantity": order.quantity,
                    "price": order.price,
                    "filled": order.filled,
                    "sequence": self._sequences[order.order_id],
                }
                for order in sorted(self._orders.values(), key=lambda item: item.order_id)
            ],
        }
