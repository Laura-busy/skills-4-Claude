"""Import eigener CSV-Kursdaten (z. B. lokal heruntergeladen).

Pflicht: Sidecar-Datei `<name>.meta.json` mit Herkunft. Ohne Herkunft
wird die Datei abgelehnt (keine Daten unklarer Quelle in produktiven Ansichten).

CSV-Format: Spalten Date,Open,High,Low,Close,Volume (Kopfzeile, Gross/Klein egal).
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from .provenance import Provenance, attach_provenance

REQUIRED_META = {"symbol", "source", "currency", "exchange_tz", "resolution", "adjusted",
                 "license_note", "retrieved_at"}


class DataProvenanceError(ValueError):
    pass


def load_csv(path: str | Path) -> pd.DataFrame:
    path = Path(path)
    meta_path = path.with_suffix(".meta.json")
    if not meta_path.exists():
        raise DataProvenanceError(f"Herkunftsdatei fehlt: {meta_path.name}")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    missing = REQUIRED_META - set(meta)
    if missing:
        raise DataProvenanceError(f"Herkunftsangaben unvollständig: {sorted(missing)}")
    df = pd.read_csv(path)
    df.columns = [c.strip().capitalize() for c in df.columns]
    need = {"Date", "Open", "High", "Low", "Close", "Volume"}
    if not need.issubset(df.columns):
        raise ValueError(f"CSV-Spalten fehlen: {sorted(need - set(df.columns))}")
    df["Date"] = pd.to_datetime(df["Date"])
    df = df.set_index("Date").sort_index()[["Open", "High", "Low", "Close", "Volume"]].astype(float)
    prov = Provenance(**{k: meta[k] for k in REQUIRED_META}, is_fixture=bool(meta.get("is_fixture", False)))
    return attach_provenance(df, prov)
