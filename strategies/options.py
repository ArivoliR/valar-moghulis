# Options strategies: Black-Scholes market making + volatility smile fitting + delta hedging.
# Used for COCONUT_COUPON (Prosperity 2) and VOLCANIC_ROCK_VOUCHER (Prosperity 3/4).
#
# Strategy outline (from CarterT27, 9th global P3):
# 1. Compute implied vol for each strike from market prices.
# 2. Fit a quadratic smile: v(m) = a*m^2 + b*m + c  where m = log(K/S)/sqrt(TTE)
# 3. Market-make each voucher against its smile-fair-value IV.
# 4. Delta hedge the underlying (VOLCANIC_ROCK) after each tick.

import math
from typing import Dict, List, Optional, Tuple

from datamodel import Order, Symbol, TradingState
from strategies.base import Strategy
from utils.math_utils import bs_call_price, bs_delta, implied_vol, mid_price


class VolatilitySmile:
    """
    Fits and evaluates a quadratic volatility smile:
        iv(m) = a*m^2 + b*m + c
    where m = log(K / S) / sqrt(TTE) is the log-moneyness normalised by sqrt time.
    """

    def __init__(self) -> None:
        self.a = 0.0
        self.b = 0.0
        self.c = 0.15  # default vol

    def fit(self, points: List[Tuple[float, float]]) -> bool:
        """
        Fit the smile from a list of (m, iv) observations.
        Requires at least 3 points. Returns True on success.
        """
        if len(points) < 3:
            return False
        # Least-squares fit: design matrix [m^2, m, 1]
        import statistics
        n = len(points)
        sum_m4 = sum(m**4 for m, _ in points)
        sum_m3 = sum(m**3 for m, _ in points)
        sum_m2 = sum(m**2 for m, _ in points)
        sum_m1 = sum(m for m, _ in points)
        sum_m0 = n
        sum_vm2 = sum(iv * m**2 for m, iv in points)
        sum_vm1 = sum(iv * m for m, iv in points)
        sum_vm0 = sum(iv for _, iv in points)
        # Solve 3x3 via Cramer's rule (small, so this is fine)
        A = [
            [sum_m4, sum_m3, sum_m2],
            [sum_m3, sum_m2, sum_m1],
            [sum_m2, sum_m1, sum_m0],
        ]
        b = [sum_vm2, sum_vm1, sum_vm0]
        try:
            det = (
                A[0][0] * (A[1][1]*A[2][2] - A[1][2]*A[2][1])
                - A[0][1] * (A[1][0]*A[2][2] - A[1][2]*A[2][0])
                + A[0][2] * (A[1][0]*A[2][1] - A[1][1]*A[2][0])
            )
            if abs(det) < 1e-12:
                return False
            def sub(col, vec):
                M = [row[:] for row in A]
                for i in range(3):
                    M[i][col] = vec[i]
                return (
                    M[0][0]*(M[1][1]*M[2][2]-M[1][2]*M[2][1])
                    - M[0][1]*(M[1][0]*M[2][2]-M[1][2]*M[2][0])
                    + M[0][2]*(M[1][0]*M[2][1]-M[1][1]*M[2][0])
                )
            self.a = sub(0, b) / det
            self.b = sub(1, b) / det
            self.c = sub(2, b) / det
            return True
        except Exception:
            return False

    def eval(self, m: float) -> float:
        return max(0.01, self.a * m**2 + self.b * m + self.c)

    def to_dict(self):
        return {"a": self.a, "b": self.b, "c": self.c}

    def from_dict(self, d):
        self.a = d.get("a", 0.0)
        self.b = d.get("b", 0.0)
        self.c = d.get("c", 0.15)


