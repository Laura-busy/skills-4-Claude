"""Paper-Session gegen einen echten Broker (IBKR-Paper) – zyklisch, fail-closed.

Ein Zyklus (z. B. alle 5 Minuten während der Handelszeit):
  Not-Aus/Steuerbefehle -> Heartbeat -> offene Orders abgleichen -> Schutzstopps abgleichen ->
  Positionsabgleich Broker vs. Ledger -> (Markt offen?) Zeitlimit / Glattstellung -> Verlustlimit ->
  einmal pro Handelstag: Tagesdaten prüfen -> Signal (Vortagesschluss) -> Risk Gate -> Limit-Order ->
  nach Ausführung Schutzstopp beim Broker.

Grundsätze: Bei jedem unklaren Zustand (Verbindung, unbekannte Order, Bestandsabweichung, veraltete Daten)
werden KEINE neuen Orders gesendet. Lieber eine verpasste Chance als eine Doppelorder.
Das virtuelle Startkapital (z. B. CHF 300) wird als eigenes Teil-Ledger geführt; das Paper-Konto
dient nur der Ausführung.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import replace
from pathlib import Path
from typing import Callable

import pandas as pd

from . import config as C
from . import market_calendar as mc
from . import signals as sg
from .broker.base import BUY, SELL, BrokerError, BrokerFill, OrderIntent, OrderStatus, OrderUpdate
from .data.quality import check_daily
from .db import DB
from .risk import AccountSnapshot, check_buy, check_sell

TERMINAL_STATES = ("EXPIRED", "HALTED_EMERGENCY_DONE")


def _coid(sid: str, sym: str, side: str, day: str, tag: str) -> str:
    return "KQ" + hashlib.sha1(f"{sid}|{sym}|{side}|{day}|{tag}".encode()).hexdigest()[:18]


class BrokerSession:
    def __init__(self, db: DB, cfg: C.SessionConfig, sid: str, broker, data_fn: Callable[[str], pd.DataFrame],
                 state: dict | None = None, kill_switch: Path | None = C.PROJECT_ROOT / "KILL_SWITCH",
                 order_timeout_s: float = 30):
        self.db, self.cfg, self.sid, self.broker, self.data_fn = db, cfg, sid, broker, data_fn
        self.kill_switch, self.order_timeout_s = kill_switch, order_timeout_s
        self.s = state or {
            "status": "CREATED", "broker": broker.name, "start": None, "deadline": None,
            "settled_cash": cfg.capital_chf, "unsettled": [], "positions": {}, "fees_paid": 0.0,
            "commission_chf": 0.0, "realized_pnl": 0.0, "last_close": {}, "signal_day": {},
            "pending": {}, "applied_exec_ids": [], "halt_reason": None, "flatten_pending": False,
            "last_cycle": None,
        }

    # ------------------------------------------------------------------ setup
    @classmethod
    def create(cls, db: DB, cfg: C.SessionConfig, broker, data_fn, **kw) -> "BrokerSession":
        cfg = replace(cfg, fractional_shares=False)          # Fractional über API nicht verifiziert
        cfg.validate()
        if not cfg.confirmed_by_user:
            raise C.SafetyViolation("Session-Parameter müssen vom Nutzer bestätigt werden (confirmed_by_user).")
        sid = f"B-{uuid.uuid4().hex[:10]}"
        db.create_session(sid, cfg.to_dict() | {"broker": broker.name})
        db.log(sid, None, "INFO", "BROKER_SESSION_CREATED", {"broker": broker.name, "paper_only": C.PAPER_ONLY})
        return cls(db, cfg, sid, broker, data_fn, **kw)

    @classmethod
    def resume(cls, db: DB, sid: str, broker, data_fn, **kw) -> "BrokerSession":
        row = db.get_session(sid)
        if row is None:
            raise KeyError(sid)
        cd = json.loads(row["config_json"])
        if cd.pop("broker", None) != broker.name:
            raise C.SafetyViolation("Session gehört zu einem anderen Broker")
        cd["fees"] = C.FeeAssumptions(**cd["fees"])
        cfg = C.SessionConfig(**cd)
        cfg.validate()
        eng = cls(db, cfg, sid, broker, data_fn, state=json.loads(row["state_json"]), **kw)
        if eng.s["status"] == "HALTED_CONNECTION":
            eng.s["status"], eng.s["halt_reason"] = "RUNNING", None
        db.log(sid, None, "INFO", "BROKER_SESSION_RESUMED", {"status": eng.s["status"]})
        return eng

    def start(self, now) -> None:
        t = _utc(now)
        self.s.update(start=str(t), deadline=str(t + pd.Timedelta(hours=self.cfg.duration_hours)), status="RUNNING")
        self._save(t, "SESSION_STARTED", {"deadline": self.s["deadline"]})

    # ---------------------------------------------------------------- helpers
    def _save(self, ts, event: str | None = None, detail: dict | None = None, level="INFO"):
        if event:
            self.db.log(self.sid, ts, level, event, detail or {})
        self.db.save_state(self.sid, self.s["status"], self.s)

    def _halt(self, ts, status: str, reason: str, flatten: bool = False):
        self.s["status"], self.s["halt_reason"] = status, reason
        self.s["flatten_pending"] = flatten and bool(self.s["positions"])
        self._save(ts, status, {"reason": reason}, "CRITICAL")

    def equity(self) -> float:
        pos = sum(p["qty"] * self.s["last_close"].get(sym, p["avg_px"]) * self.cfg.usdchf
                  for sym, p in self.s["positions"].items())
        return self.s["settled_cash"] + sum(a for a, _ in self.s["unsettled"]) + pos

    def _snapshot(self, data_ok: bool, market_open: bool) -> AccountSnapshot:
        return AccountSnapshot(self.s["settled_cash"], sum(a for a, _ in self.s["unsettled"]), self.equity(),
                               self.s["fees_paid"], {k: v["qty"] for k, v in self.s["positions"].items()},
                               self.s["status"], data_ok, market_open)

    def _settle(self, day: pd.Timestamp):
        keep = []
        for amt, sday in self.s["unsettled"]:
            if pd.Timestamp(sday) <= day:
                self.s["settled_cash"] += amt
            else:
                keep.append([amt, sday])
        self.s["unsettled"] = keep

    # ----------------------------------------------------------------- ledger
    def _apply_fill(self, f: BrokerFill, ts, day: pd.Timestamp, note: str):
        if f.exec_id and f.exec_id in self.s["applied_exec_ids"]:
            return                                              # bereits gebucht (Neustart/erneutes Polling)
        fx = self.cfg.usdchf
        comm_chf = f.commission_usd * fx
        fx_fee = f.qty * f.price_usd * fx * self.cfg.fees.auto_fx_pct
        realized = None
        if f.side == BUY:
            cost = f.qty * f.price_usd * fx + comm_chf + fx_fee
            self.s["settled_cash"] -= cost
            p = self.s["positions"].setdefault(f.symbol, {"qty": 0.0, "avg_px": 0.0, "entry_cost_chf": 0.0,
                                                          "stop_coid": None, "entry_ts": str(ts)})
            p["avg_px"] = (p["avg_px"] * p["qty"] + f.price_usd * f.qty) / (p["qty"] + f.qty)
            p["qty"] += f.qty
            p["entry_cost_chf"] += cost
            cash = -cost
        else:
            p = self.s["positions"][f.symbol]
            cash = f.qty * f.price_usd * fx - comm_chf - fx_fee
            share = min(1.0, f.qty / p["qty"])
            realized = cash - p["entry_cost_chf"] * share
            self.s["realized_pnl"] += realized
            p["entry_cost_chf"] *= (1 - share)
            p["qty"] -= f.qty
            if p["qty"] <= 1e-9:
                self.s["positions"].pop(f.symbol)
            self.s["unsettled"].append([cash, str(mc.next_session(day).date())])   # T+1
        self.s["fees_paid"] += comm_chf + fx_fee
        self.s["commission_chf"] += comm_chf
        self.s["applied_exec_ids"].append(f.exec_id)
        self.db.insert_fill(client_order_id=f.client_order_id, session_id=self.sid, sim_time=str(ts),
                            symbol=f.symbol, side=f.side, qty=f.qty, price_usd=f.price_usd,
                            commission_usd=f.commission_usd, fx_fee_chf=fx_fee, spread_slip_chf=0.0,
                            cash_effect_chf=cash, realized_pnl_chf=realized, note=f"{note} [{f.source}]")
        self.db.log(self.sid, ts, "INFO", f"BROKER_FILL_{f.side}", {"symbol": f.symbol, "qty": f.qty,
                                                                   "price_usd": f.price_usd, "exec_id": f.exec_id})

    def _track(self, upd: OrderUpdate, ts, day, meta: dict) -> str:
        for f in upd.fills:
            self._apply_fill(f, ts, day, meta.get("reason", ""))
        self.db.set_order_status(upd.client_order_id, upd.status, upd.message or None)
        if upd.status in OrderStatus.TERMINAL:
            self.s["pending"].pop(upd.client_order_id, None)
        else:
            self.s["pending"][upd.client_order_id] = meta
        return upd.status

    # ----------------------------------------------------------------- orders
    def _send(self, intent: OrderIntent, ts, day, sig: dict | None, kind: str) -> str:
        if not self.db.insert_order(intent.client_order_id, self.sid, str(ts), intent.symbol, intent.side,
                                    intent.qty, intent.reason, sig):
            self.db.log(self.sid, ts, "WARN", "DUPLICATE_ORDER_BLOCKED", {"coid": intent.client_order_id})
        try:
            upd = self.broker.submit(intent)
            if upd.status not in OrderStatus.TERMINAL:
                upd = self.broker.wait(intent.client_order_id, self.order_timeout_s)
        except BrokerError as e:
            self.db.set_order_status(intent.client_order_id, OrderStatus.BLOCKED, str(e))
            self._halt(ts, "HALTED_BROKER_GUARD", f"Order vom Broker-Guard blockiert: {e}")
            return OrderStatus.BLOCKED
        meta = {"symbol": intent.symbol, "side": intent.side, "qty": intent.qty, "kind": kind,
                "reason": intent.reason, "day": str(day.date())}
        return self._track(upd, ts, day, meta)

    def _place_stop(self, sym: str, ts, day) -> None:
        p = self.s["positions"].get(sym)
        if not p or p.get("stop_coid"):
            return
        coid = _coid(self.sid, sym, "STP", str(day.date()), p["entry_ts"])
        stop = p["avg_px"] * (1 - self.cfg.stop_loss_pct)
        self.db.insert_order(coid, self.sid, str(ts), sym, SELL, p["qty"], "Schutzstopp (beim Broker)", None)
        try:
            upd = self.broker.submit_stop(coid, sym, p["qty"], stop)
        except BrokerError as e:
            self.db.set_order_status(coid, OrderStatus.BLOCKED, str(e))
            self._halt(ts, "HALTED_RISK", f"Schutzstopp nicht platzierbar: {e} – Glattstellung", flatten=True)
            return
        if upd.status in (OrderStatus.REJECTED, OrderStatus.CANCELLED, OrderStatus.UNKNOWN):
            self.db.set_order_status(coid, upd.status, upd.message or None)
            self._halt(ts, "HALTED_RISK", f"Schutzstopp {upd.status}: {upd.message} – Glattstellung", flatten=True)
            return
        p["stop_coid"], p["stop_px"] = coid, stop
        self.db.set_order_status(coid, upd.status, upd.message or None)
        self.db.log(self.sid, ts, "INFO", "PROTECTIVE_STOP_PLACED", {"symbol": sym, "stop_usd": round(stop, 2)})

    def _sell_all(self, sym: str, ts, day, reason: str, sig: dict | None = None) -> str:
        p = self.s["positions"].get(sym)
        if not p:
            return OrderStatus.FILLED
        g = check_sell(sym, p["qty"], self._snapshot(True, True))
        if not g.approved:
            self.db.log(self.sid, ts, "WARN", "SELL_REJECTED", {"symbol": sym, "reasons": g.reasons})
            return OrderStatus.BLOCKED
        if p.get("stop_coid"):                                  # Schutzstopp zuerst entfernen (keine Doppelverkäufe)
            try:
                self.broker.cancel(p["stop_coid"])
                upd = self.broker.wait(p["stop_coid"], self.order_timeout_s)
            except BrokerError as e:
                self._halt(ts, "HALTED_RECONCILE", f"Stopp-Storno fehlgeschlagen: {e}")
                return OrderStatus.UNKNOWN
            for f in upd.fills:                                 # Stopp kann inzwischen ausgeführt sein
                self._apply_fill(f, ts, day, "Schutzstopp ausgeführt")
            if upd.status not in OrderStatus.TERMINAL:
                self._halt(ts, "HALTED_RECONCILE", f"Stopp-Storno unbestätigt ({upd.status})")
                return OrderStatus.UNKNOWN
            self.db.set_order_status(p["stop_coid"], upd.status)
            if sym not in self.s["positions"]:
                return OrderStatus.FILLED
            p["stop_coid"] = None
        ref = self.s["last_close"].get(sym, p["avg_px"])
        intent = OrderIntent(_coid(self.sid, sym, SELL, str(day.date()), reason), sym, SELL, p["qty"], ref, reason)
        return self._send(intent, ts, day, sig, "EXIT")

    # ------------------------------------------------------------------ cycle
    def cycle(self, now) -> str:
        ts = _utc(now)
        day = pd.Timestamp(ts.tz_convert(C.MARKET_TZ).date())
        self.s["last_cycle"] = str(ts)
        if self.s["status"] == "CREATED":
            raise RuntimeError("Session nicht gestartet")
        if self.s["status"] in TERMINAL_STATES:
            return self.s["status"]
        self._controls(ts)
        # 1) Verbindung
        try:
            self.broker.heartbeat()
        except BrokerError as e:
            if not self.s["status"].startswith("HALTED_EMERGENCY"):
                self._halt(ts, "HALTED_CONNECTION", str(e))
            return self.s["status"]
        if mc.is_session(day):
            self._settle(day)
        # 2) offene Orders und Schutzstopps abgleichen
        if not self._reconcile_orders(ts, day):
            return self.s["status"]
        # 3) Bestand Broker vs. Ledger
        if not self._reconcile_positions(ts):
            return self.s["status"]
        market_open = mc.is_open_at(ts)
        if not market_open:
            self._save(ts)
            return self.s["status"]
        # 4) Zeitlimit / Glattstellung
        if ts >= pd.Timestamp(self.s["deadline"]):
            if self.s["status"] in ("RUNNING", "PAUSED") or self.s["status"].startswith("HALTED_LOSS"):
                self.s["status"] = "EXPIRED_CLOSING"
            self.s["flatten_pending"] = True
        if self.s["flatten_pending"]:
            for sym in list(self.s["positions"]):
                self._sell_all(sym, ts, day, f"Glattstellung: {self.s['halt_reason'] or 'Sessionende'}")
            if not self.s["positions"] and not self.s["pending"]:
                self.s["flatten_pending"] = False
                if self.s["status"] == "EXPIRED_CLOSING":
                    self.s["status"] = "EXPIRED"
                elif self.s["status"].startswith("HALTED_EMERGENCY"):
                    self.s["status"] = "HALTED_EMERGENCY_DONE"
            self._save(ts, "FLATTEN_CYCLE", {"open": list(self.s["positions"])})
            return self.s["status"]
        if self.s["status"] != "RUNNING" or self.s["pending"]:
            self._save(ts)
            return self.s["status"]
        # 5) Verlustlimit (Bewertung zum letzten bekannten Schlusskurs)
        eq = self.equity()
        if eq <= self.cfg.capital_chf - self.cfg.loss_budget_chf:
            self._halt(ts, "HALTED_LOSS_LIMIT", f"Verlustlimit erreicht: Equity CHF {eq:.2f}", flatten=True)
            return self.s["status"]
        # 6) einmal pro Handelstag: Signal und Order
        for sym in self.cfg.universe:
            if self.s["signal_day"].get(sym) == str(day.date()):
                continue
            self.s["signal_day"][sym] = str(day.date())
            self._decide(sym, ts, day)
            if self.s["status"] != "RUNNING":
                break
        self.db.record_equity(self.sid, ts, self.equity(),
                              self.s["settled_cash"] + sum(a for a, _ in self.s["unsettled"]),
                              self.equity() - self.s["settled_cash"] - sum(a for a, _ in self.s["unsettled"]))
        self._save(ts)
        return self.s["status"]

    def _controls(self, ts):
        ctl = self.db.get_control(self.sid)
        if self.kill_switch is not None and self.kill_switch.exists():
            ctl = "EMERGENCY_STOP"
        if ctl == "EMERGENCY_STOP" and not self.s["status"].startswith("HALTED_EMERGENCY"):
            self._halt(ts, "HALTED_EMERGENCY", "Not-Aus ausgelöst", flatten=True)
        elif ctl == "PAUSE" and self.s["status"] == "RUNNING":
            self.s["status"] = "PAUSED"
            self._save(ts, "PAUSED", {"note": "Schutzstopps beim Broker bleiben aktiv"}, "WARN")
        elif ctl == "RESUME" and self.s["status"] == "PAUSED":
            self.s["status"] = "RUNNING"
            self._save(ts, "RESUMED")
        if ctl in ("PAUSE", "RESUME"):
            self.db.set_control(self.sid, None)

    def _reconcile_orders(self, ts, day) -> bool:
        for coid, meta in list(self.s["pending"].items()):
            status = self._track(self.broker.poll(coid), ts, day, meta)
            if status == OrderStatus.UNKNOWN:
                self._halt(ts, "HALTED_RECONCILE", f"Order {coid} beim Broker unklar – manuelle Prüfung nötig")
                return False
        for sym, p in list(self.s["positions"].items()):
            if p.get("stop_coid"):
                upd = self.broker.poll(p["stop_coid"])
                for f in upd.fills:
                    self._apply_fill(f, ts, day, "Schutzstopp ausgeführt (Gap-Risiko: Preis kann unter Stopp liegen)")
                if upd.status in OrderStatus.TERMINAL:
                    self.db.set_order_status(p["stop_coid"], upd.status, upd.message or None)
                    if sym in self.s["positions"]:
                        self.s["positions"][sym]["stop_coid"] = None
                        if upd.status != OrderStatus.FILLED:
                            self._halt(ts, "HALTED_RISK", f"Schutzstopp {sym} {upd.status} – Glattstellung",
                                       flatten=True)
                            return False
                elif upd.status == OrderStatus.UNKNOWN:
                    self._halt(ts, "HALTED_RECONCILE", f"Schutzstopp {sym} beim Broker nicht gefunden")
                    return False
        # Position ohne Schutzstopp (z. B. Teilausführung abgeschlossen) -> Stopp nachziehen
        for sym in list(self.s["positions"]):
            if not self.s["positions"][sym].get("stop_coid") and not self.s["pending"] \
                    and not self.s["flatten_pending"] and mc.is_open_at(ts):
                self._place_stop(sym, ts, day)
        return True

    def _reconcile_positions(self, ts) -> bool:
        try:
            held = self.broker.positions()
        except BrokerError as e:
            self._halt(ts, "HALTED_CONNECTION", str(e))
            return False
        diffs = {}
        for sym in self.cfg.universe:
            ledger = self.s["positions"].get(sym, {}).get("qty", 0.0)
            if abs(held.get(sym, 0.0) - ledger) > 1e-6:
                diffs[sym] = {"broker": held.get(sym, 0.0), "ledger": ledger}
        if diffs:
            self._halt(ts, "HALTED_RECONCILE", f"Bestand Broker ≠ Ledger: {diffs} (fremde Positionen im Paper-Konto?)")
            return False
        return True

    def _decide(self, sym: str, ts, day):
        prev = mc.nyse().previous_session(day)
        try:
            df = self.data_fn(sym)
        except BrokerError as e:
            self.db.record_signal(self.sid, ts, {"symbol": sym, "strategy": self.cfg.strategy,
                                                 "action": "NO_SIGNAL"}, "NO_TRADE", [f"Keine Daten: {e}"])
            return
        attrs = dict(df.attrs)
        df = df[df.index.normalize() <= prev]                    # unvollständigen Tagesbar von heute verwerfen
        df.attrs = attrs
        if len(df):
            self.s["last_close"][sym] = float(df["Close"].iloc[-1])
        h = check_daily(df, as_of=prev, max_age_sessions=0) if len(df) else None
        fresh = h is not None and h.usable and pd.Timestamp(df.index[-1]).normalize() == prev
        if not fresh:
            why = (h.issues if h else ["Keine Daten"]) + [f"letzter Bar muss {prev.date()} sein"]
            self.db.record_signal(self.sid, ts, {"symbol": sym, "strategy": self.cfg.strategy, "action": "NO_SIGNAL"},
                                  "NO_TRADE", ["Daten nicht aktuell/gültig – keine Order"] + why)
            self.db.log(self.sid, ts, "ERROR", "DATA_STALE", {"symbol": sym, "issues": why})
            return
        sig = sg.generate(df, self.cfg.strategy, as_of=prev).to_dict()
        holding = sym in self.s["positions"]
        if sig["action"] == "NO_SIGNAL":
            self.db.record_signal(self.sid, ts, sig, "NO_SIGNAL", [sig["reason"]])
        elif sig["state"] == "LONG" and not holding:
            ref = self.s["last_close"][sym]
            g = check_buy(sym, ref, self._snapshot(True, True), self.cfg)
            if not g.approved:
                self.db.record_signal(self.sid, ts, sig, "REJECTED", g.reasons)
                return
            reason = f"Signal {self.cfg.strategy} LONG"
            intent = OrderIntent(_coid(self.sid, sym, BUY, str(day.date()), reason), sym, BUY, g.qty, ref, reason)
            st = self._send(intent, ts, day, sig, "ENTRY")
            self.db.record_signal(self.sid, ts, sig, "SENT" if st != OrderStatus.BLOCKED else "REJECTED",
                                  g.reasons + [f"Broker-Status {st}"])
            if sym in self.s["positions"] and not self.s["pending"]:
                self._place_stop(sym, ts, day)
        elif sig["state"] == "FLAT" and holding:
            st = self._sell_all(sym, ts, day, f"Signal {self.cfg.strategy} FLAT", sig)
            self.db.record_signal(self.sid, ts, sig, "SENT", [f"Broker-Status {st}"])
        else:
            self.db.record_signal(self.sid, ts, sig, "NO_ACTION", ["Zielposition bereits erreicht"])

    def summary(self) -> dict:
        return {"session_id": self.sid, "broker": self.s["broker"], "status": self.s["status"],
                "halt_reason": self.s["halt_reason"], "equity_chf": round(self.equity(), 2),
                "realized_pnl_chf": round(self.s["realized_pnl"], 2), "fees_chf": round(self.s["fees_paid"], 2),
                "positions": self.s["positions"], "pending_orders": list(self.s["pending"]),
                "start": self.s["start"], "deadline": self.s["deadline"]}


def _utc(t) -> pd.Timestamp:
    t = pd.Timestamp(t)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
