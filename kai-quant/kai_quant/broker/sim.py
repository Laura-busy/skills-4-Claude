"""Lokaler Simulations-Broker: sofortige Ausführung zum Referenzkurs plus Spread/Slippage und Gebührenannahmen."""
from __future__ import annotations

from ..config import FeeAssumptions
from ..fees import execution_price, order_costs
from .base import BUY, BrokerFill, OrderIntent, OrderStatus, OrderUpdate


class SimBroker:
    name = "SIM"

    def __init__(self, fees: FeeAssumptions, usdchf: float):
        self.fees, self.usdchf = fees, usdchf
        self._pos: dict[str, float] = {}
        self._orders: dict[str, OrderUpdate] = {}

    def submit(self, intent: OrderIntent) -> OrderUpdate:
        if intent.client_order_id in self._orders:          # idempotent: gleiche ID -> gleiches Ergebnis
            return self._orders[intent.client_order_id]
        px = execution_price(intent.ref_price_usd, intent.side, self.fees)
        cb = order_costs(intent.qty, intent.ref_price_usd, intent.side, self.fees, self.usdchf)
        fill = BrokerFill(intent.client_order_id, intent.symbol, intent.side, intent.qty, px, cb.commission_usd,
                          cb.fx_fee_chf, cb.spread_slippage_usd, exec_id=f"SIM-{intent.client_order_id}")
        sign = 1 if intent.side == BUY else -1
        self._pos[intent.symbol] = self._pos.get(intent.symbol, 0.0) + sign * intent.qty
        if abs(self._pos[intent.symbol]) < 1e-12:
            self._pos.pop(intent.symbol)
        upd = OrderUpdate(intent.client_order_id, OrderStatus.FILLED, [fill], broker_order_id=fill.exec_id)
        self._orders[intent.client_order_id] = upd
        return upd

    def submit_stop(self, client_order_id: str, symbol: str, qty: float, stop_price: float) -> OrderUpdate:
        upd = self._orders.setdefault(client_order_id, OrderUpdate(client_order_id, OrderStatus.SUBMITTED,
                                                                   message=f"Stopp {stop_price:.2f} (simuliert)"))
        return upd

    def poll(self, client_order_id: str) -> OrderUpdate:
        return self._orders.get(client_order_id, OrderUpdate(client_order_id, OrderStatus.UNKNOWN))

    def wait(self, client_order_id: str, timeout_s: float = 0, step_s: float = 0) -> OrderUpdate:
        return self.poll(client_order_id)

    def heartbeat(self):
        return True

    def cancel(self, client_order_id: str) -> None:
        upd = self._orders.get(client_order_id)
        if upd is not None and upd.status not in OrderStatus.TERMINAL:
            upd.status = OrderStatus.CANCELLED

    def positions(self) -> dict[str, float]:
        return dict(self._pos)

    def open_order_refs(self) -> set[str]:
        return set()

    def executed_refs(self) -> dict[str, float]:
        return {k: u.filled_qty for k, u in self._orders.items()}
