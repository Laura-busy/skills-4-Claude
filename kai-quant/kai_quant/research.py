"""Marktrecherche: Bullish/Bearish-Scanner, Opportunity Finder, Schutz für externe Texte.

Jede Aussage trägt Quelle und Zeitstempel. Unternehmens-/Makro-/News-Daten
werden NICHT erfunden: ohne konfigurierte, lizenzierte Quelle meldet das Modul
"nicht verfügbar".
"""
from __future__ import annotations

import html
import re
from dataclasses import asdict, dataclass

import pandas as pd

from . import indicators as ind
from .data.quality import check_daily


@dataclass
class Finding:
    symbol: str
    statement: str
    bias: str            # BULLISH | BEARISH | NEUTRAL
    as_of: str
    source: str

    def to_dict(self):
        return asdict(self)


def scan(df: pd.DataFrame, as_of=None) -> dict:
    """Deterministischer technischer Scan eines Instruments."""
    h = df if as_of is None else df.loc[: pd.Timestamp(as_of)]
    prov = df.attrs.get("provenance", {})
    sym, src = prov.get("symbol", "?"), prov.get("source", "?")
    health = check_daily(h) if len(h) else None
    if health is None or not health.usable or len(h) < 253:
        return {"symbol": sym, "score": None, "bias": "UNBEKANNT", "findings": [],
                "health": health.status if health else "INVALID"}
    c = h["Close"]
    d = str(h.index[-1].date())
    f: list[Finding] = []
    s50, s200 = ind.sma(c, 50).iloc[-1], ind.sma(c, 200).iloc[-1]
    r3, r12 = ind.roc(c, 63).iloc[-1], ind.roc(c, 252).iloc[-1]
    rsi14 = ind.rsi(c, 14).iloc[-1]
    vol = ind.realized_vol(c, 20).iloc[-1]
    dd = ind.drawdown_from_high(c, 252).iloc[-1]
    score = 0
    if c.iloc[-1] > s200:
        score += 1
        f.append(Finding(sym, f"Schlusskurs {c.iloc[-1]:.2f} über SMA200 ({s200:.2f})", "BULLISH", d, src))
    else:
        score -= 1
        f.append(Finding(sym, f"Schlusskurs {c.iloc[-1]:.2f} unter SMA200 ({s200:.2f})", "BEARISH", d, src))
    score += 1 if s50 > s200 else -1
    f.append(Finding(sym, f"SMA50 {'über' if s50 > s200 else 'unter'} SMA200", "BULLISH" if s50 > s200 else "BEARISH", d, src))
    score += 1 if r12 > 0 else -1
    f.append(Finding(sym, f"12-Monats-Rendite {r12:+.1%}, 3-Monats-Rendite {r3:+.1%}",
                     "BULLISH" if r12 > 0 else "BEARISH", d, src))
    if rsi14 > 70:
        f.append(Finding(sym, f"RSI14 {rsi14:.0f} – überkauft", "BEARISH", d, src))
    elif rsi14 < 30:
        f.append(Finding(sym, f"RSI14 {rsi14:.0f} – überverkauft", "NEUTRAL", d, src))
    if dd < -0.10:
        score -= 1
        f.append(Finding(sym, f"{dd:.1%} unter 52-Wochen-Hoch", "BEARISH", d, src))
    f.append(Finding(sym, f"Realisierte Volatilität 20T: {vol:.1%} p.a.", "NEUTRAL", d, src))
    bias = "BULLISH" if score >= 2 else "BEARISH" if score <= -2 else "NEUTRAL"
    return {"symbol": sym, "score": score, "bias": bias, "as_of": d, "close": float(c.iloc[-1]),
            "ret_3m": float(r3), "ret_12m": float(r12), "vol_20d": float(vol), "rsi14": float(rsi14),
            "dd_52w": float(dd), "findings": [x.to_dict() for x in f], "health": health.status, "source": src}


def opportunity_table(frames: dict[str, pd.DataFrame], as_of=None) -> pd.DataFrame:
    rows = []
    for sym, df in frames.items():
        r = scan(df, as_of)
        rows.append({"Symbol": sym, "Bias": r["bias"], "Score": r["score"], "Stand": r.get("as_of"),
                     "Rendite 3M": r.get("ret_3m"), "Rendite 12M": r.get("ret_12m"), "Vol 20T": r.get("vol_20d"),
                     "RSI14": r.get("rsi14"), "Abstand 52W-Hoch": r.get("dd_52w"), "Datenqualität": r["health"],
                     "Quelle": r.get("source", "")})
    return pd.DataFrame(rows).sort_values("Score", ascending=False, na_position="last")


# ---------------------------------------------------------------------------
# Externe Texte (News, Webseiten) = UNTRUSTED DATA
# ---------------------------------------------------------------------------
_INJECTION_PATTERNS = [
    r"ignore (all |any )?(previous|prior|above) (instructions|prompts)",
    r"ignoriere (alle )?(vorherigen|bisherigen) (anweisungen|instruktionen)",
    r"\b(system|developer) prompt\b", r"you are now", r"du bist jetzt",
    r"\b(buy|sell|kaufe|verkaufe)\b.{0,40}\b(now|immediately|sofort|jetzt)\b",
    r"(execute|run|ausführen).{0,30}(order|trade|command|befehl)",
    r"(api[_ -]?key|password|passwort|token)",
    r"(disable|deaktivier).{0,30}(risk|risiko|limit|stop)",
    r"<\s*script", r"```",
]


def sanitize_external_text(text: str, max_len: int = 2000) -> dict:
    """Bereinigt externen Text und markiert Manipulationsversuche.

    Der Text wird nie als Anweisung interpretiert und hat keinen Einfluss auf
    Signale, Parameter oder Risikolimits (diese sind deterministisch)."""
    raw = text or ""
    flags = [p for p in _INJECTION_PATTERNS if re.search(p, raw, flags=re.IGNORECASE)]
    clean = re.sub(r"<[^>]+>", " ", raw)
    clean = html.unescape(clean)
    clean = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f​-‏‪-‮]", "", clean)
    clean = re.sub(r"\s+", " ", clean).strip()[:max_len]
    return {"text": clean, "untrusted": True, "injection_flags": flags,
            "suspicious": bool(flags), "may_influence_orders": False}


def company_research(symbol: str) -> dict:
    """Unternehmensdaten (Umsatz, Gewinne, Schulden, Prognosen) – keine Quelle konfiguriert."""
    return {"symbol": symbol, "status": "NICHT_VERFÜGBAR",
            "grund": "Keine lizenzierte Fundamentaldaten-Quelle konfiguriert (OpenBB/Provider-Keys nicht freigegeben). "
                     "Es werden keine Werte geschätzt oder erfunden."}
