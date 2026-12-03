"""Session-Bericht und Export (JSON/CSV/Markdown)."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from . import config as C
from .fees import order_costs


def build_report(eng) -> dict:
    s, cfg, db, sid = eng.s, eng.cfg, eng.db, eng.sid
    fills = [dict(r) for r in db.fills(sid)]
    sigs = [dict(r) for r in db.signals(sid)]
    eq = [dict(r) for r in db.equity(sid)]
    end_eq = eng.equity()
    unreal = sum((s["last_price"].get(k, p["avg_px"]) * p["qty"] * cfg.usdchf) - p["entry_cost_chf"]
                 for k, p in s["positions"].items())
    # Benchmark: Buy-and-hold des ersten Symbols, gleiche Periode, gleiche Kosten
    bench = None
    sym = cfg.universe[0]
    if sym in s["first_price"] and sym in s["last_price"]:
        p0, p1 = s["first_price"][sym], s["last_price"][sym]
        qty = cfg.capital_chf * 0.98 / (p0 * cfg.usdchf)
        c_in = order_costs(qty, p0, "BUY", cfg.fees, cfg.usdchf).total_chf
        c_out = order_costs(qty, p1, "SELL", cfg.fees, cfg.usdchf).total_chf
        pnl = qty * (p1 - p0) * cfg.usdchf - c_in - c_out
        bench = {"symbol": sym, "start_price_usd": p0, "end_price_usd": p1, "pnl_chf": round(pnl, 2),
                 "return_pct": round(pnl / cfg.capital_chf * 100, 3)}
    rejected = [{"zeit": x["sim_time"], "symbol": x["symbol"], "aktion": x["action"], "entscheid": x["decision"],
                 "gruende": x["reasons"]} for x in sigs if x["decision"] in ("REJECTED", "NO_SIGNAL", "NO_TRADE")]
    return {
        "session_id": sid,
        "hinweis": "PAPER ONLY – simulierte Ergebnisse auf historischen Daten, keine Gewinnprognose.",
        "status": s["status"], "halt_reason": s["halt_reason"],
        "zeitraum": {"start": s["start"], "deadline": s["deadline"], "letzter_bar": s["last_ts"]},
        "startkapital_chf": cfg.capital_chf, "endkapital_chf": round(end_eq, 2),
        "pnl_total_chf": round(end_eq - cfg.capital_chf, 2),
        "pnl_realisiert_chf": round(s["realized_pnl"], 2), "pnl_unrealisiert_chf": round(unreal, 2),
        "kosten_chf": {"kommission": round(s["commission_chf"], 2), "fx": round(s["fx_fees_chf"], 2),
                       "spread_slippage": round(s["spread_slip_chf"], 2), "total": round(s["fees_paid"], 2)},
        "fx_annahme_usdchf": cfg.usdchf,
        "max_drawdown_pct": round(s["max_dd"] * 100, 3),
        "benchmark_buy_and_hold": bench,
        "anzahl_trades": len(fills), "trades": fills,
        "abgelehnte_signale": rejected,
        "alle_signale": len(sigs),
        "datenluecken": s["data_issues"][:200],
        "markt_geschlossen_hinweis": s["closed_market_note"],
        "offene_positionen": s["positions"],
        "unabgewickelte_mittel_chf": s["unsettled"],
        "equity_kurve": eq,
        "datenquellen": {k: v.attrs.get("provenance", {}).get("source") for k, v in eng.daily.items()},
        "konfiguration": cfg.to_dict(),
        "paper_only": C.PAPER_ONLY,
    }


def export(report: dict, out_dir: Path) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    sid = report["session_id"]
    paths = {"json": out_dir / f"{sid}.json", "trades_csv": out_dir / f"{sid}_trades.csv",
             "equity_csv": out_dir / f"{sid}_equity.csv", "md": out_dir / f"{sid}.md"}
    paths["json"].write_text(json.dumps(report, indent=2, default=str, ensure_ascii=False), encoding="utf-8")
    pd.DataFrame(report["trades"]).to_csv(paths["trades_csv"], index=False)
    pd.DataFrame(report["equity_kurve"]).to_csv(paths["equity_csv"], index=False)
    paths["md"].write_text(to_markdown(report), encoding="utf-8")
    return paths


def to_markdown(r: dict) -> str:
    k = r["kosten_chf"]
    b = r["benchmark_buy_and_hold"]
    lines = [f"# Session-Bericht {r['session_id']}", "", f"> {r['hinweis']}", "",
             f"- Status: **{r['status']}** {('– ' + r['halt_reason']) if r['halt_reason'] else ''}",
             f"- Zeitraum (UTC): {r['zeitraum']['start']} → Deadline {r['zeitraum']['deadline']} "
             f"(letzter Bar {r['zeitraum']['letzter_bar']})",
             f"- Startkapital: CHF {r['startkapital_chf']:.2f} · Endkapital: CHF {r['endkapital_chf']:.2f} "
             f"· P&L: CHF {r['pnl_total_chf']:+.2f} (realisiert {r['pnl_realisiert_chf']:+.2f}, "
             f"unrealisiert {r['pnl_unrealisiert_chf']:+.2f})",
             f"- Kosten: Kommission {k['kommission']:.2f} · FX {k['fx']:.2f} · Spread/Slippage "
             f"{k['spread_slippage']:.2f} · Total CHF {k['total']:.2f}",
             f"- FX-Annahme USDCHF {r['fx_annahme_usdchf']} (konstant, keine Marktdaten)",
             f"- Max. Drawdown: {r['max_drawdown_pct']:.2f} %",
             f"- Benchmark Buy-and-hold {b['symbol']}: CHF {b['pnl_chf']:+.2f} ({b['return_pct']:+.2f} %)" if b else
             "- Benchmark: nicht verfügbar",
             f"- Trades: {r['anzahl_trades']} · Signale gesamt: {r['alle_signale']} · "
             f"abgelehnt/kein Signal: {len(r['abgelehnte_signale'])}",
             f"- Offene Positionen: {list(r['offene_positionen']) or 'keine'}",
             f"- Datenlücken: {len(r['datenluecken'])}",
             "", "## Trades", "", "| Zeit (UTC) | Symbol | Seite | Menge | Preis USD | Kosten CHF | P&L CHF | Notiz |",
             "|---|---|---|---|---|---|---|---|"]
    for t in r["trades"]:
        cost = t["commission_usd"] * r["fx_annahme_usdchf"] + t["fx_fee_chf"] + t["spread_slip_chf"]
        pnl = f"{t['realized_pnl_chf']:+.2f}" if t["realized_pnl_chf"] is not None else "-"
        lines.append(f"| {t['sim_time']} | {t['symbol']} | {t['side']} | {t['qty']:.4f} | {t['price_usd']:.2f} | "
                     f"{cost:.2f} | {pnl} | {t['note']} |")
    lines += ["", "## Abgelehnte Signale / kein Signal", ""]
    for x in r["abgelehnte_signale"][:50]:
        lines.append(f"- {x['zeit']} {x['symbol']} {x['aktion']} → {x['entscheid']}: {x['gruende']}")
    if r["markt_geschlossen_hinweis"]:
        lines += ["", f"**Hinweis:** {r['markt_geschlossen_hinweis']}"]
    lines += ["", "## Datenquellen", ""] + [f"- {s}: {src}" for s, src in r["datenquellen"].items()]
    return "\n".join(lines) + "\n"
