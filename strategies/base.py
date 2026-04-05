# Base strategy classes.
# Architecture adapted from jmerle/imc-prosperity-3 (25th place) which is the
# most widely copied architecture across top teams.

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from enum import IntEnum
from typing import Any, Dict, Generic, List, Optional, TypeVar

from datamodel import Order, OrderDepth, Symbol, TradingState
from utils.math_utils import best_bid, best_ask, mid_price

T = TypeVar("T")


class Signal(IntEnum):
    SHORT = -1
    NEUTRAL = 0
    LONG = 1


class Strategy(ABC):
    """Abstract base for all strategies."""

    def __init__(self, symbol: Symbol, position_limit: int) -> None:
        self.symbol = symbol
        self.position_limit = position_limit

    @abstractmethod
    def get_orders(self, state: TradingState) -> List[Order]:
        ...

    def save(self) -> Any:
        """Return JSON-serialisable state to persist across ticks."""
        return {}

    def load(self, data: Any) -> None:
        """Restore state from the dict returned by save()."""
        pass

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def position(self, state: TradingState) -> int:
        return state.position.get(self.symbol, 0)

    def buy_capacity(self, state: TradingState) -> int:
        return self.position_limit - self.position(state)

    def sell_capacity(self, state: TradingState) -> int:
        return self.position_limit + self.position(state)


