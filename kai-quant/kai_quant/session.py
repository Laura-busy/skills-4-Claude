"""Session Controller + lokale Paper-Execution + Portfolio-Ledger.

Ablauf je Zeitstempel (alle Bars eines Zeitpunkts atomar in EINER SQLite-Transaktion):
  Steuerbefehle/Not-Aus -> Zeitlimit -> Datenprüfung -> T+1-Abwicklung ->
  (neuer Handelstag) Signal des Vortagesschlusses -> Risk Gate -> Fill zur Eröffnung ->
  Stopp-Überwachung -> Bewertung zum Schlusskurs -> Verlustlimit -> Checkpoint.

Es gibt keinen Live-Order-Pfad. Alle Orders sind simuliert.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from typing import Callable, Iterable, Iterator

import pandas as pd

from . import config as C
from . import market_calendar as mc
from . import regime as rg
from . import signals as sg
from .broker.base import OrderIntent, OrderStatus
from .broker.sim import SimBroker
from .data.quality import bar_is_valid
from .db import DB
from .risk import AccountSnapshot, check_buy, check_sell


@dataclass(frozen=True)
class Bar:
    ts: pd.Timestamp       # UTC, Startzeit des Bars (Tagesbar: Börseneröffnung)
    symbol: str
    open: float
    high: float
    low: float
    close: float
    volume: float
    resolution: str        # "minute" | "daily"


def bars_from_frames(frames: dict[str, pd.DataFrame], start=None, end=None) -> list[Bar]:
    """Erzeugt einen zeitlich sortierten Bar-Strom aus Minuten- oder Tages-DataFrames."""
    out: list[Bar] = []
    cal = mc.nyse()
    for sym, df in frames.items():
        res = df.attrs.get("provenance", {}).get("resolution", "daily")
        for ts, row in df.iterrows():
            if res == "daily":
                t = cal.session_open(pd.Timestamp(ts).normalize())
            else:
                t = pd.Timestamp(ts)
            out.append(Bar(t, sym, float(row.Open), float(row.High), float(row.Low), float(row.Close),
                           float(row.Volume), res))
    out.sort(key=lambda b: (b.ts, b.symbol))
    if start is not None:
        out = [b for b in out if b.ts >= pd.Timestamp(start)]
    if end is not None:
        out = [b for b in out if b.ts <= pd.Timestamp(end)]
    return out


def _coid(sid: str, sym: str, side: str, ts, reason: str) -> str:
    return hashlib.sha1(f"{sid}|{sym}|{side}|{ts}|{reason}".encode()).hexdigest()[:20]


class SessionEngine:
    def __init__(self, db: DB, cfg: C.SessionConfig, sid: str, daily: dict[str, pd.DataFrame],
                 state: dict | None = None, kill_switch=C.PROJECT_ROOT / "KILL_SWITCH",
                 validated: dict | None = None):
        self.db, self.cfg, self.sid, self.daily = db, cfg, sid, daily
        self.kill_switch = kill_switch
        self.validated = validated or {}       # {symbol: {strategy: [(test_end, sharpe), ...]}}
        self.fault_hook: Callable[[int], None] | None = None   # nur für Tests (Absturzsimulation)
        self.broker = SimBroker(cfg.fees, cfg.usdchf)          # Historische Replays: immer lokale Simulation
        self.s = state or {
            "status": "CREATED", "settled_cash": cfg.capital_chf, "unsettled": [], "positions": {},
            "fees_paid": 0.0, "commission_chf": 0.0, "fx_fees_chf": 0.0, "spread_slip_chf": 0.0,
            "realized_pnl": 0.0, "last_ts": None, "start": None, "deadline": None,
            "day": {}, "data_ok": {}, "last_bar_ts": {}, "last_price": {}, "flatten_pending": False,
            "halt_reason": None, "peak_equity": cfg.capital_chf, "max_dd": 0.0, "groups": 0,
            "data_issues": [], "closed_market_note": None, "first_price": {},
        }

    # ------------------------------------------------------------------ setup
    @classmethod
    def create(cls, db: DB, cfg: C.SessionConfig, daily: dict[str, pd.DataFrame], **kw) -> "SessionEngine":
        cfg.validate()
        if not cfg.confirmed_by_user:
            raise C.SafetyViolation("Session-Parameter müssen vom Nutzer bestätigt werden (confirmed_by_user).")
        sid = f"S-{uuid.uuid4().hex[:10]}"
        db.create_session(sid, cfg.to_dict())
        eng = cls(db, cfg, sid, daily, **kw)
        db.log(sid, None, "INFO", "SESSION_CREATED", {"config": cfg.to_dict(), "paper_only": C.PAPER_ONLY})
        return eng

    @classmethod
    def resume(cls, db: DB, sid: str, daily: dict[str, pd.DataFrame], **kw) -> "SessionEngine":
        row = db.get_session(sid)
        if row is None:
            raise KeyError(sid)
        cd = json.loads(row["config_json"])
        cd["fees"] = C.FeeAssumptions(**cd["fees"])
        cfg = C.SessionConfig(**cd)
        cfg.validate()
        state = json.loads(row["state_json"]) if row["state_json"] else None
        eng = cls(db, cfg, sid, daily, state=state, **kw)
        if eng.s["status"] == "HALTED_CONNECTION":
            eng.s["status"] = "RUNNING"
            eng.s["halt_reason"] = None
        db.log(sid, eng.s.get("last_ts"), "INFO", "SESSION_RESUMED", {"status": eng.s["status"]})
        return eng

    def start(self, start_ts) -> None:
        t = pd.Timestamp(start_ts)
        t = t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
        self.s["start"] = str(t)
        self.s["deadline"] = str(t + pd.Timedelta(hours=self.cfg.duration_hours))
        self.s["status"] = "RUNNING"
        self.db.log(self.sid, t, "INFO", "SESSION_STARTED", {"deadline": self.s["deadline"]})
        self.db.save_state(self.sid, "RUNNING", self.s)

    # --------------------------------------------------------------- controls
    def pause(self):
        self.db.set_control(self.sid, "PAUSE")

    def resume_trading(self):
        self.db.set_control(self.sid, "RESUME")

    def emergency_stop(self):
        self.db.set_control(self.sid, "EMERGENCY_STOP")

    def _apply_controls(self, ts):
        ctl = self.db.get_control(self.sid)
        if self.kill_switch is not None and self.kill_switch.exists():
            ctl = "EMERGENCY_STOP"
        if ctl == "EMERGENCY_STOP" and not self.s["status"].startswith("HALTED_EMERGENCY"):
            self.s["status"] = "HALTED_EMERGENCY"
            self.s["halt_reason"] = "Not-Aus ausgelöst"
            self.s["flatten_pending"] = True
            self.db.log(self.sid, ts, "CRITICAL", "EMERGENCY_STOP", {"action": "keine neuen Orders, Positionen schliessen"})
        elif ctl == "PAUSE" and self.s["status"] == "RUNNING":
            self.s["status"] = "PAUSED"
            self.db.log(self.sid, ts, "WARN", "PAUSED", {"note": "Stopps/Verlustlimit bleiben aktiv"})
        elif ctl == "RESUME" and self.s["status"] == "PAUSED":
            self.s["status"] = "RUNNING"
            self.db.log(self.sid, ts, "INFO", "RESUMED", {})
        if ctl in ("PAUSE", "RESUME"):
            self.db.set_control(self.sid, None)

    # ------------------------------------------------------------- accounting
    def _settled_on(self, day: pd.Timestamp):
        keep = []
        for amt, sday in self.s["unsettled"]:
            if pd.Timestamp(sday) <= day:
                self.s["settled_cash"] += amt
            else:
                keep.append([amt, sday])
        self.s["unsettled"] = keep

    def _positions_value(self) -> float:
        return sum(p["qty"] * self.s["last_price"].get(sym, p["avg_px"]) * self.cfg.usdchf
                   for sym, p in self.s["positions"].items())

    def equity(self) -> float:
        return self.s["settled_cash"] + sum(a for a, _ in self.s["unsettled"]) + self._positions_value()

    def _snapshot(self, sym: str, market_open: bool) -> AccountSnapshot:
        return AccountSnapshot(self.s["settled_cash"], sum(a for a, _ in self.s["unsettled"]), self.equity(),
                               self.s["fees_paid"], {k: v["qty"] for k, v in self.s["positions"].items()},
                               self.s["status"], self.s["data_ok"].get(sym, True), market_open)

    def _fill(self, bar: Bar, side: str, qty: float, ref_price: float, reason: str, signal: dict | None,
              session_day: pd.Timestamp, note: str = "") -> bool:
        coid = _coid(self.sid, bar.symbol, side, bar.ts, reason)
        if not self.db.insert_order(coid, self.sid, str(bar.ts), bar.symbol, side, qty, reason, signal):
            self.db.log(self.sid, bar.ts, "WARN", "DUPLICATE_ORDER_BLOCKED", {"coid": coid})
            return False
        fx = self.cfg.usdchf
        upd = self.broker.submit(OrderIntent(coid, bar.symbol, side, qty, ref_price, reason))
        if upd.status != OrderStatus.FILLED:          # Simulation füllt immer; alles andere ist ein Fehler
            raise RuntimeError(f"Simulations-Broker meldet {upd.status} für {coid}")
        f = upd.fills[0]
        px = f.price_usd
        comm_chf = f.commission_usd * fx
        realized = None
        if side == "BUY":
            cash = -(qty * px * fx + comm_chf + f.fx_fee_chf)
            self.s["settled_cash"] += cash
            self.s["positions"][bar.symbol] = {
                "qty": qty, "avg_px": px, "entry_ts": str(bar.ts),
                "stop": ref_price * (1 - self.cfg.stop_loss_pct), "entry_cost_chf": -cash}
        else:
            pos = self.s["positions"].pop(bar.symbol)
            cash = qty * px * fx - comm_chf - f.fx_fee_chf
            realized = cash - pos["entry_cost_chf"]
            self.s["realized_pnl"] += realized
            self.s["unsettled"].append([cash, str(mc.next_session(session_day).date())])  # T+1
        self.s["fees_paid"] += comm_chf + f.fx_fee_chf + f.spread_slip_usd * fx
        self.s["commission_chf"] += comm_chf
        self.s["fx_fees_chf"] += f.fx_fee_chf
        self.s["spread_slip_chf"] += f.spread_slip_usd * fx
        self.db.insert_fill(client_order_id=coid, session_id=self.sid, sim_time=str(bar.ts), symbol=bar.symbol,
                            side=side, qty=qty, price_usd=px, commission_usd=f.commission_usd,
                            fx_fee_chf=f.fx_fee_chf, spread_slip_chf=f.spread_slip_usd * fx,
                            cash_effect_chf=cash, realized_pnl_chf=realized, note=note or reason)
        self.db.set_order_status(coid, "FILLED")
        self.db.log(self.sid, bar.ts, "INFO", f"FILL_{side}", {"symbol": bar.symbol, "qty": qty, "price_usd": px,
                                                              "reason": reason, "note": note})
        return True

    # ----------------------------------------------------------------- signals
    def _strategy_for(self, sym: str, as_of: pd.Timestamp) -> tuple[str | None, str]:
        if self.cfg.strategy != "auto":
            return self.cfg.strategy, "fest konfiguriert"
        df = self.daily[sym]
        reg = rg.detect(df, as_of)
        val = rg.validated_before(self.validated.get(sym, {}), as_of)
        key, why = rg.select(reg, val)
        return key, f"Regime {reg['regime']}/{reg['vol']}: {why}"

    def _on_new_day(self, bar: Bar, day: pd.Timestamp):
        sym = bar.symbol
        prev = mc.nyse().previous_session(day)
        if sym not in self.daily:
            self.db.log(self.sid, bar.ts, "WARN", "NO_DAILY_DATA", {"symbol": sym})
            return
        key, why = self._strategy_for(sym, prev)
        if key is None:
            sigd = {"symbol": sym, "strategy": "auto", "action": "NO_SIGNAL", "bar_date": str(prev.date())}
            self.db.record_signal(self.sid, bar.ts, sigd, "NO_TRADE", [why])
            if sym in self.s["positions"]:
                self._try_sell(bar, day, "Strategie-Selektor: keine validierte Strategie -> flat", sigd)
            return
        sig = sg.generate(self.daily[sym], key, as_of=prev).to_dict()
        reasons = [why]
        if sig["action"] == "NO_SIGNAL":
            self.db.record_signal(self.sid, bar.ts, sig, "NO_SIGNAL", reasons + [sig["reason"]])
            return
        holding = sym in self.s["positions"]
        if sig["state"] == "LONG" and not holding:
            if self.s["status"] != "RUNNING":
                self.db.record_signal(self.sid, bar.ts, sig, "REJECTED", reasons + [f"Status {self.s['status']}"])
                return
            g = check_buy(sym, bar.open, self._snapshot(sym, True), self.cfg)
            if g.approved:
                self._fill(bar, "BUY", g.qty, bar.open, f"Signal {key} LONG", sig, day)
                self.db.record_signal(self.sid, bar.ts, sig, "EXECUTED", reasons + g.reasons)
            else:
                self.db.record_signal(self.sid, bar.ts, sig, "REJECTED", reasons + g.reasons)
        elif sig["state"] == "FLAT" and holding:
            self._try_sell(bar, day, f"Signal {key} FLAT", sig)
        else:
            self.db.record_signal(self.sid, bar.ts, sig, "NO_ACTION", reasons + ["Zielposition bereits erreicht"])

    def _try_sell(self, bar: Bar, day, reason: str, sig: dict | None, ref_price: float | None = None, note=""):
        pos = self.s["positions"].get(bar.symbol)
        if not pos:
            return
        g = check_sell(bar.symbol, pos["qty"], self._snapshot(bar.symbol, True))
        if g.approved:
            self._fill(bar, "SELL", pos["qty"], ref_price if ref_price is not None else bar.open, reason, sig, day, note)
            if sig:
                self.db.record_signal(self.sid, bar.ts, sig, "EXECUTED", [reason])
        elif sig:
            self.db.record_signal(self.sid, bar.ts, sig, "REJECTED", g.reasons)

    # -------------------------------------------------------------------- run
    def run(self, feed: Iterable[Bar]) -> str:
        if self.s["status"] == "CREATED":
            raise RuntimeError("Session nicht gestartet")
        deadline = pd.Timestamp(self.s["deadline"])
        last_ts = pd.Timestamp(self.s["last_ts"]) if self.s["last_ts"] else None
        it: Iterator[Bar] = iter(feed)
        group: list[Bar] = []
        try:
            while True:
                try:
                    b = next(it)
                except StopIteration:
                    break
                if last_ts is not None and b.ts <= last_ts:
                    continue                      # bereits verarbeitet (Neustart) oder doppelter Bar
                if group and b.ts != group[0].ts:
                    self._process_group(group, deadline)
                    if self._finished():
                        return self.s["status"]
                    group = []
                group.append(b)
            if group:
                self._process_group(group, deadline)
        except (ConnectionError, TimeoutError) as e:
            self.s["status"] = "HALTED_CONNECTION"
            self.s["halt_reason"] = f"Verbindungs-/Datenabbruch: {e}"
            self.db.log(self.sid, self.s["last_ts"], "CRITICAL", "CONNECTION_LOST", {"error": str(e)})
            self.db.save_state(self.sid, self.s["status"], self.s)
            return self.s["status"]
        if not self._finished():
            last = pd.Timestamp(self.s["last_ts"]) if self.s["last_ts"] else None
            if last is not None and last < deadline:
                self.s["status"] = "COMPLETED_DATA_END" if not self.s["status"].startswith("HALTED") else self.s["status"]
                self.db.log(self.sid, last, "WARN", "DATA_END_BEFORE_DEADLINE",
                            {"note": "Datenende vor Sessionende – offene Positionen zum letzten Kurs bewertet"})
            self.db.save_state(self.sid, self.s["status"], self.s)
        return self.s["status"]

    def _finished(self) -> bool:
        st_ = self.s["status"]
        if st_ in ("EXPIRED", "COMPLETED_DATA_END"):
            return True
        if st_.startswith("HALTED") and not self.s["positions"] and not self.s["flatten_pending"]:
            return True
        return False

    def _process_group(self, group: list[Bar], deadline: pd.Timestamp):
        ts = group[0].ts
        conn = self.db.conn
        conn.execute("BEGIN")
        try:
            self._apply_controls(ts)
            for bar in group:
                self._process_bar(bar, deadline)
            self.s["last_ts"] = str(ts)
            self.s["groups"] += 1
            eq = self.equity()
            self.s["peak_equity"] = max(self.s["peak_equity"], eq)
            self.s["max_dd"] = min(self.s["max_dd"], eq / self.s["peak_equity"] - 1)
            self.db.record_equity(self.sid, ts, eq, self.s["settled_cash"] + sum(a for a, _ in self.s["unsettled"]),
                                  self._positions_value())
            # Verlustlimit (nach Bewertung zum Schlusskurs) -> nächster Bar: Glattstellung
            if eq <= self.cfg.capital_chf - self.cfg.loss_budget_chf and not self.s["status"].startswith("HALTED") \
                    and not self.s["status"].startswith("EXPIRED"):
                self.s["status"] = "HALTED_LOSS_LIMIT"
                self.s["halt_reason"] = (f"Verlustlimit erreicht: Equity CHF {eq:.2f} <= "
                                         f"{self.cfg.capital_chf - self.cfg.loss_budget_chf:.2f}")
                self.s["flatten_pending"] = bool(self.s["positions"])
                self.db.log(self.sid, ts, "CRITICAL", "LOSS_LIMIT", {"equity": eq})
            if self.fault_hook:
                self.fault_hook(self.s["groups"])
            self.db.save_state(self.sid, self.s["status"], self.s)
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise

    def _process_bar(self, bar: Bar, deadline: pd.Timestamp):
        sym = bar.symbol
        ny = bar.ts.tz_convert(C.MARKET_TZ)
        day = pd.Timestamp(ny.date())
        # 1) Datenprüfung
        if not bar_is_valid(bar.open, bar.high, bar.low, bar.close):
            self.s["data_ok"][sym] = False
            self.s["data_issues"].append(f"{bar.ts} {sym}: ungültiger Bar")
            self.db.log(self.sid, bar.ts, "ERROR", "DATA_INVALID", {"symbol": sym})
            return
        prev_ts = self.s["last_bar_ts"].get(sym)
        new_day = self.s["day"].get(sym) != str(day.date())
        if new_day:
            self.s["data_ok"][sym] = True
        elif prev_ts and bar.resolution == "minute":
            gap = (bar.ts - pd.Timestamp(prev_ts)).total_seconds() / 60
            if gap > self.cfg.max_data_gap_minutes:
                self.s["data_ok"][sym] = False
                self.s["data_issues"].append(f"{bar.ts} {sym}: Datenlücke {gap:.0f} min")
                self.db.log(self.sid, bar.ts, "ERROR", "DATA_STALE",
                            {"symbol": sym, "gap_min": gap, "action": "keine neuen Positionen bis Folgetag"})
        self.s["last_bar_ts"][sym] = str(bar.ts)
        self.s["first_price"].setdefault(sym, bar.open)
        # 2) T+1-Abwicklung
        if new_day:
            self._settled_on(day)
        # 3) Zeitlimit
        if bar.ts >= deadline:
            if not self.s["status"].startswith("EXPIRED") and not self.s["status"].startswith("HALTED"):
                self.s["status"] = "EXPIRED" if (self.cfg.end_rule == "hold_mark_to_market" or not self.s["positions"]) \
                    else "EXPIRED_CLOSING"
                self.db.log(self.sid, bar.ts, "INFO", "SESSION_TIME_LIMIT", {"end_rule": self.cfg.end_rule})
            if self.s["status"] == "EXPIRED_CLOSING" and sym in self.s["positions"]:
                late = (bar.ts - deadline) > pd.Timedelta(minutes=2)
                note = ("Markt bei Sessionende geschlossen – Glattstellung zur nächsten verfügbaren Eröffnung"
                        if late else "Glattstellung zum ersten Kurs bei Sessionende")
                if late:
                    self.s["closed_market_note"] = note
                self._try_sell(bar, day, "Sessionende (end_rule=close_at_end)", None, note=note)
                if not self.s["positions"]:
                    self.s["status"] = "EXPIRED"
            self.s["last_price"][sym] = bar.close
            return
        # 4) Glattstellung nach Not-Aus / Verlustlimit
        if self.s["flatten_pending"] and sym in self.s["positions"]:
            self._try_sell(bar, day, f"Glattstellung: {self.s['halt_reason']}", None)
            if not self.s["positions"]:
                self.s["flatten_pending"] = False
        # 5) Neuer Handelstag -> Signal (Basis: Vortagesschluss), Ausführung zur Eröffnung
        if new_day:
            self.s["day"][sym] = str(day.date())
            if self.s["status"] in ("RUNNING", "PAUSED"):
                self._on_new_day(bar, day)
        # 6) Stopp-Überwachung (gap-bewusst)
        pos = self.s["positions"].get(sym)
        if pos and bar.low <= pos["stop"]:
            gapped = bar.open < pos["stop"] and pos["entry_ts"] != str(bar.ts)
            ref = bar.open if gapped else pos["stop"]
            note = "Kurslücke: Ausführung unter Stopp (Gap-Risiko)" if gapped else "Stopp ausgelöst"
            self._try_sell(bar, day, "Stop-Loss", None, ref_price=ref, note=note)
        self.s["last_price"][sym] = bar.close

    # ------------------------------------------------------------------ report
    def report(self) -> dict:
        from .report import build_report
        return build_report(self)
