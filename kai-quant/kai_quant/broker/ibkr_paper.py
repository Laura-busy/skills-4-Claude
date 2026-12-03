"""Interactive Brokers – Adapter AUSSCHLIESSLICH für PAPER-Konten (fail-closed).

Voraussetzungen (alle zwingend, sonst keine Verbindung und keine Order):
- TWS oder IB Gateway läuft auf DIESEM Rechner im Paper-Modus (Port 7497 TWS / 4002 Gateway)
- Umgebungsvariable ``KAI_IBKR_PAPER_APPROVED=yes`` (ausdrückliche Nutzerfreigabe)
- ``KAI_IBKR_ACCOUNT`` = Paper-Konto (beginnt mit DU/DF); der Broker muss genau Paper-Konten melden
- Build-Konstanten PAPER_ONLY=True, LIVE_TRADING_ENABLED=False

Die Login-Daten bleiben in TWS/Gateway. Dieses Modul kennt kein Passwort und keinen API-Schlüssel.
Die Bibliothek ``ib_async`` wird erst beim Verbinden geladen (optionale Abhängigkeit,
``requirements-ibkr.lock``). Tests injizieren einen nachgebauten Client.

Zusätzliche, vom Risk Gate unabhängige Schranken (Defense in Depth):
- harte Obergrenze je Order ``HARD_MAX_ORDER_USD``
- nur ganze Stück (Fractional über die API ist nicht verifiziert)
- nur Symbole des Session-Universums, nur US-ETFs/Aktien über SMART in USD
- nur Limit-Orders (marketable, ``LIMIT_BAND``) und Stopps, Gültigkeit DAY bzw. GTC für Schutzstopps
- vor JEDER Order erneute Paper-Prüfung (Verbindung, Port, gemeldete Konten)
- Duplikatschutz über ``orderRef`` = client_order_id (offene Orders und heutige Ausführungen)
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass
from datetime import datetime, timezone

import pandas as pd

from .. import config as C
from .. import ibkr_guard as guard
from ..data.provenance import Provenance, attach_provenance
from .base import BUY, BrokerError, BrokerFill, OrderIntent, OrderStatus, OrderUpdate

HARD_MAX_ORDER_USD = 500.0          # unabhängig von Kapital/Konfiguration; Änderung nur per Code-Review
LIMIT_BAND = 0.005                  # Limit 0.5 % über (Kauf) bzw. unter (Verkauf) dem Referenzkurs
CONNECT_TIMEOUT_S = 15
HEARTBEAT_TIMEOUT_S = 10

_STATUS_MAP = {
    "PendingSubmit": OrderStatus.PENDING_SUBMIT, "ApiPending": OrderStatus.PENDING_SUBMIT,
    "PreSubmitted": OrderStatus.SUBMITTED, "Submitted": OrderStatus.SUBMITTED,
    "PendingCancel": OrderStatus.SUBMITTED,
    "Filled": OrderStatus.FILLED,
    "Cancelled": OrderStatus.CANCELLED, "ApiCancelled": OrderStatus.CANCELLED,
    "Inactive": OrderStatus.REJECTED,
}


@dataclass(frozen=True)
class IBKRSettings:
    host: str = "127.0.0.1"
    port: int = 7497
    account_id: str | None = None
    client_id: int = 17

    @classmethod
    def from_env(cls) -> "IBKRSettings":
        port = os.environ.get("KAI_IBKR_PORT", "7497")
        cid = os.environ.get("KAI_IBKR_CLIENT_ID", "17")
        if not port.isdigit() or not cid.isdigit():
            raise BrokerError("KAI_IBKR_PORT / KAI_IBKR_CLIENT_ID müssen Zahlen sein")
        return cls(os.environ.get("KAI_IBKR_HOST", "127.0.0.1"), int(port),
                   os.environ.get("KAI_IBKR_ACCOUNT") or None, int(cid))

    @property
    def target(self) -> guard.IBKRTarget:
        return guard.IBKRTarget(self.host, self.port, self.account_id)


def _load_api():
    try:
        import ib_async  # noqa: PLC0415 – bewusst lazy (optionale Abhängigkeit)
    except ImportError as e:                                    # pragma: no cover – nur ohne Extra-Installation
        raise BrokerError("ib_async nicht installiert. Installation: ./start.sh --ibkr "
                          "(installiert requirements-ibkr.lock mit Hashes)") from e
    return ib_async


class IBKRPaperBroker:
    name = "IBKR-PAPER"

    def __init__(self, settings: IBKRSettings, universe: list[str], *, readonly: bool = False, api=None):
        self.settings = settings
        self.universe = {s.upper() for s in universe}
        self.readonly = readonly
        self._api = api                     # Modul mit IB, Stock, LimitOrder, StopOrder (Tests: Fake)
        self.ib = None
        self._contracts: dict[str, object] = {}

    # ------------------------------------------------------------- Verbindung
    def connect(self) -> list[str]:
        """Prüft VOR und NACH dem Verbinden, dass es ein Paper-Konto ist. Gibt gemeldete Konten zurück."""
        guard.verify_paper_environment(self.settings.target)           # vor dem Verbinden (Port, Host, Freigabe)
        api = self._api or _load_api()
        self._api = api
        ib = api.IB()
        try:
            ib.connect(self.settings.host, self.settings.port, clientId=self.settings.client_id,
                       timeout=CONNECT_TIMEOUT_S, readonly=self.readonly, account=self.settings.account_id or "")
        except Exception as e:  # noqa: BLE001 – jede Verbindungsstörung -> fail-closed
            raise BrokerError(f"Keine Verbindung zu TWS/Gateway {self.settings.host}:{self.settings.port}: {e}") from e
        self.ib = ib
        accounts = list(ib.managedAccounts())
        try:
            guard.verify_paper_environment(self.settings.target, accounts)  # nach dem Verbinden (gemeldete Konten)
        except guard.IBKREnvironmentError:
            self.disconnect()
            raise
        return accounts

    def disconnect(self) -> None:
        if self.ib is not None:
            try:
                self.ib.disconnect()
            finally:
                self.ib = None

    def heartbeat(self) -> datetime:
        if self.ib is None or not self.ib.isConnected():
            raise BrokerError("Keine Verbindung zum Broker")
        try:
            t = self.ib.reqCurrentTime()
        except Exception as e:  # noqa: BLE001
            raise BrokerError(f"Heartbeat fehlgeschlagen: {e}") from e
        if t is None:
            raise BrokerError("Heartbeat ohne Antwort")
        return t

    def _assert_paper(self) -> None:
        """Wird vor JEDER Order aufgerufen. Jede Abweichung -> BrokerError, keine Order."""
        if not C.PAPER_ONLY or C.LIVE_TRADING_ENABLED:
            raise BrokerError("Build-Konfiguration nicht PAPER_ONLY")
        if self.readonly:
            raise BrokerError("Verbindung ist schreibgeschützt (readonly) – keine Orders")
        if self.ib is None or not self.ib.isConnected():
            raise BrokerError("Keine Verbindung zum Broker")
        try:
            guard.verify_paper_environment(self.settings.target, list(self.ib.managedAccounts()))
        except guard.IBKREnvironmentError as e:
            raise BrokerError(f"Paper-Prüfung fehlgeschlagen: {e}") from e

    def _contract(self, symbol: str):
        symbol = symbol.upper()
        if symbol not in self.universe:
            raise BrokerError(f"Symbol {symbol} nicht im freigegebenen Universum")
        if symbol not in self._contracts:
            c = self._api.Stock(symbol, "SMART", "USD")
            q = self.ib.qualifyContracts(c)
            if not q:
                raise BrokerError(f"Kontrakt {symbol} nicht eindeutig (qualifyContracts)")
            self._contracts[symbol] = q[0]
        return self._contracts[symbol]

    # ------------------------------------------------------------------ Orders
    def _check_intent(self, intent: OrderIntent) -> None:
        if not (math.isfinite(intent.ref_price_usd) and intent.ref_price_usd > 0):
            raise BrokerError("Ungültiger Referenzkurs")
        if abs(intent.qty - round(intent.qty)) > 1e-9:
            raise BrokerError("Nur ganze Stück erlaubt (Fractional über API nicht verifiziert)")
        notional = intent.qty * intent.ref_price_usd
        if notional > HARD_MAX_ORDER_USD:
            raise BrokerError(f"Orderwert USD {notional:.2f} > harte Obergrenze USD {HARD_MAX_ORDER_USD:.0f}")

    def submit(self, intent: OrderIntent) -> OrderUpdate:
        self._assert_paper()
        self._check_intent(intent)
        existing = self.poll(intent.client_order_id)
        if existing.status != OrderStatus.UNKNOWN:           # bereits beim Broker -> nie doppelt senden
            existing.message = "Duplikat erkannt – nicht erneut gesendet"
            return existing
        contract = self._contract(intent.symbol)
        band = (1 + LIMIT_BAND) if intent.side == BUY else (1 - LIMIT_BAND)
        order = self._api.LimitOrder(intent.side, int(round(intent.qty)), round(intent.ref_price_usd * band, 2))
        self._stamp(order, intent.client_order_id, "DAY")
        return self._send(contract, order, intent.client_order_id)

    def submit_stop(self, client_order_id: str, symbol: str, qty: float, stop_price: float) -> OrderUpdate:
        """Schutzstopp beim Broker (greift auch, wenn KAI QUANT nicht läuft). Nur Verkauf bestehender Stücke."""
        self._assert_paper()
        self._check_intent(OrderIntent(client_order_id, symbol, "SELL", qty, stop_price))
        existing = self.poll(client_order_id)
        if existing.status != OrderStatus.UNKNOWN:
            return existing
        held = self.positions().get(symbol.upper(), 0.0)
        if held + 1e-9 < qty:
            raise BrokerError(f"Stopp über {qty} Stück, Bestand nur {held} – würde Short erzeugen")
        order = self._api.StopOrder("SELL", int(round(qty)), round(stop_price, 2))
        self._stamp(order, client_order_id, "GTC")
        return self._send(self._contract(symbol), order, client_order_id)

    def _stamp(self, order, coid: str, tif: str) -> None:
        order.orderRef = coid
        order.account = self.settings.account_id
        order.tif = tif
        order.outsideRth = False
        order.transmit = True

    def _send(self, contract, order, coid: str) -> OrderUpdate:
        try:
            trade = self.ib.placeOrder(contract, order)     # einzige Stelle mit Orderversand
        except Exception as e:  # noqa: BLE001 – Zustand unklar -> UNKNOWN, Abgleich nötig
            return OrderUpdate(coid, OrderStatus.UNKNOWN, message=f"Fehler beim Senden: {e}")
        self.ib.sleep(0)
        return self._update_from_trade(coid, trade)

    def _update_from_trade(self, coid: str, trade) -> OrderUpdate:
        raw = getattr(trade.orderStatus, "status", "") or ""
        st = _STATUS_MAP.get(raw, OrderStatus.UNKNOWN)
        fills = [self._fill(coid, f) for f in getattr(trade, "fills", [])]
        qty = sum(f.qty for f in fills)
        if st == OrderStatus.SUBMITTED and qty > 0:
            st = OrderStatus.PARTIAL
        if st == OrderStatus.CANCELLED and qty >= float(trade.order.totalQuantity):
            st = OrderStatus.FILLED
        # Teilausführung + Storno (z. B. DAY-Rest verfallen) bleibt CANCELLED = abgeschlossen; Fills werden gebucht
        log = getattr(trade, "log", []) or []
        msg = "; ".join(str(getattr(e, "message", "")) for e in log if getattr(e, "message", ""))
        return OrderUpdate(coid, st, fills, broker_order_id=str(getattr(trade.order, "orderId", "")), message=msg)

    def _fill(self, coid: str, f) -> BrokerFill:
        ex = f.execution
        comm = getattr(getattr(f, "commissionReport", None), "commission", 0.0) or 0.0
        comm = 0.0 if (comm is None or not math.isfinite(comm) or comm > 1e9) else float(comm)  # IB: 1e308 = noch offen
        return BrokerFill(coid, f.contract.symbol, BUY if ex.side == "BOT" else "SELL", float(ex.shares),
                          float(ex.price), comm, exec_id=str(ex.execId), source=self.name)

    def poll(self, client_order_id: str) -> OrderUpdate:
        if self.ib is None:
            return OrderUpdate(client_order_id, OrderStatus.UNKNOWN, message="nicht verbunden")
        for t in self.ib.trades():
            if getattr(t.order, "orderRef", None) == client_order_id:
                return self._update_from_trade(client_order_id, t)
        fills = [self._fill(client_order_id, f) for f in self.ib.fills()
                 if getattr(f.execution, "orderRef", None) == client_order_id]
        if fills:
            return OrderUpdate(client_order_id, OrderStatus.FILLED, fills, message="aus Ausführungen rekonstruiert")
        return OrderUpdate(client_order_id, OrderStatus.UNKNOWN, message="beim Broker nicht gefunden")

    def wait(self, client_order_id: str, timeout_s: float = 30, step_s: float = 1.0) -> OrderUpdate:
        waited = 0.0
        upd = self.poll(client_order_id)
        while upd.status not in OrderStatus.TERMINAL and waited < timeout_s:
            self.ib.sleep(step_s)
            waited += step_s
            upd = self.poll(client_order_id)
        return upd

    def cancel(self, client_order_id: str) -> None:
        if self.ib is None:
            raise BrokerError("Keine Verbindung zum Broker")
        for t in self.ib.openTrades():
            if getattr(t.order, "orderRef", None) == client_order_id:
                self.ib.cancelOrder(t.order)

    # ----------------------------------------------------------- Abgleich
    def positions(self) -> dict[str, float]:
        if self.ib is None:
            raise BrokerError("Keine Verbindung zum Broker")
        out: dict[str, float] = {}
        for p in self.ib.positions(self.settings.account_id):
            if abs(float(p.position)) > 1e-12:
                out[p.contract.symbol.upper()] = out.get(p.contract.symbol.upper(), 0.0) + float(p.position)
        return out

    def open_order_refs(self) -> set[str]:
        return {t.order.orderRef for t in self.ib.openTrades() if getattr(t.order, "orderRef", None)}

    def executed_refs(self) -> dict[str, float]:
        out: dict[str, float] = {}
        for f in self.ib.fills():
            ref = getattr(f.execution, "orderRef", None)
            if ref:
                out[ref] = out.get(ref, 0.0) + float(f.execution.shares)
        return out

    # -------------------------------------------------------------- Marktdaten
    def daily_bars(self, symbol: str, duration: str = "2 Y") -> pd.DataFrame:
        """Tagesbars (TRADES, reguläre Handelszeit) mit Herkunftsangabe. Leere Antwort -> BrokerError."""
        if self.ib is None:
            raise BrokerError("Keine Verbindung zum Broker")
        bars = self.ib.reqHistoricalData(self._contract(symbol), endDateTime="", durationStr=duration,
                                         barSizeSetting="1 day", whatToShow="TRADES", useRTH=True, formatDate=1)
        if not bars:
            raise BrokerError(f"Keine historischen Daten für {symbol} (Marktdatenberechtigung fehlt?)")
        df = pd.DataFrame({"Open": [b.open for b in bars], "High": [b.high for b in bars],
                           "Low": [b.low for b in bars], "Close": [b.close for b in bars],
                           "Volume": [float(b.volume) for b in bars]},
                          index=pd.DatetimeIndex([pd.Timestamp(b.date) for b in bars], name="Date")).astype(float)
        prov = Provenance(symbol.upper(), "IBKR TWS API reqHistoricalData (TRADES, 1 day, RTH) über Paper-Konto",
                          "USD", C.MARKET_TZ, "daily", False,
                          "IBKR-Marktdaten: nur persönliche Nutzung, keine Weitergabe (Bedingungen prüfen)",
                          datetime.now(timezone.utc).isoformat(timespec="seconds"))
        return attach_provenance(df, prov)
