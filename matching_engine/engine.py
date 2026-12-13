from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable

from .book import OrderBook
from .orders import Order, OrderStatus, OrderType, Side, ValidationError, validate_order


@dataclass(frozen=True)
class Trade:
    trade_id: str
    symbol: str
    price: int
    quantity: int
    taker_order_id: str
    maker_order_id: str
    taker_side: Side

    def to_dict(self) -> dict[str, Any]:
        return {
            "event": "trade",
            "trade_id": self.trade_id,
            "symbol": self.symbol,
            "price": self.price,
            "quantity": self.quantity,
            "taker_order_id": self.taker_order_id,
            "maker_order_id": self.maker_order_id,
            "taker_side": self.taker_side.value,
        }


@dataclass
class SubmitResult:
    order_id: str
    status: OrderStatus
    filled: int = 0
    remaining: int = 0
    trades: list[Trade] = field(default_factory=list)
    error: ValidationError | None = None

    @property
    def accepted(self) -> bool:
        return self.error is None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "order_id": self.order_id,
            "status": self.status.value,
            "filled": self.filled,
            "remaining": self.remaining,
            "trades": [trade.to_dict() for trade in self.trades],
        }
        if self.error is not None:
            payload["error"] = {"code": self.error.code, "message": self.error.message}
        return payload


class MatchingEngine:
    """Single-writer matching engine for one or more symbols.

    Orders match with price-time priority. Every state-changing action emits
    an ordered event; writing those events to a JSONL log and replaying them
    reproduces the same book and the same trade sequence.
    """

    def __init__(self, event_sink: Callable[[dict[str, Any]], None] | None = None):
        self.books: dict[str, OrderBook] = {}
        self.trades: list[Trade] = []
        self._event_seq = 0
        self._trade_seq = 0
        self._event_sink = event_sink
        self._specs: dict[str, dict[str, Any]] = {}

    def book(self, symbol: str) -> OrderBook:
        if symbol not in self.books:
            self.books[symbol] = OrderBook(symbol)
        return self.books[symbol]

    def _emit(self, event: dict[str, Any]) -> None:
        self._event_seq += 1
        event = {"seq": self._event_seq, **event}
        if self._event_sink is not None:
            self._event_sink(event)

    def submit(
        self,
        order_id: str,
        symbol: str,
        side: str,
        order_type: str,
        quantity: int,
        price: int | None = None,
    ) -> SubmitResult:
        error = validate_order(order_id, symbol, side, order_type, quantity, price)
        if error is None and self.book(symbol).get(order_id) is not None:
            error = ValidationError("duplicate_order_id", f"order {order_id} already resting")
        if error is not None:
            self._emit(
                {
                    "event": "rejected",
                    "order_id": order_id,
                    "symbol": symbol,
                    "code": error.code,
                    "message": error.message,
                }
            )
            return SubmitResult(order_id=order_id, status=OrderStatus.REJECTED, error=error)

        book = self.book(symbol)
        order = Order(
            order_id=order_id,
            symbol=symbol,
            side=Side(side),
            order_type=OrderType(order_type),
            quantity=quantity,
            price=price,
        )
        sequence = book.next_sequence()
        self._specs[order_id] = {
            "symbol": symbol,
            "side": side,
            "order_type": order_type,
            "quantity": quantity,
            "price": price,
        }
        self._emit(
            {
                "event": "order_accepted",
                "order_id": order_id,
                "symbol": symbol,
                "side": side,
                "order_type": order_type,
                "quantity": quantity,
                "price": price,
                "book_sequence": sequence,
            }
        )

        trades = self._match(book, order)
        filled = sum(trade.quantity for trade in trades)
        remaining = quantity - filled

        if remaining > 0:
            if order.order_type is OrderType.MARKET:
                self._emit(
                    {
                        "event": "cancelled",
                        "order_id": order_id,
                        "reason": "market_order_unfilled",
                        "remaining": remaining,
                    }
                )
                status = OrderStatus.CANCELLED if filled == 0 else OrderStatus.PARTIALLY_FILLED
            else:
                book.add(order.with_fill(filled), sequence=sequence)
                self._emit(
                    {
                        "event": "rested",
                        "order_id": order_id,
                        "symbol": symbol,
                        "remaining": remaining,
                        "book_sequence": sequence,
                    }
                )
                status = OrderStatus.PARTIALLY_FILLED if filled else OrderStatus.NEW
        else:
            status = OrderStatus.FILLED

        return SubmitResult(
            order_id=order_id,
            status=status,
            filled=filled,
            remaining=remaining,
            trades=trades,
        )

    def _match(self, book: OrderBook, taker: Order) -> list[Trade]:
        opposite = Side.SELL if taker.side is Side.BUY else Side.BUY
        trades: list[Trade] = []
        filled = 0
        while filled < taker.quantity:
            maker = book.best_ask() if opposite is Side.SELL else book.best_bid()
            if maker is None:
                break
            if taker.order_type is OrderType.LIMIT:
                if taker.side is Side.BUY and maker.price > taker.price:
                    break
                if taker.side is Side.SELL and maker.price < taker.price:
                    break
            popped = book.pop_best(opposite)
            assert popped is not None
            maker, maker_sequence = popped
            book.remove(maker.order_id)
            quantity = min(taker.quantity - filled, maker.remaining)
            self._trade_seq += 1
            trade = Trade(
                trade_id=f"T{self._trade_seq:06d}",
                symbol=taker.symbol,
                price=maker.price,
                quantity=quantity,
                taker_order_id=taker.order_id,
                maker_order_id=maker.order_id,
                taker_side=taker.side,
            )
            trades.append(trade)
            self.trades.append(trade)
            filled += quantity
            leftover = maker.remaining - quantity
            self._emit({**trade.to_dict(), "maker_remaining": leftover})
            if leftover > 0:
                book.add(maker.with_fill(quantity), sequence=maker_sequence)
                self._emit(
                    {
                        "event": "maker_rested",
                        "order_id": maker.order_id,
                        "symbol": maker.symbol,
                        "remaining": leftover,
                        "book_sequence": maker_sequence,
                    }
                )
            else:
                self._emit({"event": "maker_filled", "order_id": maker.order_id})
        return trades

    def cancel(self, symbol: str, order_id: str) -> bool:
        book = self.book(symbol)
        order = book.remove(order_id)
        if order is None:
            self._emit(
                {"event": "cancel_rejected", "order_id": order_id, "symbol": symbol}
            )
            return False
        self._emit(
            {
                "event": "cancelled",
                "order_id": order_id,
                "reason": "user_cancel",
                "remaining": order.remaining,
            }
        )
        return True

    def snapshot(self, symbol: str, levels: int = 10) -> dict[str, Any]:
        return self.book(symbol).snapshot(levels)

    def state(self) -> dict[str, Any]:
        return {
            "books": [self.books[symbol].to_state() for symbol in sorted(self.books)],
            "trades": [trade.to_dict() for trade in self.trades],
        }

    def state_digest(self) -> str:
        return json.dumps(self.state(), sort_keys=True)


