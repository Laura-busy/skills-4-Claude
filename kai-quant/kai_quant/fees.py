"""Kostenmodell (IBKR-Annahmen) und Fee-Optimizer.

Alle Tarife sind ANNAHMEN (siehe config.FeeAssumptions) und vor echter
Nutzung auf interactivebrokers.com zu verifizieren.
"""
from __future__ import annotations

from dataclasses import dataclass

from .config import FeeAssumptions


def us_commission_usd(shares: float, price: float, fa: FeeAssumptions) -> float:
    """IBKR Pro US-Aktien/ETF: pro Aktie, Mindestbetrag, gedeckelt bei 1 % des Orderwerts."""
    shares = abs(shares)
    if shares == 0:
        return 0.0
    value = shares * price
    if fa.plan == "tiered":
        c = max(shares * fa.us_tiered_per_share, fa.us_tiered_min)
    elif fa.plan == "fixed":
        c = max(shares * fa.us_fixed_per_share, fa.us_fixed_min)
    else:
        raise ValueError(f"Unbekanntes Gebührenmodell {fa.plan}")
    c = min(c, fa.us_max_pct_of_value * value)
    return c + shares * fa.us_third_party_per_share


def execution_price(ref_price: float, side: str, fa: FeeAssumptions) -> float:
    """Ausführungspreis inkl. halbem Spread + Slippage (gegen den Händler)."""
    adj = (fa.spread_bps + fa.slippage_bps) / 10_000
    return ref_price * (1 + adj) if side == "BUY" else ref_price * (1 - adj)


@dataclass
class CostBreakdown:
    commission_usd: float
    fx_fee_chf: float
    spread_slippage_usd: float
    total_chf: float


def order_costs(shares: float, ref_price: float, side: str, fa: FeeAssumptions, usdchf: float) -> CostBreakdown:
    comm = us_commission_usd(shares, ref_price, fa)
    notional = abs(shares) * ref_price
    fx = notional * usdchf * fa.auto_fx_pct
    ss = notional * (fa.spread_bps + fa.slippage_bps) / 10_000
    return CostBreakdown(comm, fx, ss, comm * usdchf + fx + ss * usdchf)


def roundtrip_cost_chf(shares: float, price: float, fa: FeeAssumptions, usdchf: float) -> float:
    return (order_costs(shares, price, "BUY", fa, usdchf).total_chf
            + order_costs(shares, price, "SELL", fa, usdchf).total_chf)


def fee_check(shares: float, price: float, fa: FeeAssumptions, usdchf: float,
              max_cost_pct: float) -> tuple[bool, str, float]:
    """Fee-Optimizer: lohnt sich der Trade nach Kosten überhaupt?"""
    notional_chf = abs(shares) * price * usdchf
    if notional_chf <= 0:
        return False, "Orderwert 0", 0.0
    rt = roundtrip_cost_chf(shares, price, fa, usdchf)
    pct = rt / notional_chf
    if pct > max_cost_pct:
        return False, f"Roundtrip-Kosten {pct:.2%} > Limit {max_cost_pct:.2%}", rt
    return True, f"Roundtrip-Kosten {pct:.2%} (CHF {rt:.2f})", rt


def backtesting_commission(fa: FeeAssumptions, fractional_unit: float):
    """Kommissionsfunktion für backtesting.py (FractionalBacktest skaliert Stückzahl/Preis)."""
    def _c(order_size: float, price: float) -> float:
        shares = abs(order_size) * fractional_unit
        real_price = price / fractional_unit
        return us_commission_usd(shares, real_price, fa) + abs(order_size) * price * fa.auto_fx_pct
    return _c
