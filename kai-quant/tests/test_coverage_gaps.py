"""Gezielte Tests für Sicherheits- und Datenpfade, die die Coverage-Messung als ungetestet
ausgewiesen hat (siehe TEST_STRATEGY.md §3). Keine neuen Funktionen – nur Absicherung."""
import json
import math

import pandas as pd
import pytest

from kai_quant import config as C
from kai_quant import ibkr_guard as ib
from kai_quant import market_calendar as mc
from kai_quant import pipeline, risk
from kai_quant.data.csv_adapter import REQUIRED_META, DataProvenanceError
from kai_quant.data.quality import check_daily
from kai_quant.session import SessionEngine, bars_from_frames

from .conftest import make_daily, make_minute


def snap(**kw):
    base = dict(settled_cash_chf=300, unsettled_cash_chf=0, equity_chf=300, fees_paid_chf=0, open_positions={},
                status="RUNNING", data_ok=True, market_open=True)
    base.update(kw)
    return risk.AccountSnapshot(**base)


# --------------------------------------------------------------- Konfiguration (fail-closed)

@pytest.mark.parametrize("kw,exc,text", [
    ({"capital_chf": 0}, ValueError, "Startkapital"),
    ({"duration_hours": 0}, ValueError, "Dauer"),
    ({"max_position_pct": 1.5}, C.SafetyViolation, "Hebel"),
    ({"loss_budget_chf": 0}, ValueError, "budget"),
    ({"fee_budget_chf": -1}, ValueError, "budget"),
    ({"stop_loss_pct": 0}, ValueError, "stop_loss"),
    ({"stop_loss_pct": 0.6}, ValueError, "stop_loss"),
    ({"end_rule": "irgendwas"}, ValueError, "end_rule"),
    ({"usdchf": 0}, ValueError, "USDCHF"),
    ({"universe": []}, ValueError, "leer"),
    ({"account_type": "margin"}, C.SafetyViolation, "Cash"),
    ({"mode": "live"}, C.SafetyViolation, "gesperrt"),
])
def test_config_rejects_invalid_or_unsafe_values(kw, exc, text):
    with pytest.raises(exc, match=text):
        C.SessionConfig(**kw).validate()


def test_build_flag_tampering_blocks_config_gate_and_ibkr(monkeypatch, cfg):
    """Würde jemand LIVE_TRADING_ENABLED setzen, blockieren Konfiguration, Risk Gate und IBKR-Guard."""
    monkeypatch.setattr(C, "LIVE_TRADING_ENABLED", True)
    with pytest.raises(C.SafetyViolation, match="PAPER_ONLY"):
        C.SessionConfig().validate()
    assert not risk.check_buy("SPY", 400, snap(), cfg).approved
    assert not risk.check_sell("SPY", 1, snap(open_positions={"SPY": 1})).approved
    monkeypatch.setenv(ib.APPROVAL_ENV, "yes")
    with pytest.raises(ib.IBKREnvironmentError, match="PAPER_ONLY"):
        ib.verify_paper_environment(ib.IBKRTarget("127.0.0.1", 7497, "DU123456"))


# --------------------------------------------------------------- Risk Gate

@pytest.mark.parametrize("price", [0.0, -1.0, math.nan, math.inf])
def test_gate_rejects_invalid_price(cfg, price):
    g = risk.check_buy("SPY", price, snap(), cfg)
    assert not g.approved and "Ungültiger Preis" in g.reasons[0]


def test_gate_enforces_min_order_value(cfg):
    cfg.min_order_usd = 10_000
    g = risk.check_buy("SPY", 400, snap(), cfg)
    assert not g.approved and "Mindestorder" in g.reasons[0]


def test_sell_blocked_when_market_closed():
    g = risk.check_sell("SPY", 1, snap(open_positions={"SPY": 1}, market_open=False))
    assert not g.approved and "geschlossen" in g.reasons[0]


# --------------------------------------------------------------- IBKR-Guard

def test_ibkr_guard_rejects_unknown_hostname(monkeypatch):
    monkeypatch.setenv(ib.APPROVAL_ENV, "yes")
    ib.verify_paper_environment(ib.IBKRTarget("localhost", 7497, "DU123456"))  # zulässig
    with pytest.raises(ib.IBKREnvironmentError, match="Unbekannter Host"):
        ib.verify_paper_environment(ib.IBKRTarget("gateway.example.com", 7497, "DU123456"))


# --------------------------------------------------------------- Datenqualität

def test_quality_flags_duplicate_or_unsorted_index():
    df = make_daily([100, 101, 102, 103])
    dup = pd.concat([df, df.iloc[[1]]])
    dup.attrs = df.attrs
    h = check_daily(dup)
    assert h.status == "INVALID" and any("Duplikate" in i for i in h.issues)


