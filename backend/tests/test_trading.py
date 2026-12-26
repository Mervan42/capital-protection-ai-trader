"""Vom Signal über Paper-Trading bis zur Freigabe einer Live-Order – mit nachgestelltem Broker."""

from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
import pytest
from conftest import make_df
from sqlalchemy import delete, select

from app.brokers import base as bb
from app.brokers.manager import broker
from app.core import safety, store
from app.core.models import Bar, DataStatus, EconEvent, Instrument, OrderTicket, Position, Signal, Strategy
from app.data import service as data
from app.orders import service as orders
from app.paper import portfolio as pfm
from app.paper import service as paper
from app.strategy import library
from app.strategy import service as strategy

NOW = datetime.now(UTC)


class FakeBroker(bb.Broker):
    name, can_trade = "ibkr", True

    def __init__(self, px, **kw):
        self.px, self.placed, self.cancelled, self.states = px, [], [], {}
        self.paper, self.mode, self.age, self.hold, self.orders = True, "ok", 0, [], []
        self.__dict__.update(kw)

    def connected(self): return True
    def account(self): return bb.Account("DU1" if self.paper else "U1", self.paper, 100_000, 100_000, "EUR")
    def holdings(self): return self.hold
    def open_orders(self): return self.orders
    def quote(self, c): return bb.Quote(self.px * 0.9999, self.px * 1.0001, datetime.now(UTC) - timedelta(seconds=self.age), False)
    def preview(self, c, q, limit): return {"commission": 1.0, "commission_currency": "EUR", "warning": None}
    def cancel(self, ref): self.cancelled.append(ref)
    def order_state(self, refs): return self.states

    def place_bracket(self, *a):
        self.placed.append(a)
        if self.mode == "unklar":
            raise bb.BrokerUnclear("Zeitüberschreitung")
        if self.mode == "fehler":
            raise bb.BrokerError("abgelehnt")
        return bb.Placed({"entry": "1", "target": "2", "stop": "3", "tag": a[-1]}, "Submitted")


@pytest.fixture
def world(db, monkeypatch, settings):
    """Ein handelbares Instrument in sauberem Aufwärtstrend und eine Teststrategie, die immer auslöst."""
    settings(allow_live_mode=True)
    df = make_df(900, seed=11, drift=0.0012, vol=0.008, volume=1e7)
    # Zyklen, damit Wendepunkte und eine mittlere Volatilität entstehen
    wave = np.exp(0.02 * np.sin(np.arange(900) / 9))
    df[["open", "high", "low", "close"]] = df[["open", "high", "low", "close"]].mul(wave, axis=0)
    df.index = pd.bdate_range(end=pd.Timestamp(NOW).floor("D") - pd.Timedelta(days=1), periods=900)
    sd = library.StrategyDef("TEST", "Teststrategie", "These", "Gegenargument", {"stop_atr": (2.5,), "rr": (3.0,), "max_bars": (30,)},
                             lambda df, f, p: pd.Series(True, index=df.index))
    monkeypatch.setattr(library, "STRATEGIES", {"TEST": sd})
    monkeypatch.setattr(strategy, "STRATEGIES", {"TEST": sd})
    monkeypatch.setattr(strategy.calendar, "check", lambda s, d: {"blocking": [], "covered": True, "us_data": True})
    ctx = strategy.context_gates
    soft = {"TREND", "ZEITEBENEN", "VOLATILITAET", "SCHOCK", "MARKTPHASE", "QUARTALSZAHLEN", "GEGENPRUEFUNG"}

    def gates(*a, **k):
        # Marktabhängige Fragen sind separat getestet; hier geht es um den Ablauf.
        out = ctx(*a, **k)
        for c in out:
            if c.code in soft:
                c.ok = True
        return out

    monkeypatch.setattr(strategy, "context_gates", gates)
    with db() as s:
        s.execute(delete(Strategy))
        s.add(Strategy(key="TEST", fingerprint="fp", params=sd.combos()[0], state="PAPER", paper_since=NOW.date()))
        inst = s.scalar(select(Instrument).where(Instrument.key == "EXS1"))
        inst.fee_min, inst.active_source = 0.5, "ibkr"
        for other in s.scalars(select(Instrument).where(Instrument.key != "EXS1")):
            other.active = False
        data.upsert(s, inst, "1d", df, "ibkr", "BROKER")
        s.merge(DataStatus(instrument_id=inst.id, timeframe="1d", quality={"ok": True, "issues": [], "bars": 900}, crosscheck_pct=0.0, last_attempt=NOW))
        store.set_value(s, "capital", {"paper_start": 100_000.0, "configured": True})
        for v in ("PAPER", "LIVE"):
            pfm.snapshot(s, v, NOW.date() - timedelta(days=40), 100_000, 100_000)
        safety.set_safe_reasons(s, [])
    return df


