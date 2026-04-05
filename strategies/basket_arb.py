# Basket arbitrage strategies.
# The basket premium (basket_price - sum(component * weight)) is mean-reverting.
# Used by virtually every top team in rounds with basket products.

from typing import Dict, List, Optional, Tuple

from datamodel import Order, Symbol, TradingState
from strategies.base import Signal, Strategy
from utils.math_utils import RollingStd, best_bid, best_ask, mid_price


class BasketArbStrategy(Strategy):
    """
    Trades a single basket vs its components using z-score on the premium.

    premium = basket_mid - sum(component_mid * weight)

    Entry: premium z-score > threshold → short basket / long components
           premium z-score < -threshold → long basket / short components
    Exit:  z-score crosses back through exit_threshold

    The basket and components must all be in state.order_depths.

    Args:
        basket_symbol   : e.g. "PICNIC_BASKET1"
        components      : {symbol: weight}, e.g. {"CROISSANTS": 6, "JAMS": 3, "DJEMBES": 1}
        position_limits : {symbol: limit} for basket + all components
        window          : rolling window for z-score
        threshold       : entry z-score
        exit_threshold  : exit z-score (usually 0)
    """

    def __init__(
        self,
        basket_symbol: Symbol,
        components: Dict[Symbol, int],
        position_limits: Dict[Symbol, int],
        window: int = 100,
        threshold: float = 1.5,
        exit_threshold: float = 0.0,
    ) -> None:
        # Use basket symbol as the "primary" for the base class
        super().__init__(basket_symbol, position_limits[basket_symbol])
        self.basket_symbol = basket_symbol
        self.components = components
        self.position_limits = position_limits
        self._stats = RollingStd(window)
        self._threshold = threshold
        self._exit_threshold = exit_threshold
        self._signal = Signal.NEUTRAL

    def _premium(self, state: TradingState) -> Optional[float]:
        od = state.order_depths
        if self.basket_symbol not in od:
            return None
        basket_mid = mid_price(od[self.basket_symbol])
        if basket_mid is None:
            return None
        component_value = 0.0
        for sym, weight in self.components.items():
            if sym not in od:
                return None
            m = mid_price(od[sym])
            if m is None:
                return None
            component_value += m * weight
        return basket_mid - component_value

    def get_orders(self, state: TradingState) -> List[Order]:
        premium = self._premium(state)
        if premium is None:
            return []

        self._stats.update(premium)
        if not self._stats.ready:
            return []

        z = self._stats.zscore
        if z is None:
            return []

        # State machine
        if self._signal == Signal.LONG and z > -self._exit_threshold:
            self._signal = Signal.NEUTRAL
        elif self._signal == Signal.SHORT and z < self._exit_threshold:
            self._signal = Signal.NEUTRAL

        if z > self._threshold:
            self._signal = Signal.SHORT   # premium too high → short basket
        elif z < -self._threshold:
            self._signal = Signal.LONG    # premium too low → long basket

        if self._signal == Signal.NEUTRAL:
            return []

        orders: List[Order] = []
        od = state.order_depths

        if self._signal == Signal.LONG:
            # Buy basket, sell components
            orders.extend(self._buy_max(self.basket_symbol, state))
            for sym, weight in self.components.items():
                orders.extend(self._sell_max(sym, state))
        else:
            # Sell basket, buy components
            orders.extend(self._sell_max(self.basket_symbol, state))
            for sym, weight in self.components.items():
                orders.extend(self._buy_max(sym, state))

        return orders

    def _buy_max(self, symbol: Symbol, state: TradingState) -> List[Order]:
        od = state.order_depths.get(symbol)
        if od is None:
            return []
        pos = state.position.get(symbol, 0)
        limit = self.position_limits.get(symbol, 0)
        remaining = limit - pos
        orders = []
        for ask in sorted(od.sell_orders):
            if remaining <= 0:
                break
            qty = min(remaining, -od.sell_orders[ask])
            orders.append(Order(symbol, ask, qty))
            remaining -= qty
        return orders

    def _sell_max(self, symbol: Symbol, state: TradingState) -> List[Order]:
        od = state.order_depths.get(symbol)
        if od is None:
            return []
        pos = state.position.get(symbol, 0)
        limit = self.position_limits.get(symbol, 0)
        remaining = limit + pos
        orders = []
        for bid in sorted(od.buy_orders, reverse=True):
            if remaining <= 0:
                break
            qty = min(remaining, od.buy_orders[bid])
            orders.append(Order(symbol, bid, -qty))
            remaining -= qty
        return orders

    def save(self):
        return {"stats": self._stats.to_dict(), "signal": int(self._signal)}

    def load(self, data):
        if "stats" in data:
            self._stats.from_dict(data["stats"])
        self._signal = Signal(data.get("signal", 0))


