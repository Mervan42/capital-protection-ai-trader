"""Quartalszahlen: wann eine Aktie zuletzt berichtet hat, wann sie es voraussichtlich wieder tut und ob das einen Trade sperrt.

Drei Verlässlichkeiten für künftige Termine:
BESTAETIGT  vom Nutzer mit Link zur Seite des Unternehmens eingetragen
GEMELDET    Kalender von Alpha Vantage; der Dienst sagt nicht, ob das Unternehmen den Termin schon bestätigt hat
GESCHAETZT  Termin des Vorjahres plus 364 Tage, aus amtlichen SEC-Meldungen
"""

import csv
import io
from datetime import UTC, date, datetime, timedelta

import pandas as pd
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core import store
from app.core.config import get_settings
from app.core.models import EarningsEvent, Fundamentals, Instrument, Position
from app.core.notify import notify
from app.data import sec
from app.data.providers import DataError, _get

BEFORE, AFTER = 5, 1  # Sperre in Kalendertagen vor und nach dem Termin; danach ist die erste Kurslücke im Tageskurs enthalten
# Unsicherheit in Tagen. Schätzung: größter Fehler bei 151 echten Terminen von sieben US-Firmen waren 15 Tage (gemessen am 26.12.2026).
MARGIN = {"BESTAETIGT": 0, "GEMELDET": 7, "GESCHAETZT": 16}
MAX_GAP = 120  # Der nächste Bericht liegt nie weiter weg. Ist nur ein späterer bekannt, fehlt einer dazwischen.
CONFLICT = 21
MAX_AGE = timedelta(days=7)
# Nur geprüfte Zuordnungen: „ALV“ etwa ist dort Autoliv, nicht Allianz.
AV_SYMBOLS = {"AAPL", "MSFT", "JNJ", "PG", "KO", "XOM", "JPM", "SAP"}
WORD = {"BESTAETIGT": "bestätigt", "GEMELDET": "gemeldet", "GESCHAETZT": "geschätzt", "VEROEFFENTLICHT": "veröffentlicht"}


def _d(x: date) -> str:
    return x.strftime("%d.%m.%Y")


def _stocks(s: Session) -> dict[str, Instrument]:
    return {i.key: i for i in s.scalars(select(Instrument).where(Instrument.active, Instrument.asset_class == "AKTIE").order_by(Instrument.key))}


# --- Abruf ------------------------------------------------------------------

def estimate(past: list[date], today: date) -> date | None:
    """Nächster Termin aus dem Vorjahr. None, wenn das Vorjahr fehlt oder der geschätzte Zeitraum ohne Bericht verstrichen ist."""
    if not past:
        return None
    nxt = min((d + timedelta(days=364) for d in past if d + timedelta(days=364) > max(past) + timedelta(days=45)), default=None)
    return nxt if nxt and nxt >= today - timedelta(days=MARGIN["GESCHAETZT"]) else None


def _calendar(text: str, today: date) -> dict[str, date]:
    """Nächster Termin je Kürzel. Fehlermeldungen des Dienstes kommen teils als sinnlose CSV-Zeilen und werden als Fehler erkannt."""
    out: dict[str, date] = {}
    valid = 0
    for r in csv.DictReader(io.StringIO(text)):
        try:
            d = date.fromisoformat(r.get("reportDate") or "")
        except ValueError:
            continue
        valid += 1
        if r["symbol"] in AV_SYMBOLS and d >= today:
            out[r["symbol"]] = min(d, out.get(r["symbol"], d))
    if not valid:
        raise DataError("Alpha Vantage lieferte keinen Kalender (Schlüssel ungültig oder Tageskontingent verbraucht)")
    return out


def _replace(s: Session, iid: int, status: str, day: date | None, source: str) -> None:
    s.execute(delete(EarningsEvent).where(EarningsEvent.instrument_id == iid, EarningsEvent.status == status))
    if day:
        s.add(EarningsEvent(instrument_id=iid, day=day, status=status, source=source))