def add_bar(db, o, h, lo, c, day=0):
    with db() as s:
        i = s.scalar(select(Instrument).where(Instrument.key == "EXS1"))
        ts = pd.Timestamp(NOW).floor("D") + pd.Timedelta(days=day)
        data.upsert(s, i, "1d", pd.DataFrame([[o, h, lo, c, 1e7]], columns=["open", "high", "low", "close", "volume"], index=[ts]), "ibkr", "BROKER")


def scan(db):
    with db() as s:
        r = strategy.scan(s)
        sig = s.get(Signal, (r["accepted"] + r["rejected"])[0])
        return sig, [g for g in sig.gates if g["blocks"]]


def test_paper_ablauf_bis_zum_stop(db, world):
    sig, blocked = scan(db)
    assert sig.accepted, blocked
    with db() as s:
        assert strategy.scan(s)["accepted"] == []  # dieselbe Kerze erzeugt nie ein zweites Signal
        p = s.scalar(select(Position))
        assert p.status == "ORDER" and p.venue == "PAPER"
        c, stop = p.planned_entry, p.stop
    add_bar(db, c, c * 1.002, c * 0.999, c)
    with db() as s:
        assert paper.process(s)["fills"] == 1
    gap = stop * 0.99
    add_bar(db, gap, gap * 1.001, gap * 0.999, gap, day=1)
    with db() as s:
        paper.process(s, NOW + timedelta(days=1))
        p = s.scalar(select(Position))
        assert p.status == "GESCHLOSSEN" and "Kurslücke" in p.exit_reason and p.exit_price < stop
        assert -p.pnl > p.planned_risk  # der Stop ist keine Garantie, und das wird ehrlich gebucht
        assert pfm.paper_value(s)["equity"] == pytest.approx(100_000 + p.pnl)


def test_gesperrte_strategie_und_unklare_daten_ergeben_ablehnung(db, world):
    with db() as s:
        s.scalar(select(Strategy)).state = "GESPERRT"
        s.scalar(select(DataStatus)).quality = {"ok": False, "issues": ["Lücke"], "bars": 900}
    sig, blocked = scan(db)
    assert not sig.accepted and sig.message.startswith("KEIN HANDEL") and {"STRATEGIE", "DATEN"} <= {b["code"] for b in blocked}
    with db() as s:
        assert s.scalar(select(Position)) is None


def test_wichtiger_termin_sperrt(db):
    from app.news import calendar

    with db() as s:
        s.add(EconEvent(day=NOW.date() + timedelta(days=1), name="Test-Zinsentscheid", region="EU", importance=3, source="Test"))
        s.flush()
        assert calendar.check(s, NOW.date())["blocking"]


def test_not_aus_verhindert_paper_ausfuehrung(db, world):
    scan(db)
    with db() as s:
        safety.activate_kill(s, "Test")
    c = world["close"].iloc[-1]
    add_bar(db, c, c, c, c)
    with db() as s:
        assert paper.process(s) == {"fills": 0, "exits": 0, "expired": 1}


@pytest.fixture
def ticket(db, world):
    fb = FakeBroker(float(world["close"].iloc[-1]))
    broker.use(fb)
    with db() as s:
        s.scalar(select(Strategy)).state = "LIVE_FAEHIG"
        safety.enable_mode_b(s, safety.CONFIRM_LIVE, [])
    scan(db)
    with db() as s:
        t = s.scalar(select(OrderTicket))
        assert t.status == "OFFEN", [c for c in t.recheck if c["blocks"]]
        assert not orders.releasable(t)  # ohne frische Prüfung keine Schaltfläche
    return fb


