"""Strategievalidierung mit backtesting.py 0.6.6 (geprüft, siehe REPO_AUDIT.md).

- Ausführung: Marktorders zur Eröffnung des Folgetags (trade_on_close=False).
- Kosten: IBKR-Kommissionsannahme + Auto-FX + Spread/Slippage je Seite.
- Walk-forward: Parameter nur auf Trainingsfenster gewählt, Bewertung auf dem
  folgenden, nie gesehenen Testfenster. Finale Holdout-Periode wird nie für die
  Auswahl genutzt.
- Benchmark: Buy-and-hold desselben Instruments im selben Fenster mit Kosten.
- Währung: Instrument in USD. Mangels historischer USDCHF-Daten in der
  Offline-Umgebung wird CHF über eine konstante ANNAHME umgerechnet und das
  Währungsrisiko als Stressszenario ausgewiesen (nicht als Marktdatum).
"""
from __future__ import annotations

import itertools
import warnings
from dataclasses import dataclass

import numpy as np
import pandas as pd
from backtesting import Strategy
from backtesting.lib import FractionalBacktest

from . import strategies as st
from .config import FeeAssumptions
from .fees import backtesting_commission

FRACTIONAL_UNIT = 1e-4  # kleinste handelbare Stückelung: 0.0001 Anteile (Annahme)
SHARPE_NOTE = "Sharpe = Mittelwert/Std. der täglichen Renditen * sqrt(252), risikofreier Zins = 0 (Annahme)."


class _TargetStrategy(Strategy):
    target = None        # np.ndarray 0/1, berechnet auf Close t
    trade_start = 0      # Index ab dem gehandelt werden darf (Warm-up davor)

    def init(self):
        pass

    def next(self):
        i = len(self.data) - 1
        t = int(self.target[i])
        if i < self.trade_start:
            return
        if t == 1 and not self.position:
            self.buy(size=0.97)  # 97 % des Kapitals, Reserve für Kosten
        elif t == 0 and self.position:
            self.position.close()


@dataclass
class Metrics:
    start: str
    end: str
    net_return_pct: float
    cagr_pct: float
    max_drawdown_pct: float
    sharpe: float
    n_trades: int
    win_rate_pct: float
    max_losing_streak: int
    exposure_pct: float
    avg_trade_pct: float
    total_costs_usd: float

    def to_dict(self):
        return self.__dict__.copy()


def _metrics(equity: pd.Series, trades: pd.DataFrame, n_bars: int, costs: float) -> Metrics:
    equity = equity.dropna()
    r = equity.pct_change().dropna()
    years = max((equity.index[-1] - equity.index[0]).days / 365.25, 1e-9)
    net = equity.iloc[-1] / equity.iloc[0] - 1
    dd = (equity / equity.cummax() - 1).min()
    sharpe = float(r.mean() / r.std() * np.sqrt(252)) if r.std() > 0 else 0.0
    wins = (trades["PnL"] > 0) if len(trades) else pd.Series(dtype=bool)
    streak = best = 0
    for w in wins:
        streak = 0 if w else streak + 1
        best = max(best, streak)
    held = 0
    for _, t in trades.iterrows():
        held += int(t["ExitBar"]) - int(t["EntryBar"])
    return Metrics(str(equity.index[0].date()), str(equity.index[-1].date()), net * 100,
                   ((1 + net) ** (1 / years) - 1) * 100, dd * 100, sharpe, len(trades),
                   float(wins.mean() * 100) if len(trades) else 0.0, best,
                   held / max(n_bars, 1) * 100,
                   float(trades["ReturnPct"].mean() * 100) if len(trades) else 0.0, costs)


def run_window(df: pd.DataFrame, target: pd.Series, start, end, cash_usd: float,
               fa: FeeAssumptions) -> tuple[Metrics, pd.Series, pd.DataFrame]:
    """Backtest im Fenster [start, end]; Indikator-Warm-up nutzt nur Daten vor `start`."""
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    data = df.loc[:end]
    tgt = target.loc[:end].values
    trade_start = int(np.searchsorted(data.index.values, start.to_datetime64()))
    spread = (fa.spread_bps + fa.slippage_bps) / 10_000
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        bt = FractionalBacktest(data, _TargetStrategy, cash=cash_usd, spread=spread,
                                commission=backtesting_commission(fa, FRACTIONAL_UNIT),
                                fractional_unit=FRACTIONAL_UNIT, finalize_trades=True)
        stats = bt.run(target=tgt, trade_start=trade_start)
    eq = stats["_equity_curve"]["Equity"].iloc[trade_start:]
    trades = stats["_trades"]
    trades = trades[trades["EntryBar"] >= trade_start]
    costs = float(stats.get("Commissions [$]", 0.0))
    return _metrics(eq, trades, len(eq), costs), eq, trades