def refresh(s: Session, today: date | None = None) -> str:
    today = today or datetime.now(UTC).date()
    stocks, state, bad, new = _stocks(s), store.get_value(s, "earnings"), [], []
    checked, errors = dict(state.get("sec", {})), {}
    if get_settings().sec_user_agent:
        for key in [k for k in sec.COMPANIES if k in stocks]:
            i = stocks[key]
            try:
                fl = sec.filings(key)
                rel = sec.releases(fl)
                for r in rel[:12]:
                    s.execute(insert(EarningsEvent).values(instrument_id=i.id, day=r["day"], status="VEROEFFENTLICHT", source="SEC EDGAR", url=r["url"]).on_conflict_do_nothing())
                _replace(s, i.id, "GESCHAETZT", estimate([r["day"] for r in rel], today), "Vorjahrestermin laut SEC plus 364 Tage")
                last = next((f["accession"] for f in fl if f["form"] in ("10-Q", "10-K", "20-F")), "")
                row = s.get(Fundamentals, i.id)
                if last and (not row or row.accession != last):
                    rep = sec.fundamentals(key)
                    s.merge(Fundamentals(instrument_id=i.id, accession=last, report=rep, fetched_at=datetime.now(UTC)))
                    new.append(key)
                checked[key] = datetime.now(UTC).isoformat()
            except (DataError, KeyError, ValueError, TypeError) as e:
                errors[key] = str(e) or type(e).__name__
                bad.append(key)
        sec_text = f"SEC: {len(checked) - len(bad)} Firmen geprüft" + (f", neue Geschäftszahlen: {', '.join(new)}" if new else "") + (f", fehlgeschlagen: {', '.join(bad)}" if bad else "")
    else:
        sec_text = "SEC_USER_AGENT fehlt – keine Geschäftszahlen"
    av_at, k = state.get("calendar_at"), get_settings().alpha_vantage_api_key
    if k:
        try:
            cal = _calendar(_get("https://www.alphavantage.co/query", {"function": "EARNINGS_CALENDAR", "horizon": "6month", "apikey": k.get_secret_value()}).text, today)
            for key in AV_SYMBOLS & stocks.keys():
                _replace(s, stocks[key].id, "GEMELDET", cal.get(key), "Alpha Vantage")
            av_at, av_text = datetime.now(UTC).isoformat(), f"Alpha Vantage: {len(cal)} Termine"
        except DataError as e:
            errors["Alpha Vantage"] = av_text = str(e)
    else:
        av_text = "ALPHA_VANTAGE_API_KEY fehlt – Termine nur geschätzt"
    s.flush()
    store.set_value(s, "earnings", {"sec": checked, "calendar_at": av_at, "errors": errors})
    return f"{sec_text}; {av_text}"


# --- Auswertung ---------------------------------------------------------------

def _fresh(at: str | None, now: datetime) -> bool:
    return bool(at) and now - datetime.fromisoformat(at) < MAX_AGE


def _events(s: Session, inst: Instrument, today: date, now: datetime) -> dict[str, EarningsEvent]:
    """Je Status der maßgebliche Termin. Veraltete Abrufe zählen nicht."""
    st = store.get_value(s, "earnings")
    ok = {"GESCHAETZT": _fresh(st.get("sec", {}).get(inst.key), now), "GEMELDET": _fresh(st.get("calendar_at"), now), "BESTAETIGT": True, "VEROEFFENTLICHT": True}
    out: dict[str, EarningsEvent] = {}
    for e in s.scalars(select(EarningsEvent).where(EarningsEvent.instrument_id == inst.id).order_by(EarningsEvent.day)):
        if not ok[e.status]:
            continue
        if e.status == "VEROEFFENTLICHT":
            out[e.status] = e
        elif e.status not in out and e.day >= today - timedelta(days=AFTER if e.status == "BESTAETIGT" else MARGIN[e.status]):
            out[e.status] = e
    # Ein Termin, zu dem der Bericht schon erschienen ist, steht nicht mehr bevor.
    if last := out.get("VEROEFFENTLICHT"):
        for k in ("BESTAETIGT", "GEMELDET", "GESCHAETZT"):
            if k in out and out[k].day <= last.day + timedelta(days=MARGIN[k]):
                del out[k]
    return out


def best(ev: dict[str, EarningsEvent]) -> EarningsEvent | None:
    return next((ev[k] for k in ("BESTAETIGT", "GEMELDET", "GESCHAETZT") if k in ev), None)