def test_quality_warns_on_large_daily_jump():
    df = make_daily([100, 101, 140, 141])
    df.attrs["provenance"] = {**df.attrs["provenance"], "is_fixture": False}
    h = check_daily(df)
    assert h.status == "WARN" and any(">25 %" in i for i in h.issues)


# --------------------------------------------------------------- Börsenkalender

def test_market_calendar_open_hours_and_weekend_settlement():
    assert mc.is_open_at(pd.Timestamp("2013-10-07 14:00", tz="UTC"))          # 10:00 New York
    assert not mc.is_open_at(pd.Timestamp("2013-10-07 21:00"))                 # naiv = UTC, 17:00 NY
    assert not mc.is_session("2013-10-05")                                      # Samstag
    assert mc.next_session("2013-10-05") == pd.Timestamp("2013-10-07")         # Wochenende -> Montag
    assert mc.next_session("2013-10-07") == pd.Timestamp("2013-10-08")         # T+1


# --------------------------------------------------------------- Eigene CSV-Daten (Herkunftspflicht)

CSV_OK = b"Date,Open,High,Low,Close,Volume\n2024-01-02,10,11,9,10.5,100\n2024-01-03,10.5,11,10,10.8,120\n"


def full_meta():
    return {k: "x" for k in REQUIRED_META} | {"symbol": "TEST", "adjusted": False}


def test_user_csv_requires_complete_provenance(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "USER_DATA_DIR", tmp_path)
    meta = full_meta()
    meta.pop("source")
    with pytest.raises(ValueError, match="unvollständig"):
        pipeline.save_user_csv("TEST", CSV_OK, meta)
    with pytest.raises(ValueError, match="leere Felder"):
        pipeline.save_user_csv("TEST", CSV_OK, full_meta() | {"license_note": "  "})
    assert not list(tmp_path.iterdir())


def test_user_csv_invalid_file_is_rolled_back(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "USER_DATA_DIR", tmp_path)
    with pytest.raises(ValueError, match="Spalten"):
        pipeline.save_user_csv("TEST", b"Date,Close\n2024-01-02,10\n", full_meta())
    assert not list(tmp_path.iterdir())


def test_user_csv_saved_with_sidecar(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "USER_DATA_DIR", tmp_path)
    p = pipeline.save_user_csv("test", CSV_OK, full_meta())
    assert p.name == "TEST.csv"
    assert json.loads(p.with_suffix(".meta.json").read_text())["symbol"] == "TEST"
    assert pipeline.user_symbols() == {"TEST": p}


def test_csv_without_sidecar_rejected(tmp_path):
    from kai_quant.data.csv_adapter import load_csv
    (tmp_path / "X.csv").write_bytes(CSV_OK)
    with pytest.raises(DataProvenanceError, match="Herkunftsdatei fehlt"):
        load_csv(tmp_path / "X.csv")


# --------------------------------------------------------------- Session: Auto-Selektor ohne Validierung

def test_auto_strategy_without_validation_never_trades(db, tmp_path, spy_daily):
    """Ohne Out-of-sample-Nachweis vor dem Stichtag darf der Selektor keine Strategie wählen (kein Look-ahead)."""
    cfg = C.SessionConfig(confirmed_by_user=True, strategy="auto")
    eng = SessionEngine.create(db, cfg, {"SPY": spy_daily}, kill_switch=tmp_path / "KILL", validated={})
    minute = make_minute({"2013-10-07": lambda i: 168.0, "2013-10-08": lambda i: 168.5})
    eng.start(minute.index[0])
    eng.run(bars_from_frames({"SPY": minute}))
    sigs = [dict(r) for r in db.signals(eng.sid)]
    assert sigs and all(s["decision"] == "NO_TRADE" for s in sigs)
    assert not db.fills(eng.sid)


def test_symbol_without_daily_data_is_logged_not_traded(db, tmp_path, spy_daily):
    cfg = C.SessionConfig(confirmed_by_user=True, universe=["SPY", "QQQ"])
    eng = SessionEngine.create(db, cfg, {"SPY": spy_daily}, kill_switch=tmp_path / "KILL")
    minute = make_minute({"2013-10-07": lambda i: 75.0}, symbol="QQQ")
    eng.start(minute.index[0])
    eng.run(bars_from_frames({"QQQ": minute}))
    events = db.conn.execute("SELECT event FROM journal WHERE session_id=?", (eng.sid,)).fetchall()
    assert "NO_DAILY_DATA" in {e[0] for e in events}
    assert not db.fills(eng.sid)
