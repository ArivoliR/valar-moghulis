#!/usr/bin/env python3
"""
Grid search over PARAMS using prosperity3bt.

Usage:
    python backtesting/gridsearch.py --round 1

Define your search space in the SEARCH_SPACE dict below.
Results are printed ranked by total PnL.
"""

import itertools
import sys
import os
from copy import deepcopy
from typing import Any, Dict, List, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

try:
    import prosperity3bt
except ImportError:
    print("prosperity3bt not installed. Run: pip install prosperity3bt")
    sys.exit(1)

from trader import PARAMS, Trader

# ── Define search space ───────────────────────────────────────────────────────
# Each key matches a key in PARAMS, each value is a list of candidate values.
SEARCH_SPACE: Dict[str, Dict[str, List[Any]]] = {
    "RAINFOREST_RESIN": {
        "width": [1, 2, 3, 4],
    },
    "SQUID_INK": {
        "window":    [50, 100, 150, 200],
        "threshold": [0.5, 1.0, 1.5, 2.0],
    },
}

ROUND = 1
DAYS  = [-2, -1, 0]  # which days to backtest over


def flatten_search_space(space: Dict) -> Tuple[List[Tuple], List[Dict]]:
    """Returns (param_tuples, param_dicts) for all combinations."""
    keys = []
    values = []
    for product, pdict in space.items():
        for param, vals in pdict.items():
            keys.append((product, param))
            values.append(vals)

    combinations = list(itertools.product(*values))
    result = []
    for combo in combinations:
        d = deepcopy(PARAMS)
        for (product, param), val in zip(keys, combo):
            if product not in d:
                d[product] = {}
            d[product][param] = val
        result.append(d)
    return combinations, result


def run_backtest_in_process(params: Dict, round_num: int, days: List[int]) -> float:
    """Run backtest for given params, return total PnL across all days."""
    import io
    from contextlib import redirect_stdout

    total_pnl = 0.0
    trader = Trader(params=params)

    for day in days:
        try:
            from prosperity3bt.runner import run_backtest
            result = run_backtest(trader, round_num, day)
            total_pnl += result.total_profit
        except Exception as e:
            print(f"  Error on day {day}: {e}")

    return total_pnl


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--round", "-r", type=int, default=ROUND)
    args = parser.parse_args()

    combos, param_dicts = flatten_search_space(SEARCH_SPACE)
    print(f"Testing {len(param_dicts)} parameter combinations over round {args.round}, days {DAYS}...\n")

    results = []
    for i, params in enumerate(param_dicts):
        pnl = run_backtest_in_process(params, args.round, DAYS)
        results.append((pnl, combos[i], params))
        print(f"[{i+1}/{len(param_dicts)}] PnL={pnl:.1f}  params={combos[i]}")

    results.sort(key=lambda x: x[0], reverse=True)
    print("\n── Top 10 ────────────────────────────────────────")
    for pnl, combo, _ in results[:10]:
        print(f"  PnL={pnl:.1f}  {combo}")


if __name__ == "__main__":
    main()
