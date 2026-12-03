"""Broker-Schnittstelle (Ports & Adapters).

Die Session-Logik (Signale, Risk Gate, Ledger) kennt nur diese Typen. Konkrete Broker:
- ``SimBroker``        lokale Simulation (Standard, offline)
- ``ReplayBroker``     abgespielte Broker-Ereignisse (Tests)
- ``IBKRPaperBroker``  Interactive Brokers, ausschliesslich PAPER-Konto, fail-closed
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

BUY, SELL = "BUY", "SELL"


class OrderStatus:
    INTENT = "INTENT"                    # vom Risk Gate genehmigt, noch nicht gesendet
    PENDING_SUBMIT = "PENDING_SUBMIT"    # gesendet, keine Bestätigung
    SUBMITTED = "SUBMITTED"              # vom Broker bestätigt
    PARTIAL = "PARTIAL"                  # teilweise ausgeführt
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    UNKNOWN = "UNKNOWN"                  # Zustand unklar (Timeout/Verbindungsabbruch) -> Abgleich nötig
    BLOCKED = "BLOCKED"                  # vom Risk Gate/Guard abgelehnt, nie gesendet

    TERMINAL = frozenset({FILLED, CANCELLED, REJECTED, BLOCKED})
    OPEN = frozenset({PENDING_SUBMIT, SUBMITTED, PARTIAL, UNKNOWN})


class BrokerError(RuntimeError):
    """Broker-Fehler; die Session stoppt neue Orders (fail-closed)."""


@dataclass(frozen=True)
class OrderIntent:
    client_order_id: str
    symbol: str
    side: str                 # BUY | SELL
    qty: float
    ref_price_usd: float      # Referenzkurs für Kostenprüfung und Simulation
    reason: str = ""

    def __post_init__(self):
        if self.side not in (BUY, SELL):
            raise ValueError(f"Ungültige Seite {self.side}")
        if not (self.qty > 0):
            raise ValueError("Menge muss > 0 sein")
        if not self.client_order_id:
            raise ValueError("client_order_id fehlt")


@dataclass
class BrokerFill:
    client_order_id: str
    symbol: str
    side: str
    qty: float
    price_usd: float
    commission_usd: float
    fx_fee_chf: float = 0.0
    spread_slip_usd: float = 0.0
    exec_id: str = ""
    source: str = "SIM"


@dataclass
class OrderUpdate:
    """Ergebnis von submit/poll: Status plus bisher bekannte Ausführungen."""
    client_order_id: str
    status: str
    fills: list[BrokerFill] = field(default_factory=list)
    broker_order_id: str | None = None
    message: str = ""

    @property
    def filled_qty(self) -> float:
        return sum(f.qty for f in self.fills)


class BrokerPort(Protocol):
    name: str

    def submit(self, intent: OrderIntent) -> OrderUpdate: ...

    def poll(self, client_order_id: str) -> OrderUpdate: ...

    def cancel(self, client_order_id: str) -> None: ...

    def positions(self) -> dict[str, float]: ...

    def open_order_refs(self) -> set[str]: ...

    def executed_refs(self) -> dict[str, float]: ...   # client_order_id -> ausgeführte Menge (heute)
