# Math utilities: Black-Scholes, rolling statistics, z-score, etc.

import math
from collections import deque
from typing import Optional


# ---------------------------------------------------------------------------
# Black-Scholes
# ---------------------------------------------------------------------------

def norm_cdf(x: float) -> float:
    """Standard normal CDF via math.erfc."""
    return 0.5 * math.erfc(-x / math.sqrt(2))


def bs_call_price(S: float, K: float, T: float, r: float, sigma: float) -> float:
    """European call price via Black-Scholes."""
    if T <= 0 or sigma <= 0:
        return max(S - K, 0.0)
    d1 = (math.log(S / K) + (r + 0.5 * sigma**2) * T) / (sigma * math.sqrt(T))
    d2 = d1 - sigma * math.sqrt(T)
    return S * norm_cdf(d1) - K * math.exp(-r * T) * norm_cdf(d2)


def bs_delta(S: float, K: float, T: float, r: float, sigma: float) -> float:
    """Black-Scholes delta for a European call."""
    if T <= 0 or sigma <= 0:
        return 1.0 if S > K else 0.0
    d1 = (math.log(S / K) + (r + 0.5 * sigma**2) * T) / (sigma * math.sqrt(T))
    return norm_cdf(d1)


def implied_vol(
    market_price: float,
    S: float,
    K: float,
    T: float,
    r: float = 0.0,
    tol: float = 1e-6,
    max_iter: int = 200,
) -> Optional[float]:
    """
    Compute implied volatility via bisection.
    Returns None if price is below intrinsic or convergence fails.
    """
    intrinsic = max(S - K * math.exp(-r * T), 0.0)
    if market_price <= intrinsic:
        return None
    lo, hi = 1e-6, 10.0
    for _ in range(max_iter):
        mid = (lo + hi) / 2
        price = bs_call_price(S, K, T, r, mid)
        if abs(price - market_price) < tol:
            return mid
        if price < market_price:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


# ---------------------------------------------------------------------------
# Rolling statistics
# ---------------------------------------------------------------------------

class RollingMean:
    """Online mean over a fixed window."""

    def __init__(self, window: int) -> None:
        self.window = window
        self._buf: deque = deque()
        self._total = 0.0

    def update(self, value: float) -> None:
        self._buf.append(value)
        self._total += value
        if len(self._buf) > self.window:
            self._total -= self._buf.popleft()

    @property
    def value(self) -> Optional[float]:
        if not self._buf:
            return None
        return self._total / len(self._buf)

    @property
    def ready(self) -> bool:
        return len(self._buf) >= self.window

    def to_dict(self) -> dict:
        return {"buf": list(self._buf), "total": self._total}

    def from_dict(self, d: dict) -> None:
        self._buf = deque(d["buf"])
        self._total = d["total"]


class RollingStd:
    """Online mean + std via Welford's algorithm over a fixed window."""

    def __init__(self, window: int) -> None:
        self.window = window
        self._buf: deque = deque()

    def update(self, value: float) -> None:
        self._buf.append(value)
        if len(self._buf) > self.window:
            self._buf.popleft()

    @property
    def mean(self) -> Optional[float]:
        if not self._buf:
            return None
        return sum(self._buf) / len(self._buf)

    @property
    def std(self) -> Optional[float]:
        if len(self._buf) < 2:
            return None
        m = self.mean
        variance = sum((x - m) ** 2 for x in self._buf) / len(self._buf)
        return math.sqrt(variance)

    @property
    def zscore(self) -> Optional[float]:
        m, s = self.mean, self.std
        if m is None or s is None or s == 0:
            return None
        last = self._buf[-1]
        return (last - m) / s

    @property
    def ready(self) -> bool:
        return len(self._buf) >= self.window

    def to_dict(self) -> dict:
        return {"buf": list(self._buf)}

    def from_dict(self, d: dict) -> None:
        self._buf = deque(d["buf"])


# ---------------------------------------------------------------------------
# Order book helpers
# ---------------------------------------------------------------------------

def best_bid(order_depth) -> Optional[int]:
    if not order_depth.buy_orders:
        return None
    return max(order_depth.buy_orders)


def best_ask(order_depth) -> Optional[int]:
    if not order_depth.sell_orders:
        return None
    return min(order_depth.sell_orders)


def mid_price(order_depth) -> Optional[float]:
    bid, ask = best_bid(order_depth), best_ask(order_depth)
    if bid is None or ask is None:
        return None
    return (bid + ask) / 2


def vwap(order_depth, depth: int = 3) -> Optional[float]:
    """Volume-weighted average price across top `depth` levels on each side."""
    total_qty = 0
    total_val = 0.0
    for price, qty in sorted(order_depth.buy_orders.items(), reverse=True)[:depth]:
        total_qty += qty
        total_val += price * qty
    for price, qty in sorted(order_depth.sell_orders.items())[:depth]:
        qty = abs(qty)
        total_qty += qty
        total_val += price * qty
    if total_qty == 0:
        return None
    return total_val / total_qty