def check(s: Session, inst: Instrument, today: date, live: bool, now: datetime | None = None) -> tuple[bool | None, str]:
    """False: Bericht im Sperrfenster. None: nicht verlässlich bekannt. True: kein Bericht in Reichweite."""
    ev = _events(s, inst, today, now or datetime.now(UTC))
    last = ev.pop("VEROEFFENTLICHT", None)
    if last and today <= last.day + timedelta(days=AFTER):
        return False, f"Zahlen am {_d(last.day)} erschienen, die erste Reaktion läuft noch."
    # Ein bestätigter Termin ersetzt die ungenaueren, ein gemeldeter ergänzt die Schätzung.
    use = {"BESTAETIGT": ev["BESTAETIGT"]} if "BESTAETIGT" in ev else ev
    for k, e in use.items():
        m = MARGIN[k]
        if e.day - timedelta(days=BEFORE + m) <= today <= e.day + timedelta(days=AFTER + m):
            return False, f"Quartalszahlen {WORD[k]} für {_d(e.day)}" + (f", Unsicherheit {m} Tage." if m else ".")
    e = best(ev)
    if not e:
        return None, "Kein künftiger Berichtstermin bekannt."
    if e.day > today + timedelta(days=MAX_GAP):
        return None, f"Nächster bekannter Termin {_d(e.day)} liegt zu weit weg, dazwischen fehlt vermutlich einer."
    days = [x.day for x in ev.values()]
    if (max(days) - min(days)).days > CONFLICT:
        return None, "Quellen widersprechen sich: " + ", ".join(f"{_d(x.day)} ({WORD[k]})" for k, x in ev.items()) + "."
    text = f"Nächste Quartalszahlen {WORD[e.status]} für {_d(e.day)}."
    if live and "BESTAETIGT" not in ev and len(ev) < 2:
        return None, text + " Für echtes Geld fehlt ein bestätigter Termin oder eine zweite Quelle."
    return True, text


def upcoming(s: Session, today: date, days: int) -> list[dict]:
    now, out = datetime.now(UTC), []
    for i in _stocks(s).values():
        ev = _events(s, i, today, now)
        ev.pop("VEROEFFENTLICHT", None)
        e = best(ev)
        if e and today <= e.day <= today + timedelta(days=days):
            out.append({"day": e.day, "name": f"Quartalszahlen {i.name} ({WORD[e.status]})", "region": "US" if i.currency == "USD" else "EU", "source": e.source, "importance": 2, "instrument": i.key})
    return sorted(out, key=lambda x: x["day"])


def reactions(df: pd.DataFrame, past: list[date]) -> list[dict]:
    """Kursänderung vom Schluss vor dem Berichtstag bis zum Schluss am Tag danach, unabhängig von der Uhrzeit des Berichts."""
    out = []
    for d in past:
        k = int(df.index.searchsorted(pd.Timestamp(d, tz="UTC")))
        if 0 < k and k + 1 < len(df):
            out.append({"day": d, "move_pct": float((df["close"].iloc[k + 1] / df["close"].iloc[k - 1] - 1) * 100)})
    return out


def detail(s: Session, inst: Instrument, df: pd.DataFrame, today: date) -> dict:
    ev = _events(s, inst, today, datetime.now(UTC))
    ok, text = check(s, inst, today, live=False)
    ok_live, text_live = check(s, inst, today, live=True)
    rows = s.scalars(select(EarningsEvent).where(EarningsEvent.instrument_id == inst.id).order_by(EarningsEvent.day.desc())).all()
    past = [e for e in rows if e.status == "VEROEFFENTLICHT"][:8]
    moves = {r["day"]: r["move_pct"] for r in reactions(df, [e.day for e in past])} if len(df) else {}
    return {
        "check": {"ok": ok, "text": text}, "live": {"ok": ok_live, "text": text_live},
        "next": [{"id": e.id, "day": e.day, "status": k, "source": e.source, "url": e.url, "margin": MARGIN[k]} for k, e in ev.items() if k != "VEROEFFENTLICHT"],
        "confirmed": [{"id": e.id, "day": e.day, "url": e.url} for e in reversed(rows) if e.status == "BESTAETIGT" and e.day >= today],
        "past": [{"day": e.day, "url": e.url, "move_pct": moves.get(e.day)} for e in past],
        "official": inst.key in sec.COMPANIES and inst.key not in sec.ANNUAL, "error": store.get_value(s, "earnings").get("errors", {}).get(inst.key),
    }


