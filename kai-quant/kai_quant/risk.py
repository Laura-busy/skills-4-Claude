"""Risk Gate – deterministische Vorabprüfung jeder simulierten Order (fail-closed).

Hinweis: Das Verlustlimit begrenzt die geplante Positionsgrösse, ist aber KEINE
Garantie gegen Kurslücken (Gaps): Stopps werden ggf. zum schlechteren
Eröffnungskurs ausgeführt.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from . import config as C
from .fees import fee_check, roundtrip_cost_chf


@dataclass
class GateDecision:
    approved: bool
    qty: float = 0.0
    reasons: list[str] = field(default_factory=list)


@dataclass
class AccountSnapshot:
    settled_cash_chf: float
    unsettled_cash_chf: float
    equity_chf: float
    fees_paid_chf: float
    open_positions: dict          # symbol -> qty
    status: str                   # RUNNING, PAUSED, HALTED_*, EXPIRED ...
    data_ok: bool
    market_open: bool


def _round_qty(q: float, fractional: bool) -> float:
    if fractional:
        return math.floor(q * 10_000) / 10_000
    return float(math.floor(q))


def check_buy(symbol: str, price_usd: float, acct: AccountSnapshot, cfg: C.SessionConfig) -> GateDecision:
    r: list[str] = []
    if not C.PAPER_ONLY or C.LIVE_TRADING_ENABLED or cfg.mode != "paper":
        return GateDecision(False, reasons=["Kein Paper-Modus – Order blockiert (fail-closed)"])
    if acct.status != "RUNNING":
        return GateDecision(False, reasons=[f"Session-Status {acct.status} – keine neuen Positionen"])
    if not acct.data_ok:
        return GateDecision(False, reasons=["Daten fehlerhaft/veraltet – keine neuen Positionen"])
    if not acct.market_open:
        return GateDecision(False, reasons=["Markt geschlossen"])
    if not (price_usd > 0 and math.isfinite(price_usd)):
        return GateDecision(False, reasons=["Ungültiger Preis"])
    if symbol in acct.open_positions:
        return GateDecision(False, reasons=["Position bereits offen (keine Pyramidisierung)"])
    if len(acct.open_positions) >= cfg.max_open_positions:
        return GateDecision(False, reasons=[f"Max. offene Positionen ({cfg.max_open_positions}) erreicht"])

    fx = cfg.usdchf
    loss_used = max(0.0, cfg.capital_chf - acct.equity_chf)
    loss_left = cfg.loss_budget_chf - loss_used
    if loss_left <= 0:
        return GateDecision(False, reasons=["Verlustbudget aufgebraucht"])
    # Restbudget auf die noch freien Positionsplätze verteilen (sonst Summe der geplanten Risiken > Budget)
    free_slots = max(1, cfg.max_open_positions - len(acct.open_positions))
    loss_left = loss_left / free_slots
    # Obergrenzen: verfügbare abgewickelte Mittel (Cash-Konto, T+1), Positionslimit
    cap_cash = acct.settled_cash_chf * 0.98
    cap_pos = cfg.capital_chf * cfg.max_position_pct
    # Risikobasiert: Verlust bis Stopp + Roundtrip-Kosten <= Restbudget
    d = cfg.stop_loss_pct + 2 * (cfg.fees.spread_bps + cfg.fees.slippage_bps) / 10_000
    notional = min(cap_cash, cap_pos)
    for _ in range(20):  # Kosten hängen von der Grösse ab -> iterativ verkleinern
        qty = _round_qty(notional / (price_usd * fx), cfg.fractional_shares)
        rt = roundtrip_cost_chf(qty, price_usd, cfg.fees, fx) if qty > 0 else 0.0
        if qty * price_usd * fx * d + rt <= loss_left or qty == 0:
            break
        notional = max(0.0, (loss_left - rt) / d) if loss_left > rt else 0.0
    if qty <= 0:
        r.append(f"Positionsgrösse 0 nach Risiko-/Cashprüfung (Rest-Verlustbudget CHF {loss_left:.2f}, "
                 f"verfügbar CHF {acct.settled_cash_chf:.2f})")
        return GateDecision(False, reasons=r)
    if qty * price_usd < cfg.min_order_usd:
        return GateDecision(False, reasons=[f"Orderwert < Mindestorder USD {cfg.min_order_usd}"])
    ok, msg, rt = fee_check(qty, price_usd, cfg.fees, fx, cfg.max_cost_pct_per_trade)
    if not ok:
        return GateDecision(False, reasons=[f"Fee-Optimizer: {msg}"])
    if acct.fees_paid_chf + rt > cfg.fee_budget_chf:
        return GateDecision(False, reasons=[f"Gebührenbudget überschritten (bezahlt {acct.fees_paid_chf:.2f} + "
                                            f"erwartet {rt:.2f} > {cfg.fee_budget_chf:.2f})"])
    cost = qty * price_usd * fx
    if cost > acct.settled_cash_chf:
        return GateDecision(False, reasons=["Nicht genug abgewickelte Mittel (Cash-Konto, T+1)"])
    r += [msg, f"Max. geplanter Verlust bis Stopp inkl. Kosten ≈ CHF {qty * price_usd * fx * d + rt:.2f} "
          f"(Rest-Budget {loss_left:.2f}); Gaps können höhere Verluste verursachen"]
    return GateDecision(True, qty, r)


def check_sell(symbol: str, qty_requested: float, acct: AccountSnapshot) -> GateDecision:
    if not C.PAPER_ONLY or C.LIVE_TRADING_ENABLED:
        return GateDecision(False, reasons=["Kein Paper-Modus – Order blockiert"])
    held = acct.open_positions.get(symbol, 0.0)
    if held <= 0:
        return GateDecision(False, reasons=["Keine Position – Leerverkauf im Cash-Konto nicht erlaubt"])
    if qty_requested > held + 1e-12:
        return GateDecision(False, reasons=["Verkaufsmenge > Bestand – würde Short erzeugen"])
    if not acct.market_open:
        return GateDecision(False, reasons=["Markt geschlossen"])
    return GateDecision(True, qty_requested, ["Verkauf bestehender Position"])