def ready(db):
    with db() as s:
        t = orders.recheck(s, 1)
        assert orders.releasable(t), [c for c in t.recheck if c["blocks"]]


def test_order_nur_nach_freigabe_und_nur_einmal(db, ticket):
    ready(db)
    assert ticket.placed == []
    t = orders.approve(1)
    assert t.status == "GESENDET" and len(ticket.placed) == 1
    _, qty, limit, target, stop, tag = ticket.placed[0]
    assert stop < limit < target and tag == "CPT-1"
    assert qty * (limit - stop) < 100  # 0,10 % von 100.000 €
    with pytest.raises(ValueError):
        orders.approve(1)
    assert len(ticket.placed) == 1


def test_ohne_neupruefung_keine_freigabe(db, ticket):
    with pytest.raises(ValueError):
        orders.approve(1)
    assert ticket.placed == []


@pytest.mark.parametrize("change", [
    {"px_factor": 1.03}, {"px_factor": 0.9}, {"age": 60}, {"hold": [bb.Holding("EXS1", 5, 100)]}, {"hold": [bb.Holding("FREMD", 5, 100)]},
    {"paper": False},
])
def test_abweichung_nach_klick_lehnt_ab(db, ticket, change):
    ready(db)
    ticket.px *= change.pop("px_factor", 1)
    ticket.__dict__.update(change)
    assert orders.approve(1).status == "ABGELEHNT" and ticket.placed == []


def test_kurzdaten_verfallen(db, ticket):
    ready(db)
    with pytest.raises(ValueError):
        orders.approve(1, now=datetime.now(UTC) + timedelta(minutes=6))


def test_not_aus_vor_dem_senden(db, ticket):
    ready(db)
    with db() as s:
        safety.activate_kill(s, "Test")
    assert orders.approve(1).status == "ABGELEHNT" and ticket.placed == []


def test_unklarer_status_loest_not_aus_aus(db, ticket):
    ready(db)
    ticket.mode = "unklar"
    assert orders.approve(1).status == "UNKLAR"
    with db() as s:
        assert safety.get(s).kill


def test_not_aus_storniert_einstieg_behaelt_schutzorders(db, ticket):
    ticket.orders = [bb.OpenOrder("1", "EXS1", "BUY", "LMT", 5, 0, "Submitted", False), bb.OpenOrder("3", "EXS1", "SELL", "STP", 5, 0, "PreSubmitted", True)]
    with db() as s:
        orders.review_pending(s)
    assert ticket.cancelled == ["1"]


def test_abgleich_live_position(db, ticket):
    ready(db)
    orders.approve(1)
    px, ts = ticket.px, datetime.now(UTC).isoformat()
    leg = lambda st, f=0, p=None: {"status": st, "filled": f, "avg_price": p, "commission": 1.0 if f else 0, "ts": ts if f else None}  # noqa: E731
    q = ticket.placed[0][1]
    ticket.hold = [bb.Holding("EXS1", q, px)]
    ticket.states = {"entry": leg("Filled", q, px), "stop": leg("Cancelled"), "target": leg("Submitted")}
    with db() as s:
        assert any("ohne aktiven Stop" in x for x in orders.sync_live(s))
    ticket.states["stop"] = leg("Filled", q, px * 0.97)
    with db() as s:
        orders.sync_live(s)
        p = s.scalar(select(Position).where(Position.venue == "LIVE"))
        assert p.status == "GESCHLOSSEN" and p.exit_reason == "Stop" and p.pnl == pytest.approx(-q * px * 0.03 - 2, rel=1e-6)


def test_altes_signal_wird_nicht_mehr_freigegeben(db, ticket):
    c = ticket.px
    add_bar(db, c, c, c, c)
    with db() as s:
        t = orders.recheck(s, 1)
        assert "SIGNAL" in {x["code"] for x in t.recheck if x["blocks"]}
        assert s.scalar(select(Bar).limit(1))
