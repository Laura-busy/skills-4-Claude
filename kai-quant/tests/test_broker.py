"""Broker-Schnittstelle, IBKR-Paper-Adapter (gegen nachgebauten IB-Client) und Broker-Session.

Keine Netzwerkverbindung, kein ib_async nötig: tests/fake_ib.py bildet die genutzte API nach.
Die Tagesdaten sind synthetisch (Quelle "TEST-SYNTHETISCH"), damit Signal und Preis exakt steuerbar sind."""
import numpy as np
import pandas as pd
import pytest

from kai_quant import broker_session as bs
from kai_quant import config as C
from kai_quant import ibkr_guard as guard
from kai_quant.broker.base import BrokerError, OrderIntent, OrderStatus
from kai_quant.broker.ibkr_paper import HARD_MAX_ORDER_USD, LIMIT_BAND, IBKRPaperBroker, IBKRSettings
from kai_quant.broker.sim import SimBroker
from kai_quant.data.provenance import Provenance, attach_provenance
from kai_quant import market_calendar as mc

from .fake_ib import FakeIB, bars_from_df, make_api

NOW = pd.Timestamp("2024-06-17 14:30", tz="UTC")      # Montag 10:30 New York
PREV = pd.Timestamp("2024-06-14")                      # vorheriger Handelstag


def daily(end=PREV, n=300, last=200.0, rising=True, extra_today=None):
    idx = mc.sessions(end - pd.Timedelta(days=700), end)[-n:]
    c = np.linspace(last * 0.75, last, n) if rising else np.linspace(last * 1.3, last, n)
    o = np.r_[c[0], c[:-1]]
    df = pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.002, "Low": np.minimum(o, c) * 0.998, "Close": c,
                       "Volume": 1e6}, index=pd.DatetimeIndex(idx, name="Date"))
    if extra_today is not None:
        df.loc[pd.Timestamp(extra_today)] = [999.0, 999.0, 999.0, 999.0, 1.0]
    return attach_provenance(df, Provenance("IWM", "TEST-SYNTHETISCH (Broker-Tests)", "USD", C.MARKET_TZ, "daily",
                                            False, "nur Tests", "2024-06-17T00:00:00Z"))


@pytest.fixture(autouse=True)
def approved(monkeypatch):
    monkeypatch.setenv(guard.APPROVAL_ENV, "yes")


def make_broker(fake=None, settings=None, universe=("IWM",), readonly=False):
    fake = fake or FakeIB(bars={"IWM": bars_from_df(daily())})
    b = IBKRPaperBroker(settings or IBKRSettings("127.0.0.1", 7497, "DU1234567"), list(universe),
                        readonly=readonly, api=make_api(fake))
    return b, fake


def intent(coid="C1", side="BUY", qty=1, px=200.0, sym="IWM"):
    return OrderIntent(coid, sym, side, qty, px, "test")


# ======================================================================= Adapter: Verbindung (fail-closed)

def test_connect_requires_user_approval(monkeypatch):
    monkeypatch.delenv(guard.APPROVAL_ENV)
    b, fake = make_broker()
    with pytest.raises(guard.IBKREnvironmentError, match="freigabe"):
        b.connect()
    assert fake.connect_kwargs is None                      # gar nicht erst verbunden


@pytest.mark.parametrize("settings,text", [
    (IBKRSettings("127.0.0.1", 7496, "DU1234567"), "Live-Port"),
    (IBKRSettings("127.0.0.1", 4001, "DU1234567"), "Live-Port"),
    (IBKRSettings("127.0.0.1", 5555, "DU1234567"), "unbekannt"),
    (IBKRSettings("10.0.0.5", 7497, "DU1234567"), "localhost"),
    (IBKRSettings("127.0.0.1", 7497, "U1234567"), "Paper-Konto"),
    (IBKRSettings("127.0.0.1", 7497, None), "Paper-Konto"),
])
def test_connect_rejects_non_paper_targets(settings, text):
    b, fake = make_broker(settings=settings)
    with pytest.raises(guard.IBKREnvironmentError, match=text):
        b.connect()
    assert fake.connect_kwargs is None


