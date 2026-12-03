"""Market Regime Detector + Strategy Selector (deterministisch, versioniert).

Der Selektor wählt nur Strategien, deren Walk-forward-Testfenster VOR dem
Stichtag endeten und dort im Mittel eine positive Sharpe Ratio hatten
(keine Nutzung zukünftiger Validierungsergebnisse).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import indicators as ind

SELECTOR_VERSION = "1.0.0"
REGIME_MAP = {
    "BULL": ["trend_sma", "momentum", "breakout"],
    "SIDEWAYS": ["mean_reversion"],
    "BEAR": [],          # fallende Märkte: nur Research, keine Long-Einstiege, keine Shorts
}


def detect(df: pd.DataFrame, as_of) -> dict:
    h = df.loc[: pd.Timestamp(as_of)]
    c = h["Close"]
    s200 = ind.sma(c, 200)
    if len(h) < 221 or pd.isna(s200.iloc[-1]) or pd.isna(s200.iloc[-21]):
        return {"regime": "UNKNOWN", "vol": "UNKNOWN", "evidence": "zu wenig Historie"}
    slope = s200.iloc[-1] / s200.iloc[-21] - 1
    above = c.iloc[-1] > s200.iloc[-1]
    vol = ind.realized_vol(c, 20).iloc[-1]
    if above and slope > 0:
        r = "BULL"
    elif not above and slope < 0:
        r = "BEAR"
    else:
        r = "SIDEWAYS"
    return {"regime": r, "vol": "HIGH" if vol > 0.25 else "NORMAL",
            "evidence": f"Close {c.iloc[-1]:.2f} vs SMA200 {s200.iloc[-1]:.2f}, SMA200-Steigung 20T {slope:+.2%}, "
                        f"Vol20 {vol:.1%} (Stand {h.index[-1].date()})"}


def validated_before(per_strategy: dict, as_of) -> dict:
    """{strategy: [(test_end_iso, sharpe), ...]} -> {strategy: mittlere Sharpe} nur für Folds vor as_of."""
    out = {}
    t = pd.Timestamp(as_of)
    for k, folds in per_strategy.items():
        vals = [s for end, s in folds if pd.Timestamp(end) < t and s is not None]
        if len(vals) >= 3:
            out[k] = float(np.mean(vals))
    return out


def select(regime: dict, validated: dict) -> tuple[str | None, str]:
    cands = [k for k in REGIME_MAP.get(regime["regime"], []) if validated.get(k, -1) > 0]
    if regime["regime"] in ("UNKNOWN", "BEAR"):
        return None, f"Regime {regime['regime']} – keine Long-Einstiege ({regime['evidence']})"
    if not cands:
        return None, "keine für dieses Regime validierte Strategie (OOS-Sharpe > 0, >= 3 Folds vor Stichtag)"
    best = max(cands, key=lambda k: validated[k])
    return best, f"{best} gewählt (OOS-Sharpe vor Stichtag {validated[best]:.2f})"
