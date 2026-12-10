"""Moving average crossover backtest with honest frictions.

Rules:
  * signal decided on the close of day t
  * order filled at the OPEN of day t+1 (next bar)
  * 0.1% fees plus slippage charged on every buy and every sell
  * the last 30% of the history is held out as out of sample
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def run(df: pd.DataFrame, fast: int = 50, slow: int = 200, cost: float = 0.001, oos: float = 0.30) -> dict:
    o, c = df["Open"], df["Close"]
    sig = (c.rolling(fast).mean() > c.rolling(slow).mean()).astype(int)
    sig[c.rolling(slow).mean().isna()] = 0
    pos = sig.shift(1).fillna(0)          # held during bar t, filled at open t
    prev = pos.shift(1).fillna(0)

    held = (pos == 1) & (prev == 1)
    enter = (pos == 1) & (prev == 0)
    exit_ = (pos == 0) & (prev == 1)

    r = pd.Series(0.0, index=df.index)
    r[held] = (c / c.shift(1) - 1)[held]
    r[enter] = (c / o - 1)[enter] - cost
    r[exit_] = (o / c.shift(1) - 1)[exit_] - cost

    bh = (c / c.shift(1) - 1).fillna(0)
    trades = int((pos.diff().abs() == 1).sum())

    split = int(len(df) * (1 - oos))
    res = {
        "fast": fast, "slow": slow, "cost": cost,
        "start": df.index[0].date(), "split": df.index[split].date(), "end": df.index[-1].date(),
        "trades": trades,
        "exposure": float(pos.mean()),
        "equity": (1 + r).cumprod(), "bh_equity": (1 + bh).cumprod(),
        "rows": {},
    }
    for label, sl in (("Full", slice(None)), ("In sample", slice(0, split)), ("Out of sample", slice(split, None))):
        res["rows"][label] = (_stats(r.iloc[sl]), _stats(bh.iloc[sl]))
    return res


def _stats(r: pd.Series) -> dict:
    if len(r) < 2:
        return {"ret": np.nan, "cagr": np.nan, "sharpe": np.nan, "mdd": np.nan}
    eq = (1 + r).cumprod()
    years = len(r) / 252
    sd = r.std()
    return {
        "ret": eq.iloc[-1] - 1,
        "cagr": eq.iloc[-1] ** (1 / years) - 1 if years > 0 else np.nan,
        "sharpe": r.mean() / sd * np.sqrt(252) if sd > 0 else np.nan,
        "mdd": (eq / eq.cummax() - 1).min(),
    }
