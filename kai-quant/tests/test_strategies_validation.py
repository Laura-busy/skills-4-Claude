import numpy as np
import pandas as pd
import pytest

from kai_quant import regime as rg
from kai_quant import signals as sg
from kai_quant import strategies as st
from kai_quant import validation as v
from kai_quant.config import FeeAssumptions
from kai_quant.fees import (backtesting_commission, fee_check, roundtrip_cost_chf,
                            us_commission_usd)

from .conftest import make_daily


@pytest.mark.parametrize("key", list(st.STRATEGIES))
def test_no_lookahead_truncation_invariance(spy_daily, key):
    """Zielposition an Tag t darf sich nicht ändern, wenn spätere Daten fehlen."""
    spec = st.get(key)
    df = spy_daily.loc["2005":"2012"]
    full = spec.target(df)
    for cut in [300, 800, 1500, len(df) - 1]:
        part = spec.target(df.iloc[: cut + 1])
        assert part.iloc[-1] == full.iloc[cut], f"{key} Look-ahead bei {df.index[cut]}"
        assert (part.values == full.iloc[: cut + 1].values).all()


def test_santa_target_is_seven_sessions_per_year(spy_daily):
    t = st.get("santa_claus").target(spy_daily.loc["2010-06-01":"2011-06-01"])
    held = t[t == 1].index
    # Zielposition gesetzt am Vortag jedes Fenster-Handelstags -> 7 Tage
    assert len(held) == 7
    assert held[0] == pd.Timestamp("2010-12-23") and held[-1] == pd.Timestamp("2011-01-03")


def test_trend_rule_matches_definition():
    up = make_daily(np.linspace(50, 150, 400))
    t = st.get("trend_sma").target(up)
    assert t.iloc[:199].sum() == 0 and t.iloc[-1] == 1


def test_signal_fields_and_no_signal_on_stale(spy_daily):
    s = sg.generate(spy_daily, "trend_sma", as_of="2013-10-04")
    d = s.to_dict()
    for k in ["symbol", "strategy_version", "action", "bar_date", "valid_for_session", "rule", "params",
              "data_source", "risk_note"]:
        assert d[k] not in (None, "")
    assert s.bar_date == "2013-10-04" and s.valid_for_session == "2013-10-07" and s.state == "LONG"
    stale = sg.generate(spy_daily, "trend_sma", as_of="2026-12-03")
    assert stale.action == "NO_SIGNAL" and "veraltet" in stale.reason


def test_signal_no_signal_on_fixture_and_warmup():
    fx = make_daily(np.linspace(100, 120, 300))
    assert sg.generate(fx, "trend_sma").action == "NO_SIGNAL"


def test_fee_model_min_and_cap():
    fa = FeeAssumptions()
    assert us_commission_usd(1, 400, fa) == pytest.approx(0.35)          # Minimum
    assert us_commission_usd(0.05, 400, fa) == pytest.approx(0.20)       # 1 %-Deckel (Orderwert 20 USD)
    assert us_commission_usd(1000, 50, fa) == pytest.approx(3.5)
    fixed = FeeAssumptions(plan="fixed")
    assert us_commission_usd(1, 400, fixed) == pytest.approx(1.0)
    with pytest.raises(ValueError):
        us_commission_usd(1, 1, FeeAssumptions(plan="xyz"))


def test_fee_optimizer_rejects_tiny_orders():
    fa = FeeAssumptions()
    ok, msg, rt = fee_check(0.02, 400, fa, 0.8, 0.01)   # 8 USD Orderwert
    assert not ok and "Roundtrip" in msg
    ok2, _, _ = fee_check(0.5, 400, fa, 0.8, 0.01)
    assert ok2
    assert roundtrip_cost_chf(1, 400, fa, 0.8) > 2 * 0.35 * 0.8


def test_backtesting_commission_scaling():
    fa = FeeAssumptions()
    c = backtesting_commission(fa, 1e-4)
    # 1 Aktie à 400 USD = 10'000 Einheiten à 0.04
    assert c(10_000, 0.04) == pytest.approx(0.35 + 400 * fa.auto_fx_pct)


def test_execution_next_open_and_costs(spy_daily):
    """Einstieg zur Eröffnung des Folgetags (+ Spread/Slippage) – kein Fill zum Signal-Schlusskurs."""
    df = spy_daily.loc["2012-01-03":"2012-03-30"]
    tgt = pd.Series(0, index=df.index)
    tgt.iloc[10:] = 1
    fa = FeeAssumptions()
    m, eq, trades = v.run_window(df, tgt, df.index[0], df.index[-1], 1000, fa)
    entry = trades.iloc[0]
    assert entry["EntryTime"] == df.index[11]
    expected = df["Open"].iloc[11] * (1 + (fa.spread_bps + fa.slippage_bps) / 1e4)
    assert entry["EntryPrice"] == pytest.approx(expected, rel=1e-6)
    m0, _, _ = v.run_window(df, tgt, df.index[0], df.index[-1], 1000,
                            FeeAssumptions(spread_bps=0, slippage_bps=0, us_tiered_min=0, us_tiered_per_share=0,
                                           auto_fx_pct=0))
    assert m.net_return_pct < m0.net_return_pct and m.total_costs_usd > 0


def test_backtest_reproducible(spy_daily):
    fa = FeeAssumptions()
    a = v.walk_forward(spy_daily.loc[:"2012"], "trend_sma", 375, fa)
    b = v.walk_forward(spy_daily.loc[:"2012"], "trend_sma", 375, fa)
    assert a.oos.to_dict() == b.oos.to_dict() and a.folds == b.folds


def test_walk_forward_selects_only_on_train(spy_daily, monkeypatch):
    calls = []
    orig = v.select_params

    def spy_select(df, spec, train_start, train_end, *a, **k):
        calls.append(pd.Timestamp(train_end))
        return orig(df, spec, train_start, train_end, *a, **k)
    monkeypatch.setattr(v, "select_params", spy_select)
    r = v.walk_forward(spy_daily.loc[:"2012"], "momentum", 375, FeeAssumptions())
    for f, te in zip(r.folds, calls):
        test_start = pd.Timestamp(f["test"]["start"])
        assert te < test_start
    hold_start = pd.Timestamp(r.holdout.start)
    assert calls[-1] < hold_start


def test_seasonal_study_multi_year(spy_daily):
    s = v.seasonal_study(spy_daily, 375, FeeAssumptions())
    assert len(s) >= 20 and {"Jahr", "Netto_Strategie_%", "Kosten_USD"} <= set(s.columns)


def test_regime_selector_uses_only_past_folds():
    folds = {"trend_sma": [("2010-12-31", 0.5), ("2011-12-31", 0.6), ("2012-12-31", 0.7), ("2020-12-31", -5)]}
    assert rg.validated_before(folds, "2013-06-01") == {"trend_sma": pytest.approx(0.6)}
    assert rg.validated_before(folds, "2012-06-01") == {}           # < 3 Folds
    key, _ = rg.select({"regime": "BULL", "vol": "NORMAL", "evidence": ""}, {"trend_sma": 0.6})
    assert key == "trend_sma"
    key, why = rg.select({"regime": "BEAR", "vol": "HIGH", "evidence": ""}, {"trend_sma": 0.6})
    assert key is None and "BEAR" in why


def test_regime_detect(spy_daily):
    assert rg.detect(spy_daily, "2013-10-04")["regime"] == "BULL"
    assert rg.detect(spy_daily, "2008-11-20")["regime"] == "BEAR"
