"""Nachrichten ausschließlich aus Primärquellen (Notenbanken, Aufsicht, SEC). Texte Dritter gelten als Daten, nie als Anweisung."""

import hashlib
import html
import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

from defusedxml import ElementTree
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core import store
from app.core.config import get_settings
from app.core.models import NewsItem
from app.data.providers import DataError, _get

FEEDS = {
    "Europäische Zentralbank": "https://www.ecb.europa.eu/rss/press.html",
    "Federal Reserve – Geldpolitik": "https://www.federalreserve.gov/feeds/press_monetary.xml",
    "Federal Reserve – Aufsicht": "https://www.federalreserve.gov/feeds/press_bcreg.xml",
}
SEC_CIK = {"AAPL": 320193, "MSFT": 789019, "JNJ": 200406, "PG": 80424, "KO": 21344, "XOM": 34088, "JPM": 19617}
SEC_FORMS = {"8-K": "Ad-hoc-Meldung", "10-Q": "Quartalsbericht", "10-K": "Jahresbericht"}


def _text(x: str | None, n: int = 600) -> str | None:
    if not x:
        return None
    t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(x)))).strip()
    return (t[: n - 1] + "…" if len(t) > n else t) or None


def _when(x: str | None) -> datetime | None:
    if not x:
        return None
    try:
        d = parsedate_to_datetime(x)
    except (ValueError, TypeError):
        try:
            d = datetime.fromisoformat(x)
        except ValueError:
            return None
    return (d if d.tzinfo else d.replace(tzinfo=UTC)).astimezone(UTC)


def parse_feed(xml: str) -> list[dict]:
    """RSS 2.0, RSS 1.0 (RDF) und Atom. Meldungen ohne Zeitpunkt, Titel oder https-Link werden verworfen."""
    out = []
    for it in ElementTree.fromstring(xml.encode()).iter():
        if it.tag.split("}")[-1] not in ("item", "entry"):
            continue
        v: dict = {}
        for c in it:
            k = c.tag.split("}")[-1]
            v.setdefault(k, c.get("href") if k == "link" and c.get("href") else c.text)
        ts = _when(v.get("pubDate") or v.get("date") or v.get("published") or v.get("updated"))
        title, link = _text(v.get("title"), 300), (v.get("link") or "").strip()
        if ts and title and link.startswith("https://"):
            out.append({"title": title, "url": link, "summary": _text(v.get("description") or v.get("summary")), "published_at": ts})
    return out


def _store(s: Session, source: str, items: list[dict]) -> int:
    n = 0
    for i in items:
        if i["published_at"] > datetime.now(UTC).replace(microsecond=0) and (i["published_at"] - datetime.now(UTC)).days >= 1:
            continue
        uid = hashlib.sha256((source + i["url"] + i["title"]).encode()).hexdigest()
        n += s.scalar(insert(NewsItem).values(uid=uid, source=source, primary_source=True, **i)
                       .on_conflict_do_nothing(index_elements=["uid"]).returning(NewsItem.id)) is not None
    return n


def _sec() -> list[dict]:
    ua, items = get_settings().sec_user_agent, []
    for sym, cik in SEC_CIK.items():
        r = _get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", headers={"User-Agent": ua}).json()["filings"]["recent"]
        for form, d, acc, doc in list(zip(r["form"], r["filingDate"], r["accessionNumber"], r["primaryDocument"], strict=True))[:60]:
            if form in SEC_FORMS:
                items.append({"title": f"{sym}: {SEC_FORMS[form]} ({form})", "summary": None, "published_at": datetime.fromisoformat(d).replace(tzinfo=UTC),
                              "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{doc}"})
    return items


def refresh(s: Session) -> dict:
    status = {}
    jobs = {name: (lambda u=url: parse_feed(_get(u).text)) for name, url in FEEDS.items()}
    if get_settings().sec_user_agent:
        jobs["SEC EDGAR"] = _sec
    else:
        status["SEC EDGAR"] = {"ok": False, "detail": "SEC_USER_AGENT fehlt", "at": None}
    for name, job in jobs.items():
        try:
            n = _store(s, name, job())
            status[name] = {"ok": True, "detail": f"{n} neue Meldungen", "at": datetime.now(UTC).isoformat()}
        except (DataError, ElementTree.ParseError, KeyError, ValueError) as e:
            status[name] = {"ok": False, "detail": str(e) or type(e).__name__, "at": datetime.now(UTC).isoformat()}
    store.set_value(s, "news_status", status)
    return status