def valuation(rep: dict, close: float | None, currency: str) -> dict:
    """Bewertung zum letzten Schlusskurs. Nur bei gleicher Währung, bei Verlust gibt es kein KGV."""
    if close is None or rep["currency"] != currency:
        return {"pe": None, "market_cap": None, "dividend_yield_pct": None}
    return {"pe": close / rep["eps"] if rep["eps"] and rep["eps"] > 0 else None, "market_cap": close * rep["shares"] if rep["shares"] else None,
            "dividend_yield_pct": rep["dividends_per_share"] / close * 100 if rep["dividends_per_share"] else None}


def outdated(rep: dict, today: date) -> bool:
    return (today - date.fromisoformat(rep["period_end"])).days > (500 if rep["annual"] else 200)


def fundamentals(s: Session, inst: Instrument, close: float | None, today: date) -> dict:
    row = s.get(Fundamentals, inst.id)
    if row:
        return {"available": True, "source": "SEC EDGAR", "fetched_at": row.fetched_at, "outdated": outdated(row.report, today)} | row.report | valuation(row.report, close, inst.currency)
    if inst.key not in sec.COMPANIES:
        return {"available": False, "reason": "Für dieses Unternehmen gibt es keine amtliche, frei abrufbare Quelle. Die Zahlen stehen auf der Investor-Relations-Seite."}
    if not get_settings().sec_user_agent:
        return {"available": False, "reason": "SEC_USER_AGENT ist nicht eingetragen. Die SEC verlangt eine Kontaktangabe."}
    return {"available": False, "reason": store.get_value(s, "earnings").get("errors", {}).get(inst.key) or "Noch nicht abgerufen. Das geschieht beim nächsten Tageslauf."}


def warnings(s: Session, inst: Instrument, today: date) -> list[str]:
    """Sachliche Gegenargumente aus Terminen und Geschäftszahlen. Kein Kaufgrund, nur Vorsicht."""
    out = []
    if inst.asset_class != "AKTIE":
        return out
    ev = _events(s, inst, today, datetime.now(UTC))
    ev.pop("VEROEFFENTLICHT", None)
    if (e := best(ev)) and e.day <= today + timedelta(days=45):
        out.append(f"Quartalszahlen {WORD[e.status]} für {_d(e.day)} können in die Haltedauer fallen. Eine Kurslücke kann den Stop überspringen.")
    if row := s.get(Fundamentals, inst.id):
        r = row.report
        if outdated(r, today):
            out.append(f"Letzte Geschäftszahlen sind alt (Stand {_d(date.fromisoformat(r['period_end']))}).")
        if r["net_income"] is not None and r["net_income"] < 0:
            out.append("Das Unternehmen hat in den letzten zwölf Monaten Verlust gemacht.")
        if r["revenue_growth_pct"] is not None and r["revenue_growth_pct"] < 0:
            out.append(f"Der Umsatz schrumpft: {r['revenue_growth_pct']:.1f} % zum Vorjahr.".replace(".", ",", 1))
    return out


def warn_positions(s: Session, today: date | None = None) -> str:
    """Meldet einmal je Termin, wenn für eine offene Position Zahlen anstehen. Verkauft wird nie automatisch."""
    today = today or datetime.now(UTC).date()
    sent, n = store.get_value(s, "earnings_warned", {}), 0
    for p in s.scalars(select(Position).where(Position.status == "OFFEN")):
        i = s.get(Instrument, p.instrument_id)
        if i.asset_class != "AKTIE":
            continue
        ev = _events(s, i, today, datetime.now(UTC))
        ev.pop("VEROEFFENTLICHT", None)
        e = best(ev)
        if e and today <= e.day <= today + timedelta(days=BEFORE) and sent.get(str(p.id)) != e.day.isoformat():
            live = p.venue == "LIVE"
            notify(s, "WARNUNG" if live else "INFO", f"Quartalszahlen: {i.key}", f"{'Live' if live else 'Paper'}-Position {p.id}: Zahlen {WORD[e.status]} für {_d(e.day)}. "
                   "Eine Kurslücke kann den Stop überspringen." + (" Bitte selbst entscheiden." if live else ""))
            sent[str(p.id)] = e.day.isoformat()
            n += 1
    store.set_value(s, "earnings_warned", sent)
    return f"{n} Hinweise"
