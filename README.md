# valar-moghulis — IMC Prosperity 4 Trading Bot

## Quick start

```bash
# 1. Clone (include the visualizer submodule — only needed once)
git clone --recurse-submodules https://github.com/ArivoliR/valar-moghulis.git
cd valar-moghulis

# 2. Python deps
pip install -r requirements.txt

# 3. Visualizer (one-time setup)
cd visualizer && pnpm install && cd ..

# 4. Run a backtest (once round data is available via prosperity3bt)
python backtesting/run_backtest.py --round 1 --day -2
# log is saved to logs/r1d-2.log

# 5. Open the visualizer, drag and drop the log file
cd visualizer && pnpm dev
# → http://localhost:5173
```

> After the initial clone, `git pull` is all you need — no special flags.

## Repo structure

```
trader.py               ← Main submission file. Edit this each round.
datamodel.py            ← Platform types (keep in sync with competition version)
strategies/
  base.py               ← MarketMakingStrategy, SignalStrategy, Signal enum
  market_making.py      ← StaticFairValueMM, MidPriceMM, MeanReversionMM
  mean_reversion.py     ← ZScoreReversion (SQUID_INK, VOLCANIC_ROCK)
  basket_arb.py         ← BasketArbStrategy, CrossBasketSpreadArb
  conversion_arb.py     ← ConversionArbStrategy (MACARONS/ORCHIDS)
  options.py            ← VoucherMMStrategy, DeltaHedger, VolatilitySmile (B-S)
  signal_copy.py        ← BotFollowStrategy, InsiderFollowStrategy
utils/
  logger.py             ← jmerle-compatible compressed logger (required for visualizer)
  math_utils.py         ← Black-Scholes, RollingStd/Mean, order book helpers
backtesting/
  run_backtest.py       ← prosperity3bt wrapper
  gridsearch.py         ← Parameter grid search
analysis/
  eda_template.ipynb    ← EDA notebook (price stationarity, z-score, bot analysis)
rounds/
  round1/trader.py      ← Archived submissions per round
  round2/trader.py
  ...
logs/                   ← Backtest outputs (git-ignored)
```

## Workflow

1. **Explore the data** — run EDA notebook after your first backtest of a round.
2. **Write strategy** — pick the right base class:
   - Stationary price → `StaticFairValueMM`
   - Slow drift → `MidPriceMM`
   - Mean-reverting with spikes → `ZScoreReversion`
   - Basket vs components → `BasketArbStrategy`
   - Conversion market → `ConversionArbStrategy`
   - Call options/vouchers → `VoucherMMStrategy` + `DeltaHedger`
   - Named bot signal → `BotFollowStrategy`
3. **Tune** — put all constants in `PARAMS`, run `gridsearch.py`.
4. **Archive** — copy `trader.py` to `rounds/roundN/trader.py` before next round.

## Execution schema (Take → Clear → Make)

Every market-making strategy follows this order within each tick:

1. **Take** — aggress any resting order that is clearly mispriced vs fair value.
2. **Clear** — reduce existing inventory at 0-EV or better prices.
3. **Make** — post passive bid/ask quotes around fair value to earn the spread.

## State persistence

`traderData` is a JSON string persisted across ticks. Size limit is ~3750 chars total.
Each strategy implements `save()` / `load()`. Keep rolling windows short and use `int` over `float` where possible.

## Key references

| Resource | Link |
|---|---|
| Official wiki | https://imc-prosperity.notion.site/prosperity-4-wiki |
| Visualizer | `cd visualizer && pnpm install && pnpm dev` → http://localhost:5173 |
| Backtester (PyPI) | `pip install prosperity3bt` |
| Fundamentals PDF | https://github.com/youalreadycan/prosperity-fundamentals |
| jmerle P3 repo (25th) | https://github.com/jmerle/imc-prosperity-3 |
| ericcccsliu P2 repo (2nd) | https://github.com/ericcccsliu/imc-prosperity-2 |
| CarterT27 P3 repo (9th) | https://github.com/CarterT27/imc-prosperity-3 |
| Log analyser tool | https://prosperity.equirag.com |
