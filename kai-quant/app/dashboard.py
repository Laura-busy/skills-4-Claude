"""KAI QUANT Dashboard (Streamlit). Start: streamlit run app/dashboard.py

PAPER ONLY: keine Echtgeldorders, keine Broker-Verbindung.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kai_quant import config as C  # noqa: E402
from kai_quant import fees, research, signals, strategies  # noqa: E402
from kai_quant import market_calendar as mc  # noqa: E402
from kai_quant import pipeline as P  # noqa: E402
from kai_quant import regime as rg  # noqa: E402
from kai_quant.data import etf_meta  # noqa: E402
from kai_quant.db import DB  # noqa: E402
from kai_quant.repo_audit import PINNED_REPOS  # noqa: E402
from kai_quant.report import export, to_markdown  # noqa: E402

st.set_page_config(page_title="KAI QUANT – Paper Trading", page_icon="📊", layout="wide")

st.markdown(
    """<div style="background:#b71c1c;color:#fff;padding:10px 14px;border-radius:8px;font-weight:700;
    text-align:center;margin-bottom:10px">PAPER ONLY – Simulation mit virtuellem Geld. Keine Echtgeldorders,
    keine Anlageberatung, keine Gewinngarantie.</div>""", unsafe_allow_html=True)

PAGES = ["Übersicht", "Chancen-Finder", "Signal-Center", "Saison-Scanner", "Backtests & Validierung",
         "Paper Trading", "Journal & Performance", "Risiko & Kosten", "Research & News",
         "Datenqualität", "Repository-Status"]
page = st.sidebar.radio("Bereich", PAGES)
st.sidebar.caption("Daten: reale historische Kurse aus dem QuantConnect-LEAN-Repository (bis 31.03.2021) "
                   "oder eigene CSV-Importe mit Herkunftsangabe.")
kill_active = (C.PROJECT_ROOT / "KILL_SWITCH").exists()
if st.sidebar.button("🛑 NOT-AUS (alle Sessions)", type="primary", width="stretch"):
    (C.PROJECT_ROOT / "KILL_SWITCH").write_text("Not-Aus aktiv\n")
    st.sidebar.error("Not-Aus aktiv – laufende Sessions stoppen beim nächsten Bar.")
    kill_active = True
if kill_active:
    st.sidebar.error("Not-Aus ist AKTIV.")
    if st.sidebar.button("Not-Aus aufheben"):
        (C.PROJECT_ROOT / "KILL_SWITCH").unlink(missing_ok=True)
        st.rerun()


@st.cache_data(show_spinner="Lade Kursdaten …")
def universe():
    frames, health = P.load_universe()
    return frames, health


@st.cache_data(show_spinner=False)
def validation_reports() -> dict:
    out = {}
    for p in sorted(C.REPORT_DIR.glob("validation_*.json")):
        d = json.loads(p.read_text())
        out[d["symbol"]] = d
    return out


def db() -> DB:
    return DB(C.DB_PATH)


def zurich(ts) -> str:
    try:
        return pd.Timestamp(ts).tz_convert(C.DISPLAY_TZ).strftime("%d.%m.%Y %H:%M")
    except Exception:
        return str(ts)


frames, health = universe()
last_dates = {s: df.index[-1] for s, df in frames.items()}
data_end = max(last_dates.values()) if last_dates else None

# ------------------------------------------------------------------------------------------
if page == "Übersicht":
    st.header("Marktübersicht & Watchlist")
    st.info(f"Datenstand: **{data_end.date() if data_end is not None else '–'}** (historische Offline-Daten). "
            "Alle Kennzahlen beziehen sich auf diesen Stand – es sind **keine aktuellen** Marktdaten.")
    rows = []
    for sym in C.DEFAULT_WATCHLIST + [s for s in frames if s not in C.DEFAULT_WATCHLIST]:
        if sym not in frames:
            rows.append({"Symbol": sym, "Status": "keine lokalen Daten – CSV-Import (Bereich Datenqualität)"})
            continue
        df = frames[sym]
        c = df["Close"]
        rows.append({"Symbol": sym, "Status": health[sym]["status"], "Stand": str(df.index[-1].date()),
                     "Schluss (adj.) USD": round(c.iloc[-1], 2),
                     "1M %": round((c.iloc[-1] / c.iloc[-22] - 1) * 100, 1),
                     "3M %": round((c.iloc[-1] / c.iloc[-64] - 1) * 100, 1),
                     "12M %": round((c.iloc[-1] / c.iloc[-253] - 1) * 100, 1),
                     "Regime": rg.detect(df, df.index[-1])["regime"],
                     "Quelle": df.attrs["provenance"]["source"]})
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    sel = st.selectbox("Chart", list(frames))
    if sel:
        df = frames[sel].loc[:, ["Close"]].copy()
        df["SMA50"] = df["Close"].rolling(50).mean()
        df["SMA200"] = df["Close"].rolling(200).mean()
        yrs = st.slider("Jahre", 1, 20, 5)
        st.line_chart(df.iloc[-252 * yrs:])
        st.caption(f"Quelle: {frames[sel].attrs['provenance']['source']} · Preise split-/dividendenadjustiert")

# ------------------------------------------------------------------------------------------
elif page == "Chancen-Finder":
    st.header("Chancen-Finder: Bullish/Bearish-Scanner")
    st.caption("Deterministischer technischer Scan. Kein Kaufsignal, keine Empfehlung.")
    as_of = st.date_input("Stichtag", value=data_end.date(), min_value=pd.Timestamp("2000-01-01").date(),
                          max_value=data_end.date())
    tbl = research.opportunity_table(frames, pd.Timestamp(as_of))
    st.dataframe(tbl.style.format({c: "{:.1%}" for c in ["Rendite 3M", "Rendite 12M", "Vol 20T", "Abstand 52W-Hoch"]}
                                  | {"RSI14": "{:.0f}"}, na_rep="–"), width="stretch", hide_index=True)
    for sym, df in frames.items():
        r = research.scan(df, pd.Timestamp(as_of))
        reg = rg.detect(df, pd.Timestamp(as_of))
        with st.expander(f"{sym}: {r['bias']} · Regime {reg['regime']}/{reg['vol']}"):
            st.write(reg["evidence"])
            for f in r["findings"]:
                st.write(f"- **{f['bias']}** – {f['statement']} _(Stand {f['as_of']}, Quelle: {f['source']})_")

# ------------------------------------------------------------------------------------------
elif page == "Signal-Center":
    st.header("Signal-Center")
    st.caption(signals.RISK_NOTE)
    as_of = st.date_input("Signal-Stichtag (Schlusskurs)", value=data_end.date(), max_value=data_end.date())
    strict = st.checkbox("Veraltete Daten blockieren (empfohlen)", value=False,
                         help="Bei aktivierter Prüfung erzeugen Daten, die älter als 3 Handelstage relativ zu heute "
                              "sind, NO_SIGNAL. Für historische Analysen deaktiviert.")
    rows = []
    for sym, df in frames.items():
        for k in strategies.STRATEGIES:
            g = signals.generate(df, k, as_of=pd.Timestamp(as_of) if not strict else pd.Timestamp.today().normalize(),
                                 max_age_sessions=3 if strict else 10**6)
            rows.append({"Symbol": sym, "Strategie": k, "Version": g.strategy_version, "Signal": g.action,
                         "Zustand": g.state, "Basis-Schluss": g.bar_date, "Frühestens ausführbar": g.valid_for_session,
                         "Parameter": json.dumps(g.params), "Grund": g.reason})
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    with st.expander("Regeln (versioniert)"):
        for k, s in strategies.STRATEGIES.items():
            st.write(f"**{s.name}** (`{k}` v{s.version}, Horizont {s.horizon}): {s.rule}")
    st.download_button("Signale als CSV", pd.DataFrame(rows).to_csv(index=False), "signale.csv", "text/csv")

# ------------------------------------------------------------------------------------------
elif page == "Saison-Scanner":
    st.header("Saison-Scanner: Santa-Claus-Fenster")
    st.caption("Letzte 5 Handelstage im Dezember + erste 2 im Januar (NYSE-Kalender). Netto nach Kosten, "
               "Kapital USD 375 (≈ CHF 300 bei Annahme USDCHF 0.80).")
    vr = validation_reports()
    sym = st.selectbox("Instrument", [s for s in vr] or list(frames))
    if sym in vr:
        df = pd.DataFrame(vr[sym]["seasonal"])
        c1, c2, c3 = st.columns(3)
        c1.metric("Jahre", len(df))
        c2.metric("Trefferquote netto", f"{(df['Netto_Strategie_%'] > 0).mean():.0%}")
        c3.metric("Ø Netto pro Fenster", f"{df['Netto_Strategie_%'].mean():+.2f} %")
        st.bar_chart(df.set_index("Jahr")["Netto_Strategie_%"])
        st.dataframe(df, width="stretch", hide_index=True)
        st.warning("Saisonale Muster sind instabil; vergangene Fenster sagen nichts über künftige aus. "
                   "Bei CHF 300 fressen Mindestgebühren einen grossen Teil eines typischen Fenstergewinns.")
    else:
        st.info("Noch keine Validierung vorhanden – im Bereich ‹Backtests & Validierung› starten.")
    st.write("Kommende Fenster:", {y: [d.strftime("%d.%m.%Y") for d in mc.santa_claus_window(y)]
                                   for y in (2026, 2027)})

# ------------------------------------------------------------------------------------------
elif page == "Backtests & Validierung":
    st.header("Backtests & Validierung (backtesting.py 0.6.6)")
    st.markdown("Walk-forward: 5 Jahre Training → 1 Jahr Test, rollierend; danach **2 Jahre Holdout**, nie zur "
                "Parameterwahl verwendet. Ausführung zur Eröffnung des Folgetags, IBKR-Kostenannahmen, Spread "
                "+ Slippage 5 bp je Seite. Benchmark: Buy-and-hold mit Kosten.")
    if st.button("Validierung neu berechnen (ca. 1 Minute)"):
        with st.spinner("Rechne Walk-forward für SPY, IWM, QQQ …"):
            P.run_validation()
        validation_reports.clear()
    vr = validation_reports()
    if not vr:
        st.info("Noch keine Ergebnisse. Bitte Validierung starten.")
    for sym, d in vr.items():
        st.subheader(f"{sym} · Quelle: {d['source']}")
        rows = []
        for k, x in d["strategies"].items():
            o, b, h, hb = x["oos"], x["oos_benchmark"], x["holdout"], x["holdout_benchmark"]
            rows.append({"Strategie": k, "OOS Netto %": o["net_return_pct"], "OOS MaxDD %": o["max_drawdown_pct"],
                         "OOS Sharpe": o["sharpe"], "OOS Trades": o["n_trades"],
                         "B&H Netto %": b["net_return_pct"], "B&H MaxDD %": b["max_drawdown_pct"],
                         "B&H Sharpe": b["sharpe"], "Holdout %": h["net_return_pct"],
                         "Holdout B&H %": hb["net_return_pct"], "Holdout-Parameter": json.dumps(x["holdout_params"])})
        st.dataframe(pd.DataFrame(rows).round(2), width="stretch", hide_index=True)
        k = st.selectbox("Details", list(d["strategies"]), key=f"det_{sym}")
        x = d["strategies"][k]
        eq = pd.DataFrame({"Strategie (OOS)": pd.Series(x["oos_equity"]),
                           "Buy & Hold (OOS)": pd.Series(x["bench_equity"])})
        eq.index = pd.to_datetime(eq.index)
        st.line_chart(eq)
        st.write("Stress-/Sensitivitätstest (Holdout-Periode):")
        st.dataframe(pd.DataFrame(x["stress"]), width="stretch", hide_index=True)
        with st.expander("Walk-forward-Folds"):
            st.dataframe(pd.DataFrame([{"Training": f["train"], "Test": f["test"]["start"] + ".." + f["test"]["end"],
                                        "Parameter": json.dumps(f["params"]),
                                        "Test Netto %": round(f["test"]["net_return_pct"], 2),
                                        "B&H %": round(f["benchmark"]["net_return_pct"], 2),
                                        "Trades": f["test"]["n_trades"]} for f in x["folds"]]),
                         width="stretch", hide_index=True)
        st.caption(" · ".join(x["notes"]))
    st.warning("Kein Ergebnis ist eine Profitabilitäts- oder Live-Freigabe.")

# ------------------------------------------------------------------------------------------
elif page == "Paper Trading":
    st.header("Paper Trading (lokaler Simulator)")
    st.caption("Replay realer historischer Kurse. Signal = Vortagesschluss, Ausführung zur nächsten Eröffnung, "
               "Cash-Konto mit T+1-Abwicklung, keine Shorts, kein Hebel.")
    mode = st.radio("Datenbasis", ["48h-Demo: SPY-Minutendaten 07.–11.10.2013", "Tagesdaten (frei wählbar)"])
    with st.form("session"):
        c1, c2, c3 = st.columns(3)
        capital = c1.number_input("Virtuelles Startkapital CHF", 50.0, 100_000.0, 300.0, 50.0)
        hours = c2.selectbox("Dauer", ["24h", "48h", "7 Tage", "30 Tage", "frei"], index=1)
        free_h = c3.number_input("Freie Dauer (Stunden)", 1.0, 24.0 * 365, 72.0)
        c4, c5, c6 = st.columns(3)
        loss = c4.number_input("Verlustbudget CHF (Testparameter)", 0.5, 10_000.0, 3.0, 0.5)
        feeb = c5.number_input("Gebührenbudget CHF", 0.0, 10_000.0, 3.0, 0.5)
        maxpos = c6.slider("Max. Positionsgrösse (% Kapital)", 5, 100, 80)
        c7, c8, c9 = st.columns(3)
        stop = c7.slider("Stop-Loss %", 0.5, 20.0, 1.0, 0.5)
        usdchf = c8.number_input("USDCHF-Annahme", 0.5, 1.5, 0.80, 0.01)
        strat = c9.selectbox("Strategie", ["trend_sma", "auto"] + [k for k in strategies.STRATEGIES if k != "trend_sma"])
        end_rule = st.selectbox("Regel bei Zeitablauf", ["close_at_end", "hold_mark_to_market"],
                                format_func=lambda x: {"close_at_end": "Positionen zum ersten Kurs ab Ablauf schliessen",
                                                       "hold_mark_to_market": "Positionen halten, zum letzten Kurs bewerten"}[x])
        if mode.startswith("Tages"):
            syms = st.multiselect("Universum", list(frames), default=[s for s in ["SPY", "IWM"] if s in frames])
            start = st.date_input("Startdatum", value=pd.Timestamp("2020-02-14").date(),
                                  min_value=pd.Timestamp("2005-01-03").date(), max_value=data_end.date())
        confirm = st.checkbox("Ich bestätige diese Parameter. Mir ist klar: virtuelles Geld, keine Gewinngarantie, "
                              "Stopps sind keine garantierten Ausführungspreise.")
        go = st.form_submit_button("Session starten", type="primary")
    if go:
        if not confirm:
            st.error("Bitte Parameter bestätigen.")
        elif kill_active:
            st.error("Not-Aus aktiv – zuerst aufheben.")
        else:
            h = {"24h": 24, "48h": 48, "7 Tage": 168, "30 Tage": 720, "frei": free_h}[hours]
            kw = dict(loss_budget_chf=loss, fee_budget_chf=feeb, max_position_pct=maxpos / 100,
                      stop_loss_pct=stop / 100, usdchf=usdchf, end_rule=end_rule)
            try:
                with st.spinner("Simulation läuft …"):
                    if mode.startswith("48h"):
                        rep = P.demo_session_48h(C.DB_PATH, capital, strat if strat != "auto" else "trend_sma",
                                                 duration_hours=h, **kw)
                    else:
                        rep = P.daily_session(C.DB_PATH, syms, str(start), h / 24, capital, strat, **kw)
                st.session_state["last_report"] = rep
            except C.SafetyViolation as e:
                st.error(f"Sicherheitsregel: {e}")
            except ValueError as e:
                st.error(f"Ungültige Eingabe: {e}")
    rep = st.session_state.get("last_report")
    if rep:
        st.subheader(f"Ergebnis {rep['session_id']} – Status {rep['status']}")
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Endkapital CHF", f"{rep['endkapital_chf']:.2f}", f"{rep['pnl_total_chf']:+.2f}")
        c2.metric("Kosten CHF", f"{rep['kosten_chf']['total']:.2f}")
        c3.metric("Max. Drawdown", f"{rep['max_drawdown_pct']:.2f} %")
        b = rep["benchmark_buy_and_hold"]
        c4.metric("Buy & Hold CHF", f"{b['pnl_chf']:+.2f}" if b else "–")
        eq = pd.DataFrame(rep["equity_kurve"])
        if not eq.empty:
            eq["Zeit"] = pd.to_datetime(eq["sim_time"])
            st.line_chart(eq.set_index("Zeit")["equity_chf"])
        st.markdown(to_markdown(rep))
        st.download_button("Bericht JSON", json.dumps(rep, default=str, ensure_ascii=False, indent=1),
                           f"{rep['session_id']}.json", "application/json")
        st.download_button("Trades CSV", pd.DataFrame(rep["trades"]).to_csv(index=False),
                           f"{rep['session_id']}_trades.csv", "text/csv")

# ------------------------------------------------------------------------------------------
elif page == "Journal & Performance":
    st.header("Journal & Performance")
    d = db()
    sess = [dict(r) for r in d.list_sessions()]
    if not sess:
        st.info("Noch keine Sessions.")
    else:
        st.dataframe(pd.DataFrame(sess), width="stretch", hide_index=True)
        sid = st.selectbox("Session", [s["id"] for s in sess])
        row = d.get_session(sid)
        state = json.loads(row["state_json"] or "{}")
        c1, c2 = st.columns(2)
        if c1.button("⏸ Pause (Session)"):
            d.set_control(sid, "PAUSE")
            st.success("Pause gesetzt – wirkt beim nächsten Bar einer laufenden Session.")
        if c2.button("🛑 Not-Aus (Session)"):
            d.set_control(sid, "EMERGENCY_STOP")
            st.error("Not-Aus für diese Session gesetzt.")
        eq = pd.DataFrame([dict(r) for r in d.equity(sid)])
        if not eq.empty:
            eq["Zeit"] = pd.to_datetime(eq["sim_time"])
            st.line_chart(eq.set_index("Zeit")[["equity_chf", "cash_chf"]])
        tr = pd.DataFrame([dict(r) for r in d.fills(sid)])
        if not tr.empty:
            tr["Zeit (Zürich)"] = tr["sim_time"].map(zurich)
            st.subheader("Trades")
            st.dataframe(tr, width="stretch", hide_index=True)
        st.subheader("Signale & Entscheide")
        st.dataframe(pd.DataFrame([dict(r) for r in d.signals(sid)]).drop(columns=["signal_json"], errors="ignore"),
                     width="stretch", hide_index=True)
        st.subheader("Journal")
        j = pd.DataFrame([dict(r) for r in d.journal(sid)])
        if not j.empty:
            j["Zeit (Zürich)"] = j["sim_time"].map(lambda x: zurich(x) if x else "")
        st.dataframe(j, width="stretch", hide_index=True)
        broker = state.get("broker", "SIM (historische Simulation)")
        if broker == "IBKR-PAPER":
            st.warning("IBKR-PAPER-Session: Orders gingen an das Paper-Konto (virtuelles Geld). Schutzstopps liegen "
                       "beim Broker. Not-Aus wirkt beim nächsten Zyklus von `ibkr-paper`.")
        st.caption(f"Broker: {broker} · Status: {row['status']} · Grund: {state.get('halt_reason') or '–'} · "
                   f"Positionen: {state.get('positions')}")

# ------------------------------------------------------------------------------------------
elif page == "Risiko & Kosten":
    st.header("Risiko-Manager & Gebührenrechner")
    fa = C.FeeAssumptions()
    st.warning("Gebühren sind ANNAHMEN (IBKR Pro Tiered/Fixed laut Projektspezifikation). Die offizielle IBKR-Seite "
               "war in der Build-Umgebung nicht erreichbar – vor jeder echten Nutzung selbst prüfen.")
    c1, c2, c3 = st.columns(3)
    notional = c1.number_input("Orderwert CHF", 1.0, 100_000.0, 240.0)
    price = c2.number_input("Kurs USD", 1.0, 5000.0, 400.0)
    fx = c3.number_input("USDCHF", 0.5, 1.5, 0.80)
    plan = st.radio("Tarif", ["tiered", "fixed"], horizontal=True)
    f = C.FeeAssumptions(plan=plan)
    qty = notional / fx / price
    buy = fees.order_costs(qty, price, "BUY", f, fx)
    rt = fees.roundtrip_cost_chf(qty, price, f, fx)
    ok, msg, _ = fees.fee_check(qty, price, f, fx, 0.01)
    st.metric("Roundtrip-Kosten CHF", f"{rt:.2f}", f"{rt / notional:.2%} des Orderwerts", delta_color="inverse")
    st.write(f"Kauf: Kommission USD {buy.commission_usd:.2f}, FX CHF {buy.fx_fee_chf:.3f}, "
             f"Spread/Slippage USD {buy.spread_slippage_usd:.3f}. Fee-Optimizer (Limit 1 %): "
             f"{'✅' if ok else '❌'} {msg}")
    tbl = pd.DataFrame([{"Trades (Roundtrips)": n, "Kosten CHF": round(n * rt, 2),
                         "Anteil an CHF 300": f"{n * rt / 300:.1%}"} for n in (1, 5, 10, 20, 50)])
    st.dataframe(tbl, hide_index=True)
    st.subheader("Kostenübersicht Betrieb")
    st.table(pd.DataFrame([
        {"Posten": "KAI QUANT Software, Python-Pakete", "Kosten": "CHF 0 (Open Source)"},
        {"Posten": "Historische LEAN-Beispieldaten", "Kosten": "CHF 0 (im Repository enthalten)"},
        {"Posten": "IBKR Paper-Konto (TWS/Gateway lokal)", "Kosten": "CHF 0 – Adapter: ibkr-check / ibkr-paper (siehe IBKR_PAPER.md)"},
        {"Posten": "Echtzeit-Marktdaten", "Kosten": "nicht genutzt – kostenpflichtig, nur nach Freigabe"},
        {"Posten": "KI-API (Claude)", "Kosten": "nicht genutzt – verbrauchsabhängig, nur nach Freigabe"},
        {"Posten": "Hosting", "Kosten": "lokal: CHF 0"}]))
    st.subheader("Risikoregeln (fest verdrahtet)")
    st.markdown("- Nur Paper-Modus, Cash-Konto, kein Hebel, keine Shorts\n- Positionsgrösse so, dass Verlust bis Stopp "
                "+ Kosten ≤ Rest-Verlustbudget\n- Verlustlimit erreicht → Glattstellung + Stopp der Session\n"
                "- Gebührenbudget, Mindestorder, max. offene Positionen\n- Fehlerhafte/veraltete Daten → keine neuen "
                "Positionen\n- Nur abgewickelte Mittel (T+1) handelbar\n- Not-Aus (global & je Session)\n"
                "- **Stopps/Verlustlimits schützen nicht vor Kurslücken**")

# ------------------------------------------------------------------------------------------
elif page == "Research & News":
    st.header("Research & News")
    sym = st.selectbox("Unternehmen/ETF", list(frames))
    st.json(research.company_research(sym))
    st.subheader("ETF-Stammdaten & Suche (offline)")
    st.caption(f"Quelle: {etf_meta.SOURCE}, SHA256-geprüft. Nur Stammdaten – keine Kurse, keine Empfehlung. "
               "Für neue Symbole werden Kursdaten per CSV-Import (Datenqualität) benötigt.")
    try:
        st.json(etf_meta.describe(sym))
        c1, c2, c3 = st.columns(3)
        q = c1.text_input("Suche (Symbol, Name oder ISIN)", "")
        cur = c2.selectbox("Währung", ["alle", "CHF", "USD", "EUR"], index=1)
        ex = c3.selectbox("Börse", ["alle", "EBS (SIX)", "PCX (NYSE Arca)", "NGM (Nasdaq)"], index=1)
        hits = etf_meta.search(q, currency=None if cur == "alle" else cur,
                               exchange=None if ex == "alle" else ex.split()[0])
        st.caption(f"{len(hits)} Treffer (max. 200, ohne delistete ETFs)")
        st.dataframe(hits.reset_index(), width="stretch", hide_index=True)
    except etf_meta.MetadataIntegrityError as e:
        st.error(f"ETF-Stammdaten nicht geladen: {e}")
    st.subheader("Externer Text prüfen (untrusted)")
    st.caption("Nachrichten/Webseiten sind nicht vertrauenswürdige Daten. Sie werden bereinigt, auf "
               "Manipulationsversuche geprüft und beeinflussen niemals Signale, Parameter oder Orders.")
    txt = st.text_area("Text einfügen (z. B. News-Ausschnitt mit Quelle und Datum)")
    if txt:
        r = research.sanitize_external_text(txt)
        (st.error if r["suspicious"] else st.success)(
            "Manipulationsmuster erkannt" if r["suspicious"] else "Keine Manipulationsmuster erkannt")
        st.json(r)

# ------------------------------------------------------------------------------------------
elif page == "Datenqualität":
    st.header("Datenqualität")
    st.dataframe(pd.DataFrame([{"Symbol": s, **h, "issues": "; ".join(h["issues"])} for s, h in health.items()]),
                 width="stretch", hide_index=True)
    st.subheader("Eigene Kursdaten importieren (CSV)")
    st.caption("Spalten: Date,Open,High,Low,Close,Volume. Herkunftsangaben sind Pflicht.")
    with st.form("csv"):
        up = st.file_uploader("CSV-Datei", type=["csv"])
        c1, c2, c3 = st.columns(3)
        sym = c1.text_input("Symbol")
        src = c2.text_input("Quelle (z. B. URL/Anbieter)")
        cur = c3.text_input("Währung", "USD")
        c4, c5, c6 = st.columns(3)
        tz = c4.text_input("Zeitzone der Börse", "America/New_York")
        adj = c5.checkbox("Split-/Dividendenadjustiert")
        lic = c6.text_input("Lizenz/Nutzungsrecht", "privat")
        ret = st.text_input("Abgerufen am (ISO)", pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%dT%H:%M:%SZ"))
        if st.form_submit_button("Importieren") and up is not None:
            try:
                p = P.save_user_csv(sym, up.getvalue(), {"symbol": sym.upper(), "source": src, "currency": cur,
                                                         "exchange_tz": tz, "resolution": "daily", "adjusted": adj,
                                                         "license_note": lic, "retrieved_at": ret})
                universe.clear()
                st.success(f"Gespeichert: {p.name}")
            except Exception as e:
                st.error(f"Import abgelehnt: {e}")

# ------------------------------------------------------------------------------------------
elif page == "Repository-Status":
    st.header("Repository- & Abhängigkeits-Status")
    st.dataframe(pd.DataFrame([{"Repository": r, **v} for r, v in PINNED_REPOS.items()]),
                 width="stretch", hide_index=True)
    audits = sorted(C.REPORT_DIR.glob("repo_audit_*.json"))
    if audits:
        a = json.loads(audits[-1].read_text())
        st.subheader(f"Letzter automatischer Audit: {a['date']}")
        st.json(a["summary"])
    st.caption("Wöchentlich: `python -m kai_quant audit`. Keine automatischen Upgrades – siehe UPDATE.md.")
    md = C.PROJECT_ROOT / "REPO_AUDIT.md"
    if md.exists():
        with st.expander("REPO_AUDIT.md"):
            st.markdown(md.read_text(encoding="utf-8"))
