import numpy as np
import pandas as pd
import pytest
from conftest import make_df

from app.analysis import indicators as ind
from app.data.service import resample
from app.strategy.library import STRATEGIES


@pytest.mark.parametrize("cut", [400, 777, 1203])
def test_merkmale_sehen_nie_in_die_zukunft(cut):
    df = make_df(1500)
    full, part = ind.features(df), ind.features(df.iloc[:cut])
    pd.testing.assert_frame_equal(full.iloc[:cut], part)
    pd.testing.assert_series_equal(ind.regime(full, df["close"]).iloc[:cut], ind.regime(part, df["close"].iloc[:cut]))
    for a, b in zip(ind.pivots(df), ind.pivots(df.iloc[:cut]), strict=True):
        pd.testing.assert_series_equal(a.iloc[:cut], b)


@pytest.mark.parametrize("key", STRATEGIES)
def test_strategiesignale_sehen_nie_in_die_zukunft(key):
    df, sd = make_df(1500, seed=3), STRATEGIES[key]
    for p in sd.combos():
        a = sd.entries(df, ind.features(df), p)
        b = sd.entries(df.iloc[:900], ind.features(df.iloc[:900]), p)
        pd.testing.assert_series_equal(a.iloc[:900], b, check_names=False)


def test_rsi_grenzfaelle():
    idx = pd.RangeIndex(40)
    assert ind.rsi(pd.Series(np.arange(1, 41.0), idx)).iloc[-1] == 100
    assert ind.rsi(pd.Series(np.arange(40, 0, -1.0), idx)).iloc[-1] == 0
    assert ind.rsi(pd.Series(5.0, idx)).iloc[-1] == 50


def test_atr_und_vwap():
    idx = pd.date_range("2024-01-01", periods=60, tz="UTC")
    df = pd.DataFrame({"open": 10.0, "high": 11.0, "low": 9.0, "close": 10.0, "volume": 5.0}, index=idx)
    assert ind.atr(df).iloc[-1] == pytest.approx(2)
    assert ind.vwap_rolling(df).iloc[-1] == pytest.approx(10)


def test_wochentrend_zaehlt_erst_in_der_folgewoche():
    df = make_df(600, drift=0.003, vol=0.002)
    changed = df.copy()
    changed.iloc[-1, changed.columns.get_loc("close")] *= 0.2
    assert ind.weekly_trend_up(df).iloc[-1] == ind.weekly_trend_up(changed).iloc[-1]


def test_resample_liefert_nur_volle_kerzen():
    idx = pd.date_range("2024-01-01", periods=7, freq="5min", tz="UTC")
    df = pd.DataFrame({"open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5, "volume": 1.0}, index=idx)
    assert len(resample(df, "15m")) == 2
