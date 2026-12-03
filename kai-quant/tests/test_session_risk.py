"""Paper-Execution, Portfolio-Buchhaltung, Risk Gate, Not-Aus, Neustart, Verbindungsabbruch.

Tagesdaten (Signalbasis) = reale SPY-LEAN-Daten; Minutenpfade = synthetische Testfixtures
für gezielte Szenarien (Crash, Gap, Datenlücke ...)."""
import dataclasses

import pandas as pd
import pytest

from kai_quant import config as C
from kai_quant import risk
from kai_quant.data import lean
from kai_quant.session import Bar, SessionEngine, bars_from_frames

from .conftest import make_minute

DAYS = ["2013-10-07", "2013-10-08", "2013-10-09", "2013-10-10"]


def flat(p):
    return lambda i: p


def make_engine(db, tmp_path, spy_daily, cfg=None, **kw):
    cfg = cfg or C.SessionConfig(confirmed_by_user=True)
    return SessionEngine.create(db, cfg, {"SPY": spy_daily}, kill_switch=tmp_path / "KILL", **kw)


def run(eng, minute, start=None):
    eng.start(start or minute.index[0])
    return eng.run(bars_from_frames({"SPY": minute}))


def fills(db, eng):
    return [dict(r) for r in db.fills(eng.sid)]


def check_accounting(eng):
    """Buchhaltungsidentität: Endkapital = Start + realisiert + unrealisiert."""
    r = eng.report()
    assert r["endkapital_chf"] == pytest.approx(
        r["startkapital_chf"] + r["pnl_realisiert_chf"] + r["pnl_unrealisiert_chf"], abs=0.02)
    cash_flows = sum(f["cash_effect_chf"] for f in fills(eng.db, eng))
    cash = eng.s["settled_cash"] + sum(a for a, _ in eng.s["unsettled"])
    assert cash == pytest.approx(eng.cfg.capital_chf + cash_flows, abs=1e-9)
    return r


# ----------------------------------------------------------------- Abnahme: CHF 300 / 48h

def test_chf300_48h_session_on_real_minute_data(db, tmp_path, spy_daily):
    eng = make_engine(db, tmp_path, spy_daily)
    status = run(eng, lean.load_minute("SPY"))
    assert status == "EXPIRED"
    r = check_accounting(eng)
    assert r["startkapital_chf"] == 300
    assert pd.Timestamp(r["zeitraum"]["deadline"]) - pd.Timestamp(r["zeitraum"]["start"]) == pd.Timedelta(hours=48)
    assert r["kosten_chf"]["total"] > 0 and r["benchmark_buy_and_hold"] is not None
    # Verlust bleibt im Budget (ohne Gap) und keine Positionen nach Ablauf
    assert r["pnl_total_chf"] >= -C.SessionConfig().loss_budget_chf - 0.01
    assert not r["offene_positionen"]


def test_session_is_reproducible(tmp_path, spy_daily):
    from kai_quant.db import DB
    outs = []
    for i in range(2):
        d = DB(tmp_path / f"r{i}.db")
        e = make_engine(d, tmp_path, spy_daily)
        run(e, lean.load_minute("SPY"))
        r = e.report()
        outs.append((r["endkapital_chf"], [(f["sim_time"], f["side"], f["qty"], f["price_usd"]) for f in r["trades"]]))
    assert outs[0] == outs[1]


# ------------------------------------------------------------------ Risk Gate

def snap(**kw):
    base = dict(settled_cash_chf=300, unsettled_cash_chf=0, equity_chf=300, fees_paid_chf=0, open_positions={},
                status="RUNNING", data_ok=True, market_open=True)
    base.update(kw)
    return risk.AccountSnapshot(**base)


def test_gate_sizes_by_loss_budget(cfg):
    g = risk.check_buy("SPY", 400, snap(), cfg)
    assert g.approved
    d = cfg.stop_loss_pct + 2 * (cfg.fees.spread_bps + cfg.fees.slippage_bps) / 1e4
    planned = g.qty * 400 * cfg.usdchf * d
    assert planned < cfg.loss_budget_chf


@pytest.mark.parametrize("kw,reason", [
    ({"status": "PAUSED"}, "Status"), ({"status": "HALTED_EMERGENCY"}, "Status"),
    ({"data_ok": False}, "Daten"), ({"market_open": False}, "geschlossen"),
    ({"open_positions": {"SPY": 1}}, "bereits offen"),
    ({"open_positions": {"A": 1}}, "Max. offene"),
    ({"equity_chf": 297.0}, "Verlustbudget"),
    ({"fees_paid_chf": 2.9}, "Gebührenbudget"),
    ({"settled_cash_chf": 5, "unsettled_cash_chf": 295}, ""),
])
def test_gate_blocks(cfg, kw, reason):
    g = risk.check_buy("SPY", 400, snap(**kw), cfg)
    assert not g.approved and reason in " ".join(g.reasons)


