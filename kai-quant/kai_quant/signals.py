"""Signal-Center: hypothetische Modellereignisse BUY/SELL/HOLD/NO_SIGNAL.

Ein Signal ist KEINE Kaufempfehlung. Jedes Signal trägt Zeit, Datenquelle,
Regel, Parameter, Risikohinweis und Gültigkeit.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import pandas as pd

from . import market_calendar as mc
from . import strategies as st
from .data.quality import check_daily

RISK_NOTE = ("Hypothetisches Modellsignal aus historischen Daten. Keine Anlageempfehlung, "
             "keine Gewinngarantie. Ausführung frühestens zur nächsten Eröffnung; Stopps sind "
             "keine garantierten Ausführungspreise.")


@dataclass
class Signal:
    symbol: str
    strategy: str
    strategy_version: str
    action: str                 # BUY | SELL | HOLD | NO_SIGNAL
    state: str                  # LONG | FLAT | UNKNOWN
    bar_date: str               # Datum des Schlusskurses, auf dem das Signal basiert
    valid_for_session: str      # nächste handelbare Session (Ausführung frühestens dann)
    rule: str
    params: dict
    data_source: str
    reason: str
    risk_note: str = RISK_NOTE

    def to_dict(self) -> dict:
        return asdict(self)


def generate(df: pd.DataFrame, strategy_key: str, as_of: pd.Timestamp | None = None,
             params: dict | None = None, max_age_sessions: int = 3) -> Signal:
    spec = st.get(strategy_key)
    p = {**spec.defaults, **(params or {})}
    prov = df.attrs.get("provenance", {})
    sym = prov.get("symbol", "?")
    hist = df if as_of is None else df.loc[: pd.Timestamp(as_of)]
    hist.attrs = dict(df.attrs)

    def no_signal(reason: str, bar: str = "-") -> Signal:
        return Signal(sym, spec.key, spec.version, "NO_SIGNAL", "UNKNOWN", bar, "-", spec.rule, p,
                      prov.get("source", "unbekannt"), reason)

    if hist.empty:
        return no_signal("Keine Daten bis zum Stichtag")
    health = check_daily(hist, as_of=as_of, max_age_sessions=max_age_sessions)
    if not health.usable:
        return no_signal(f"Datenqualität {health.status}: {'; '.join(health.issues)}",
                         str(hist.index[-1].date()))
    raw = spec.fn(hist, **p)
    if len(raw) < 2 or pd.isna(raw.iloc[-1]):
        return no_signal("Zu wenig Historie für Indikatoren (Warm-up)", str(hist.index[-1].date()))
    now, prev = int(raw.iloc[-1]), int(raw.fillna(0).iloc[-2])
    action = "BUY" if now == 1 and prev == 0 else "SELL" if now == 0 and prev == 1 else "HOLD"
    bar = hist.index[-1]
    return Signal(sym, spec.key, spec.version, action, "LONG" if now else "FLAT", str(bar.date()),
                  str(mc.next_session(bar).date()), spec.rule, p, prov.get("source", "?"),
                  f"Zielposition gestern={prev}, heute={now}")