class VoucherMMStrategy(Strategy):
    """
    Market makes a single European call voucher using Black-Scholes + smile pricing.

    Args:
        voucher_symbol   : e.g. "VOLCANIC_ROCK_VOUCHER_9500"
        underlying_symbol: e.g. "VOLCANIC_ROCK"
        position_limit   : max voucher position (keep ≤80 to ensure delta-hedgeability)
        strike           : option strike price
        tte_start        : time-to-expiry at round start (in trading days or ticks)
        tte_per_tick     : how much TTE decreases per timestamp
        risk_free_rate   : annualised risk-free rate (usually 0)
        width            : half-spread in IV units to quote around fair
    """

    def __init__(
        self,
        voucher_symbol: Symbol,
        underlying_symbol: Symbol,
        position_limit: int,
        strike: float,
        tte_start: float,
        tte_per_tick: float,
        risk_free_rate: float = 0.0,
        width: float = 0.02,
    ) -> None:
        super().__init__(voucher_symbol, position_limit)
        self.underlying = underlying_symbol
        self.strike = strike
        self.tte_start = tte_start
        self.tte_per_tick = tte_per_tick
        self.r = risk_free_rate
        self.width = width
        self.smile = VolatilitySmile()
        self._tick = 0

    def _tte(self) -> float:
        return max(1e-6, self.tte_start - self._tick * self.tte_per_tick)

    def _moneyness(self, S: float, K: float, T: float) -> float:
        return math.log(K / S) / math.sqrt(T)

    def get_orders(self, state: TradingState) -> List[Order]:
        self._tick += 1

        od_u = state.order_depths.get(self.underlying)
        od_v = state.order_depths.get(self.symbol)
        if od_u is None or od_v is None:
            return []

        S = mid_price(od_u)
        if S is None or S <= 0:
            return []

        T = self._tte()
        m = self._moneyness(S, self.strike, T)
        fair_iv = self.smile.eval(m)

        fair_price = bs_call_price(S, self.strike, T, self.r, fair_iv)

        pos = self.position(state)
        orders: List[Order] = []

        # Market-make around fair price
        bid_iv = fair_iv - self.width
        ask_iv = fair_iv + self.width
        bid_price = int(bs_call_price(S, self.strike, T, self.r, bid_iv))
        ask_price = int(bs_call_price(S, self.strike, T, self.r, ask_iv)) + 1

        buy_cap = self.position_limit - pos
        sell_cap = self.position_limit + pos

        # Take mispriced orders
        for ask in sorted(od_v.sell_orders):
            if ask >= fair_price:
                break
            qty = min(buy_cap, -od_v.sell_orders[ask])
            if qty <= 0:
                break
            orders.append(Order(self.symbol, ask, qty))
            buy_cap -= qty

        for bid in sorted(od_v.buy_orders, reverse=True):
            if bid <= fair_price:
                break
            qty = min(sell_cap, od_v.buy_orders[bid])
            if qty <= 0:
                break
            orders.append(Order(self.symbol, bid, -qty))
            sell_cap -= qty

        # Post passive quotes
        if buy_cap > 0:
            orders.append(Order(self.symbol, bid_price, buy_cap))
        if sell_cap > 0:
            orders.append(Order(self.symbol, ask_price, -sell_cap))

        return orders

    def update_smile(self, smile: VolatilitySmile) -> None:
        """Inject an externally fitted smile (computed across all strikes)."""
        self.smile = smile

    def save(self):
        return {"tick": self._tick, "smile": self.smile.to_dict()}

    def load(self, data):
        self._tick = data.get("tick", 0)
        if "smile" in data:
            self.smile.from_dict(data["smile"])


class DeltaHedger:
    """
    Helper: computes the net delta of a voucher book and returns orders to
    hedge the underlying position to target_delta (usually 0).

    Usage:
        hedger = DeltaHedger("VOLCANIC_ROCK", rock_position_limit)
        hedge_orders = hedger.hedge(state, voucher_positions, voucher_deltas)
    """

    def __init__(self, underlying: Symbol, position_limit: int) -> None:
        self.underlying = underlying
        self.position_limit = position_limit

    def hedge(
        self,
        state: TradingState,
        voucher_net_delta: float,
        target_delta: float = 0.0,
    ) -> List[Order]:
        od = state.order_depths.get(self.underlying)
        if od is None:
            return []

        current_pos = state.position.get(self.underlying, 0)
        # Total delta exposure = voucher delta + underlying position
        total_delta = voucher_net_delta + current_pos
        delta_to_hedge = target_delta - total_delta

        orders = []
        if delta_to_hedge > 0:
            # Need to buy underlying
            remaining = min(int(delta_to_hedge), self.position_limit - current_pos)
            for ask in sorted(od.sell_orders):
                if remaining <= 0:
                    break
                qty = min(remaining, -od.sell_orders[ask])
                orders.append(Order(self.underlying, ask, qty))
                remaining -= qty
        elif delta_to_hedge < 0:
            # Need to sell underlying
            remaining = min(int(-delta_to_hedge), self.position_limit + current_pos)
            for bid in sorted(od.buy_orders, reverse=True):
                if remaining <= 0:
                    break
                qty = min(remaining, od.buy_orders[bid])
                orders.append(Order(self.underlying, bid, -qty))
                remaining -= qty

        return orders
