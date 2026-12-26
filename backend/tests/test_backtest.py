import numpy as np
import pandas as pd
import pytest
from conftest import make_df

from app.backtest import metrics
from app.backtest.engine import Series, run
from app.backtest.execution import entry_rejection, exit_on_bar
from app.backtest.validate import validate
from app.risk.costs import CostModel
from app.risk.limits import RiskLimits
from app.strategy.library import STRATEGIES, StrategyDef

FREE, LIM = CostModel(0, 0, 0, 0, 0), RiskLimits()
COST = CostModel(4, 5, 1)


def ser(df, key="X", costs=COST, cls="ETF"):
    return Series(key, cls, "EUR", True, costs, df, pd.Series(1.0, index=df.index))


def once(day):
    return StrategyDef("T", "T", "", "", {"stop_atr": (2.0,), "rr": (2.0,), "max_bars": (30,)},
                       lambda df, f, p: pd.Series(np.arange(len(df)) == day, index=df.index))


P = {"stop_atr": 2.0, "rr": 2.0, "max_bars": 30}


def test_ausstieg_unguenstigster_fall():
    a = dict(stop=95, target=110, max_bars=10, costs=FREE)
    assert exit_on_bar(100, 111, 94, 100, held=1, **a).price == 95  # beide berührt: Stop zählt
    assert exit_on_bar(90, 92, 89, 91, held=1, **a).price == 90  # Kurslücke: schlechter als Stop
    assert exit_on_bar(112, 113, 111, 112, held=1, **a).price == 112
    assert exit_on_bar(100, 101, 99, 100.5, held=10, **a).reason == "Zeitablauf"
    assert exit_on_bar(100, 101, 99, 100.5, held=9, **a) is None
    assert entry_rejection(106, 95, 105) and entry_rejection(94, 95, 105) and not entry_rejection(100, 95, 105)


def test_einstieg_erst_zur_naechsten_eroeffnung():
    df = make_df(700, vol=0.01)
    df.iloc[501, df.columns.get_loc("open")] = df["close"].iloc[500]
    r = run(once(500), [ser(df, costs=FREE)], P, 100_000, LIM)
    t = r.trades[0]
    assert t.entry_ts == df.index[501] and t.entry == pytest.approx(df["open"].iloc[501])


def test_zukunft_aendert_vergangenheit_nicht():
    df = make_df(1600, seed=5, drift=0.0008)
    sd = STRATEGIES["TREND_RUECKSETZER"]
    cut = df.index[1200]
    evil = df.copy()
    evil.loc[evil.index >= cut, ["open", "high", "low", "close"]] *= 3
    a = [t for t in run(sd, [ser(df)], sd.combos()[0], 1e5, LIM).trades if t.exit_ts < cut]
    b = [t for t in run(sd, [ser(evil)], sd.combos()[0], 1e5, LIM).trades if t.exit_ts < cut]
    assert a and a == b


def test_ergebnis_stimmt_mit_kontostand_ueberein():
    data = [ser(make_df(1500, seed=i, drift=0.0008), f"I{i}") for i in range(4)]
    for sd in STRATEGIES.values():
        r = run(sd, data, sd.combos()[0], 1e5, LIM)
        closed = [t for t in r.trades if t.reason != "Testende"]
        if len(closed) == len(r.trades):
            assert r.equity.iloc[-1] - 1e5 == pytest.approx(sum(t.pnl for t in r.trades), abs=0.01)
        assert all(t.costs > 0 for t in r.trades)
        assert all(t.pnl > -1e5 * 0.005 for t in r.trades)


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("key", STRATEGIES)
def test_zufallskurse_werden_nicht_freigegeben(seed, key):
    """Ohne echten Vorteil darf die Pipeline keine Strategie durchwinken (18 unabhängige Prüfungen auf Zufallsmärkten)."""
    data = [ser(make_df(2600, seed=1000 * seed + i, drift=0.0004, start="2012-01-02"), f"R{i}") for i in range(5)]
    rep = validate(STRATEGIES[key], data, 1e5, LIM)
    assert rep["full"]["trades"] > 5  # sonst wäre der Test inhaltsleer
    assert rep["passed"] is False


def test_echter_vorteil_kann_bestehen():
    """Gegenprobe: Ein künstlich eingebauter, starker Vorteil muss durchkommen, sonst wäre die Hürde nur ein Nein-Sager."""
    rng = np.random.default_rng(0)
    data = []
    for k in range(6):
        df = make_df(2600, seed=50 + k, drift=0.0006, vol=0.01, start="2012-01-02")
        sig = np.zeros(len(df), bool)
        sig[np.sort(rng.choice(np.arange(300, 2560), 60, replace=False))] = True
        lr = np.log(df["close"]).diff().fillna(0).to_numpy().copy()
        for i in np.flatnonzero(sig):
            lr[i + 1:i + 11] += 0.008
        c = 100 * np.exp(np.cumsum(lr))
        s = c / df["close"].to_numpy()
        df = df.mul(np.r_[1, s[:-1]], axis=0).assign(volume=df["volume"], close=c)
        df["high"], df["low"] = df[["open", "high", "close"]].max(axis=1), df[["open", "low", "close"]].min(axis=1)
        df["sig"] = sig
        data.append(ser(df, f"E{k}"))
    sd = StrategyDef("T", "T", "", "", {"stop_atr": (2.0, 2.5), "rr": (2.0,), "max_bars": (30,)}, lambda df, f, p: df["sig"].astype(bool))
    rep = validate(sd, data, 1e5, LIM)
    assert rep["passed"], [h for h in rep["hurdles"] if h["ok"] is not True]
    # Dieselben Kurse als Einzelaktien: Der Katalog kennt nur Überlebende, deshalb keine Freigabe.
    for x in data:
        x.asset_class = "AKTIE"
    assert [h["label"] for h in validate(sd, data, 1e5, LIM)["hurdles"] if h["ok"] is not True] == ["Trägt auch ohne Einzelaktien"]


def test_zu_wenig_daten_sperren():
    rep = validate(STRATEGIES["AUSBRUCH"], [ser(make_df(500))], 1e5, LIM)
    assert not rep["passed"] and "Datenlage" in rep["hurdles"][0]["label"]
    assert not validate(STRATEGIES["AUSBRUCH"], [], 1e5, LIM)["passed"]


def test_kennzahlen():
    T = type("T", (), {})
    ts = []
    for p in (100, -50, -50, 200, -50):
        t = T()
        t.pnl, t.r, t.costs = p, p / 50, 1
        ts.append(t)
    m = metrics.summarize(ts)
    assert m["profit_factor"] == 2 and m["win_rate"] == 0.4 and m["loss_streak"] == 2 and m["expectancy_r"] == pytest.approx(0.6)
    assert metrics.summarize([])["win_rate"] is None
    assert metrics.drawdown(pd.Series([100, 120, 90, 130.0])) == pytest.approx(25)
