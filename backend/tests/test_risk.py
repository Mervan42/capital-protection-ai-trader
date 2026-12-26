from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from app.risk import engine as r
from app.risk import limits
from app.risk.costs import CostModel
from app.risk.limits import RiskLimits

LIM = RiskLimits()
CHEAP = CostModel(2, 1, 0)


def prop(**kw):
    d = dict(key="X", asset_class="ETF", currency="EUR", direction="LONG", entry=100.0, stop=95.0, target=115.0, fx=1.0, costs=CHEAP,
             fractional=False, turnover=1e8, worst_gap=0.05, returns=None)
    return r.Proposal(**(d | kw))


def port(equity=100_000.0, cash=None, **kw):
    d = dict(day_start=equity, week_start=equity, month_start=equity)
    return r.Portfolio(equity, equity if cash is None else cash, **(d | kw))


def failed(dec):
    return {c.code for c in dec.checks if c.blocks}


def test_sauberer_trade_besteht_und_haelt_budget():
    d = r.assess(prop(), port(), LIM)
    assert d.approved, failed(d)
    assert 0 < d.sizing.planned_risk <= 100.0  # 0,10 % von 100.000 €


def test_risikobudget_wird_nie_ueberschritten():
    rng = np.random.default_rng(0)
    for _ in range(3000):
        e = rng.uniform(1, 5000)
        c = CostModel(rng.uniform(0, 60), rng.uniform(0, 60), rng.uniform(0, 5))
        p = prop(entry=e, stop=e * rng.uniform(0.5, 0.999), target=e * rng.uniform(1.01, 2), costs=c, fractional=bool(rng.integers(2)), fx=rng.uniform(0.005, 2))
        pf = port(rng.uniform(500, 1e6), cash=rng.uniform(0, 1e6))
        z = r.size_position(p, pf, LIM)
        assert z.planned_risk <= pf.equity * LIM.risk_per_trade_pct / 100 + 1e-6
        assert z.notional + (c.fee(z.notional) if z.qty else 0) <= pf.cash + 1e-6
        assert z.notional <= pf.equity * LIM.max_position_pct / 100 + 1e-6


@pytest.mark.parametrize("kw,code", [
    (dict(direction="SHORT"), "PRODUKT"), (dict(leverage=2.0), "PRODUKT"), (dict(product="CFD"), "PRODUKT"),
    (dict(fx=None), "BERECHNUNG"), (dict(stop=101.0), "BERECHNUNG"), (dict(stop=float("nan")), "BERECHNUNG"),
    (dict(turnover=None), "LIQUIDITAET"), (dict(worst_gap=None), "KURSLUECKE"), (dict(target=104.0), "CRV"),
    (dict(costs=CostModel(50, 1, 0)), "SPREAD"), (dict(costs=CostModel(2, 1, 25)), "KOSTEN"),
])
def test_einzelne_regel_sperrt(kw, code):
    d = r.assess(prop(**kw), port(), LIM)
    assert not d.approved and code in failed(d)


@pytest.mark.parametrize("field,start,code", [("day_start", 100_260, "LIMIT_TAG"), ("week_start", 100_510, "LIMIT_WOCHE"), ("month_start", 101_100, "LIMIT_MONAT")])
def test_verlustlimits_sperren(field, start, code):
    assert code in failed(r.assess(prop(), port(**{field: start}), LIM))


def test_unbekannter_ausgangswert_sperrt():
    assert "LIMIT_TAG" in failed(r.assess(prop(), port(day_start=None), LIM))


def test_ausgeloeste_sperre_bleibt_trotz_erholung():
    assert "LIMIT_TAG" in failed(r.assess(prop(), port(locks={"tag": "2099-01-01"}), LIM))


def test_restbudget_beruecksichtigt_offene_stops():
    # 0,20 % Tagesverlust: ein weiterer Trade mit 0,1 % könnte das Limit von 0,25 % sprengen.
    assert "RESTBUDGET" in failed(r.assess(prop(), port(day_start=100_200.5), LIM))


def test_kein_nachkauf_und_gesamtrisiko():
    same = r.OpenPosition("X", "ETF", "EUR", 1000, 50)
    assert "KEIN_NACHKAUF" in failed(r.assess(prop(), port(positions=[same]), LIM))
    many = [r.OpenPosition(f"P{i}", "AKTIE", "EUR", 1000, 90, pd.Series(np.random.default_rng(i).normal(size=100))) for i in range(2)]
    assert "RISIKO_GESAMT" in failed(r.assess(prop(returns=pd.Series(np.random.default_rng(9).normal(size=100))), port(positions=many), LIM))


def test_korrelation_auch_wenn_unbekannt():
    a = pd.Series(np.random.default_rng(1).normal(size=200))
    b = a + np.random.default_rng(2).normal(size=200) * 0.1
    assert "KORRELATION" in failed(r.assess(prop(returns=a), port(positions=[r.OpenPosition("Y", "AKTIE", "EUR", 1000, 50, b)]), LIM))
    assert "KORRELATION" in failed(r.assess(prop(returns=a), port(positions=[r.OpenPosition("Y", "AKTIE", "EUR", 1000, 50, None)]), LIM))
    c = pd.Series(np.random.default_rng(3).normal(size=200))
    assert "KORRELATION" not in failed(r.assess(prop(returns=a), port(positions=[r.OpenPosition("Y", "AKTIE", "EUR", 1000, 50, c)]), LIM))


def test_kein_martingale_nach_verlust():
    before = r.assess(prop(), port(100_000), LIM).sizing.qty
    after = r.assess(prop(), port(99_900, day_start=100_000, week_start=100_000, month_start=100_000), LIM).sizing.qty
    assert after <= before


def test_kleines_konto_wird_ehrlich_abgelehnt():
    d = r.assess(prop(costs=CostModel(8, 5, 3)), port(5_000), LIM)
    assert not d.approved and "BERECHNUNG" in failed(d)


def test_nachpruefung_mit_groesserer_menge_sperrt():
    ok = r.assess(prop(), port(), LIM).sizing.qty
    assert "MENGE" in failed(r.assess(prop(), port(), LIM, fixed_qty=ok + 1))
    d = r.assess(prop(), port(), LIM, fixed_qty=ok - 1)
    assert d.approved and d.sizing.qty == ok - 1


def test_limits_lockern_dauert_24_stunden(db):
    now = datetime(2026, 1, 5, tzinfo=UTC)
    with db() as s:
        out = limits.change(s, {"risk_per_trade_pct": 0.2, "monthly_loss_pct": 0.8, "min_reward_risk": 2.0}, now)
        assert set(out["applied"]) == {"monthly_loss_pct", "min_reward_risk"} and set(out["pending"]) == {"risk_per_trade_pct"}
        assert limits.current(s, now + timedelta(hours=23)).risk_per_trade_pct == 0.10
        assert limits.current(s, now + timedelta(hours=25)).risk_per_trade_pct == 0.20


@pytest.mark.parametrize("new", [{"risk_per_trade_pct": 5.0}, {"daily_loss_pct": 0.9}, {"foo": 1.0}, {"risk_per_trade_pct": float("nan")}])
def test_limits_ungueltig(db, new):
    with db() as s, pytest.raises(ValueError):
        limits.change(s, new)
