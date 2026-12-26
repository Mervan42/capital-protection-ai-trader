"""Ablaufsteuerung. Jeder Schritt läuft in eigener Transaktion; ein Fehler stoppt Folgeschritte nicht unbemerkt, sondern wird protokolliert."""

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.ai import service as ai
from app.analysis import market
from app.brokers.base import BrokerError
from app.brokers.manager import broker
from app.core import safety, store
from app.core.config import get_settings
from app.core.db import session_scope
from app.core.events import bus
from app.core.models import Instrument, NewsItem
from app.core.notify import notify
from app.data import catalog
from app.data import service as data
from app.journal import service as journal
from app.learning import report
from app.learning import service as learning
from app.monitoring import service as monitoring
from app.news import calendar, earnings
from app.news import service as news
from app.paper import portfolio as pfm
from app.paper import service as paper
from app.risk import limits
from app.strategy import service as strategy
from app.strategy.library import STRATEGIES

log = logging.getLogger("cpt.pipeline")
_running: dict[str, threading.Lock] = {}


def bootstrap() -> None:
    with session_scope() as s:
        catalog.seed(s)
        calendar.seed(s)
        strategy.sync(s)
        if not store.get_value(s, safety.KEY):
            store.set_value(s, safety.KEY, {"mode": "A", "kill": False, "kill_reason": None, "kill_at": None, "safe_reasons": ["Noch keine Sicherheitsprüfung gelaufen."]})
            journal.log(s, "SYSTEM", "Plattform eingerichtet – Modus A (absoluter Kapitalschutz) aktiv", {})
            pfm.snapshot(s, "PAPER", datetime.now(UTC).date(), pfm.paper_capital(s)["paper_start"], pfm.paper_capital(s)["paper_start"])
        safety.to_mode_a(s, "Neustart der Anwendung")


def _record(name: str, ok: bool, detail: str, started: datetime) -> None:
    with session_scope() as s:
        j = store.get_value(s, "jobs", lock=True)
        j[name] = {"ok": ok, "detail": detail[:500], "started": started.isoformat(), "finished": datetime.now(UTC).isoformat()}
        store.set_value(s, "jobs", j)
        if not ok:
            journal.log(s, "FEHLER", f"Aufgabe {name} fehlgeschlagen", {"fehler": detail[:500]})
    bus.publish("job", {"name": name, "ok": ok, "detail": detail[:500]})


_WORDS = {"findings": "Erkenntnisse", "proposals": "Vorschläge", "rejections": "Ablehnungsgründe", "checked": "geprüft", "accepted": "angenommen", "rejected": "abgelehnt",
          "fills": "Käufe", "exits": "Verkäufe", "expired": "verfallen", "ok": "unversehrt", "entries": "Einträge", "broken_at": "beschädigt ab"}


def _text(r) -> str:
    """Ergebnis eines Schritts lesbar machen; Listen erscheinen als Anzahl."""
    if isinstance(r, dict):
        return ", ".join(f"{_WORDS.get(k, k)}: {len(v) if isinstance(v, list | dict) else {True: 'ja', False: 'nein', None: '–'}[v] if v is None or isinstance(v, bool) else v}" for k, v in r.items()) or "erledigt"
    if isinstance(r, list):
        return "; ".join(map(str, r)) or "keine Beanstandung"
    return "erledigt" if r is None else str(r)


def step(name: str, fn: Callable, *a) -> bool:
    t = datetime.now(UTC)
    try:
        with session_scope() as s:
            r = fn(s, *a)
        _record(name, True, _text(r), t)
        return True
    except Exception as e:
        log.exception("Schritt %s", name)
        _record(name, False, f"{type(e).__name__}: {e}", t)
        return False


def _ingest(classes: set[str] | None = None) -> None:
    with session_scope() as s:
        ids = [(i.id, i.key) for i in s.scalars(select(Instrument).where(Instrument.active).order_by(Instrument.id)) if not classes or i.asset_class in classes]
    t, errs = datetime.now(UTC), []
    for iid, key in ids:
        try:
            with session_scope() as s:
                st = data.ingest(s, s.get(Instrument, iid))
                if st.last_error:
                    errs.append(key)
        except Exception as e:
            log.exception("Ingest %s", key)
            errs.append(f"{key} ({type(e).__name__})")
    _record("daten" if not classes else "daten_krypto", len(errs) < len(ids), f"{len(ids) - len(errs)} von {len(ids)} Reihen aktuell" + (f"; ohne Daten: {', '.join(errs)}" if errs else ""), t)