def buy_and_hold(df: pd.DataFrame, start, end, cash_usd: float, fa: FeeAssumptions):
    ones = pd.Series(1, index=df.index)
    return run_window(df, ones, start, end, cash_usd, fa)


def _grid(spec: st.StrategySpec):
    keys = list(spec.grid)
    for combo in itertools.product(*[spec.grid[k] for k in keys]):
        p = dict(zip(keys, combo))
        if spec.key == "trend_sma" and p["fast"] >= p["slow"]:
            continue
        yield p


def select_params(df, spec, train_start, train_end, cash_usd, fa, min_trades: int = 2):
    """Parameterwahl NUR auf Trainingsdaten (Ziel: Sharpe, min. Tradeanzahl)."""
    best, best_score = dict(spec.defaults), -np.inf
    for p in _grid(spec):
        tgt = spec.target(df, **{**spec.defaults, **p})
        m, _, _ = run_window(df, tgt, train_start, train_end, cash_usd, fa)
        score = m.sharpe if m.n_trades >= min_trades else -np.inf
        if score > best_score:
            best, best_score = {**spec.defaults, **p}, score
    return best, best_score


@dataclass
class WalkForwardResult:
    strategy: str
    symbol: str
    folds: list[dict]
    oos: Metrics
    oos_benchmark: Metrics
    holdout: Metrics | None
    holdout_benchmark: Metrics | None
    holdout_params: dict | None
    oos_equity: pd.Series
    bench_equity: pd.Series
    notes: list[str]


def walk_forward(df: pd.DataFrame, strategy_key: str, cash_usd: float, fa: FeeAssumptions,
                 train_years: int = 5, test_years: int = 1, holdout_years: int = 2) -> WalkForwardResult:
    spec = st.get(strategy_key)
    sym = df.attrs.get("provenance", {}).get("symbol", "?")
    first, last = df.index[0], df.index[-1]
    holdout_start = last - pd.DateOffset(years=holdout_years) + pd.Timedelta(days=1)
    warm = pd.DateOffset(years=1)  # Indikator-Warm-up vor erstem Trainingsfenster
    folds, eq_parts, bench_parts = [], [], []
    t0 = first + warm
    while True:
        train_end = t0 + pd.DateOffset(years=train_years) - pd.Timedelta(days=1)
        test_start, test_end = train_end + pd.Timedelta(days=1), train_end + pd.DateOffset(years=test_years)
        if test_end >= holdout_start:
            break
        params, score = select_params(df, spec, t0, train_end, cash_usd, fa)
        tgt = spec.target(df, **params)
        m, eq, _ = run_window(df, tgt, test_start, test_end, cash_usd, fa)
        bm, beq, _ = buy_and_hold(df, test_start, test_end, cash_usd, fa)
        folds.append({"train": f"{t0.date()}..{train_end.date()}", "test": f"{test_start.date()}..{test_end.date()}",
                      "params": params, "train_sharpe": round(float(score), 3) if np.isfinite(score) else None,
                      "test": m.to_dict(), "benchmark": bm.to_dict()})
        eq_parts.append(eq.pct_change().fillna(0))
        bench_parts.append(beq.pct_change().fillna(0))
        t0 = t0 + pd.DateOffset(years=test_years)
    notes = [SHARPE_NOTE, "Universum fest vorgegeben (ETF-Watchlist) – keine dynamische Titelauswahl, "
             "daher kein Survivorship-Filter nötig; ETF-Auswahl selbst ist jedoch rückblickend getroffen."]
    if not folds:
        raise ValueError("Zu wenig Historie für Walk-forward.")
    oos_eq = (1 + pd.concat(eq_parts)).cumprod() * cash_usd
    b_eq = (1 + pd.concat(bench_parts)).cumprod() * cash_usd
    empty = pd.DataFrame(columns=["PnL", "ExitBar", "EntryBar", "ReturnPct"])
    oos = _metrics(oos_eq, empty, len(oos_eq), 0.0)
    n_tr = sum(f["test"]["n_trades"] for f in folds)
    oos.n_trades, oos.total_costs_usd = n_tr, sum(f["test"]["total_costs_usd"] for f in folds)
    oos.exposure_pct = float(np.mean([f["test"]["exposure_pct"] for f in folds]))
    oos.win_rate_pct = float(np.mean([f["test"]["win_rate_pct"] for f in folds if f["test"]["n_trades"]] or [0]))
    oos.max_losing_streak = max(f["test"]["max_losing_streak"] for f in folds)
    bench = _metrics(b_eq, empty, len(b_eq), 0.0)
    # Finaler Holdout: Parameter nur aus den letzten `train_years` VOR dem Holdout
    tr_start = holdout_start - pd.DateOffset(years=train_years)
    hp, _ = select_params(df, spec, max(tr_start, first + warm), holdout_start - pd.Timedelta(days=1), cash_usd, fa)
    hm, _, _ = run_window(df, spec.target(df, **hp), holdout_start, last, cash_usd, fa)
    hb, _, _ = buy_and_hold(df, holdout_start, last, cash_usd, fa)
    return WalkForwardResult(spec.key, sym, folds, oos, bench, hm, hb, hp, oos_eq, b_eq, notes)