@pytest.mark.parametrize("reported,text", [(["U7654321"], "Nicht-Paper"), ([], "keine Konten"),
                                           (["DU9999999"], "nicht in Brokerliste")])
def test_connect_rejects_when_broker_reports_other_accounts(reported, text):
    b, fake = make_broker(FakeIB(accounts=reported))
    with pytest.raises(guard.IBKREnvironmentError, match=text):
        b.connect()
    assert not fake.connected and b.ib is None              # sofort wieder getrennt


def test_connect_ok_and_passes_account_and_readonly():
    b, fake = make_broker(readonly=True)
    assert b.connect() == ["DU1234567"]
    assert fake.connect_kwargs == dict(host="127.0.0.1", port=7497, clientId=17, readonly=True, account="DU1234567")


def test_settings_from_env(monkeypatch):
    monkeypatch.setenv("KAI_IBKR_PORT", "4002")
    monkeypatch.setenv("KAI_IBKR_ACCOUNT", "DU42")
    s = IBKRSettings.from_env()
    assert (s.host, s.port, s.account_id, s.client_id) == ("127.0.0.1", 4002, "DU42", 17)
    monkeypatch.setenv("KAI_IBKR_PORT", "abc")
    with pytest.raises(BrokerError):
        IBKRSettings.from_env()


# ======================================================================= Adapter: Orders

def test_limit_order_is_stamped_and_filled():
    b, fake = make_broker()
    b.connect()
    upd = b.submit(intent())
    o = fake.placed[0]
    assert (o.orderRef, o.account, o.tif, o.outsideRth, o.orderType) == ("C1", "DU1234567", "DAY", False, "LMT")
    assert o.lmtPrice == round(200 * (1 + LIMIT_BAND), 2) and o.action == "BUY" and o.totalQuantity == 1
    assert upd.status == OrderStatus.FILLED and upd.filled_qty == 1 and upd.fills[0].commission_usd == 0.35
    assert b.positions() == {"IWM": 1.0}


def test_duplicate_client_order_id_is_never_sent_twice():
    b, fake = make_broker()
    b.connect()
    b.submit(intent())
    again = b.submit(intent())
    assert len(fake.placed) == 1 and again.status == OrderStatus.FILLED and "Duplikat" in again.message


@pytest.mark.parametrize("kw,text", [
    ({"qty": 3, "px": 200.0}, "harte Obergrenze"),                 # 600 USD > 500
    ({"qty": 1.5}, "ganze Stück"),
    ({"sym": "SPY"}, "Universum"),
    ({"px": float("nan")}, "Referenzkurs"),
])
def test_adapter_hard_limits_block_before_sending(kw, text):
    b, fake = make_broker()
    b.connect()
    with pytest.raises(BrokerError, match=text):
        b.submit(intent(**kw))
    assert fake.placed == []
    assert HARD_MAX_ORDER_USD == 500.0


def test_readonly_connection_never_sends():
    b, fake = make_broker(readonly=True)
    b.connect()
    with pytest.raises(BrokerError, match="readonly"):
        b.submit(intent())
    assert fake.placed == []


def test_account_switch_after_connect_blocks_orders():
    b, fake = make_broker()
    b.connect()
    fake.accounts = ["U7654321"]                            # z. B. TWS mit Live-Login neu gestartet
    with pytest.raises(BrokerError, match="Paper-Prüfung"):
        b.submit(intent())
    assert fake.placed == []


def test_build_flag_tampering_blocks_adapter(monkeypatch):
    b, fake = make_broker()
    b.connect()
    monkeypatch.setattr(C, "LIVE_TRADING_ENABLED", True)
    with pytest.raises(BrokerError, match="PAPER_ONLY"):
        b.submit(intent())
    assert fake.placed == []


def test_disconnected_adapter_never_sends():
    b, fake = make_broker()
    with pytest.raises(BrokerError, match="Verbindung"):
        b.submit(intent())
    assert fake.placed == []


