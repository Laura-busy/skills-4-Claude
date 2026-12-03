"""SQLite-Persistenz: Sessions, Orders (idempotent), Fills, Journal, Equity, Signale."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY, created_at TEXT NOT NULL, config_json TEXT NOT NULL,
  status TEXT NOT NULL, state_json TEXT, updated_at TEXT,
  control TEXT DEFAULT NULL           -- PAUSE | RESUME | EMERGENCY_STOP (von UI gesetzt)
);
CREATE TABLE IF NOT EXISTS orders (
  client_order_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, sim_time TEXT NOT NULL,
  symbol TEXT NOT NULL, side TEXT NOT NULL CHECK(side IN ('BUY','SELL')),
  qty REAL NOT NULL CHECK(qty > 0), status TEXT NOT NULL, reason TEXT, signal_json TEXT
);
CREATE TABLE IF NOT EXISTS fills (
  id INTEGER PRIMARY KEY AUTOINCREMENT, client_order_id TEXT NOT NULL UNIQUE,
  session_id TEXT NOT NULL, sim_time TEXT NOT NULL, symbol TEXT NOT NULL, side TEXT NOT NULL,
  qty REAL NOT NULL, price_usd REAL NOT NULL, commission_usd REAL NOT NULL,
  fx_fee_chf REAL NOT NULL, spread_slip_chf REAL NOT NULL, cash_effect_chf REAL NOT NULL,
  realized_pnl_chf REAL, note TEXT
);
CREATE TABLE IF NOT EXISTS journal (
  id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL, sim_time TEXT,
  wall_time TEXT NOT NULL, level TEXT NOT NULL, event TEXT NOT NULL, detail_json TEXT
);
CREATE TABLE IF NOT EXISTS equity (
  session_id TEXT NOT NULL, sim_time TEXT NOT NULL, equity_chf REAL NOT NULL,
  cash_chf REAL NOT NULL, positions_chf REAL NOT NULL, PRIMARY KEY (session_id, sim_time)
);
CREATE TABLE IF NOT EXISTS signals (
  id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL, sim_time TEXT NOT NULL,
  symbol TEXT NOT NULL, strategy TEXT NOT NULL, action TEXT NOT NULL, decision TEXT NOT NULL,
  reasons TEXT, signal_json TEXT
);
"""


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class DB:
    def __init__(self, path: str | Path):
        self.path = str(path)
        self.conn = sqlite3.connect(self.path, isolation_level=None, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)

    def close(self):
        self.conn.close()

    # --- sessions -----------------------------------------------------------
    def create_session(self, sid: str, config: dict):
        self.conn.execute("INSERT INTO sessions(id, created_at, config_json, status, updated_at) VALUES (?,?,?,?,?)",
                          (sid, now_utc(), json.dumps(config, default=str), "CREATED", now_utc()))

    def save_state(self, sid: str, status: str, state: dict):
        self.conn.execute("UPDATE sessions SET status=?, state_json=?, updated_at=? WHERE id=?",
                          (status, json.dumps(state, default=str), now_utc(), sid))

    def get_session(self, sid: str):
        return self.conn.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()

    def list_sessions(self):
        return self.conn.execute("SELECT id, created_at, status, updated_at FROM sessions ORDER BY created_at DESC").fetchall()

    def set_control(self, sid: str, control: str | None):
        if control not in (None, "PAUSE", "RESUME", "EMERGENCY_STOP"):
            raise ValueError("Unbekannter Steuerbefehl")
        self.conn.execute("UPDATE sessions SET control=? WHERE id=?", (control, sid))

    def get_control(self, sid: str) -> str | None:
        r = self.conn.execute("SELECT control FROM sessions WHERE id=?", (sid,)).fetchone()
        return r["control"] if r else None

    # --- orders/fills -------------------------------------------------------
    def insert_order(self, coid: str, sid: str, sim_time: str, symbol: str, side: str, qty: float,
                     reason: str, signal: dict | None) -> bool:
        """Idempotent: gibt False zurück, wenn die client_order_id bereits existiert."""
        try:
            self.conn.execute("INSERT INTO orders VALUES (?,?,?,?,?,?,?,?,?)",
                              (coid, sid, sim_time, symbol, side, qty, "PENDING", reason,
                               json.dumps(signal, default=str) if signal else None))
            return True
        except sqlite3.IntegrityError:
            return False

    def set_order_status(self, coid: str, status: str, reason: str | None = None):
        self.conn.execute("UPDATE orders SET status=?, reason=COALESCE(?, reason) WHERE client_order_id=?",
                          (status, reason, coid))

    def insert_fill(self, **f):
        cols = ",".join(f)
        self.conn.execute(f"INSERT INTO fills({cols}) VALUES ({','.join('?' * len(f))})", tuple(f.values()))

    def orders(self, sid):
        return self.conn.execute("SELECT * FROM orders WHERE session_id=? ORDER BY sim_time", (sid,)).fetchall()

    def fills(self, sid):
        return self.conn.execute("SELECT * FROM fills WHERE session_id=? ORDER BY id", (sid,)).fetchall()

    # --- journal/equity/signals --------------------------------------------
    def log(self, sid: str, sim_time, level: str, event: str, detail: dict | None = None):
        self.conn.execute("INSERT INTO journal(session_id, sim_time, wall_time, level, event, detail_json) "
                          "VALUES (?,?,?,?,?,?)", (sid, str(sim_time) if sim_time is not None else None,
                                                   now_utc(), level, event, json.dumps(detail or {}, default=str)))

    def journal(self, sid):
        return self.conn.execute("SELECT * FROM journal WHERE session_id=? ORDER BY id", (sid,)).fetchall()

    def record_equity(self, sid, sim_time, equity, cash, pos):
        self.conn.execute("INSERT OR REPLACE INTO equity VALUES (?,?,?,?,?)", (sid, str(sim_time), equity, cash, pos))

    def equity(self, sid):
        return self.conn.execute("SELECT * FROM equity WHERE session_id=? ORDER BY sim_time", (sid,)).fetchall()

    def record_signal(self, sid, sim_time, sig: dict, decision: str, reasons: list[str]):
        self.conn.execute("INSERT INTO signals(session_id, sim_time, symbol, strategy, action, decision, reasons, "
                          "signal_json) VALUES (?,?,?,?,?,?,?,?)",
                          (sid, str(sim_time), sig.get("symbol"), sig.get("strategy"), sig.get("action"), decision,
                           "; ".join(reasons), json.dumps(sig, default=str)))

    def signals(self, sid):
        return self.conn.execute("SELECT * FROM signals WHERE session_id=? ORDER BY id", (sid,)).fetchall()