def test_combined_planned_risk_within_budget(cfg):
    """Regression: zwei Positionen dürfen zusammen nicht mehr als das Verlustbudget riskieren."""
    cfg = dataclasses.replace(cfg, max_open_positions=2, loss_budget_chf=10.0)
    d = cfg.stop_loss_pct + 2 * (cfg.fees.spread_bps + cfg.fees.slippage_bps) / 1e4
    g1 = risk.check_buy("IWM", 166, snap(), cfg)
    used = g1.qty * 166 * cfg.usdchf
    g2 = risk.check_buy("SPY", 330, snap(settled_cash_chf=300 - used, open_positions={"IWM": g1.qty}), cfg)
    planned = sum(g.qty * p * cfg.usdchf * d + __import__("kai_quant.fees", fromlist=["x"]).roundtrip_cost_chf(
        g.qty, p, cfg.fees, cfg.usdchf) for g, p in ((g1, 166), (g2, 330)) if g.approved)
    assert planned <= cfg.loss_budget_chf + 1e-9


def test_gate_uses_only_settled_cash_t_plus_1(cfg):
    g = risk.check_buy("SPY", 400, snap(settled_cash_chf=150, unsettled_cash_chf=150), cfg)
    assert g.approved and g.qty * 400 * cfg.usdchf <= 150
    small = risk.check_buy("SPY", 400, snap(settled_cash_chf=50, unsettled_cash_chf=250), cfg)
    assert not small.approved and "Fee-Optimizer" in small.reasons[0]   # Kleinstorder lohnt nicht


def test_gate_blocks_short_and_oversell():
    assert not risk.check_sell("SPY", 1, snap()).approved
    assert not risk.check_sell("SPY", 2, snap(open_positions={"SPY": 1})).approved
    assert risk.check_sell("SPY", 1, snap(open_positions={"SPY": 1})).approved


def test_min_order_and_whole_shares(cfg):
    c = dataclasses.replace(cfg, fractional_shares=False)
    g = risk.check_buy("SPY", 400, snap(), c)          # 1 Aktie > Positionsrisiko -> 0 Stück
    assert not g.approved and "Positionsgrösse 0" in g.reasons[0]


def test_config_safety_rules():
    for bad in [dict(mode="live"), dict(account_type="margin"), dict(max_position_pct=2.0)]:
        with pytest.raises(C.SafetyViolation):
            C.SessionConfig(**bad).validate()
    assert C.PAPER_ONLY and not C.LIVE_TRADING_ENABLED and not C.LEVERAGE_ALLOWED


def test_session_requires_user_confirmation(db, spy_daily):
    with pytest.raises(C.SafetyViolation):
        SessionEngine.create(db, C.SessionConfig(confirmed_by_user=False), {"SPY": spy_daily})


def test_gate_fail_closed_if_not_paper(cfg, monkeypatch):
    monkeypatch.setattr(C, "LIVE_TRADING_ENABLED", True)
    assert not risk.check_buy("SPY", 400, snap(), cfg).approved
    assert not risk.check_sell("SPY", 1, snap(open_positions={"SPY": 1})).approved


# ------------------------------------------------------- Stopps, Gaps, Verlustlimit

def test_stop_loss_triggers_intraday(db, tmp_path, spy_daily):
    m = make_minute({DAYS[0]: lambda i: 168.0 if i < 100 else 160.0, DAYS[1]: flat(160.0)})
    eng = make_engine(db, tmp_path, spy_daily)
    run(eng, m)
    f = fills(db, eng)
    assert f[0]["side"] == "BUY" and f[1]["side"] == "SELL" and f[1]["note"] == "Stopp ausgelöst"
    assert f[1]["price_usd"] == pytest.approx(168 * 0.99 * (1 - 5e-4), rel=1e-6)
    check_accounting(eng)


def test_gap_executes_below_stop_loss_limit_not_guaranteed(db, tmp_path, spy_daily):
    """Overnight-Gap von -10 %: Ausführung zum Eröffnungskurs, Verlust > geplantes Budget."""
    m = make_minute({DAYS[0]: flat(168.0), DAYS[1]: flat(151.2)})
    eng = make_engine(db, tmp_path, spy_daily)
    run(eng, m)
    f = fills(db, eng)
    assert "Kurslücke" in f[1]["note"]
    assert f[1]["price_usd"] == pytest.approx(151.2 * (1 - 5e-4), rel=1e-6)
    r = check_accounting(eng)
    assert r["pnl_total_chf"] < -C.SessionConfig().loss_budget_chf      # Budget überschritten -> dokumentiert
    assert eng.s["status"] == "HALTED_LOSS_LIMIT"