class CrossBasketSpreadArb(Strategy):
    """
    Trades the SPREAD between two basket premiums rather than the absolute premium.
    Avoids doubling component position limits.

    spread = premium(basket1) - premium(basket2)

    When spread is large → short basket1, long basket2 (or vice versa).
    Used by chrispyroberts (7th global P3) for PICNIC_BASKET1 vs PICNIC_BASKET2.
    """

    def __init__(
        self,
        basket1: Symbol,
        basket2: Symbol,
        components: Dict[Symbol, Tuple[int, int]],  # symbol -> (weight_in_b1, weight_in_b2)
        position_limits: Dict[Symbol, int],
        window: int = 100,
        threshold: float = 20.0,
    ) -> None:
        super().__init__(basket1, position_limits[basket1])
        self.basket1 = basket1
        self.basket2 = basket2
        self.components = components
        self.position_limits = position_limits
        self._stats = RollingStd(window)
        self._threshold = threshold

    def _spread(self, state: TradingState) -> Optional[float]:
        od = state.order_depths
        def _premium(basket: Symbol, weights: Dict[Symbol, int]) -> Optional[float]:
            if basket not in od:
                return None
            m = mid_price(od[basket])
            if m is None:
                return None
            val = 0.0
            for sym, w in weights.items():
                if sym not in od:
                    return None
                cm = mid_price(od[sym])
                if cm is None:
                    return None
                val += cm * w
            return m - val

        w1 = {s: v[0] for s, v in self.components.items()}
        w2 = {s: v[1] for s, v in self.components.items()}
        p1 = _premium(self.basket1, w1)
        p2 = _premium(self.basket2, w2)
        if p1 is None or p2 is None:
            return None
        return p1 - p2

    def get_orders(self, state: TradingState) -> List[Order]:
        spread = self._spread(state)
        if spread is None:
            return []
        self._stats.update(spread)
        z = self._stats.zscore
        if z is None or abs(z) < self._threshold:
            return []

        orders: List[Order] = []
        if z > self._threshold:
            # Spread too wide: short basket1, long basket2
            orders.extend(self._sell_max(self.basket1, state))
            orders.extend(self._buy_max(self.basket2, state))
        else:
            orders.extend(self._buy_max(self.basket1, state))
            orders.extend(self._sell_max(self.basket2, state))
        return orders

    def _buy_max(self, symbol, state):
        od = state.order_depths.get(symbol)
        if od is None:
            return []
        pos = state.position.get(symbol, 0)
        remaining = self.position_limits.get(symbol, 0) - pos
        orders = []
        for ask in sorted(od.sell_orders):
            if remaining <= 0:
                break
            qty = min(remaining, -od.sell_orders[ask])
            orders.append(Order(symbol, ask, qty))
            remaining -= qty
        return orders

    def _sell_max(self, symbol, state):
        od = state.order_depths.get(symbol)
        if od is None:
            return []
        pos = state.position.get(symbol, 0)
        remaining = self.position_limits.get(symbol, 0) + pos
        orders = []
        for bid in sorted(od.buy_orders, reverse=True):
            if remaining <= 0:
                break
            qty = min(remaining, od.buy_orders[bid])
            orders.append(Order(symbol, bid, -qty))
            remaining -= qty
        return orders

    def save(self):
        return {"stats": self._stats.to_dict()}

    def load(self, data):
        if "stats" in data:
            self._stats.from_dict(data["stats"])
