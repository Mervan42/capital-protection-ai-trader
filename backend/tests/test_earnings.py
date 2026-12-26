from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from conftest import make_df
from pydantic import SecretStr
from sqlalchemy import select
from test_api import H, client, user  # noqa: F401
from test_data import fake

from app.core import store
from app.core.models import EarningsEvent, Fundamentals, Instrument, Notification, Position
from app.data import sec
from app.data.providers import DataError
from app.news import earnings as ea

D = date.fromisoformat
NOW = datetime.now(UTC)
TODAY = NOW.date()


def filing(form, filed, period, items=""):
    return {"form": form, "filed": D(filed), "items": items.split(","), "period": D(period), "accession": filed, "url": "https://www.sec.gov/x"}


def test_zahlentermin_wird_vom_vorabhinweis_unterschieden():
    fl = [filing("8-K", "2025-10-31", "2025-10-31", "2.02,7.01"), filing("10-Q", "2025-11-03", "2025-09-30"),
          filing("8-K", "2026-07-31", "2026-07-31", "2.02"), filing("10-Q", "2026-08-03", "2026-06-30"),
          filing("8-K", "2026-10-16", "2026-10-16", "2.02"),  # Vorabhinweis, zwei Wochen vor den Zahlen
          filing("8-K", "2026-08-20", "2026-08-20", "5.02")]
    assert [r["day"] for r in sec.releases(fl)] == [D("2026-07-31"), D("2025-10-31")]
    # Zahlen sind da, der ausführliche Bericht fehlt noch
    assert sec.releases([*fl, filing("8-K", "2026-10-30", "2026-10-30", "2.02,9.01")])[0]["day"] == D("2026-10-30")


def test_schaetzung_aus_dem_vorjahr():
    past = [D(x) for x in ("2025-10-30", "2026-01-29", "2026-04-30", "2026-07-30", "2026-11-02")]
    assert ea.estimate(past, D("2026-12-26")) == D("2027-01-28")
    assert ea.estimate(past, D("2027-02-20")) is None  # Zeitraum ohne Bericht verstrichen
    assert ea.estimate([], TODAY) is None and ea.estimate([D("2026-11-02")], D("2026-12-01")) == D("2027-11-01")


def fact(start, end, val, filed="2026-11-01"):
    return {"start": start, "end": end, "val": val, "filed": filed} if start else {"end": end, "val": val, "filed": filed}


