"""Gemeinsame Test-Fixtures. Synthetische Daten sind AUSSCHLIESSLICH Testfixtures
(Provenance is_fixture=True) und werden nie in produktiven Ansichten verwendet."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from kai_quant import market_calendar as mc
from kai_quant.config import SessionConfig
from kai_quant.data import lean
from kai_quant.data.provenance import Provenance, attach_provenance
from kai_quant.db import DB


def fixture_prov(symbol="FIX", resolution="daily"):
    return Provenance(symbol, "TEST-FIXTURE (synthetisch)", "USD", "America/New_York", resolution, False,
                      "nur Tests", "2026-12-03T00:00:00Z", is_fixture=True)


def make_daily(closes, start="2015-01-02", symbol="FIX", fixture=True) -> pd.DataFrame:
    idx = mc.sessions(start, pd.Timestamp(start) + pd.Timedelta(days=len(closes) * 2 + 30))[: len(closes)]
    c = np.asarray(closes, dtype=float)
    o = np.r_[c[0], c[:-1]]
    df = pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.001, "Low": np.minimum(o, c) * 0.999,
                       "Close": c, "Volume": 1e6}, index=pd.DatetimeIndex(idx, name="Date"))
    if fixture:
        attach_provenance(df, fixture_prov(symbol))
    return df


def make_minute(day_paths: dict[str, list[float] | callable], symbol="SPY", n_per_day=390) -> pd.DataFrame:
    """day_paths: {'2013-10-07': [preise...] (Länge n) oder f(i)->preis}."""
    frames = []
    for d, path in day_paths.items():
        t0 = pd.Timestamp(f"{d} 09:30", tz="America/New_York").tz_convert("UTC")
        prices = [path(i) for i in range(n_per_day)] if callable(path) else list(path)
        idx = pd.DatetimeIndex([t0 + pd.Timedelta(minutes=i) for i in range(len(prices))], name="Time")
        p = np.asarray(prices, dtype=float)
        o = np.r_[p[0], p[:-1]]
        frames.append(pd.DataFrame({"Open": o, "High": np.maximum(o, p) + 0.01, "Low": np.minimum(o, p) - 0.01,
                                    "Close": p, "Volume": 1000.0}, index=idx))
    df = pd.concat(frames)
    return attach_provenance(df, fixture_prov(symbol, "minute"))


@pytest.fixture(scope="session")
def spy_daily():
    return lean.load_daily("SPY")


@pytest.fixture
def db(tmp_path):
    d = DB(tmp_path / "test.sqlite3")
    yield d
    d.close()


@pytest.fixture
def cfg():
    return SessionConfig(confirmed_by_user=True)
