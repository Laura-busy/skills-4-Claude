"""Leser für das LEAN-Datenformat (QuantConnect) – reale historische Daten.

Herkunft: https://github.com/QuantConnect/Lean, Verzeichnis Data/equity/usa,
Commit siehe data/lean_sample/PROVENANCE.md. Format (LEAN-Dokumentation):
  daily : "YYYYMMDD 00:00,open,high,low,close,volume", Preise * 10'000, unadjustiert
  minute: "ms_seit_Mitternacht,open,high,low,close,volume", Zeit = America/New_York
  factor_files: "YYYYMMDD,price_factor,split_factor,reference_price"; der Faktor
  einer Zeile gilt für alle Handelstage <= Zeilendatum (und > vorheriger Zeile).
"""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from ..config import LEAN_DATA_DIR
from .provenance import Provenance, attach_provenance

LEAN_COMMIT = "bbcf0cbc645931a276c63f0833f48812c1e2e738"
_RETRIEVED = "2026-12-03T00:00:00Z"
_LICENSE = ("Enthalten im Apache-2.0-lizenzierten LEAN-Repository; "
            "QuantConnect-Datenbedingungen vor Weitergabe prüfen.")
_COLS = ["Open", "High", "Low", "Close", "Volume"]


def available_symbols(root: Path = LEAN_DATA_DIR) -> list[str]:
    return sorted(p.stem.upper() for p in (root / "daily").glob("*.zip"))


def _read_zip_csv(path: Path, names: list[str]) -> pd.DataFrame:
    with zipfile.ZipFile(path) as zf:
        inner = zf.namelist()[0]
        raw = zf.read(inner).decode("ascii")
    return pd.read_csv(io.StringIO(raw), header=None, names=names)


def load_factor_file(symbol: str, root: Path = LEAN_DATA_DIR) -> pd.DataFrame:
    path = root / "factor_files" / f"{symbol.lower()}.csv"
    ff = pd.read_csv(path, header=None, names=["date", "price_factor", "split_factor", "ref"])
    ff["date"] = pd.to_datetime(ff["date"].astype(str), format="%Y%m%d")
    return ff.sort_values("date").reset_index(drop=True)


def adjustment_factors(dates: pd.DatetimeIndex, ff: pd.DataFrame) -> np.ndarray:
    """Faktor je Datum = Zeile mit dem kleinsten Datum >= Handelstag."""
    idx = np.searchsorted(ff["date"].values, dates.values, side="left")
    idx = np.clip(idx, 0, len(ff) - 1)
    return (ff["price_factor"].values * ff["split_factor"].values)[idx]


def load_daily(symbol: str, adjusted: bool = True, root: Path = LEAN_DATA_DIR) -> pd.DataFrame:
    path = root / "daily" / f"{symbol.lower()}.zip"
    if not path.exists():
        raise FileNotFoundError(f"Keine LEAN-Tagesdaten für {symbol} vorhanden ({path}).")
    df = _read_zip_csv(path, ["ts"] + _COLS)
    df.index = pd.to_datetime(df.pop("ts").str.slice(0, 8), format="%Y%m%d")
    df.index.name = "Date"
    for c in ["Open", "High", "Low", "Close"]:
        df[c] = df[c] / 10_000.0
    df["Volume"] = df["Volume"].astype(float)
    if adjusted:
        f = adjustment_factors(df.index, load_factor_file(symbol, root))
        for c in ["Open", "High", "Low", "Close"]:
            df[c] = df[c] * f
    prov = Provenance(
        symbol=symbol.upper(),
        source=f"QuantConnect/Lean@{LEAN_COMMIT[:12]} Data/equity/usa/daily/{symbol.lower()}.zip",
        currency="USD", exchange_tz="America/New_York", resolution="daily",
        adjusted=adjusted, license_note=_LICENSE, retrieved_at=_RETRIEVED,
    )
    return attach_provenance(df, prov)


def available_minute_dates(symbol: str, root: Path = LEAN_DATA_DIR) -> list[str]:
    d = root / "minute" / symbol.lower()
    return sorted(p.name.split("_")[0] for p in d.glob("*_trade.zip")) if d.exists() else []


def load_minute(symbol: str, dates: list[str] | None = None, regular_hours_only: bool = True,
                root: Path = LEAN_DATA_DIR) -> pd.DataFrame:
    """Minutenbars (unadjustiert). Index = Bar-Startzeit in UTC (tz-aware)."""
    dates = dates or available_minute_dates(symbol, root)
    frames = []
    for d in dates:
        path = root / "minute" / symbol.lower() / f"{d}_trade.zip"
        df = _read_zip_csv(path, ["ms"] + _COLS)
        local = pd.DatetimeIndex(pd.Timestamp(d) + pd.to_timedelta(df.pop("ms"), unit="ms"))
        df.index = local.tz_localize("America/New_York").tz_convert("UTC")
        frames.append(df)
    if not frames:
        raise FileNotFoundError(f"Keine Minutendaten für {symbol}.")
    out = pd.concat(frames)
    out.index = pd.DatetimeIndex(out.index, name="Time")
    for c in ["Open", "High", "Low", "Close"]:
        out[c] = out[c] / 10_000.0
    out["Volume"] = out["Volume"].astype(float)
    if regular_hours_only:
        ny = out.index.tz_convert("America/New_York")
        mins = ny.hour * 60 + ny.minute
        out = out[(mins >= 9 * 60 + 30) & (mins < 16 * 60)]
    prov = Provenance(
        symbol=symbol.upper(),
        source=f"QuantConnect/Lean@{LEAN_COMMIT[:12]} Data/equity/usa/minute/{symbol.lower()}/*_trade.zip",
        currency="USD", exchange_tz="America/New_York", resolution="minute",
        adjusted=False, license_note=_LICENSE, retrieved_at=_RETRIEVED,
    )
    return attach_provenance(out, prov)