@pytest.mark.parametrize("mode,status", [("reject", OrderStatus.REJECTED), ("raise", OrderStatus.UNKNOWN),
                                         ("silent", OrderStatus.PENDING_SUBMIT), ("rest", OrderStatus.SUBMITTED),
                                         ("partial", OrderStatus.PARTIAL)])
def test_order_outcomes_are_mapped(mode, status):
    b, fake = make_broker(FakeIB(mode=mode))
    b.connect()
    upd = b.submit(intent(qty=2))
    assert upd.status == status
    if mode == "reject":
        assert "rejected" in upd.message
    if mode == "silent":                                     # keine Bestätigung -> beim Nachfragen unbekannt
        assert b.poll("C1").status == OrderStatus.UNKNOWN


def test_stop_cannot_exceed_holding():
    b, fake = make_broker()
    b.connect()
    with pytest.raises(BrokerError, match="Short"):
        b.submit_stop("S1", "IWM", 1, 190.0)
    assert fake.placed == []


def test_heartbeat_failure_raises():
    b, fake = make_broker()
    b.connect()
    fake.heartbeat_ok = False
    with pytest.raises(BrokerError, match="Heartbeat"):
        b.heartbeat()


def test_daily_bars_have_provenance_and_empty_is_error():
    b, fake = make_broker()
    b.connect()
    df = b.daily_bars("IWM")
    assert df.attrs["provenance"]["source"].startswith("IBKR TWS API") and len(df) == 300
    fake.bars = {}
    with pytest.raises(BrokerError, match="Keine historischen Daten"):
        b.daily_bars("IWM")


# ======================================================================= Broker-Session (IBKR-Paper, nachgebaut)

def session(db, tmp_path, fake=None, data=None, **cfgkw):
    fake = fake or FakeIB()
    b = IBKRPaperBroker(IBKRSettings("127.0.0.1", 7497, "DU1234567"), ["IWM"], api=make_api(fake))
    b.connect()
    df = data if data is not None else daily()
    cfg = C.SessionConfig(confirmed_by_user=True, universe=["IWM"], **cfgkw)
    s = bs.BrokerSession.create(db, cfg, b, lambda sym: df, kill_switch=tmp_path / "KILL", order_timeout_s=0)
    s.start(NOW)
    return s, fake


def statuses(db, sid):
    return {r["client_order_id"]: r["status"] for r in db.orders(sid)}


def test_session_buys_once_and_places_broker_stop(db, tmp_path):
    s, fake = session(db, tmp_path)
    assert s.cycle(NOW) == "RUNNING"
    buy, stop = fake.placed
    assert (buy.orderType, buy.totalQuantity, stop.orderType, stop.tif) == ("LMT", 1, "STP", "GTC")
    assert stop.auxPrice == pytest.approx(s.s["positions"]["IWM"]["avg_px"] * (1 - s.cfg.stop_loss_pct), abs=0.01)
    assert s.s["positions"]["IWM"]["qty"] == 1 and s.s["settled_cash"] < 300
    assert s.cfg.fractional_shares is False
    s.cycle(NOW + pd.Timedelta(minutes=5))                   # gleicher Tag: keine zweite Order
    assert len(fake.placed) == 2
    assert set(statuses(db, s.sid).values()) == {OrderStatus.FILLED, OrderStatus.SUBMITTED}


def test_stop_gap_is_booked_and_loss_limit_halts(db, tmp_path):
    s, fake = session(db, tmp_path)
    s.cycle(NOW)
    fake.trigger_stop("IWM", open_price=194.0)               # Gap unter Stopp (≈ 198)
    nxt = NOW + pd.Timedelta(days=1)
    st = s.cycle(nxt)
    assert "IWM" not in s.s["positions"] and fake.positions() == []
    sell = [f for f in db.fills(s.sid) if f["side"] == "SELL"][0]
    assert sell["price_usd"] == 194.0 and sell["realized_pnl_chf"] < -3.0   # Verlust > Budget: keine Garantie
    assert st == "HALTED_LOSS_LIMIT" and len(fake.placed) == 2               # keine neue Order


