"""CLI für die IBKR-Paper-Anbindung. Läuft nur auf dem Rechner, auf dem TWS/IB Gateway (PAPER) läuft."""
from __future__ import annotations

import json
import sys
import time

import pandas as pd

from . import config as C
from . import strategies as st
from .broker.base import BrokerError
from .broker.ibkr_paper import HARD_MAX_ORDER_USD, IBKRPaperBroker, IBKRSettings
from .data.quality import check_daily
from .db import DB
from .ibkr_guard import IBKREnvironmentError

STOP_STATES = ("EXPIRED", "HALTED_EMERGENCY_DONE", "HALTED_RECONCILE", "HALTED_BROKER_GUARD")


ENV_KEYS = ("KAI_IBKR_PAPER_APPROVED", "KAI_IBKR_ACCOUNT", "KAI_IBKR_HOST", "KAI_IBKR_PORT", "KAI_IBKR_CLIENT_ID")


def load_env_file(path=C.PROJECT_ROOT / ".env") -> list[str]:
    """Liest nur die KAI_IBKR_*-Einstellungen aus der lokalen .env (nie committet). Gesetzte Variablen haben Vorrang."""
    import os
    loaded = []
    if not path.exists():
        return loaded
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        k, v = (x.strip() for x in line.split("=", 1))
        if k in ENV_KEYS and v and k not in os.environ:
            os.environ[k] = v.strip('"').strip("'")
            loaded.append(k)
    return loaded


def _print(obj) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False, default=str))


def check(symbols: list[str], api=None) -> dict:
    """Schreibgeschützte Verbindung. Sendet nie Orders (readonly=True wird von TWS durchgesetzt)."""
    b = IBKRPaperBroker(IBKRSettings.from_env(), symbols, readonly=True, api=api)
    out: dict = {"paper_check": "FEHLGESCHLAGEN"}
    try:
        out["konten"] = b.connect()
        out["paper_check"] = "OK"
        out["server_zeit"] = str(b.heartbeat())
        held = b.positions()
        out["bestand_universum"] = {s: held.get(s, 0.0) for s in symbols}
        out["fremde_positionen_im_universum"] = {s: q for s, q in out["bestand_universum"].items() if q}
        out["daten"] = {}
        for s in symbols:
            try:
                df = b.daily_bars(s, "1 M")
                h = check_daily(df)
                out["daten"][s] = {"bars": len(df), "letzter_bar": str(df.index[-1].date()), "status": h.status,
                                   "quelle": df.attrs["provenance"]["source"]}
            except BrokerError as e:
                out["daten"][s] = {"status": "NICHT VERFÜGBAR", "grund": str(e)}
        out["harte_order_obergrenze_usd"] = HARD_MAX_ORDER_USD
    finally:
        b.disconnect()
    return out


def run(a) -> int:
    load_env_file()
    symbols = [s.strip().upper() for s in a.symbols.split(",") if s.strip()]
    if a.cmd == "ibkr-check":
        try:
            _print(check(symbols))
            return 0
        except (IBKREnvironmentError, BrokerError) as e:
            _print({"paper_check": "FEHLGESCHLAGEN", "grund": str(e)})
            return 2
    # ---------------------------------------------------------------- ibkr-paper
    from .broker_session import BrokerSession
    strategy = "trend_sma" if a.strategy == "auto" else a.strategy
    if strategy not in st.STRATEGIES:
        print(f"Unbekannte Strategie {strategy}. Verfügbar: {', '.join(st.STRATEGIES)}", file=sys.stderr)
        return 2
    if not a.resume and not a.confirm:
        print("Bitte Parameter prüfen und mit --confirm bestätigen (Kapital, Dauer, Symbole, Strategie).",
              file=sys.stderr)
        return 2
    b = IBKRPaperBroker(IBKRSettings.from_env(), symbols)
    try:
        b.connect()
    except (IBKREnvironmentError, BrokerError) as e:
        _print({"paper_check": "FEHLGESCHLAGEN", "grund": str(e), "orders": "keine"})
        return 2
    db = DB(C.DB_PATH)
    s = None
    try:
        if a.resume:
            s = BrokerSession.resume(db, a.resume, b, b.daily_bars)
        else:
            cfg = C.SessionConfig(name="IBKR-Paper", capital_chf=a.capital, duration_hours=a.hours,
                                  universe=symbols, strategy=strategy, confirmed_by_user=True)
            s = BrokerSession.create(db, cfg, b, b.daily_bars)
            s.start(pd.Timestamp.now(tz="UTC"))
        print(f"Session {s.sid} – Not-Aus: python -m kai_quant kill   (Schutzstopps liegen beim Broker)",
              file=sys.stderr)
        while True:
            status = s.cycle(pd.Timestamp.now(tz="UTC"))
            _print(s.summary())
            if a.once or status in STOP_STATES:
                break
            time.sleep(max(1.0, a.interval * 60))
    except KeyboardInterrupt:
        sid = s.sid if s else "<ID>"
        print("Abgebrochen. Zustand gespeichert; Schutzstopps beim Broker bleiben aktiv. "
              f"Fortsetzen: python -m kai_quant ibkr-paper --resume {sid}", file=sys.stderr)
    finally:
        b.disconnect()
        db.close()
    return 0