def replay(events: list[dict[str, Any]]) -> MatchingEngine:
    """Rebuild an engine by replaying an ordered JSONL event list."""
    engine = MatchingEngine()
    specs: dict[str, dict[str, Any]] = {}
    for event in events:
        kind = event["event"]
        engine._event_seq = max(engine._event_seq, int(event.get("seq", 0)))
        if kind == "order_accepted":
            specs[event["order_id"]] = {
                "symbol": event["symbol"],
                "side": event["side"],
                "order_type": event["order_type"],
                "quantity": event["quantity"],
                "price": event["price"],
            }
            engine.book(event["symbol"]).set_sequence(event["book_sequence"])
        elif kind in ("rested", "maker_rested"):
            spec = specs[event["order_id"]]
            book = engine.book(spec["symbol"])
            book.remove(event["order_id"])
            order = Order(
                order_id=event["order_id"],
                symbol=spec["symbol"],
                side=Side(spec["side"]),
                order_type=OrderType(spec["order_type"]),
                quantity=spec["quantity"],
                price=spec["price"],
                filled=spec["quantity"] - event["remaining"],
            )
            book.add(order, sequence=event["book_sequence"])
        elif kind in ("maker_filled", "cancelled"):
            for book in engine.books.values():
                book.remove(event["order_id"])
        elif kind == "trade":
            engine._trade_seq = max(engine._trade_seq, int(event["trade_id"][1:]))
            engine.trades.append(
                Trade(
                    trade_id=event["trade_id"],
                    symbol=event["symbol"],
                    price=event["price"],
                    quantity=event["quantity"],
                    taker_order_id=event["taker_order_id"],
                    maker_order_id=event["maker_order_id"],
                    taker_side=Side(event["taker_side"]),
                )
            )
    engine._specs = specs
    return engine
