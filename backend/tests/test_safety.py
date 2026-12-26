import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import text

from app.brokers.base import Broker
from app.brokers.ibkr import IbkrBroker
from app.brokers.mt5 import Mt5Broker
from app.core import safety, store
from app.core.models import JournalEntry
from app.core.types import Mode
from app.journal import service as journal
from app.monitoring import service as monitoring
from app.paper import portfolio as pfm
from app.risk import engine as risk
from app.risk.limits import RiskLimits

APP = Path(__file__).parent.parent / "app"


def test_modus_a_ist_standard(db):
    with db() as s:
        st = safety.get(s)
        assert st.mode is Mode.A and not st.live_allowed


def test_unlesbarer_zustand_heisst_modus_a_und_gesperrt(db):
    with db() as s:
        store.set_value(s, safety.KEY, {"mode": "XYZ"})
        st = safety.get(s)
        assert st.mode is Mode.A and not st.new_orders_allowed


def test_modus_b_braucht_alle_drei_sperren(db, settings):
    with db() as s:
        safety.set_safe_reasons(s, [])
        with pytest.raises(ValueError, match="exakt"):
            safety.enable_mode_b(s, "ja", [])
        with pytest.raises(ValueError, match="ALLOW_LIVE_MODE"):
            safety.enable_mode_b(s, safety.CONFIRM_LIVE, [])
        settings(allow_live_mode=True)
        with pytest.raises(ValueError, match="Strategie"):
            safety.enable_mode_b(s, safety.CONFIRM_LIVE, ["Keine Strategie bestanden."])
        safety.enable_mode_b(s, safety.CONFIRM_LIVE, [])
        assert safety.get(s).live_allowed


def test_not_aus_blockiert_und_bleibt_nach_aufhebung_in_modus_a(db, settings):
    settings(allow_live_mode=True)
    with db() as s:
        safety.set_safe_reasons(s, [])
        safety.enable_mode_b(s, safety.CONFIRM_LIVE, [])
        safety.activate_kill(s, "Test")
        st = safety.get(s)
        assert st.kill and st.mode is Mode.A and not st.new_orders_allowed
        with pytest.raises(ValueError):
            safety.enable_mode_b(s, safety.CONFIRM_LIVE, [])
        with pytest.raises(ValueError):
            safety.release_kill(s, "falsch", "")
        safety.release_kill(s, safety.CONFIRM_RELEASE, "ok")
        assert safety.get(s).mode is Mode.A


def test_neustart_und_sicherer_zustand_beenden_modus_b(db, settings):
    from app import pipeline

    settings(allow_live_mode=True)
    for trigger in ("neustart", "zustand"):
        with db() as s:
            safety.set_safe_reasons(s, [])
            safety.enable_mode_b(s, safety.CONFIRM_LIVE, [])
        if trigger == "neustart":
            pipeline.bootstrap()
        else:
            with db() as s:
                safety.set_safe_reasons(s, ["Datenfehler"])
        with db() as s:
            assert safety.get(s).mode is Mode.A


def test_ohne_marktdaten_sicherer_zustand(db):
    with db() as s:
        assert "Keine Marktdaten geladen." in monitoring.run(s)
        assert not safety.get(s).new_orders_allowed


def test_fehler_in_der_ueberwachung_sperrt(db, monkeypatch):
    monkeypatch.setattr(monitoring, "findings", lambda *a: 1 / 0)
    with db() as s:
        monitoring.run(s)
        assert "ZeroDivisionError" in safety.get(s).safe_reasons[0]


def test_journal_ist_unveraenderlich_und_kette_erkennt_manipulation(db):
    with db() as s:
        for i in range(5):
            journal.log(s, "TEST", f"Eintrag {i}", {"wert": 0.1 * i, "text": "äöü"})
        assert journal.verify_chain(s)["ok"]
    for sql in ("UPDATE journal SET title='x'", "DELETE FROM journal", "TRUNCATE journal"):
        with pytest.raises(Exception, match="unveraenderlich"), db() as s:
            s.execute(text(sql))
    with db() as s:
        s.execute(text("ALTER TABLE journal DISABLE TRIGGER journal_no_change"))
        s.execute(text("UPDATE journal SET title='gefälscht' WHERE id=3"))
    with db() as s:
        r = journal.verify_chain(s)
        assert not r["ok"] and r["broken_at"] == 3
        assert s.get(JournalEntry, 3)


def test_verlustsperre_haelt_bis_periodenende(db):
    d = date(2026, 3, 4)  # Mittwoch
    with db() as s:
        pf = risk.Portfolio(9_940, 9_940, 10_000, 10_000, 10_000)
        got = pfm.update_locks(s, "PAPER", pf, RiskLimits(), d)
        assert got == {"tag": "2026-03-05", "woche": "2026-03-09"}
        assert pfm.locks(s, "PAPER", d + timedelta(days=1)) == {"woche": "2026-03-09"}
        assert pfm.locks(s, "PAPER", date(2026, 3, 9)) == {}


def test_keine_auszahlung_und_nur_ein_weg_zur_order():
    for cls in (Broker, IbkrBroker, Mt5Broker):
        assert not [m for m in dir(cls) if re.search(r"withdraw|transfer|auszahl|payout|deposit", m, re.I)]
    callers = {p.relative_to(APP).as_posix() for p in APP.rglob("*.py") if re.search(r"orders\.approve\(|\bapprove\(tid|place_bracket\(", p.read_text())}
    assert callers == {"api/routes.py", "orders/service.py", "brokers/base.py", "brokers/ibkr.py"}
    assert "approve" not in (APP / "pipeline.py").read_text() and "approve" not in (APP / "main.py").read_text()


def test_kein_geheimnis_im_quelltext():
    pat = re.compile(r"sk-ant-[\w-]{8,}|(password|api_key|secret)\s*=\s*[\"'][^\"']{6,}[\"']", re.I)
    assert not [p for p in APP.rglob("*.py") if pat.search(p.read_text())]


def test_zeitangaben_sind_utc(db):
    with db() as s:
        e = journal.log(s, "TEST", "Zeit", {})
        assert abs((e.ts - datetime.now(UTC)).total_seconds()) < 5
