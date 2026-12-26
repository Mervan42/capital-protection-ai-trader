"""Wirtschaftskalender. Notenbanktermine fest hinterlegt, US-Daten über die FRED-API (mit Schlüssel)."""

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core import store
from app.core.config import get_settings
from app.core.models import EconEvent

# Am 26.12.2026 mit den Originalseiten abgeglichen: federalreserve.gov/monetarypolicy/fomccalendars.htm und
# ecb.europa.eu/press/calendars/mgcgc. Die Fed nennt ihre Termine vorläufig, deshalb jährlich neu prüfen.
_CHECKED = "Originalkalender, Stand 26.12.2026"
FED = ["2027-01-27", "2027-03-17", "2027-04-28", "2027-06-09", "2027-07-28", "2027-09-15", "2027-11-17"]
ECB = ["2027-02-04", "2027-03-18", "2027-04-29", "2027-06-10", "2027-07-22", "2027-09-09", "2027-10-28", "2027-12-16"]
COVERAGE_UNTIL = date(2027, 12, 16)
FRED_RELEASES = {10: "US-Verbraucherpreise (CPI)", 50: "US-Arbeitsmarktbericht", 53: "US-Bruttoinlandsprodukt", 54: "US-PCE-Inflation"}
WINDOW_DAYS = 2


def _add(s: Session, day: date, name: str, region: str, importance: int, source: str) -> None:
    s.execute(insert(EconEvent).values(day=day, name=name, region=region, importance=importance, source=source)
              .on_conflict_do_update(index_elements=["day", "name"], set_={"source": source}))


def seed(s: Session) -> None:
    for d in FED:
        _add(s, date.fromisoformat(d), "Zinsentscheid US-Notenbank (FOMC)", "US", 3, f"Fed – {_CHECKED}")
    _add(s, date(2027, 10, 27), "Strategiesitzung US-Notenbank (FOMC)", "US", 3, f"Fed – {_CHECKED}")
    for d in ECB:
        _add(s, date.fromisoformat(d), "Zinsentscheid EZB", "EU", 3, f"EZB – {_CHECKED}")


def refresh(s: Session) -> str:
    key = get_settings().fred_api_key
    if not key:
        return "FRED_API_KEY fehlt – US-Konjunkturtermine nicht abgedeckt."
    from app.data.providers import _get

    for rid, name in FRED_RELEASES.items():
        rows = _get("https://api.stlouisfed.org/fred/release/dates", {
            "release_id": rid, "include_release_dates_with_no_data": "true", "sort_order": "desc", "limit": 40,
            "file_type": "json", "api_key": key.get_secret_value()}).json()["release_dates"]
        for r in rows:
            _add(s, date.fromisoformat(r["date"]), name, "US", 3, "FRED-API")
    store.set_value(s, "calendar", {"us_data_at": datetime.now(UTC).isoformat()})
    return "aktualisiert"


def upcoming(s: Session, today: date, days: int) -> list[EconEvent]:
    return list(s.scalars(select(EconEvent).where(EconEvent.day >= today, EconEvent.day <= today + timedelta(days=days)).order_by(EconEvent.day)))


def check(s: Session, today: date) -> dict:
    """blocking: Termin im Sperrfenster. covered: Notenbanktermine bekannt. us_data: US-Datentermine aktuell."""
    ev = [e for e in upcoming(s, today, WINDOW_DAYS) if e.importance >= 3]
    at = store.get_value(s, "calendar").get("us_data_at")
    us = bool(at and datetime.now(UTC) - datetime.fromisoformat(at) < timedelta(days=7))
    return {"blocking": [f"{e.day.strftime('%d.%m.')} {e.name}" for e in ev],
            "covered": today + timedelta(days=WINDOW_DAYS) <= COVERAGE_UNTIL, "us_data": us}
