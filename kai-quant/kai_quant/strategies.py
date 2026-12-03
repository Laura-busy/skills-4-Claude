"""Versionierte, deterministische Strategieregeln (nur Long, kein Hebel).

Jede Strategie liefert eine Zielposition je Handelstag (1 = investiert, 0 = flat),
berechnet auf dem Schlusskurs von Tag t. Ausführung frühestens zur Eröffnung
von Tag t+1 (siehe validation.py / session.py) -> kein Look-ahead.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import pandas as pd

from . import indicators as ind
from . import market_calendar as mc


@dataclass(frozen=True)
class StrategySpec:
    key: str
    name: str
    version: str
    horizon: str
    rule: str
    defaults: dict
    grid: dict = field(default_factory=dict)
    fn: Callable[..., pd.Series] | None = None

    def target(self, df: pd.DataFrame, **params) -> pd.Series:
        p = {**self.defaults, **params}
        t = self.fn(df, **p)
        return t.fillna(0).astype(int).clip(0, 1)

    def warmup(self, **params) -> int:
        p = {**self.defaults, **params}
        return int(max([v for v in p.values() if isinstance(v, (int, np.integer))] + [1]))


def _trend_sma(df, fast: int, slow: int) -> pd.Series:
    c = df["Close"]
    f, s = ind.sma(c, fast), ind.sma(c, slow)
    t = ((c > s) & (f > s)).astype(float)
    return t.where(s.notna())


def _momentum(df, lookback: int, filter_sma: int) -> pd.Series:
    c = df["Close"]
    r, s = ind.roc(c, lookback), ind.sma(c, filter_sma)
    t = ((r > 0) & (c > s)).astype(float)
    return t.where(r.notna() & s.notna())


def _mean_reversion(df, rsi_n: int, entry: int, exit_sma: int, regime_sma: int) -> pd.Series:
    c = df["Close"].values
    r = ind.rsi(df["Close"], rsi_n).values
    ex = ind.sma(df["Close"], exit_sma).values
    reg = ind.sma(df["Close"], regime_sma).values
    out = np.full(len(c), np.nan)
    pos = 0
    for i in range(len(c)):
        if np.isnan(r[i]) or np.isnan(ex[i]) or np.isnan(reg[i]):
            continue
        if pos == 0 and r[i] < entry and c[i] > reg[i]:
            pos = 1
        elif pos == 1 and (c[i] > ex[i] or c[i] < reg[i]):
            pos = 0
        out[i] = pos
    return pd.Series(out, index=df.index)


def _breakout(df, entry_n: int, exit_n: int) -> pd.Series:
    hi = df["High"].rolling(entry_n, min_periods=entry_n).max().shift(1).values
    lo = df["Low"].rolling(exit_n, min_periods=exit_n).min().shift(1).values
    c = df["Close"].values
    out = np.full(len(c), np.nan)
    pos = 0
    for i in range(len(c)):
        if np.isnan(hi[i]) or np.isnan(lo[i]):
            continue
        if pos == 0 and c[i] > hi[i]:
            pos = 1
        elif pos == 1 and c[i] < lo[i]:
            pos = 0
        out[i] = pos
    return pd.Series(out, index=df.index)


def _santa_claus(df, pre_days: int = 0) -> pd.Series:
    """Investiert, wenn der NÄCHSTE Handelstag im Santa-Claus-Fenster liegt.
    Der Börsenkalender ist im Voraus bekannt -> kein Look-ahead."""
    idx = pd.DatetimeIndex(df.index.normalize())
    window: set[pd.Timestamp] = set()
    for y in range(idx[0].year - 1, idx[-1].year + 1):
        w = mc.santa_claus_window(y)
        if pre_days:
            before = mc.sessions(w[0] - pd.Timedelta(days=20), w[0] - pd.Timedelta(days=1))[-pre_days:]
            w = list(before) + w
        window.update(w)
    sess = mc.sessions(idx[0], idx[-1] + pd.Timedelta(days=10))
    nxt = sess[np.minimum(np.searchsorted(sess.values, idx.values, side="right"), len(sess) - 1)]
    return pd.Series([1.0 if d in window else 0.0 for d in nxt], index=df.index)


STRATEGIES: dict[str, StrategySpec] = {
    s.key: s for s in [
        StrategySpec("trend_sma", "ETF-Trendfolge (SMA)", "1.0.0", "Wochen bis Monate",
                     "Long, wenn Close > SMA(slow) und SMA(fast) > SMA(slow); sonst flat.",
                     {"fast": 50, "slow": 200}, {"fast": [20, 50, 100], "slow": [150, 200, 250]}, _trend_sma),
        StrategySpec("momentum", "Absolutes Momentum", "1.0.0", "Wochen bis Monate",
                     "Long, wenn Rendite über `lookback` Tage > 0 und Close > SMA(filter_sma).",
                     {"lookback": 126, "filter_sma": 100}, {"lookback": [63, 126, 252], "filter_sma": [50, 100, 200]},
                     _momentum),
        StrategySpec("mean_reversion", "Mean Reversion (RSI) im Aufwärtsregime", "1.0.0", "Tage",
                     "Long, wenn RSI(rsi_n) < entry und Close > SMA(regime_sma); Exit bei Close > SMA(exit_sma) "
                     "oder Close < SMA(regime_sma).",
                     {"rsi_n": 2, "entry": 10, "exit_sma": 5, "regime_sma": 200},
                     {"entry": [5, 10, 20], "exit_sma": [5, 10]}, _mean_reversion),
        StrategySpec("breakout", "Donchian-Breakout / Swing", "1.0.0", "Tage bis Wochen",
                     "Long, wenn Close > Hoch der letzten `entry_n` Tage; Exit bei Close < Tief der letzten `exit_n` Tage.",
                     {"entry_n": 55, "exit_n": 20}, {"entry_n": [20, 55, 100], "exit_n": [10, 20]}, _breakout),
        StrategySpec("santa_claus", "Saisonal: Santa-Claus-Fenster", "1.0.0", "7 Handelstage",
                     "Investiert über die letzten 5 Dezember- und ersten 2 Januar-Handelstage (NYSE-Kalender).",
                     {"pre_days": 0}, {"pre_days": [0, 3]}, _santa_claus),
    ]
}


def get(key: str) -> StrategySpec:
    if key not in STRATEGIES:
        raise KeyError(f"Unbekannte Strategie: {key}")
    return STRATEGIES[key]
