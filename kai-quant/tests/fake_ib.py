"""Nachbau der von KAI QUANT genutzten ib_async-Schnittstelle (nur Tests, keine Netzwerkverbindung).

Verhalten je Szenario steuerbar: Ausführung, Teilausführung, Ablehnung, keine Antwort, Senden mit Fehler,
Verbindungsverlust, Kontowechsel, fremde Positionen, Stopp-Auslösung mit Gap.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from types import SimpleNamespace


class Stock:
    def __init__(self, symbol, exchange, currency):
        self.symbol, self.exchange, self.currency = symbol, exchange, currency


class _Order:
    def __init__(self, action, totalQuantity):
        self.action, self.totalQuantity = action, totalQuantity
        self.orderRef = self.account = self.tif = None
        self.outsideRth = None
        self.transmit = True
        self.orderId = 0


class LimitOrder(_Order):
    def __init__(self, action, totalQuantity, lmtPrice):
        super().__init__(action, totalQuantity)
        self.orderType, self.lmtPrice = "LMT", lmtPrice


class StopOrder(_Order):
    def __init__(self, action, totalQuantity, stopPrice):
        super().__init__(action, totalQuantity)
        self.orderType, self.auxPrice = "STP", stopPrice


@dataclass
class Trade:
    contract: Stock
    order: _Order
    orderStatus: SimpleNamespace
    fills: list = field(default_factory=list)
    log: list = field(default_factory=list)


class FakeIB:
    """Ein Paper-Konto. `mode` steuert, wie Limit-Orders reagieren:
    fill | partial | reject | silent (keine Antwort) | raise (Exception beim Senden) | rest (bleibt offen)."""

    def __init__(self, accounts=("DU1234567",), mode="fill", prices=None, bars=None):
        self.accounts = list(accounts)
        self.mode = mode
        self.prices = dict(prices or {"IWM": 200.0})
        self.bars = bars or {}
        self.connected = False
        self.readonly = None
        self._trades: list[Trade] = []
        self._fills: list = []
        self._pos: dict[str, float] = {}
        self.extra_positions: dict[str, float] = {}
        self.placed: list[_Order] = []
        self.next_id = 1
        self.heartbeat_ok = True
        self.connect_kwargs = None
        self.hist_calls = 0

    # ---------------------------------------------------------------- Verbindung
    def connect(self, host, port, clientId, timeout, readonly, account):
        self.connect_kwargs = dict(host=host, port=port, clientId=clientId, readonly=readonly, account=account)
        self.connected, self.readonly = True, readonly

    def disconnect(self):
        self.connected = False

    def isConnected(self):
        return self.connected

    def managedAccounts(self):
        return list(self.accounts)

    def reqCurrentTime(self):
        if not self.heartbeat_ok:
            raise ConnectionError("socket closed")
        return datetime.now(timezone.utc)

    def sleep(self, s):
        return None

    def qualifyContracts(self, c):
        c.conId = abs(hash(c.symbol)) % 10_000
        return [c]

    # ---------------------------------------------------------------- Orders
    def placeOrder(self, contract, order):
        if self.readonly:
            raise PermissionError("readonly")
        if self.mode == "raise":
            raise ConnectionError("Verbindung beim Senden verloren")
        order.orderId = self.next_id
        self.next_id += 1
        self.placed.append(order)
        t = Trade(contract, order, SimpleNamespace(status="PendingSubmit"))
        if self.mode == "silent":
            return t                                    # Broker antwortet nicht; Trade nicht in trades()
        self._trades.append(t)
        if order.orderType == "STP":
            t.orderStatus.status = "PreSubmitted"
            return t
        if self.mode == "reject":
            t.orderStatus.status = "Inactive"
            t.log.append(SimpleNamespace(message="Order rejected: no trading permissions"))
        elif self.mode == "rest":
            t.orderStatus.status = "Submitted"
        else:
            qty = order.totalQuantity if self.mode == "fill" else max(1, order.totalQuantity // 2)
            self._execute(t, qty, order.lmtPrice if order.action == "SELL" else min(order.lmtPrice,
                                                                                    self.prices[contract.symbol]))
            t.orderStatus.status = "Filled" if qty == order.totalQuantity else "Submitted"
        return t

    def _execute(self, t: Trade, qty, price):
        sym = t.contract.symbol
        ex = SimpleNamespace(side="BOT" if t.order.action == "BUY" else "SLD", shares=float(qty), price=float(price),
                             execId=f"E{len(self._fills) + 1}", orderRef=t.order.orderRef)
        f = SimpleNamespace(execution=ex, contract=t.contract, commissionReport=SimpleNamespace(commission=0.35))
        t.fills.append(f)
        self._fills.append(f)
        self._pos[sym] = self._pos.get(sym, 0.0) + (qty if t.order.action == "BUY" else -qty)

    def trigger_stop(self, symbol, open_price):
        """Simuliert Stopp-Auslösung; bei Gap Ausführung zum (tieferen) Eröffnungskurs."""
        for t in self._trades:
            if t.contract.symbol == symbol and t.order.orderType == "STP" and t.orderStatus.status == "PreSubmitted":
                self._execute(t, t.order.totalQuantity, min(open_price, t.order.auxPrice))
                t.orderStatus.status = "Filled"

    def trades(self):
        return list(self._trades)

    def openTrades(self):
        return [t for t in self._trades if t.orderStatus.status in ("PendingSubmit", "PreSubmitted", "Submitted")]

    def fills(self):
        return list(self._fills)

    def cancelOrder(self, order):
        for t in self._trades:
            if t.order is order and t.orderStatus.status in ("PreSubmitted", "Submitted", "PendingSubmit"):
                t.orderStatus.status = "Cancelled"

    def positions(self, account=None):
        allpos = dict(self._pos)
        for k, v in self.extra_positions.items():
            allpos[k] = allpos.get(k, 0.0) + v
        return [SimpleNamespace(account=account, contract=SimpleNamespace(symbol=k), position=v, avgCost=0.0)
                for k, v in allpos.items() if v]

    # ---------------------------------------------------------------- Marktdaten
    def reqHistoricalData(self, contract, endDateTime, durationStr, barSizeSetting, whatToShow, useRTH, formatDate):
        self.hist_calls += 1
        return self.bars.get(contract.symbol, [])


def make_api(fake: FakeIB):
    """Modul-Ersatz für ``ib_async`` mit derselben Fake-Instanz."""
    return SimpleNamespace(IB=lambda: fake, Stock=Stock, LimitOrder=LimitOrder, StopOrder=StopOrder)


def bars_from_df(df):
    return [SimpleNamespace(date=ts.date(), open=r.Open, high=r.High, low=r.Low, close=r.Close, volume=r.Volume)
            for ts, r in df.iterrows()]