class MarketMakingStrategy(Strategy, ABC):
    """
    Canonical market making loop used by all top teams:
        1. Take mispriced resting orders (aggressive)
        2. Clear / reduce existing position at acceptable prices
        3. Make new quotes to earn the spread

    Subclasses must implement `fair_value()` and may override any step.
    Soft/hard liquidation is built in (adapted from jmerle).
    """

    SOFT_LIQUIDATE_THRESHOLD = 0.5   # fraction of at-limit ticks before soft liquidation
    HARD_LIQUIDATE_THRESHOLD = 1.0   # fraction before hard liquidation
    AT_LIMIT_WINDOW = 10

    def __init__(self, symbol: Symbol, position_limit: int) -> None:
        super().__init__(symbol, position_limit)
        self._at_limit_history: List[bool] = []

    @abstractmethod
    def fair_value(self, state: TradingState) -> Optional[float]:
        """Return the estimated fair value of the product."""
        ...

    # Width (half-spread) and quote size can be overridden per product
    def quote_width(self, state: TradingState) -> int:
        return 2

    def quote_size(self, state: TradingState) -> int:
        return self.position_limit // 3

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------

    def get_orders(self, state: TradingState) -> List[Order]:
        fv = self.fair_value(state)
        if fv is None:
            return []

        orders: List[Order] = []
        pos = self.position(state)
        od = state.order_depths[self.symbol]

        # Track "at-limit" ticks for soft/hard liquidation
        at_limit = abs(pos) >= self.position_limit
        self._at_limit_history.append(at_limit)
        if len(self._at_limit_history) > self.AT_LIMIT_WINDOW:
            self._at_limit_history.pop(0)

        frac_at_limit = sum(self._at_limit_history) / len(self._at_limit_history)

        # Hard liquidation: dump half position at/through fair value
        if frac_at_limit >= self.HARD_LIQUIDATE_THRESHOLD and abs(pos) > 0:
            qty = pos // 2
            if qty != 0:
                price = int(fv) if qty < 0 else int(fv)
                orders.append(Order(self.symbol, price, -qty))
            return orders

        orders.extend(self._take_orders(od, fv, pos))
        orders.extend(self._clear_orders(od, fv, pos, orders))
        orders.extend(self._make_orders(od, fv, pos, orders, frac_at_limit))
        return orders

    # ------------------------------------------------------------------
    # Step 1: Take
    # ------------------------------------------------------------------

    def _take_orders(self, od: OrderDepth, fv: float, pos: int) -> List[Order]:
        """Aggress any resting order that is clearly mispriced vs fair value."""
        orders: List[Order] = []
        buy_cap = self.position_limit - pos
        sell_cap = self.position_limit + pos

        # Buy underpriced asks
        for ask_price in sorted(od.sell_orders):
            if ask_price >= fv:
                break
            qty = min(-od.sell_orders[ask_price], buy_cap)
            if qty <= 0:
                break
            orders.append(Order(self.symbol, ask_price, qty))
            buy_cap -= qty

        # Sell overpriced bids
        for bid_price in sorted(od.buy_orders, reverse=True):
            if bid_price <= fv:
                break
            qty = min(od.buy_orders[bid_price], sell_cap)
            if qty <= 0:
                break
            orders.append(Order(self.symbol, bid_price, -qty))
            sell_cap -= qty

        return orders

    # ------------------------------------------------------------------
    # Step 2: Clear (position reduction at 0-EV or better prices)
    # ------------------------------------------------------------------

    def _clear_orders(
        self, od: OrderDepth, fv: float, pos: int, existing: List[Order]
    ) -> List[Order]:
        """Reduce inventory when we're holding a position against us."""
        orders: List[Order] = []
        net_pos = pos + sum(o.quantity for o in existing)

        if net_pos > 0:
            # We're long: look for bids at or above fair value to sell into
            for bid_price in sorted(od.buy_orders, reverse=True):
                if bid_price < fv:
                    break
                qty = min(net_pos, od.buy_orders[bid_price])
                if qty <= 0:
                    break
                orders.append(Order(self.symbol, bid_price, -qty))
                net_pos -= qty
        elif net_pos < 0:
            # We're short: look for asks at or below fair value to buy
            for ask_price in sorted(od.sell_orders):
                if ask_price > fv:
                    break
                qty = min(-net_pos, -od.sell_orders[ask_price])
                if qty <= 0:
                    break
                orders.append(Order(self.symbol, ask_price, qty))
                net_pos += qty

        return orders

    # ------------------------------------------------------------------
    # Step 3: Make (passive quotes)
    # ------------------------------------------------------------------

    def _make_orders(
        self,
        od: OrderDepth,
        fv: float,
        pos: int,
        existing: List[Order],
        frac_at_limit: float,
    ) -> List[Order]:
        """Post passive bid/ask quotes around fair value."""
        orders: List[Order] = []
        net_pos = pos + sum(o.quantity for o in existing)
        width = self.quote_width(None)  # type: ignore[arg-type]
        size = self.quote_size(None)    # type: ignore[arg-type]

        # Skew quotes toward liquidation when soft-limit triggered
        skew = 0
        if frac_at_limit >= self.SOFT_LIQUIDATE_THRESHOLD:
            skew = 1 if net_pos > 0 else -1

        bid_price = int(fv) - width + skew
        ask_price = int(fv) + width + skew

        buy_cap = self.position_limit - net_pos
        sell_cap = self.position_limit + net_pos

        if buy_cap > 0:
            # Penny the best existing bid if it's within our range
            best = best_bid(od)
            if best is not None and best >= bid_price:
                bid_price = best + 1
            orders.append(Order(self.symbol, bid_price, min(size, buy_cap)))

        if sell_cap > 0:
            best = best_ask(od)
            if best is not None and best <= ask_price:
                ask_price = best - 1
            orders.append(Order(self.symbol, ask_price, -min(size, sell_cap)))

        return orders

    # ------------------------------------------------------------------
    # State persistence
    # ------------------------------------------------------------------

    def save(self) -> Any:
        return {"at_limit_history": self._at_limit_history}

    def load(self, data: Any) -> None:
        self._at_limit_history = data.get("at_limit_history", [])


class SignalStrategy(Strategy):
    """
    Strategy that generates LONG / SHORT / NEUTRAL signals and
    targets maximum position (±limit) when signalled.
    """

    def get_signal(self, state: TradingState) -> Signal:
        return Signal.NEUTRAL

    def get_orders(self, state: TradingState) -> List[Order]:
        signal = self.get_signal(state)
        if signal == Signal.NEUTRAL:
            return []

        pos = self.position(state)
        od = state.order_depths.get(self.symbol)
        if od is None:
            return []

        orders: List[Order] = []
        if signal == Signal.LONG:
            target = self.position_limit
            remaining = target - pos
            for ask_price in sorted(od.sell_orders):
                if remaining <= 0:
                    break
                qty = min(remaining, -od.sell_orders[ask_price])
                orders.append(Order(self.symbol, ask_price, qty))
                remaining -= qty
        else:  # SHORT
            target = -self.position_limit
            remaining = pos - abs(target)
            for bid_price in sorted(od.buy_orders, reverse=True):
                if remaining <= 0:
                    break
                qty = min(remaining, od.buy_orders[bid_price])
                orders.append(Order(self.symbol, bid_price, -qty))
                remaining -= qty

        return orders
