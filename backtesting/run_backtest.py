#!/usr/bin/env python3
"""
Convenience wrapper around prosperity3bt (jmerle's open-source backtester).

Install:
    pip install prosperity3bt

Usage:
    python backtesting/run_backtest.py --round 1 --day 1
    python backtesting/run_backtest.py --round 1 --day 1 --out logs/r1d1.log

The output log is compatible with the visualizer at:
    https://jmerle.github.io/imc-prosperity-3-visualizer/
"""

import argparse
import subprocess
import sys
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Run local backtest via prosperity3bt")
    parser.add_argument("--round", "-r", type=int, required=True, help="Round number (1-5)")
    parser.add_argument("--day",   "-d", type=int, required=True, help="Day number (-2, -1, 0, 1, 2, 3)")
    parser.add_argument("--trader", "-t", default="trader.py", help="Path to trader file")
    parser.add_argument("--out",   "-o", default=None, help="Output log file path")
    args = parser.parse_args()

    out_path = args.out or f"logs/r{args.round}d{args.day}.log"
    Path("logs").mkdir(exist_ok=True)

    cmd = [
        sys.executable, "-m", "prosperity3bt",
        args.trader,
        str(args.round),
        "--day", str(args.day),
        "--out", out_path,
        "--print",
    ]

    print(f"Running: {' '.join(cmd)}")
    result = subprocess.run(cmd)
    if result.returncode == 0:
        print(f"\nLog written to: {out_path}")
        print("Open in visualizer: https://jmerle.github.io/imc-prosperity-3-visualizer/")


if __name__ == "__main__":
    main()