def refresh_market(s) -> str:
    lim = limits.current(s)
    ms = []
    for i in s.scalars(select(Instrument).where(Instrument.active).order_by(Instrument.asset_class, Instrument.key)):
        a = market.analyze(s, i)
        if i.tradable and a.get("atr_pct"):
            a["min_capital"] = strategy.min_capital(i, a["atr_pct"] / 100, data.fx_at(data.fx_to_eur(s, i.currency), datetime.now(UTC)), lim)
        ms.append(a)
    store.set_value(s, "market", journal.clean({"at": datetime.now(UTC).isoformat(), "markets": ms}))
    return f"{sum(m['available'] for m in ms)} von {len(ms)} Märkten auswertbar"


def refresh_news(s) -> dict:
    st = news.refresh(s)
    if ai.available():
        rows = s.scalars(select(NewsItem).where(NewsItem.ki.is_(None), NewsItem.published_at > datetime.now(UTC) - timedelta(days=3)).order_by(NewsItem.published_at.desc()).limit(20)).all()
        try:
            notes = ai.annotate_news([{"id": n.id, "titel": n.title, "text": n.summary, "quelle": n.source} for n in rows])
            for n in rows:
                n.ki = notes.get(n.id)
        except ai.AiUnavailable as e:
            log.warning("KI-Zusammenfassung nicht möglich: %s", e)
    return {k: v["detail"] for k, v in st.items()}


def _live_time_exits(s) -> None:
    """Zeitliche Ausstiege werden live nie automatisch ausgeführt, nur gemeldet."""
    for p in pfm.open_positions(s, "LIVE"):
        if p.status == "OFFEN" and len(data.load(s, p.instrument_id, start=p.entry_ts)) == p.max_bars:
            notify(s, "WARNUNG", "Haltedauer erreicht", f"Live-Position {p.id} hat die maximale Haltedauer der Strategie erreicht. Bitte selbst entscheiden.")


def _verify(s) -> dict:
    r = journal.verify_chain(s)
    store.set_value(s, "journal_check", r | {"at": datetime.now(UTC).isoformat()})
    return r


def exclusive(name: str, fn: Callable[[], None]) -> bool:
    lock = _running.setdefault(name, threading.Lock())
    if not lock.acquire(blocking=False):
        return False
    try:
        fn()
        return True
    finally:
        lock.release()


def daily_cycle() -> None:
    def run() -> None:
        _ingest()
        step("kalender", calendar.refresh)
        step("quartalszahlen", earnings.refresh)
        step("nachrichten", refresh_news)
        step("journalpruefung", _verify)
        step("ueberwachung", monitoring.run)
        step("paper", paper.process)
        step("marktanalyse", refresh_market)
        step("signale", strategy.scan)
        step("prognosen", learning.make_forecasts)
        step("lernen", learning.daily_review)
        step("haltedauer", _live_time_exits)
        step("zahlenwarnung", earnings.warn_positions)
        step("bericht", lambda s: report.build(s).day)
        with session_scope() as s:
            store.set_value(s, "daily_cycle", {"at": datetime.now(UTC).isoformat()})

    exclusive("daily", run)


def crypto_cycle() -> None:
    def run() -> None:
        _ingest({"KRYPTO"})
        step("marktanalyse", refresh_market)

    if not _running.setdefault("daily", threading.Lock()).locked():
        exclusive("crypto", run)


def monitor_cycle() -> None:
    def run() -> None:
        c = get_settings()
        if (c.ibkr_enabled or c.mt5_enabled) and not broker.connected():
            try:
                broker.connect()
            except BrokerError as e:
                log.info("Broker: %s", e)
        try:
            with session_scope() as s:
                monitoring.run(s)
        except Exception:
            log.exception("Überwachung")

    exclusive("monitor", run)


def news_cycle() -> None:
    exclusive("news", lambda: step("nachrichten", refresh_news))


def validate_all(keys: list[str] | None = None) -> None:
    def run() -> None:
        for k in keys or list(STRATEGIES):
            step(f"backtest_{k}", lambda s, k=k: "bestanden" if strategy.run_validation(s, k).passed else "nicht bestanden")

    exclusive("validate", run)
