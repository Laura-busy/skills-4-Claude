import json

import numpy as np
import pandas as pd
import pytest

from kai_quant import market_calendar as mc
from kai_quant.data import csv_adapter, lean, quality
from kai_quant.data.provenance import get_provenance

from .conftest import make_daily


def test_lean_daily_loads_with_provenance(spy_daily):
    p = get_provenance(spy_daily)
    assert p["currency"] == "USD" and p["resolution"] == "daily" and not p["is_fixture"]
    assert "QuantConnect/Lean@" in p["source"]
    assert spy_daily.index[0] == pd.Timestamp("1998-01-02")
    assert spy_daily.index[-1] == pd.Timestamp("2021-03-31")
    assert spy_daily.index.is_monotonic_increasing


def test_raw_prices_scaled_correctly():
    raw = lean.load_daily("SPY", adjusted=False)
    # Rohdatei: 19980102 open 973100 -> 97.31 USD
    assert raw.loc["1998-01-02", "Open"] == pytest.approx(97.31)


def test_split_adjustment_removes_qqq_split_jump():
    raw = lean.load_daily("QQQ", adjusted=False)
    adj = lean.load_daily("QQQ", adjusted=True)
    raw_jump = raw.loc["2000-03-20", "Close"] / raw.loc["2000-03-17", "Close"] - 1
    adj_jump = adj.loc["2000-03-20", "Close"] / adj.loc["2000-03-17", "Close"] - 1
    assert raw_jump < -0.45          # 2:1-Split im Rohpreis sichtbar
    assert abs(adj_jump) < 0.06      # adjustiert: normale Tagesbewegung


def test_dividend_adjustment_factor_applies_before_row_date():
    ff = lean.load_factor_file("SPY")
    dates = pd.DatetimeIndex(["1998-01-02", "1998-03-19", "1998-03-20"])
    f = lean.adjustment_factors(dates, ff)
    assert f[0] == pytest.approx(0.6566606) and f[1] == pytest.approx(0.6566606)
    assert f[2] == pytest.approx(0.6585481)


def test_minute_data_regular_hours_utc():
    m = lean.load_minute("SPY", ["20131007"])
    ny = m.index.tz_convert("America/New_York")
    assert ny.min().strftime("%H:%M") == "09:30" and ny.max().strftime("%H:%M") == "15:59"
    assert str(m.index.tz) == "UTC" and len(m) == 390


def test_quality_ok_on_real_spy(spy_daily):
    h = quality.check_daily(spy_daily)
    assert h.status == "OK", h.issues


def test_quality_detects_stale(spy_daily):
    h = quality.check_daily(spy_daily, as_of=pd.Timestamp("2026-12-03"))
    assert h.status == "STALE" and not h.usable


@pytest.mark.parametrize("mutate,expect", [
    (lambda d: d.__setitem__("Close", d["Close"].where(d.index != d.index[5], np.nan)), "fehlenden Preisen"),
    (lambda d: d.__setitem__("Low", d["Low"].where(d.index != d.index[5], -1.0)), "Nicht-positive"),
    (lambda d: d.__setitem__("High", d["High"].where(d.index != d.index[5], 0.5)), "inkonsistentem OHLC"),
])
def test_quality_detects_invalid(mutate, expect):
    d = make_daily(np.linspace(100, 110, 30), fixture=False)
    d.attrs["provenance"] = {"symbol": "X", "source": "test", "is_fixture": False}
    mutate(d)
    h = quality.check_daily(d)
    assert h.status == "INVALID" and any(expect in i for i in h.issues)


def test_fixture_never_usable_for_production():
    d = make_daily(np.linspace(100, 110, 30))
    h = quality.check_daily(d)
    assert h.status == "INVALID" and "Testfixture" in h.issues[0]


def test_missing_provenance_rejected():
    d = make_daily(np.linspace(100, 110, 30), fixture=False)
    assert quality.check_daily(d).status == "INVALID"


def test_usable_segment_cuts_qqqq_gap():
    qqq = lean.load_daily("QQQ")
    seg, notes = quality.usable_segment(qqq)
    assert seg.index[0] == pd.Timestamp("2011-03-23") and notes
    assert quality.check_daily(seg).status == "OK"


def test_csv_requires_provenance(tmp_path):
    p = tmp_path / "x.csv"
    p.write_text("Date,Open,High,Low,Close,Volume\n2020-01-02,1,1,1,1,1\n")
    with pytest.raises(csv_adapter.DataProvenanceError):
        csv_adapter.load_csv(p)
    (tmp_path / "x.meta.json").write_text(json.dumps({"symbol": "X", "source": "Stooq", "currency": "USD",
                                                      "exchange_tz": "America/New_York", "resolution": "daily",
                                                      "adjusted": False, "license_note": "privat",
                                                      "retrieved_at": "2026-12-03"}))
    df = csv_adapter.load_csv(p)
    assert get_provenance(df)["source"] == "Stooq" and len(df) == 1


def test_santa_claus_window_known_dates():
    w = mc.santa_claus_window(2019)
    assert [d.strftime("%Y-%m-%d") for d in w] == ["2019-12-24", "2019-12-26", "2019-12-27", "2019-12-30",
                                                   "2019-12-31", "2020-01-02", "2020-01-03"]


def test_t_plus_one_skips_weekend_and_holiday():
    assert mc.next_session("2019-12-24") == pd.Timestamp("2019-12-26")   # Weihnachten
    assert mc.next_session("2013-10-11") == pd.Timestamp("2013-10-14")   # Wochenende
