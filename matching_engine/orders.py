from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Side(str, Enum):
    BUY = "buy"
    SELL = "sell"


class OrderType(str, Enum):
    LIMIT = "limit"
    MARKET = "market"


class OrderStatus(str, Enum):
    NEW = "new"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


@dataclass(frozen=True)
class Order:
    order_id: str
    symbol: str
    side: Side
    order_type: OrderType
    quantity: int
    price: int | None

    @property
    def remaining(self) -> int:
        return self.quantity - self.filled

    filled: int = 0

    def with_fill(self, quantity: int) -> "Order":
        return Order(
            order_id=self.order_id,
            symbol=self.symbol,
            side=self.side,
            order_type=self.order_type,
            quantity=self.quantity,
            price=self.price,
            filled=self.filled + quantity,
        )


@dataclass(frozen=True)
class ValidationError:
    code: str
    message: str


def validate_order(
    order_id: str,
    symbol: str,
    side: str,
    order_type: str,
    quantity: int,
    price: int | None,
) -> ValidationError | None:
    if not order_id or not isinstance(order_id, str):
        return ValidationError("missing_order_id", "order_id must be a non-empty string")
    if not symbol or not isinstance(symbol, str):
        return ValidationError("missing_symbol", "symbol must be a non-empty string")
    if side not in (Side.BUY.value, Side.SELL.value):
        return ValidationError("invalid_side", "side must be 'buy' or 'sell'")
    if order_type not in (OrderType.LIMIT.value, OrderType.MARKET.value):
        return ValidationError("invalid_order_type", "order_type must be 'limit' or 'market'")
    if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity <= 0:
        return ValidationError("invalid_quantity", "quantity must be a positive integer number of lots")
    if order_type == OrderType.LIMIT.value:
        if not isinstance(price, int) or isinstance(price, bool) or price <= 0:
            return ValidationError("invalid_price", "limit orders need a positive integer tick price")
    elif price is not None:
        return ValidationError("unexpected_price", "market orders must not carry a price")
    return None
