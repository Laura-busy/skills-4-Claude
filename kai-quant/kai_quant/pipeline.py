"""Hochlevel-Abläufe für CLI und Dashboard (Validierung, Demo-Session, Daten laden)."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from . import strategies as st
from . import validation as v
from .config import REPORT_DIR, FeeAssumptions, SessionConfig
from .data import lean
from .data.quality import check_daily, usable_segment
from .db import DB
from .report import export
from .session import SessionEngine, bars_from_frames


USER_DATA_DIR = lean.LEAN_DATA_DIR.parent / "user"


def user_symbols() -> dict[str, Path]:
    return {p.stem.upper(): p for p in USER_DATA_DIR.glob("*.csv")} if USER_DATA_DIR.exists() else {}


def save_user_csv(symbol: str, csv_bytes: bytes, meta: dict) -> Path:
    """Speichert eigene Kursdaten + Herkunft (Pflicht). Validiert vor dem Speichern."""
    from .data.csv_adapter import REQUIRED_META, load_csv
    missing = REQUIRED_META - set(meta)
    if missing or any(str(meta[k]).strip() == "" for k in REQUIRED_META):
        raise ValueError(f"Herkunftsangaben unvollständig: {sorted(missing) or 'leere Felder'}")
    USER_DATA_DIR.mkdir(parents=True, exist_ok=True)
    p = USER_DATA_DIR / f"{symbol.upper()}.csv"
    p.write_bytes(csv_bytes)
    p.with_suffix(".meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    try:
        load_csv(p)
    except Exception:
        p.unlink(missing_ok=True)
        p.with_suffix(".meta.json").unlink(missing_ok=True)
        raise
    return p


def load_universe(symbols: list[str] | None = None) -> tuple[dict[str, pd.DataFrame], dict[str, dict]]:
    """Lädt reale Tagesdaten (LEAN-Sample adjustiert bzw. eigene CSV mit Herkunft),
    schneidet auf saubere Segmente zu. Eigene CSVs haben Vorrang vor LEAN-Daten."""
    from .data.csv_adapter import load_csv
    frames, health = {}, {}
    users = user_symbols()
    for s in symbols or sorted(set(lean.available_symbols()) | set(users)):
        try:
            df = load_csv(users[s]) if s in users else lean.load_daily(s)
        except (FileNotFoundError, ValueError) as e:
            health[s] = {"status": "FEHLT", "issues": [str(e)]}
            continue
        seg, notes = usable_segment(df)
        h = check_daily(seg)
        frames[s] = seg
        health[s] = {"status": h.status, "issues": notes + h.issues, "first": str(seg.index[0].date()),
                     "last": h.last_bar, "bars": h.n_bars, "source": h.source}
    return frames, health


def validation_cache_path(symbol: str) -> Path:
    return REPORT_DIR / f"validation_{symbol}.json"


def validate_symbol(df: pd.DataFrame, cash_usd: float = 375.0, fa: FeeAssumptions | None = None) -> dict:
    fa = fa or FeeAssumptions()
    sym = df.attrs["provenance"]["symbol"]
    out = {"symbol": sym, "source": df.attrs["provenance"]["source"], "cash_usd": cash_usd,
           "fees": fa.__dict__, "strategies": {}}
    for key in st.STRATEGIES:
        r = v.walk_forward(df, key, cash_usd, fa)
        out["strategies"][key] = {
            "version": st.get(key).version, "rule": st.get(key).rule,
            "oos": r.oos.to_dict(), "oos_benchmark": r.oos_benchmark.to_dict(),
            "holdout": r.holdout.to_dict(), "holdout_benchmark": r.holdout_benchmark.to_dict(),
            "holdout_params": r.holdout_params, "folds": r.folds, "notes": r.notes,
            "oos_equity": {str(k.date()): round(float(x), 4) for k, x in r.oos_equity.iloc[::5].items()},
            "bench_equity": {str(k.date()): round(float(x), 4) for k, x in r.bench_equity.iloc[::5].items()},
        }
        hp = r.holdout_params
        hstart = pd.Timestamp(r.holdout.start)
        out["strategies"][key]["stress"] = v.stress_test(df, key, hp, hstart, df.index[-1], cash_usd, fa, 0.8) \
            .to_dict(orient="records")
    out["seasonal"] = v.seasonal_study(df, cash_usd, fa).to_dict(orient="records")
    return out


def run_validation(symbols=("SPY", "IWM", "QQQ")) -> dict[str, dict]:
    frames, _ = load_universe(list(symbols))
    REPORT_DIR.mkdir(exist_ok=True)
    res = {}
    for s, df in frames.items():
        res[s] = validate_symbol(df)
        validation_cache_path(s).write_text(json.dumps(res[s], indent=1, default=str), encoding="utf-8")
    return res


def load_validated_folds() -> dict:
    """{symbol: {strategy: [(test_end, sharpe), ...]}} aus gespeicherten Validierungen."""
    out = {}
    for p in REPORT_DIR.glob("validation_*.json"):
        d = json.loads(p.read_text())
        out[d["symbol"]] = {k: [(f["test"]["end"], f["test"]["sharpe"]) for f in s["folds"]]
                            for k, s in d["strategies"].items()}
    return out


def demo_session_48h(db_path: Path, capital: float = 300.0, strategy: str = "trend_sma",
                     duration_hours: float = 48.0, **cfg_kw) -> dict:
    """CHF-300/48h-Session auf realen SPY-Minutendaten (07.–11.10.2013, LEAN-Repository)."""
    daily = {"SPY": lean.load_daily("SPY")}
    minute = lean.load_minute("SPY")
    cfg = SessionConfig(name="Demo 48h SPY", capital_chf=capital, duration_hours=duration_hours,
                        universe=["SPY"], strategy=strategy, confirmed_by_user=True, **cfg_kw)
    db = DB(db_path)
    eng = SessionEngine.create(db, cfg, daily, validated=load_validated_folds())
    eng.start(minute.index[0])
    eng.run(bars_from_frames({"SPY": minute}))
    rep = eng.report()
    paths = export(rep, REPORT_DIR / "sessions")
    rep["export"] = {k: str(p) for k, p in paths.items()}
    return rep


def daily_session(db_path: Path, symbols: list[str], start: str, days: float, capital: float = 300.0,
                  strategy: str = "auto", **cfg_kw) -> dict:
    """Session auf Tagesdaten (z. B. 7 Tage, 30 Tage) mit mehreren ETFs."""
    frames, _ = load_universe(symbols)
    cfg = SessionConfig(name=f"Tages-Session {start}", capital_chf=capital, duration_hours=days * 24,
                        universe=list(frames), strategy=strategy, confirmed_by_user=True, **cfg_kw)
    db = DB(db_path)
    eng = SessionEngine.create(db, cfg, frames, validated=load_validated_folds())
    from . import market_calendar as mc
    t0 = mc.nyse().session_open(mc.nyse().date_to_session(pd.Timestamp(start), direction="next"))
    eng.start(t0)
    end = t0 + pd.Timedelta(hours=cfg.duration_hours) + pd.Timedelta(days=5)
    eng.run(bars_from_frames(frames, start=t0, end=end))
    rep = eng.report()
    paths = export(rep, REPORT_DIR / "sessions")
    rep["export"] = {k: str(p) for k, p in paths.items()}
    return rep