def test_unknown_order_halts_for_reconcile(db, tmp_path):
    s, fake = session(db, tmp_path, FakeIB(mode="silent"))
    s.cycle(NOW)
    assert s.s["pending"]
    st = s.cycle(NOW + pd.Timedelta(minutes=5))
    assert st == "HALTED_RECONCILE" and len(fake.placed) == 1
    s.cycle(NOW + pd.Timedelta(days=1))                      # auch am Folgetag keine neue Order
    assert len(fake.placed) == 1


def test_rejected_order_leaves_no_position(db, tmp_path):
    s, fake = session(db, tmp_path, FakeIB(mode="reject"))
    assert s.cycle(NOW) == "RUNNING"
    assert not s.s["positions"] and not s.s["pending"] and len(fake.placed) == 1
    assert OrderStatus.REJECTED in statuses(db, s.sid).values()


def test_foreign_position_in_paper_account_halts_before_trading(db, tmp_path):
    fake = FakeIB()
    fake.extra_positions = {"IWM": 5}
    s, fake = session(db, tmp_path, fake)
    assert s.cycle(NOW) == "HALTED_RECONCILE" and fake.placed == []


def test_stale_daily_data_blocks_orders(db, tmp_path):
    s, fake = session(db, tmp_path, data=daily(end=pd.Timestamp("2024-06-12")))
    s.cycle(NOW)
    assert fake.placed == []
    sig = [dict(r) for r in db.signals(s.sid)][0]
    assert sig["decision"] == "NO_TRADE" and "nicht aktuell" in sig["reasons"]


def test_incomplete_bar_of_today_is_ignored(db, tmp_path):
    s, fake = session(db, tmp_path, data=daily(extra_today="2024-06-17"))
    s.cycle(NOW)
    assert s.s["last_close"]["IWM"] == pytest.approx(200.0)
    assert fake.placed[0].lmtPrice == round(200 * (1 + LIMIT_BAND), 2)


def test_connection_loss_halts_then_resume(db, tmp_path):
    s, fake = session(db, tmp_path)
    fake.heartbeat_ok = False
    assert s.cycle(NOW) == "HALTED_CONNECTION" and fake.placed == []
    fake.heartbeat_ok = True
    s2 = bs.BrokerSession.resume(db, s.sid, s.broker, s.data_fn, kill_switch=tmp_path / "KILL", order_timeout_s=0)
    assert s2.cycle(NOW + pd.Timedelta(minutes=5)) == "RUNNING" and len(fake.placed) == 2


def test_restart_does_not_double_order_or_double_book(db, tmp_path):
    s, fake = session(db, tmp_path)
    s.cycle(NOW)
    cash = s.s["settled_cash"]
    s2 = bs.BrokerSession.resume(db, s.sid, s.broker, s.data_fn, kill_switch=tmp_path / "KILL", order_timeout_s=0)
    s2.cycle(NOW + pd.Timedelta(minutes=10))
    assert len(fake.placed) == 2 and s2.s["settled_cash"] == pytest.approx(cash)
    assert len(db.fills(s.sid)) == 1


def test_kill_switch_cancels_stop_and_flattens(db, tmp_path):
    s, fake = session(db, tmp_path)
    s.cycle(NOW)
    (tmp_path / "KILL").write_text("stop")
    st = s.cycle(NOW + pd.Timedelta(minutes=5))
    assert st == "HALTED_EMERGENCY_DONE" and fake.positions() == [] and not s.s["positions"]
    stop_trade = [t for t in fake.trades() if t.order.orderType == "STP"][0]
    assert stop_trade.orderStatus.status == "Cancelled"
    assert s.cycle(NOW + pd.Timedelta(days=1)) == "HALTED_EMERGENCY_DONE" and len(fake.placed) == 3


def test_market_closed_no_orders_and_no_data_requests(db, tmp_path):
    s, fake = session(db, tmp_path)
    s.cycle(pd.Timestamp("2024-06-15 15:00", tz="UTC"))     # Samstag
    assert fake.placed == []


def test_deadline_flattens_and_expires(db, tmp_path):
    s, fake = session(db, tmp_path, duration_hours=24)
    s.cycle(NOW)
    st = s.cycle(NOW + pd.Timedelta(hours=25))
    assert st == "EXPIRED" and fake.positions() == [] and not s.s["positions"]


