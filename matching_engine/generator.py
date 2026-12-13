from __future__ import annotations

import random
from dataclasses import dataclass


@dataclass(frozen=True)
class SyntheticOrder:
    order_id: str
    symbol: str
    side: str
    order_type: str
    quantity: int
    price: int | None

    def as_kwargs(self) -> dict:
        return {
            "order_id": self.order_id,
            "symbol": self.symbol,
            "side": self.side,
            "order_type": self.order_type,
            "quantity": self.quantity,
            "price": self.price,
        }


class SyntheticOrderGenerator:
    """Deterministic synthetic order flow.

    Orders walk around a reference price so the book stays liquid. All data
    is synthetic and is not derived from any real market.
    """

    def __init__(
        self,
        symbol: str = "SYN",
        seed: int = 7,
        reference_price: int = 10000,
        tick: int = 1,
        market_probability: float = 0.1,
    ):
        self.symbol = symbol
        self.random = random.Random(seed)
        self.reference_price = reference_price
        self.tick = tick
        self.market_probability = market_probability
        self._counter = 0

    def next(self) -> SyntheticOrder:
        self._counter += 1
        self.reference_price = max(
            self.tick * 10, self.reference_price + self.random.choice([-2, -1, -1, 0, 1, 1, 2])
        )
        side = self.random.choice(["buy", "sell"])
        order_type = (
            "market" if self.random.random() < self.market_probability else "limit"
        )
        offset = self.random.randint(-20, 20) * self.tick
        price = self.reference_price + offset if order_type == "limit" else None
        return SyntheticOrder(
            order_id=f"S{self._counter:07d}",
            symbol=self.symbol,
            side=side,
            order_type=order_type,
            quantity=self.random.choice([1, 1, 2, 5, 10]),
            price=price,
        )

    def take(self, count: int) -> list[SyntheticOrder]:
        return [self.next() for _ in range(count)]
