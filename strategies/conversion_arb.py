# Conversion arbitrage strategy.
# Used for ORCHIDS (Prosperity 2) and MAGNIFICENT_MACARONS (Prosperity 3/4).
#
# The platform offers "conversions": convert your position to/from a foreign market
# at an implied price derived from the ConversionObservation.
#
# Implied bid = foreign_bid - transport_fees - export_tariff
# Implied ask = foreign_ask + transport_fees + import_tariff
#
# If the local market is above implied ask → buy locally + convert out (or vice versa).
# Top teams found the most robust approach: always convert the entire position away
# (net zero), then take/make orders against the implied prices.

from typing import List, Optional, Tuple

from datamodel import ConversionObservation, Order, Symbol, TradingState
from strategies.base import Strategy


class ConversionArbStrategy(Strategy):
    """
    Arbitrage between the local order book and the foreign conversion market.

    Each tick:
    1. Compute implied bid/ask from ConversionObservation.
    2. Convert any existing position to zero (capture the conversion PnL).
    3. Take any local orders outside the implied spread.
    4. Make quotes at the implied bid/ask edges.

    Args:
        symbol              : product symbol
        position_limit      : max position
        conversion_limit    : max conversions per tick (usually 10)
        edge                : extra margin added to take/make prices
    """

    def __init__(
        self,
        symbol: Symbol,
        position_limit: int,
        conversion_limit: int = 10,
        edge: float = 1.0,
    ) -> None:
        super().__init__(symbol, position_limit)
        self._conversion_limit = conversion_limit
        self._edge = edge

    def _implied_prices(self, state: TradingState) -> Optional[Tuple[float, float]]:
        obs = state.observations.conversionObservations.get(self.symbol)
        if obs is None:
            return None
        implied_bid = obs.bidPrice - obs.transportFees - obs.exportTariff
        implied_ask = obs.askPrice + obs.transportFees + obs.importTariff
        return implied_bid, implied_ask

    def get_conversions(self, state: TradingState) -> int:
        """Return number of conversions to request (positive = buy foreign, negative = sell)."""
        pos = self.position(state)
        if pos == 0:
            return 0
        # Convert away entire position, capped at conversion limit
        conversions = max(-self._conversion_limit, min(self._conversion_limit, -pos))
        return conversions

    def get_orders(self, state: TradingState) -> List[Order]:
        prices = self._implied_prices(state)
        if prices is None:
            return []
        implied_bid, implied_ask = prices

        od = state.order_depths.get(self.symbol)
        if od is None:
            return []

        orders: List[Order] = []
        pos = self.position(state)

        # Step 1: Take local orders that are outside the implied spread
        buy_cap = self.position_limit - pos
        sell_cap = self.position_limit + pos

        # Buy cheap asks (below implied_bid - edge) and plan to convert out
        for ask in sorted(od.sell_orders):
            if ask >= implied_bid - self._edge:
                break
            qty = min(buy_cap, -od.sell_orders[ask])
            if qty <= 0:
                break
            orders.append(Order(self.symbol, ask, qty))
            buy_cap -= qty

        # Sell expensive bids (above implied_ask + edge)
        for bid in sorted(od.buy_orders, reverse=True):
            if bid <= implied_ask + self._edge:
                break
            qty = min(sell_cap, od.buy_orders[bid])
            if qty <= 0:
                break
            orders.append(Order(self.symbol, bid, -qty))
            sell_cap -= qty

        # Step 2: Make quotes at the implied edges
        net_pos = pos + sum(o.quantity for o in orders)
        buy_cap2 = self.position_limit - net_pos
        sell_cap2 = self.position_limit + net_pos

        if buy_cap2 > 0:
            orders.append(Order(self.symbol, int(implied_bid - self._edge), buy_cap2))
        if sell_cap2 > 0:
            orders.append(Order(self.symbol, int(implied_ask + self._edge), -sell_cap2))

        return orders