def test_account_switch_mid_session_halts(db, tmp_path):
    s, fake = session(db, tmp_path)
    fake.accounts = ["U7654321"]
    assert s.cycle(NOW) == "HALTED_BROKER_GUARD" and fake.placed == []


def test_sim_broker_runs_same_session_offline(db, tmp_path):
    """Dieselbe Broker-Session mit dem lokalen Simulator (z. B. Trockenlauf ohne TWS)."""
    cfg = C.SessionConfig(confirmed_by_user=True, universe=["IWM"])
    df = daily()
    s = bs.BrokerSession.create(db, cfg, SimBroker(cfg.fees, cfg.usdchf), lambda sym: df,
                                kill_switch=tmp_path / "KILL", order_timeout_s=0)
    s.start(NOW)
    assert s.cycle(NOW) == "RUNNING" and s.s["positions"]["IWM"]["qty"] == 1
    assert s.s["positions"]["IWM"]["stop_coid"]


# ======================================================================= CLI

def test_cli_check_is_readonly_and_reports(monkeypatch):
    from kai_quant import ibkr_cli
    fake = FakeIB(bars={"IWM": bars_from_df(daily())})
    fake.extra_positions = {"IWM": 3}
    monkeypatch.setenv("KAI_IBKR_ACCOUNT", "DU1234567")
    out = ibkr_cli.check(["IWM"], api=make_api(fake))
    assert out["paper_check"] == "OK" and out["konten"] == ["DU1234567"]
    assert fake.connect_kwargs["readonly"] is True and fake.placed == [] and not fake.connected
    assert out["fremde_positionen_im_universum"] == {"IWM": 3}
    assert out["daten"]["IWM"]["letzter_bar"] == "2024-06-14"


def test_cli_paper_requires_confirm_and_approval(monkeypatch, tmp_path, capsys):
    from kai_quant import __main__ as cli
    from kai_quant.broker import ibkr_paper
    fake = FakeIB()
    monkeypatch.setattr(ibkr_paper, "_load_api", lambda: make_api(fake))
    monkeypatch.setattr(C, "DB_PATH", tmp_path / "cli.db")
    monkeypatch.setenv("KAI_IBKR_ACCOUNT", "DU1234567")
    assert cli.main(["ibkr-paper", "--symbols", "IWM"]) == 2           # ohne --confirm
    assert fake.connect_kwargs is None
    monkeypatch.delenv(guard.APPROVAL_ENV)
    assert cli.main(["ibkr-paper", "--symbols", "IWM", "--confirm", "--once"]) == 2
    assert fake.connect_kwargs is None and "FEHLGESCHLAGEN" in capsys.readouterr().out


def test_cli_paper_once_runs_one_cycle(monkeypatch, tmp_path, capsys):
    from kai_quant import __main__ as cli
    from kai_quant.broker import ibkr_paper
    fake = FakeIB(bars={"IWM": bars_from_df(daily())})
    monkeypatch.setattr(ibkr_paper, "_load_api", lambda: make_api(fake))
    monkeypatch.setattr(C, "DB_PATH", tmp_path / "cli.db")
    monkeypatch.setenv("KAI_IBKR_ACCOUNT", "DU1234567")
    assert cli.main(["ibkr-paper", "--symbols", "IWM", "--confirm", "--once"]) == 0
    out = capsys.readouterr().out
    assert '"broker": "IBKR-PAPER"' in out and not fake.connected
    assert fake.placed == []          # Testdaten von 2024 sind veraltet bzw. Markt zu -> keine Order


