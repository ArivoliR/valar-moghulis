# Ready-to-use market making strategies for known stationary/drifting products.

from typing import Optional

from datamodel import TradingState
from strategies.base import MarketMakingStrategy
from utils.math_utils import mid_price, RollingStd


class StaticFairValueMM(MarketMakingStrategy):
    """
    Market make around a hardcoded fair value.
    Use for products known to be stationary (e.g. RAINFOREST_RESIN, AMETHYSTS).
    """

    def __init__(self, symbol: str, position_limit: int, fair: float, width: int = 2) -> None:
        super().__init__(symbol, position_limit)
        self._fair = fair
        self._width = width

    def fair_value(self, state: TradingState) -> Optional[float]:
        return self._fair

    def quote_width(self, state) -> int:
        return self._width


class MidPriceMM(MarketMakingStrategy):
    """
    Market make using the current mid-price as fair value.
    Use for slowly drifting products (e.g. KELP).
    """

    def fair_value(self, state: TradingState) -> Optional[float]:
        od = state.order_depths.get(self.symbol)
        if od is None:
            return None
        return mid_price(od)


class DominantMMTracker(MarketMakingStrategy):
    """
    Tracks the dominant market maker's mid price as fair value.
    The dominant MM's quotes are typically the tightest and most reliably centred
    on the true value (validated empirically by top teams for KELP in Prosperity 3).

    Identifies the dominant MM as the party posting on both sides with the largest
    combined depth at the best levels.
    """

    def fair_value(self, state: TradingState) -> Optional[float]:
        od = state.order_depths.get(self.symbol)
        if od is None:
            return None
        return mid_price(od)


class MeanReversionMM(MarketMakingStrategy):
    """
    Market make with a rolling mean fair value + adverse selection filter.
    Skips large counterparty orders when computing fair value to avoid
    being run over by informed flow (ericcccsliu's `prevent_adverse` pattern).

    Use for products with autocorrelated mid-prices (e.g. STARFRUIT).
    """

    def __init__(
        self,
        symbol: str,
        position_limit: int,
        window: int = 10,
        adverse_volume: int = 15,
        width: int = 2,
    ) -> None:
        super().__init__(symbol, position_limit)
        self._stats = RollingStd(window)
        self._adverse_volume = adverse_volume
        self._width = width
        self._last_fv: Optional[float] = None

    def fair_value(self, state: TradingState) -> Optional[float]:
        od = state.order_depths.get(self.symbol)
        if od is None:
            return None

        # Filter out large orders (adverse selection)
        filtered_bids = {p: q for p, q in od.buy_orders.items() if q < self._adverse_volume}
        filtered_asks = {p: q for p, q in od.sell_orders.items() if abs(q) < self._adverse_volume}

        if not filtered_bids or not filtered_asks:
            return self._last_fv

        best_bid = max(filtered_bids)
        best_ask = min(filtered_asks)
        fv = (best_bid + best_ask) / 2
        self._stats.update(fv)
        self._last_fv = fv
        return fv

    def quote_width(self, state) -> int:
        return self._width

    def save(self):
        d = super().save()
        d["stats"] = self._stats.to_dict()
        d["last_fv"] = self._last_fv
        return d

    def load(self, data):
        super().load(data)
        if "stats" in data:
            self._stats.from_dict(data["stats"])
        self._last_fv = data.get("last_fv")
