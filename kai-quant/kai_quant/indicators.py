"""Deterministische technische Indikatoren (kausal: Wert bei t nutzt nur Daten <= t)."""
from __future__ import annotations

import numpy as np
import pandas as pd


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def rsi(s: pd.Series, n: int = 14) -> pd.Series:
    d = s.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = up / dn.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    return out.where(dn != 0, 100.0).where(up.notna())


def roc(s: pd.Series, n: int) -> pd.Series:
    return s / s.shift(n) - 1


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    prev = df["Close"].shift(1)
    tr = pd.concat([df["High"] - df["Low"], (df["High"] - prev).abs(), (df["Low"] - prev).abs()], axis=1).max(axis=1)
    return tr.rolling(n, min_periods=n).mean()


def realized_vol(s: pd.Series, n: int = 20) -> pd.Series:
    return s.pct_change().rolling(n, min_periods=n).std() * np.sqrt(252)


def drawdown_from_high(s: pd.Series, n: int = 252) -> pd.Series:
    return s / s.rolling(n, min_periods=1).max() - 1