def test_env_file_only_loads_ibkr_keys_and_never_overrides(tmp_path, monkeypatch):
    from kai_quant import ibkr_cli
    monkeypatch.delenv("KAI_IBKR_ACCOUNT", raising=False)
    monkeypatch.delenv("KAI_IBKR_PORT", raising=False)
    monkeypatch.setenv("KAI_IBKR_HOST", "127.0.0.1")
    env = tmp_path / ".env"
    env.write_text("KAI_IBKR_ACCOUNT=DU555\nKAI_IBKR_HOST=10.0.0.1\nKAI_IBKR_PORT=\nOTHER_SECRET=x\n# KAI_IBKR_PORT=7496\n")
    assert ibkr_cli.load_env_file(env) == ["KAI_IBKR_ACCOUNT"]
    import os
    assert os.environ["KAI_IBKR_HOST"] == "127.0.0.1" and "OTHER_SECRET" not in os.environ


def test_stop_cancelled_in_tws_triggers_flatten(db, tmp_path):
    """Schutzstopp von Hand in TWS storniert -> Position ungeschützt -> HALTED_RISK und Glattstellung."""
    s, fake = session(db, tmp_path)
    s.cycle(NOW)
    stop_trade = [t for t in fake.trades() if t.order.orderType == "STP"][0]
    stop_trade.orderStatus.status = "Cancelled"
    assert s.cycle(NOW + pd.Timedelta(minutes=5)) == "HALTED_RISK"
    s.cycle(NOW + pd.Timedelta(minutes=10))
    assert not s.s["positions"] and fake.positions() == []
    assert len(fake.placed) == 3                              # Kauf, Stopp, Glattstellung – kein neuer Kauf


def test_stop_rejected_by_broker_triggers_flatten(db, tmp_path, monkeypatch):
    s, fake = session(db, tmp_path)
    orig = fake.placeOrder

    def place(contract, order):
        t = orig(contract, order)
        if order.orderType == "STP":
            t.orderStatus.status = "Inactive"
        return t
    monkeypatch.setattr(fake, "placeOrder", place)
    assert s.cycle(NOW) == "HALTED_RISK" and s.s["flatten_pending"]
    s.cycle(NOW + pd.Timedelta(minutes=5))
    assert not s.s["positions"] and fake.positions() == []


def test_pause_blocks_new_orders_and_resume_allows(db, tmp_path):
    s, fake = session(db, tmp_path)
    db.set_control(s.sid, "PAUSE")
    assert s.cycle(NOW) == "PAUSED" and fake.placed == []
    db.set_control(s.sid, "RESUME")
    assert s.cycle(NOW + pd.Timedelta(minutes=5)) == "RUNNING" and len(fake.placed) == 2


def test_signal_flat_sells_after_cancelling_stop(db, tmp_path):
    s, fake = session(db, tmp_path)
    s.cycle(NOW)
    s.data_fn = lambda sym: daily(end=pd.Timestamp("2024-06-17"), rising=False, last=200.0)
    st = s.cycle(NOW + pd.Timedelta(days=1))
    assert st == "RUNNING" and not s.s["positions"] and fake.positions() == []
    stop_trade = [t for t in fake.trades() if t.order.orderType == "STP"][0]
    assert stop_trade.orderStatus.status == "Cancelled"
    sell = [o for o in fake.placed if o.action == "SELL" and o.orderType == "LMT"][0]
    assert sell.lmtPrice == round(200 * (1 - LIMIT_BAND), 2)


def test_partial_fill_books_only_filled_qty_and_protects_it(db, tmp_path, monkeypatch):
    fake = FakeIB(mode="partial", prices={"IWM": 100.0})
    s, fake = session(db, tmp_path, fake, data=daily(last=100.0))
    s.cycle(NOW)
    qty = s.s["positions"]["IWM"]["qty"]
    assert fake.placed[0].totalQuantity == 2 and qty == 1                # 1 von 2 Stück ausgeführt
    assert qty == fake.positions()[0].position and s.s["pending"]        # Rest der Order noch offen
    for t in fake.trades():                                              # Tagesende: Rest verfällt (DAY)
        if t.orderStatus.status == "Submitted":
            t.orderStatus.status = "Cancelled"
    s.cycle(NOW + pd.Timedelta(minutes=5))
    assert not s.s["pending"] and s.s["positions"]["IWM"]["stop_coid"]
    stop = [o for o in fake.placed if o.orderType == "STP"][0]
    assert stop.totalQuantity == qty
