from __future__ import annotations

from dataclasses import asdict, dataclass

import pandas as pd


@dataclass(frozen=True)
class Provenance:
    symbol: str
    source: str            # z. B. "QuantConnect LEAN repo Data/equity/usa/daily/spy.zip @ <sha>"
    currency: str          # z. B. "USD"
    exchange_tz: str       # Zeitzone der Rohdaten
    resolution: str        # "daily" | "minute"
    adjusted: bool         # Split/Dividenden-adjustiert?
    license_note: str
    retrieved_at: str      # ISO-Zeitpunkt, wann die Daten bezogen wurden
    is_fixture: bool = False  # synthetische Testdaten -> nie in produktiven Ansichten

    def to_dict(self) -> dict:
        return asdict(self)


def attach_provenance(df: pd.DataFrame, prov: Provenance) -> pd.DataFrame:
    df.attrs["provenance"] = prov.to_dict()
    return df


def get_provenance(df: pd.DataFrame) -> dict:
    prov = df.attrs.get("provenance")
    if not prov:
        raise ValueError("Zeitreihe ohne Herkunftsangabe – wird nicht verwendet.")
    return prov
