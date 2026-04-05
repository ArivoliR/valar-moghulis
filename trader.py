# Main Trader class — the only file the platform evaluates.
# Edit this file (or copy it into the submission portal) each round.
#
# Architecture:
#   - One Strategy object per symbol, instantiated in __init__
#   - State persistence via traderData (JSON)
#   - jmerle-compatible compressed logging for the visualizer

import json
from typing import Dict, List

from datamodel import Order, TradingState
from utils.logger import Logger

# ── Import whatever strategies you need ──────────────────────────────────────
from strategies.market_making import StaticFairValueMM, MidPriceMM
from strategies.mean_reversion import ZScoreReversion
from strategies.basket_arb import BasketArbStrategy
from strategies.conversion_arb import ConversionArbStrategy
from strategies.options import VoucherMMStrategy, DeltaHedger, VolatilitySmile
from strategies.signal_copy import BotFollowStrategy
from strategies.base import Strategy

logger = Logger()

# ── Tunable parameters ────────────────────────────────────────────────────────
# Put every numeric constant here so you can grid-search them with the backtester.
#
# IMPORTANT: Product names below are PLACEHOLDERS based on Prosperity 3.
# Update symbol names + position limits once the Prosperity 4 wiki goes live
# on April 14. Check: https://imc-prosperity.notion.site/prosperity-4-wiki
PARAMS: Dict = {
    # Round 1 — fill in actual symbols from the wiki on April 14
    # "SYMBOL_STATIONARY": {"fair": 10_000, "width": 2},
    # "SYMBOL_DRIFTING":   {"width": 2},
    # "SYMBOL_MEANREV":    {"window": 150, "threshold": 1.0, "exit": 0.0},
}


class Trader:
    def __init__(self, params: Dict = PARAMS) -> None:
        self.params = params
        self.strategies: Dict[str, Strategy] = self._build_strategies()

    def _build_strategies(self) -> Dict[str, Strategy]:
        p = self.params
        strats: Dict[str, Strategy] = {}

        # ── Round 1 ──────────────────────────────────────────────────────────
        # Uncomment and fill in actual product names + limits on April 14.
        #
        # Stationary product (e.g. fair value ~10000, just market make):
        # if "SYMBOL_STATIONARY" in p:
        #     strats["SYMBOL_STATIONARY"] = StaticFairValueMM(
        #         "SYMBOL_STATIONARY",
        #         position_limit=50,           # check wiki
        #         fair=p["SYMBOL_STATIONARY"]["fair"],
        #         width=p["SYMBOL_STATIONARY"]["width"],
        #     )
        #
        # Slowly drifting product (use current mid as fair value):
        # if "SYMBOL_DRIFTING" in p:
        #     strats["SYMBOL_DRIFTING"] = MidPriceMM("SYMBOL_DRIFTING", position_limit=50)
        #
        # Mean-reverting product (z-score entry/exit):
        # if "SYMBOL_MEANREV" in p:
        #     sp = p["SYMBOL_MEANREV"]
        #     strats["SYMBOL_MEANREV"] = ZScoreReversion(
        #         "SYMBOL_MEANREV",
        #         position_limit=50,
        #         window=sp["window"],
        #         threshold=sp["threshold"],
        #         exit_threshold=sp["exit"],
        #     )

        # ── Round 2 ──────────────────────────────────────────────────────────
        # Uncomment and configure once you have Round 2 data.
        #
        # PICNIC_BASKET1 = 6*CROISSANTS + 3*JAMS + 1*DJEMBES
        # PICNIC_BASKET2 = 4*CROISSANTS + 2*JAMS
        #
        # strats["PICNIC_BASKET1"] = BasketArbStrategy(
        #     "PICNIC_BASKET1",
        #     components={"CROISSANTS": 6, "JAMS": 3, "DJEMBES": 1},
        #     position_limits={
        #         "PICNIC_BASKET1": 60, "CROISSANTS": 250,
        #         "JAMS": 350, "DJEMBES": 60,
        #     },
        # )

        # ── Round 3 ──────────────────────────────────────────────────────────
        # VOLCANIC_ROCK options — configure strike/TTE once wiki is published.
        #
        # strats["VOLCANIC_ROCK_VOUCHER_10000"] = VoucherMMStrategy(
        #     "VOLCANIC_ROCK_VOUCHER_10000",
        #     underlying_symbol="VOLCANIC_ROCK",
        #     position_limit=200,
        #     strike=10_000,
        #     tte_start=7.0,
        #     tte_per_tick=1/252,
        # )
        # self.delta_hedger = DeltaHedger("VOLCANIC_ROCK", 400)

        # ── Round 4 ──────────────────────────────────────────────────────────
        # strats["MAGNIFICENT_MACARONS"] = ConversionArbStrategy(
        #     "MAGNIFICENT_MACARONS", position_limit=75, conversion_limit=10
        # )

        # ── Round 5 ──────────────────────────────────────────────────────────
        # strats["SQUID_INK_FOLLOW"] = BotFollowStrategy(
        #     "SQUID_INK", position_limit=50, bot_name="Olivia"
        # )

        return strats

    # ── State persistence ─────────────────────────────────────────────────────

    def _load_state(self, trader_data: str) -> None:
        if not trader_data:
            return
        try:
            data = json.loads(trader_data)
        except Exception:
            return
        for name, strategy in self.strategies.items():
            if name in data:
                strategy.load(data[name])

    def _save_state(self) -> str:
        return json.dumps({name: s.save() for name, s in self.strategies.items()})

    # ── Main entry point ──────────────────────────────────────────────────────

    def run(self, state: TradingState):
        self._load_state(state.traderData)

        all_orders: Dict[str, List[Order]] = {}
        conversions = 0

        for symbol, strategy in self.strategies.items():
            if symbol not in state.order_depths:
                continue
            try:
                orders = strategy.get_orders(state)
                if orders:
                    all_orders[symbol] = orders
            except Exception as e:
                logger.print(f"[ERROR] {symbol}: {e}")

        # Conversion arb (round 4+)
        conv_strat = self.strategies.get("MAGNIFICENT_MACARONS")
        if conv_strat is not None and hasattr(conv_strat, "get_conversions"):
            conversions = conv_strat.get_conversions(state)

        trader_data = self._save_state()
        logger.flush(state, all_orders, conversions, trader_data)
        return all_orders, conversions, trader_data
