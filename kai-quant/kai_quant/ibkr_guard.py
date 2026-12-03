"""Interactive Brokers – Fail-closed-Umgebungsprüfung (KEIN Order-Adapter im MVP).

Dieser Modul enthält bewusst keine Funktion, die Orders an IBKR sendet.
Er prüft nur, ob eine zukünftige Verbindung als PAPER-Konto zulässig wäre.
Unbekannte oder Live-Umgebungen werden immer abgelehnt.

Bekannte IBKR-Konventionen (Annahmen, vor Nutzung verifizieren):
- Paper-Konten beginnen mit "DU" (Einzelkonto) bzw. "DF" (Advisor-Paper).
- Standardports: TWS Paper 7497, IB Gateway Paper 4002; Live: 7496 / 4001.
"""
from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass

from . import config as C

PAPER_PORTS = {7497, 4002}
LIVE_PORTS = {7496, 4001}
PAPER_ACCOUNT_PREFIXES = ("DU", "DF")
APPROVAL_ENV = "KAI_IBKR_PAPER_APPROVED"


class IBKREnvironmentError(C.SafetyViolation):
    pass


@dataclass(frozen=True)
class IBKRTarget:
    host: str
    port: int
    account_id: str | None


def verify_paper_environment(t: IBKRTarget, reported_accounts: list[str] | None = None) -> None:
    """Wirft IBKREnvironmentError, wenn irgendetwas nicht eindeutig PAPER ist."""
    problems = []
    if C.LIVE_TRADING_ENABLED or not C.PAPER_ONLY:
        problems.append("Build-Konfiguration nicht PAPER_ONLY")
    if os.environ.get(APPROVAL_ENV) != "yes":
        problems.append(f"Keine Nutzerfreigabe ({APPROVAL_ENV}=yes fehlt)")
    try:
        if not ipaddress.ip_address(t.host).is_loopback:
            problems.append("Gateway nicht auf localhost – öffentlich exponierte Ports verboten")
    except ValueError:
        if t.host != "localhost":
            problems.append("Unbekannter Host")
    if t.port in LIVE_PORTS:
        problems.append(f"Port {t.port} ist ein Live-Port")
    elif t.port not in PAPER_PORTS:
        problems.append(f"Port {t.port} unbekannt – fail-closed")
    if not t.account_id or not t.account_id.upper().startswith(PAPER_ACCOUNT_PREFIXES):
        problems.append(f"Konto '{t.account_id}' nicht als Paper-Konto erkennbar")
    if reported_accounts is not None:
        if not reported_accounts:
            problems.append("Broker meldet keine Konten – Umgebung unbekannt")
        for a in reported_accounts:
            if not a.upper().startswith(PAPER_ACCOUNT_PREFIXES):
                problems.append(f"Broker meldet Nicht-Paper-Konto {a}")
        if t.account_id and t.account_id not in reported_accounts:
            problems.append("Konfiguriertes Konto nicht in Brokerliste")
    if problems:
        raise IBKREnvironmentError("; ".join(problems))