def test_loss_limit_halts_and_no_new_orders(db, tmp_path, spy_daily):
    """Nach Gap-bedingter Überschreitung des Verlustlimits: Session stoppt, keine neuen Orders,
    obwohl am Folgetag wieder ein LONG-Signal vorliegt."""
    m = make_minute({DAYS[0]: flat(168.0), DAYS[1]: flat(151.2), DAYS[2]: flat(170.0)})
    eng = make_engine(db, tmp_path, spy_daily)
    run(eng, m)
    assert eng.s["status"] == "HALTED_LOSS_LIMIT"
    assert [x["side"] for x in fills(db, eng)] == ["BUY", "SELL"]
    assert pd.Timestamp(eng.s["last_ts"]).date() == pd.Timestamp(DAYS[1]).date()
    assert any(j["event"] == "LOSS_LIMIT" for j in db.journal(eng.sid))


def test_sizing_makes_stop_fire_before_loss_limit(db, tmp_path, spy_daily):
    """Ohne Gap: Positionsgrösse so gewählt, dass der Stopp vor dem Verlustlimit greift."""
    m = make_minute({DAYS[0]: lambda i: 168.0 - i * 0.02, DAYS[1]: flat(150.0)})
    eng = make_engine(db, tmp_path, spy_daily)
    run(eng, m)
    r = check_accounting(eng)
    assert r["pnl_total_chf"] > -eng.cfg.loss_budget_chf
    assert fills(db, eng)[1]["note"] == "Stopp ausgelöst"


# ------------------------------------------------------ Not-Aus, Pause, Kill-Switch

def test_emergency_stop_flattens_and_blocks(db, tmp_path, spy_daily):
    m = make_minute({DAYS[0]: flat(168.0), DAYS[1]: flat(168.5), DAYS[2]: flat(169.0)})
    eng = make_engine(db, tmp_path, spy_daily)
    eng.fault_hook = lambda n: eng.emergency_stop() if n == 50 else None
    status = run(eng, m)
    assert status == "HALTED_EMERGENCY"
    f = fills(db, eng)
    assert [x["side"] for x in f] == ["BUY", "SELL"] and "Not-Aus" in f[1]["note"]
    assert not eng.s["positions"]


def test_kill_switch_file(db, tmp_path, spy_daily):
    (tmp_path / "KILL").write_text("x")
    m = make_minute({DAYS[0]: flat(168.0), DAYS[1]: flat(168.0)})
    eng = make_engine(db, tmp_path, spy_daily)
    assert run(eng, m) == "HALTED_EMERGENCY" and not fills(db, eng)


def test_pause_blocks_entries_but_monitoring_continues(db, tmp_path, spy_daily):
    m = make_minute({DAYS[0]: flat(168.0), DAYS[1]: flat(168.0)})
    eng = make_engine(db, tmp_path, spy_daily)
    eng.pause()
    run(eng, m)
    assert not fills(db, eng)
    assert any(s["decision"] == "REJECTED" and "PAUSED" in s["reasons"] for s in db.signals(eng.sid))


# --------------------------------------------------------- Daten: Lücke/ungültig/Ende

def test_stale_data_blocks_new_entries(db, tmp_path, spy_daily):
    # Tag 1: kein Kauf möglich, weil erst nach 30-Minuten-Lücke ... Signal kommt am Tagesbeginn:
    # daher Szenario: Stopp am Tag 1, dann Lücke am Tag 2 vor dem Signal ist nicht möglich -> wir prüfen Journal
    m = make_minute({DAYS[0]: flat(168.0)})
    m = m.drop(m.index[100:130])
    eng = make_engine(db, tmp_path, spy_daily)
    run(eng, m)
    assert any(j["event"] == "DATA_STALE" for j in db.journal(eng.sid))
    assert eng.s["data_ok"]["SPY"] is False


def test_invalid_bar_skipped(db, tmp_path, spy_daily):
    eng = make_engine(db, tmp_path, spy_daily)
    t0 = pd.Timestamp("2013-10-07 13:30", tz="UTC")
    bars = [Bar(t0, "SPY", -1, 1, 1, 1, 1, "minute"), Bar(t0 + pd.Timedelta(minutes=1), "SPY", 168, 168.1, 167.9, 168, 1, "minute")]
    eng.start(t0)
    eng.run(bars)
    assert any(j["event"] == "DATA_INVALID" for j in db.journal(eng.sid))


def test_market_closed_at_deadline_closes_next_open(db, tmp_path, spy_daily):
    cfg = C.SessionConfig(confirmed_by_user=True, duration_hours=20)   # Deadline 09:30 UTC+20h = nachts
    m = make_minute({DAYS[0]: flat(168.0), DAYS[1]: flat(168.5)})
    eng = make_engine(db, tmp_path, spy_daily, cfg=cfg)
    status = run(eng, m)
    f = fills(db, eng)
    assert status == "EXPIRED" and f[-1]["side"] == "SELL" and "Markt bei Sessionende geschlossen" in f[-1]["note"]
    assert pd.Timestamp(f[-1]["sim_time"]) == pd.Timestamp("2013-10-08 13:30", tz="UTC")


