# Named-bot signal copying strategy.
# In Prosperity, certain bots follow deterministic strategies and their trades
# are visible in market_trades. In round 5, counterparties are deanonymized,
# letting you identify and copy their direction.
#
# Bots seen in past competitions:
#   Prosperity 2: Rihanna, Vladimir, Vinnie (ROSES, CHOCOLATE, COCONUT)
#   Prosperity 3: Olivia (insider — SQUID_INK, CROISSANTS)

from typing import List, Optional

from datamodel import Order, Symbol, TradingState
from strategies.base import Signal, SignalStrategy


class BotFollowStrategy(SignalStrategy):
    """
    Copies the directional trades of a specific named counterparty.

    Logic:
    - When the target bot buys → LONG
    - When the target bot sells → SHORT
    - Tracks a rolling window of recent bot trade net direction
      to smooth noisy signals.

    Args:
        symbol         : product to trade
        position_limit : max position
        bot_name       : counterparty name to follow (as it appears in Trade.buyer/seller)
        window         : number of recent bot trades to aggregate direction over
        threshold      : net direction threshold to enter (avoids noise)
    """

    def __init__(
        self,
        symbol: Symbol,
        position_limit: int,
        bot_name: str,
        window: int = 10,
        threshold: int = 1,
    ) -> None:
        super().__init__(symbol, position_limit)
        self.bot_name = bot_name
        self._window = window
        self._threshold = threshold
        self._history: List[int] = []  # +1 = buy, -1 = sell

    def get_signal(self, state: TradingState) -> Signal:
        trades = state.market_trades.get(self.symbol, [])

        for trade in trades:
            if trade.buyer == self.bot_name:
                self._history.append(1)
            elif trade.seller == self.bot_name:
                self._history.append(-1)

        # Keep only the last `window` signals
        if len(self._history) > self._window:
            self._history = self._history[-self._window:]

        if not self._history:
            return Signal.NEUTRAL

        net = sum(self._history)
        if net >= self._threshold:
            return Signal.LONG
        elif net <= -self._threshold:
            return Signal.SHORT
        return Signal.NEUTRAL

    def save(self):
        return {"history": self._history}

    def load(self, data):
        self._history = data.get("history", [])


class InsiderFollowStrategy(SignalStrategy):
    """
    Identifies the best-performing counterparty from market_trades and follows them.
    For rounds where counterparties are deanonymized but you don't know who the
    insider is in advance.

    Tracks each counterparty's net profit proxy (buys at low price = profitable signal)
    and follows whoever has the highest net profitable-trade fraction.

    Simpler alternative: hardcode the known insider name once identified in research.
    """

    def __init__(
        self,
        symbol: Symbol,
        position_limit: int,
        min_trades: int = 20,
        eval_window: int = 50,
    ) -> None:
        super().__init__(symbol, position_limit)
        self._min_trades = min_trades
        self._eval_window = eval_window
        self._bot_trades: dict = {}  # bot_name -> list of (direction, price)
        self._best_bot: Optional[str] = None

    def _update(self, state: TradingState) -> None:
        trades = state.market_trades.get(self.symbol, [])
        for trade in trades:
            for name, direction in [(trade.buyer, 1), (trade.seller, -1)]:
                if name in ("", "SUBMISSION"):
                    continue
                if name not in self._bot_trades:
                    self._bot_trades[name] = []
                self._bot_trades[name].append((direction, trade.price))
                if len(self._bot_trades[name]) > self._eval_window:
                    self._bot_trades[name].pop(0)

    def _score_bot(self, name: str) -> float:
        """Fraction of trades where bot bought below subsequent prices (rough proxy)."""
        trades = self._bot_trades.get(name, [])
        if len(trades) < self._min_trades:
            return 0.0
        # Simple score: fraction of buys (positive direction) that were below mean price
        prices = [p for _, p in trades]
        mean_p = sum(prices) / len(prices)
        correct = sum(1 for d, p in trades if (d == 1 and p < mean_p) or (d == -1 and p > mean_p))
        return correct / len(trades)

    def get_signal(self, state: TradingState) -> Signal:
        self._update(state)

        # Re-evaluate best bot periodically
        if self._bot_trades:
            scores = {name: self._score_bot(name) for name in self._bot_trades}
            self._best_bot = max(scores, key=scores.get)
            if scores[self._best_bot] < 0.55:  # not convincingly better than random
                return Signal.NEUTRAL

        if self._best_bot is None:
            return Signal.NEUTRAL

        recent = self._bot_trades.get(self._best_bot, [])[-5:]
        if not recent:
            return Signal.NEUTRAL

        net = sum(d for d, _ in recent)
        if net > 0:
            return Signal.LONG
        elif net < 0:
            return Signal.SHORT
        return Signal.NEUTRAL

    def save(self):
        return {"bot_trades": self._bot_trades, "best_bot": self._best_bot}

    def load(self, data):
        self._bot_trades = data.get("bot_trades", {})
        self._best_bot = data.get("best_bot")
