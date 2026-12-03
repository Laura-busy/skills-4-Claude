"""Offline-ETF-Stammdaten aus FinanceDatabase (gepinnter Commit, MIT).

Nur Metadaten (Name, Währung, Börse, Kategorie, ISIN) – keine Kurse. Wird für die Suche und Filterung
des Universums genutzt (z. B. CHF-gelistete ETFs an der SIX). Die Datei wird beim Laden gegen SHA256
geprüft; bei Abweichung wird nichts geladen (fail-closed)."""
from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path

import pandas as pd

from ..config import PROJECT_ROOT

FD_DIR = PROJECT_ROOT / "data" / "financedatabase"
FD_FILE = "etfs.bz2"
FD_COMMIT = "ddb8432236b4ca145cefd505e44fb748eefd58b5"
FD_SHA256 = "cb5f61565e077dabb36a01d3c2892a90a901fd52c37e71b20657753983eec101"
SOURCE = f"FinanceDatabase@{FD_COMMIT[:12]} (MIT)"

# Börsenkürzel laut FinanceDatabase -> lesbarer Name
EXCHANGE_NAMES = {"EBS": "SIX Swiss Exchange", "PCX": "NYSE Arca", "NGM": "Nasdaq", "NMS": "Nasdaq",
                  "NYQ": "NYSE", "BTS": "Cboe BZX", "LSE": "London", "GER": "Xetra", "FRA": "Frankfurt"}


class MetadataIntegrityError(RuntimeError):
    pass


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@lru_cache(maxsize=2)
def load_etfs(path: str | None = None, expected_sha256: str = FD_SHA256) -> pd.DataFrame:
    p = Path(path) if path else FD_DIR / FD_FILE
    if not p.exists():
        raise MetadataIntegrityError(f"ETF-Stammdaten fehlen: {p}")
    digest = _sha256(p)
    if digest != expected_sha256:
        raise MetadataIntegrityError(f"SHA256 stimmt nicht ({digest[:12]}…) – Datei verändert, nicht geladen")
    df = pd.read_csv(p, compression="bz2", index_col=0, keep_default_na=True)
    df.index.name = "symbol"
    df["delisted"] = df["delisted"].astype(str).str.lower().eq("true")
    df.attrs["source"] = SOURCE
    return df


def search(query: str = "", currency: str | None = None, exchange: str | None = None,
           category_group: str | None = None, include_delisted: bool = False, limit: int = 200,
           df: pd.DataFrame | None = None) -> pd.DataFrame:
    """Filtert die Stammdaten. Liefert Spalten ohne die lange Beschreibung."""
    d = load_etfs() if df is None else df
    m = pd.Series(True, index=d.index)
    if not include_delisted:
        m &= ~d["delisted"]
    if currency:
        m &= d["currency"].eq(currency.upper())
    if exchange:
        m &= d["exchange"].eq(exchange.upper())
    if category_group:
        m &= d["category_group"].eq(category_group)
    q = (query or "").strip()
    if q:
        m &= (d.index.to_series().str.contains(q, case=False, regex=False, na=False)
              | d["name"].str.contains(q, case=False, regex=False, na=False)
              | d["isin"].fillna("").str.contains(q, case=False, regex=False))
    cols = ["name", "currency", "exchange", "category_group", "category", "family", "isin"]
    return d.loc[m, cols].head(limit)


def describe(symbol: str, df: pd.DataFrame | None = None) -> dict:
    """Stammdaten eines Symbols mit Herkunft. Beschreibung wird als Fremdtext bereinigt."""
    from ..research import sanitize_external_text
    d = load_etfs() if df is None else df
    sym = symbol.upper()
    if sym not in d.index:
        return {"symbol": sym, "status": "NICHT_VERFÜGBAR", "quelle": SOURCE}
    row = d.loc[sym]
    if isinstance(row, pd.DataFrame):  # doppelte Symbole: erste aktive Zeile
        row = row.sort_values("delisted").iloc[0]
    summ = sanitize_external_text(row.get("summary") if isinstance(row.get("summary"), str) else "", max_len=600)
    out = {k: (None if pd.isna(row.get(k)) else row.get(k))
           for k in ("name", "currency", "category_group", "category", "family", "exchange", "mic", "isin")}
    out.update({"symbol": sym, "status": "OK", "delisted": bool(row["delisted"]),
                "börse": EXCHANGE_NAMES.get(out["exchange"], out["exchange"]),
                "beschreibung": summ["text"] or None, "beschreibung_verdächtig": summ["suspicious"],
                "quelle": SOURCE, "hinweis": "Stammdaten können veraltet sein; keine Kurse, keine Empfehlung."})
    return out