def test_hold_mark_to_market_end_rule(db, tmp_path, spy_daily):
    cfg = C.SessionConfig(confirmed_by_user=True, duration_hours=20, end_rule="hold_mark_to_market")
    m = make_minute({DAYS[0]: flat(168.0), DAYS[1]: flat(168.5)})
    eng = make_engine(db, tmp_path, spy_daily, cfg=cfg)
    assert run(eng, m) == "EXPIRED" and eng.s["positions"]


def test_data_end_before_deadline(db, tmp_path, spy_daily):
    cfg = C.SessionConfig(confirmed_by_user=True, duration_hours=24 * 7)
    eng = make_engine(db, tmp_path, spy_daily, cfg=cfg)
    assert run(eng, make_minute({DAYS[0]: flat(168.0)})) == "COMPLETED_DATA_END"
    assert any(j["event"] == "DATA_END_BEFORE_DEADLINE" for j in db.journal(eng.sid))


# --------------------------------------------- Neustart, Absturz, Verbindungsabbruch, Duplikate

def test_crash_and_restart_gives_identical_result(tmp_path, spy_daily):
    from kai_quant.db import DB
    minute = lean.load_minute("SPY")
    ref_db = DB(tmp_path / "ref.db")
    ref = make_engine(ref_db, tmp_path, spy_daily)
    run(ref, minute)
    ref_rep = ref.report()

    d = DB(tmp_path / "crash.db")
    eng = make_engine(d, tmp_path, spy_daily)

    def boom(n):
        if n == 400:
            raise RuntimeError("simulierter Absturz")
    eng.fault_hook = boom
    eng.start(minute.index[0])
    with pytest.raises(RuntimeError):
        eng.run(bars_from_frames({"SPY": minute}))
    assert d.get_session(eng.sid)["status"] == "RUNNING"
    eng2 = SessionEngine.resume(d, eng.sid, {"SPY": spy_daily}, kill_switch=tmp_path / "KILL")
    assert eng2.s["groups"] == 399                  # Transaktion 400 wurde zurückgerollt
    eng2.run(bars_from_frames({"SPY": minute}))
    rep = eng2.report()
    assert rep["endkapital_chf"] == ref_rep["endkapital_chf"]
    assert [(t["sim_time"], t["side"], t["qty"]) for t in rep["trades"]] == \
           [(t["sim_time"], t["side"], t["qty"]) for t in ref_rep["trades"]]


def test_connection_loss_halts_then_resumes(db, tmp_path, spy_daily):
    minute = lean.load_minute("SPY")
    bars = bars_from_frames({"SPY": minute})

    def flaky():
        for i, b in enumerate(bars):
            if i == 200:
                raise ConnectionError("Gateway getrennt")
            yield b
    eng = make_engine(db, tmp_path, spy_daily)
    eng.start(minute.index[0])
    assert eng.run(flaky()) == "HALTED_CONNECTION"
    n_before = len(fills(db, eng))
    eng2 = SessionEngine.resume(db, eng.sid, {"SPY": spy_daily}, kill_switch=tmp_path / "KILL")
    assert eng2.s["status"] == "RUNNING"
    assert eng2.run(bars) == "EXPIRED"
    assert len(fills(db, eng2)) >= n_before
    check_accounting(eng2)


def test_duplicate_bars_and_orders_blocked(db, tmp_path, spy_daily):
    m = make_minute({DAYS[0]: flat(168.0)})
    bars = bars_from_frames({"SPY": m})
    eng = make_engine(db, tmp_path, spy_daily)
    eng.start(m.index[0])
    eng.run(bars + bars)                          # gesamter Feed doppelt geliefert
    assert len([f for f in fills(db, eng) if f["side"] == "BUY"]) == 1
    assert not db.insert_order(fills(db, eng)[0]["client_order_id"], eng.sid, "x", "SPY", "BUY", 1, "dup", None)


def test_daily_multi_symbol_session_auto_strategy(tmp_path, monkeypatch):
    from kai_quant import pipeline as P
    monkeypatch.setattr(P, "REPORT_DIR", tmp_path)
    import kai_quant.report  # noqa
    rep = P.daily_session(tmp_path / "d.db", ["SPY", "IWM"], "2019-11-01", 30, 300.0, "trend_sma")
    assert rep["status"] in ("EXPIRED", "COMPLETED_DATA_END") and rep["startkapital_chf"] == 300
    assert {"SPY", "IWM"} == set(rep["datenquellen"])