def seasonal_study(df: pd.DataFrame, cash_usd: float, fa: FeeAssumptions) -> pd.DataFrame:
    """Santa-Claus-Fenster je Jahr (Netto nach Kosten) vs. Buy-and-hold im selben Fenster."""
    from . import market_calendar as mc
    spec = st.get("santa_claus")
    tgt = spec.target(df)
    rows = []
    for y in range(df.index[0].year, df.index[-1].year):
        w = mc.santa_claus_window(y)
        start = mc.sessions(w[0] - pd.Timedelta(days=10), w[0] - pd.Timedelta(days=1))[-1]
        end = mc.sessions(w[-1] + pd.Timedelta(days=1), w[-1] + pd.Timedelta(days=10))[0]
        if start < df.index[0] + pd.Timedelta(days=5) or end > df.index[-1]:
            continue
        m, _, _ = run_window(df, tgt, start, end, cash_usd, fa)
        gross = df["Close"].loc[w[-1]] / df["Close"].loc[:w[0]].iloc[-2] - 1 if w[-1] in df.index else np.nan
        rows.append({"Jahr": y, "Fenster": f"{w[0].date()}..{w[-1].date()}",
                     "Netto_Strategie_%": round(m.net_return_pct, 3),
                     "Brutto_Close_zu_Close_%": round(gross * 100, 3) if pd.notna(gross) else None,
                     "Kosten_USD": round(m.total_costs_usd, 2)})
    return pd.DataFrame(rows)


def stress_test(df, strategy_key, params, start, end, cash_usd, fa: FeeAssumptions, usdchf: float) -> pd.DataFrame:
    """Sensitivität: Gebühren x2, Slippage x3, CHF-Aufwertung 10 %, Fixed- statt Tiered-Tarif."""
    from dataclasses import replace
    spec = st.get(strategy_key)
    tgt = spec.target(df, **params)
    scen = {
        "Basis": fa,
        "Spread+Slippage x3": replace(fa, spread_bps=fa.spread_bps * 3, slippage_bps=fa.slippage_bps * 3),
        "Kommission Fixed-Tarif": replace(fa, plan="fixed"),
        "Mindestkommission x2": replace(fa, us_tiered_min=fa.us_tiered_min * 2),
    }
    rows = []
    for name, f in scen.items():
        m, _, _ = run_window(df, tgt, start, end, cash_usd, f)
        rows.append({"Szenario": name, "Netto_USD_%": round(m.net_return_pct, 2),
                     "Netto_CHF_%_konstanter_Kurs": round(m.net_return_pct, 2),
                     "MaxDD_%": round(m.max_drawdown_pct, 2), "Trades": m.n_trades,
                     "Kosten_USD": round(m.total_costs_usd, 2)})
    base = rows[0]["Netto_USD_%"] / 100
    rows.append({"Szenario": "CHF +10 % ggü. USD (FX-Stress)", "Netto_USD_%": rows[0]["Netto_USD_%"],
                 "Netto_CHF_%_konstanter_Kurs": round(((1 + base) / 1.10 - 1) * 100, 2),
                 "MaxDD_%": rows[0]["MaxDD_%"], "Trades": rows[0]["Trades"], "Kosten_USD": rows[0]["Kosten_USD"]})
    return pd.DataFrame(rows)
