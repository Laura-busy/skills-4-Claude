"""Datenqualitätsprüfung. Fehlerhafte oder veraltete Daten -> keine Signale (NO_SIGNAL)."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .. import market_calendar as mc


@dataclass
class DataHealth:
    symbol: str
    status: str                       # OK | WARN | STALE | INVALID
    issues: list[str] = field(default_factory=list)
    last_bar: str | None = None
    n_bars: int = 0
    source: str = ""

    @property
    def usable(self) -> bool:
        return self.status in ("OK", "WARN")


def check_daily(df: pd.DataFrame, as_of: pd.Timestamp | None = None,
                max_age_sessions: int = 3) -> DataHealth:
    prov = df.attrs.get("provenance", {})
    sym = prov.get("symbol", "?")
    issues: list[str] = []
    status = "OK"
    if not prov:
        return DataHealth(sym, "INVALID", ["Keine Herkunftsangabe"], n_bars=len(df))
    if prov.get("is_fixture"):
        issues.append("Synthetische Testfixture – nicht für produktive Ansichten")
        status = "INVALID"
    if df.empty:
        return DataHealth(sym, "INVALID", ["Keine Daten"], source=prov.get("source", ""))
    px = df[["Open", "High", "Low", "Close"]]
    if px.isna().any().any():
        issues.append(f"{int(px.isna().any(axis=1).sum())} Bars mit fehlenden Preisen")
        status = "INVALID"
    if (px <= 0).any().any():
        issues.append("Nicht-positive Preise")
        status = "INVALID"
    bad_hl = (df["High"] < df["Low"]) | (df["High"] < df[["Open", "Close"]].max(axis=1) - 1e-9) | \
             (df["Low"] > df[["Open", "Close"]].min(axis=1) + 1e-9)
    if bad_hl.any():
        issues.append(f"{int(bad_hl.sum())} Bars mit inkonsistentem OHLC")
        status = "INVALID"
    if not df.index.is_monotonic_increasing or df.index.has_duplicates:
        issues.append("Zeitindex nicht streng aufsteigend / Duplikate")
        status = "INVALID"
    # Lücken gegenüber NYSE-Kalender
    expected = mc.sessions(df.index[0], df.index[-1])
    missing = expected.difference(pd.DatetimeIndex(df.index.normalize()))
    if len(missing) > 0:
        issues.append(f"{len(missing)} fehlende Handelstage ggü. NYSE-Kalender "
                      f"(z. B. {', '.join(d.strftime('%Y-%m-%d') for d in missing[:3])})")
        if status == "OK":
            status = "WARN"
    rets = df["Close"].pct_change().abs()
    jumps = rets[rets > 0.25]
    if len(jumps):
        issues.append(f"{len(jumps)} Tagesbewegungen >25 % (Split/Datenfehler prüfen)")
        if status == "OK":
            status = "WARN"
    if as_of is not None:
        last = pd.Timestamp(df.index[-1]).normalize()
        age = len(mc.sessions(last, pd.Timestamp(as_of).normalize())) - 1
        if age > max_age_sessions:
            issues.append(f"Daten veraltet: letzter Bar {last.date()}, {age} Handelstage alt")
            if status != "INVALID":
                status = "STALE"
    return DataHealth(sym, status, issues, last_bar=str(pd.Timestamp(df.index[-1]).date()),
                      n_bars=len(df), source=prov.get("source", ""))


def usable_segment(df: pd.DataFrame, max_gap_sessions: int = 5,
                   max_jump: float = 0.25) -> tuple[pd.DataFrame, list[str]]:
    """Liefert den letzten zusammenhängenden Abschnitt ohne schwere Anomalien
    (Lücke > `max_gap_sessions` Handelstage oder Tagessprung > `max_jump`).
    Es werden keine Daten verändert oder interpoliert – nur abgeschnitten."""
    if df.empty:
        return df, ["Keine Daten"]
    sess = mc.sessions(df.index[0], df.index[-1])
    pos = np.searchsorted(sess.values, pd.DatetimeIndex(df.index.normalize()).values)
    gap = np.diff(pos, prepend=pos[0])  # 1 = lückenlos
    jump = df["Close"].pct_change().abs().fillna(0).values
    severe = np.where((gap > max_gap_sessions) | (jump > max_jump))[0]
    notes: list[str] = []
    out = df
    if len(severe):
        cut = int(severe[-1])
        notes.append(f"Schwere Anomalie am {df.index[cut].date()} "
                     f"(Lücke {int(gap[cut])} Sessions / Sprung {jump[cut]:.0%}); "
                     f"verwendet ab {df.index[cut].date()}")
        out = df.iloc[cut:].copy()
        out.attrs = dict(df.attrs)
    return out, notes


def bar_is_valid(o: float, h: float, l: float, c: float) -> bool:
    vals = np.array([o, h, l, c], dtype=float)
    if not np.all(np.isfinite(vals)) or np.any(vals <= 0):
        return False
    return h >= max(o, c) - 1e-9 and l <= min(o, c) + 1e-9 and h >= l