def companyfacts(shares=100, eps=1.0):
    def flow(k):
        return [fact("2024-01-01", "2024-12-31", 300 * k), fact("2024-01-01", "2024-09-30", 210 * k), fact("2025-01-01", "2025-12-31", 400 * k), fact("2025-01-01", "2025-09-30", 280 * k),
                fact("2025-07-01", "2025-09-30", 100 * k), fact("2026-01-01", "2026-09-30", 330 * k), fact("2026-07-01", "2026-09-30", 111 * k, "2026-10-30"), fact("2026-07-01", "2026-09-30", 110 * k)]
    g = {"Revenues": flow(10), "NetIncomeLoss": flow(1), "OperatingIncomeLoss": flow(2), "EarningsPerShareDiluted": flow(eps / 100),
         "StockholdersEquity": [fact(None, "2026-09-30", 500)], "Assets": [fact(None, "2026-09-30", 2000)]}
    unit = lambda k: "USD/shares" if "PerShare" in k else "USD"  # noqa: E731
    return {"facts": {"us-gaap": {k: {"units": {unit(k): v}} for k, v in g.items()},
                      "dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [{"end": "2026-10-20", "filed": "2026-11-01", "val": shares}]}}}}}


def test_kennzahlen_ueber_zwoelf_monate():
    r = sec.fundamentals("AAPL", [companyfacts()])
    assert r["net_income"] == 400 + 330 - 280 and r["revenue"] == 4500 and r["net_income_before"] == 300 + 280 - 210
    assert r["eps"] == pytest.approx(4.5) and r["net_margin_pct"] == 10 and r["operating_margin_pct"] == 20 and r["equity_ratio_pct"] == 25
    assert r["free_cash_flow"] is None and r["dividends_per_share"] is None  # nicht gemeldet, nicht geschätzt
    q = {p["end"]: p["net_income"] for p in r["periods"]}
    assert q["2026-09-30"] == 110 and q["2025-12-31"] == 120  # spätere Fassung gilt; viertes Quartal = Jahr minus neun Monate
    v = ea.valuation(r, 45.0, "USD")
    assert v["pe"] == pytest.approx(10) and v["market_cap"] == 4500 and ea.valuation(r, 45.0, "EUR")["pe"] is None


def test_aktiensplit_verhindert_falsches_kgv():
    r = sec.fundamentals("AAPL", [companyfacts(shares=1000)])
    assert r["eps"] is None and "Aktiensplit" in r["notes"][0] and ea.valuation(r, 45.0, "USD")["pe"] is None


def test_kalender_erkennt_fehlermeldung_und_fremde_kuerzel():
    head = "symbol,name,reportDate,fiscalDateEnding,estimate,currency,timeOfTheDay\r\n"
    c = ea._calendar(head + "ALV,AUTOLIV INCORPORATED,2027-01-29,2026-12-31,3.56,USD,\r\nAAPL,APPLE INC,2027-02-04,2026-12-31,2.94,USD,\r\n", D("2026-12-26"))
    assert c == {"AAPL": D("2027-02-04")}
    for broken in (head + "I,n,f,o,r,m,a\r\n", '{"Information": "limit"}', ""):
        with pytest.raises(DataError):
            ea._calendar(broken, TODAY)


@pytest.fixture
def aapl(db):
    with db() as s:
        i = s.scalar(select(Instrument).where(Instrument.key == "AAPL"))
        store.set_value(s, "earnings", {"sec": {"AAPL": NOW.isoformat()}, "calendar_at": NOW.isoformat()})

        def put(status, days):
            s.add(EarningsEvent(instrument_id=i.id, day=TODAY + timedelta(days=days), status=status, source="Test"))
            s.flush()
        yield s, i, put


def test_ohne_termin_nicht_pruefbar(aapl):
    s, i, put = aapl
    assert ea.check(s, i, TODAY, live=True)[0] is None
    put("BESTAETIGT", 200)
    ok, text = ea.check(s, i, TODAY, live=True)
    assert ok is None and "dazwischen fehlt" in text


@pytest.mark.parametrize("status,days,expect", [
    ("BESTAETIGT", 5, False), ("BESTAETIGT", 6, True), ("BESTAETIGT", 0, False), ("BESTAETIGT", -1, False),
    ("GEMELDET", 12, False), ("GEMELDET", 13, True), ("GESCHAETZT", 21, False), ("GESCHAETZT", 22, True), ("GESCHAETZT", -10, False)])
def test_sperrfenster_je_verlaesslichkeit(aapl, status, days, expect):
    s, i, put = aapl
    put(status, days)
    assert ea.check(s, i, TODAY, live=False)[0] is expect


def test_echtes_geld_braucht_bestaetigung_oder_zwei_quellen(aapl):
    s, i, put = aapl
    put("GESCHAETZT", 40)
    assert ea.check(s, i, TODAY, live=False)[0] is True and ea.check(s, i, TODAY, live=True)[0] is None
    put("GEMELDET", 45)
    assert ea.check(s, i, TODAY, live=True)[0] is True
    store.set_value(s, "earnings", {"sec": {"AAPL": NOW.isoformat()}, "calendar_at": (NOW - timedelta(days=8)).isoformat()})
    assert ea.check(s, i, TODAY, live=True)[0] is None  # veralteter Kalender zählt nicht
    put("BESTAETIGT", 41)
    assert ea.check(s, i, TODAY, live=True)[0] is True


def test_widerspruch_der_quellen_ist_nicht_pruefbar(aapl):
    s, i, put = aapl
    put("GESCHAETZT", 40)
    put("GEMELDET", 70)
    ok, text = ea.check(s, i, TODAY, live=False)
    assert ok is None and "widersprechen" in text


def test_frisch_erschienene_zahlen_sperren_und_loeschen_die_erwartung(aapl):
    s, i, put = aapl
    put("VEROEFFENTLICHT", -1)
    put("GESCHAETZT", 3)
    assert ea.check(s, i, TODAY, live=False)[0] is False
    assert ea.check(s, i, TODAY + timedelta(days=1), live=False)[0] is None  # Termin erledigt, nächster unbekannt


def test_abruf_speichert_termine_und_zahlen(db, monkeypatch, settings):
    settings(sec_user_agent="Test test@example.org", alpha_vantage_api_key=SecretStr("k"))
    monkeypatch.setattr(sec.time, "sleep", lambda _: None)
    d = [TODAY - timedelta(days=x) for x in (330, 240, 150, 60)]
    calls = []

    def h(req):
        calls.append(req)
        if "alphavantage" in req.url.host:
            return httpx.Response(200, text=f"symbol,name,reportDate\nAAPL,APPLE,{TODAY + timedelta(days=35)}\nZZZ,X,{TODAY}\n")
        cik = int(req.url.path.split("CIK")[1][:10])
        if "companyfacts" in req.url.path:
            return httpx.Response(200, json=companyfacts())
        key = next(k for k, v in sec.COMPANIES.items() if cik in v)
        rows = [("8-K", x, "2.02,9.01", x) for x in d] + [("10-Q", x + timedelta(days=1), "", x - timedelta(days=30)) for x in d]
        return httpx.Response(200, json={"tickers": [key] if key != "XOM" else [], "filings": {"recent": {
            "form": [r[0] for r in rows], "filingDate": [str(r[1]) for r in rows], "items": [r[2] for r in rows], "reportDate": [str(r[3]) for r in rows],
            "accessionNumber": [f"0-{n}" for n in range(len(rows))], "primaryDocument": ["a.htm"] * len(rows)}}})

    fake(monkeypatch, h)
    with db() as s:
        text = ea.refresh(s)
        assert "fehlgeschlagen: XOM" in text and "1 Termine" in text  # veraltete Firmennummer fällt auf
        assert "gehört nicht mehr" in store.get_value(s, "earnings")["errors"]["XOM"]
        i = s.scalar(select(Instrument).where(Instrument.key == "AAPL"))
        ev = {e.status: e.day for e in s.scalars(select(EarningsEvent).where(EarningsEvent.instrument_id == i.id, EarningsEvent.status != "VEROEFFENTLICHT"))}
        assert ev == {"GESCHAETZT": d[0] + timedelta(days=364), "GEMELDET": TODAY + timedelta(days=35)}
        assert s.get(Fundamentals, i.id).report["net_income"] == 450
    facts = lambda: len([c for c in calls if "companyfacts" in c.url.path and "0001000184" not in c.url.path])  # noqa: E731 – SAP meldet in EUR und scheitert hier
    n = facts()
    with db() as s:
        ea.refresh(s)
        assert facts() == n == 6  # ohne neuen Bericht kein erneuter Abruf
        assert "Quartalszahlen Apple (gemeldet)" in [e["name"] for e in ea.upcoming(s, TODAY, 60)]


def test_kursreaktion_ohne_blick_in_die_zukunft():
    df = make_df(100)
    d = df.index[50].date()
    r = ea.reactions(df, [d, df.index[-1].date()])
    assert len(r) == 1 and r[0]["move_pct"] == pytest.approx((df["close"].iloc[51] / df["close"].iloc[49] - 1) * 100)


def test_hinweis_fuer_offene_position_nur_einmal(aapl):
    s, i, put = aapl
    put("BESTAETIGT", 3)
    s.add(Position(venue="PAPER", status="OFFEN", instrument_id=i.id, strategy_key="X", fingerprint="f", signal_ts=NOW, qty=1, planned_entry=1, max_entry=1, stop=1, target=1, max_bars=9, planned_risk=1))
    s.flush()
    assert ea.warn_positions(s) == "1 Hinweise" and ea.warn_positions(s) == "0 Hinweise"
    assert s.scalar(select(Notification.title).order_by(Notification.id.desc())) == "Quartalszahlen: AAPL"
    assert "Haltedauer" in ea.warnings(s, i, TODAY)[0]


def test_termin_eintragen_und_entfernen(user):  # noqa: F811
    day = str(TODAY + timedelta(days=40))
    post = lambda key, **b: user.post(f"/api/markets/{key}/earnings", json=b, headers=H)  # noqa: E731
    assert post("SIE", day=day, url="https://www.siemens.com/ir").status_code == 200
    assert post("SIE", day=day, url="javascript:alert(1)").status_code == 422
    assert post("SIE", day="2020-01-01", url="https://www.siemens.com/ir").status_code == 400
    assert post("BTC-EUR", day=day, url="https://www.siemens.com/ir").status_code == 400
    d = user.get("/api/markets/SIE").json()
    assert d["earnings"]["live"]["ok"] is True and d["fundamentals"]["available"] is False
    assert any(e["name"] == "Quartalszahlen Siemens (bestätigt)" for e in user.get("/api/news").json()["events"])
    eid = d["earnings"]["confirmed"][0]["id"]
    assert user.delete(f"/api/markets/ALV/earnings/{eid}", headers=H).status_code == 404
    assert user.delete(f"/api/markets/SIE/earnings/{eid}", headers=H).status_code == 200
    assert user.get("/api/markets/SIE").json()["earnings"]["live"]["ok"] is None
    assert "Termin für Quartalszahlen entfernt: SIE" in [e["title"] for e in user.get("/api/journal").json()["items"]]
