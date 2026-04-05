# Z-score mean reversion strategy.
# Used by top teams for SQUID_INK (P3), VOLCANIC_ROCK (P3), and any product
# with a stationary premium that occasionally spikes.

from typing import Optional

from datamodel import Order, TradingState
from strategies.base import MarketMakingStrategy, Signal, SignalStrategy
from utils.math_utils import RollingStd, mid_price


class ZScoreReversion(SignalStrategy):
    """
    Enter a mean-reversion position when rolling z-score exceeds `threshold`.
    - z < -threshold → LONG (price is depressed, expect recovery)
    - z > +threshold → SHORT (price is elevated, expect pullback)
    - |z| < exit_threshold → NEUTRAL (close position)

    Params:
        window        : rolling window for mean/std computation
        threshold     : entry z-score
        exit_threshold: z-score at which to exit (usually 0)
        max_pos_frac  : cap position to this fraction of limit when vol is elevated
        vol_threshold : if rolling std > this, reduce max position (spike filter)
    """

    def __init__(
        self,
        symbol: str,
        position_limit: int,
        window: int = 150,
        threshold: float = 1.0,
        exit_threshold: float = 0.0,
        max_pos_frac: float = 1.0,
        vol_threshold: Optional[float] = None,
    ) -> None:
        super().__init__(symbol, position_limit)
        self._stats = RollingStd(window)
        self._threshold = threshold
        self._exit_threshold = exit_threshold
        self._max_pos_frac = max_pos_frac
        self._vol_threshold = vol_threshold
        self._signal = Signal.NEUTRAL

    def get_signal(self, state: TradingState) -> Signal:
        od = state.order_depths.get(self.symbol)
        if od is None:
            return Signal.NEUTRAL

        mp = mid_price(od)
        if mp is None:
            return Signal.NEUTRAL

        self._stats.update(mp)
        if not self._stats.ready:
            return Signal.NEUTRAL

        z = self._stats.zscore
        if z is None:
            return Signal.NEUTRAL

        # Spike filter: reduce exposure during high-vol regimes
        if self._vol_threshold is not None:
            std = self._stats.std
            if std is not None and std > self._vol_threshold:
                return Signal.NEUTRAL

        # State-machine: hold existing signal until exit threshold crossed
        if self._signal == Signal.LONG and z > -self._exit_threshold:
            self._signal = Signal.NEUTRAL
        elif self._signal == Signal.SHORT and z < self._exit_threshold:
            self._signal = Signal.NEUTRAL

        if z < -self._threshold:
            self._signal = Signal.LONG
        elif z > self._threshold:
            self._signal = Signal.SHORT

        return self._signal

    def get_orders(self, state: TradingState) -> list:
        signal = self.get_signal(state)
        if signal == Signal.NEUTRAL:
            return []

        pos = self.position(state)
        od = state.order_depths.get(self.symbol)
        if od is None:
            return []

        # Potentially cap position size during elevated vol
        effective_limit = int(self.position_limit * self._max_pos_frac)

        orders = []
        if signal == Signal.LONG:
            remaining = effective_limit - pos
            for ask_price in sorted(od.sell_orders):
                if remaining <= 0:
                    break
                qty = min(remaining, -od.sell_orders[ask_price])
                orders.append(Order(self.symbol, ask_price, qty))
                remaining -= qty
        else:
            remaining = pos + effective_limit
            for bid_price in sorted(od.buy_orders, reverse=True):
                if remaining <= 0:
                    break
                qty = min(remaining, od.buy_orders[bid_price])
                orders.append(Order(self.symbol, bid_price, -qty))
                remaining -= qty

        return orders

    def save(self):
        return {"stats": self._stats.to_dict(), "signal": int(self._signal)}

    def load(self, data):
        if "stats" in data:
            self._stats.from_dict(data["stats"])
        self._signal = Signal(data.get("signal", 0))
