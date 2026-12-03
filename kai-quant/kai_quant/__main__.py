"""Kommandozeile: python -m kai_quant <befehl>

  health      Datenqualität aller lokalen Datensätze
  validate    Walk-forward/Holdout/Saisonalität/Stress für SPY, IWM, QQQ (schreibt reports/)
  demo        CHF-300/48h-Paper-Session auf realen SPY-Minutendaten
  session     Tages-Session: --start 2020-02-14 --days 30 --symbols SPY,IWM
  signals     Aktuelle (= letzter Datenstand) Signale aller Strategien
  audit       Repository-/Dependency-Audit (Netzwerk nötig, keine Upgrades)
  kill        Not-Aus setzen (Datei KILL_SWITCH) ;  unkill  entfernen
"""
from __future__ import annotations

import argparse
import json
import sys

from . import config as C


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="kai_quant", description="KAI QUANT – PAPER ONLY")
    ap.add_argument("cmd", choices=["health", "validate", "demo", "session", "signals", "audit", "kill", "unkill"])
    ap.add_argument("--start", default="2020-02-14")
    ap.add_argument("--days", type=float, default=7)
    ap.add_argument("--symbols", default="SPY,IWM")
    ap.add_argument("--capital", type=float, default=300.0)
    ap.add_argument("--strategy", default="auto")
    a = ap.parse_args(argv)
    print("*** KAI QUANT – PAPER ONLY – keine Echtgeldorders ***", file=sys.stderr)
    from . import pipeline as P
    if a.cmd == "health":
        _, h = P.load_universe()
        print(json.dumps(h, indent=2, ensure_ascii=False))
    elif a.cmd == "validate":
        res = P.run_validation()
        for s, r in res.items():
            for k, x in r["strategies"].items():
                o, b = x["oos"], x["oos_benchmark"]
                print(f"{s:4} {k:15} OOS {o['net_return_pct']:+7.1f}% DD {o['max_drawdown_pct']:6.1f}% "
                      f"Sharpe {o['sharpe']:+.2f} Trades {o['n_trades']:3} | B&H {b['net_return_pct']:+7.1f}% "
                      f"DD {b['max_drawdown_pct']:6.1f}% | Holdout {x['holdout']['net_return_pct']:+6.1f}% vs "
                      f"B&H {x['holdout_benchmark']['net_return_pct']:+6.1f}%")
    elif a.cmd == "demo":
        r = P.demo_session_48h(C.DB_PATH, capital=a.capital,
                               strategy=a.strategy if a.strategy != "auto" else "trend_sma")
        print(open(r["export"]["md"], encoding="utf-8").read())
    elif a.cmd == "session":
        r = P.daily_session(C.DB_PATH, a.symbols.split(","), a.start, a.days, a.capital, a.strategy)
        print(open(r["export"]["md"], encoding="utf-8").read())
    elif a.cmd == "signals":
        from . import signals as sg
        from . import strategies as st
        frames, _ = P.load_universe()
        for s, df in frames.items():
            for k in st.STRATEGIES:
                g = sg.generate(df, k, max_age_sessions=10**6)
                print(f"{s:4} {k:15} {g.action:9} {g.state:6} Stand {g.bar_date} -> gültig für {g.valid_for_session}")
        print("Hinweis: Datenstand der Offline-Daten endet 2021-03-31 – historische Signale, keine aktuellen.")
    elif a.cmd == "audit":
        from .repo_audit import main as am
        return am()
    elif a.cmd == "kill":
        (C.PROJECT_ROOT / "KILL_SWITCH").write_text("Not-Aus aktiv\n")
        print("Not-Aus gesetzt: laufende Sessions stoppen beim nächsten Bar.")
    elif a.cmd == "unkill":
        (C.PROJECT_ROOT / "KILL_SWITCH").unlink(missing_ok=True)
        print("Not-Aus entfernt.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
