"""Zentrale Konfiguration von KAI QUANT.

Sicherheitsregeln sind hier als Konstanten verankert und werden beim
Erzeugen jeder Session validiert (fail-closed).
"""
from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

# ---------------------------------------------------------------------------
# Harte Sicherheitskonstanten (MVP). Nicht über UI/ENV änderbar.
# ---------------------------------------------------------------------------
PAPER_ONLY: bool = True
LIVE_TRADING_ENABLED: bool = False
LEVERAGE_ALLOWED: bool = False
SHORT_SELLING_ALLOWED: bool = False  # nur Research, keine Short-Positionen im Paper-Ledger

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
LEAN_DATA_DIR = DATA_DIR / "lean_sample"
DB_PATH = Path(os.environ.get("KAI_QUANT_DB", PROJECT_ROOT / "kai_quant.sqlite3"))
REPORT_DIR = PROJECT_ROOT / "reports"

DISPLAY_TZ = "Europe/Zurich"
MARKET_TZ = "America/New_York"

DEFAULT_WATCHLIST = ["SPY", "QQQ", "IWM", "DIA", "SMH", "XLK", "XLY", "GLD"]


class SafetyViolation(RuntimeError):
    """Wird ausgelöst, wenn eine Konfiguration eine Sicherheitsregel verletzt."""


@dataclass(frozen=True)
class FeeAssumptions:
    """IBKR-Gebührenannahmen. ANNAHMEN – nicht live verifiziert.

    Quelle der Werte: Projektspezifikation IBKR.md (Stand 03.12.2026) und
    öffentlich bekannte IBKR-Pro-Tarifstruktur. Die offizielle Seite
    https://www.interactivebrokers.com/en/pricing/commissions-stocks.php war
    in der Build-Umgebung nicht erreichbar (Proxy 403) -> vor Echtgeldnutzung
    unbedingt manuell prüfen.
    """
    plan: str = "tiered"                 # "tiered" | "fixed"
    us_tiered_per_share: float = 0.0035  # USD
    us_tiered_min: float = 0.35          # USD pro Order
    us_fixed_per_share: float = 0.005    # USD
    us_fixed_min: float = 1.00           # USD pro Order
    us_max_pct_of_value: float = 0.01    # Kommission max. 1 % des Orderwerts
    us_third_party_per_share: float = 0.0  # Börsen/Clearing/Regulatorik: konservativ separat via Stress
    auto_fx_pct: float = 0.0003          # 0.03 % automatische Währungsumrechnung
    spread_bps: float = 2.0              # halber Spread je Seite (Annahme ETF, liquide)
    slippage_bps: float = 3.0            # Slippage je Seite (Annahme)


@dataclass
class SessionConfig:
    """Parameter einer Paper-Trading-Session. Alle Limits sind Testparameter,
    keine Empfehlungen; der Nutzer bestätigt sie vor dem Start."""
    name: str = "Session"
    capital_chf: float = 300.0
    duration_hours: float = 48.0
    universe: list[str] = field(default_factory=lambda: ["SPY"])
    loss_budget_chf: float = 3.0          # Beispiel-Verlustlimit (Testparameter)
    fee_budget_chf: float = 3.0
    max_position_pct: float = 0.80        # max. Anteil des Kapitals pro Position
    max_open_positions: int = 1           # bei CHF 300 / CHF 3 Budget wirtschaftlich nur 1 Position (Mindestgebühren)
    stop_loss_pct: float = 0.01           # Stopps sind KEINE garantierten Ausführungspreise
    max_cost_pct_per_trade: float = 0.01  # Fee-Optimizer: Roundtrip-Kosten max. 1 % Notional
    min_order_usd: float = 1.0            # Annahme Mindestordergrösse Fractional
    fractional_shares: bool = True
    account_type: str = "cash"            # nur "cash" erlaubt
    usdchf: float = 0.80                  # ANNAHME, keine Marktdaten – im UI änderbar
    strategy: str = "trend_sma"
    end_rule: str = "close_at_end"        # "close_at_end" | "hold_mark_to_market"
    max_data_gap_minutes: int = 15        # während Handelszeit: grössere Lücke -> DATA_STALE
    mode: str = "paper"                   # nur "paper" (oder "research") erlaubt
    fees: FeeAssumptions = field(default_factory=FeeAssumptions)
    confirmed_by_user: bool = False

    def validate(self) -> None:
        if self.mode not in ("paper", "research"):
            raise SafetyViolation(f"Modus '{self.mode}' ist im MVP gesperrt (nur paper/research).")
        if not PAPER_ONLY or LIVE_TRADING_ENABLED:
            raise SafetyViolation("Build-Konfiguration verletzt PAPER_ONLY.")
        if self.account_type != "cash":
            raise SafetyViolation("Nur Cash-Konto-Simulation erlaubt (kein Margin/Hebel).")
        if self.capital_chf <= 0:
            raise ValueError("Startkapital muss > 0 sein.")
        if self.duration_hours <= 0:
            raise ValueError("Dauer muss > 0 sein.")
        if not (0 < self.max_position_pct <= 1.0):
            raise SafetyViolation("max_position_pct muss in (0, 1] liegen – kein Hebel.")
        if self.loss_budget_chf <= 0 or self.fee_budget_chf < 0:
            raise ValueError("Verlust-/Gebührenbudget ungültig.")
        if self.stop_loss_pct <= 0 or self.stop_loss_pct >= 0.5:
            raise ValueError("stop_loss_pct muss zwischen 0 und 0.5 liegen.")
        if self.end_rule not in ("close_at_end", "hold_mark_to_market"):
            raise ValueError("Unbekannte end_rule.")
        if self.usdchf <= 0:
            raise ValueError("USDCHF-Annahme muss > 0 sein.")
        if not self.universe:
            raise ValueError("Marktuniversum ist leer.")

    def to_dict(self) -> dict:
        return asdict(self)
