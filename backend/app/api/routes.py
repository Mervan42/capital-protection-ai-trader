import csv
import io
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import pipeline, status_info
from app.ai import service as ai
from app.analysis import indicators as ind
from app.analysis import market as market_mod
from app.api.auth import check_password, require_user
from app.brokers.base import BrokerError
from app.brokers.manager import broker
from app.core import safety, store
from app.core.config import get_settings
from app.core.db import get_session, session_scope
from app.core.models import (
    BacktestRun,
    DailyReport,
    DataStatus,
    EarningsEvent,
    Instrument,
    JournalEntry,
    NewsItem,
    Notification,
    OrderTicket,
    Position,
    Signal,
    Strategy,
)
from app.data import service as data
from app.data.providers import PROVIDERS, DataError
from app.journal import service as journal
from app.learning import service as learning
from app.news import calendar, earnings
from app.orders import service as orders
from app.paper import portfolio as pfm
from app.paper import service as paper
from app.paper.stats import venue_stats
from app.risk import engine as risk
from app.risk import limits
from app.strategy import service as strategy
from app.strategy.library import STRATEGIES

router = APIRouter(prefix="/api", dependencies=[Depends(require_user)])


def bad(e: Exception, code: int = 400) -> HTTPException:
    return HTTPException(code, str(e))


def _names(s: Session) -> dict[int, Instrument]:
    return {i.id: i for i in s.scalars(select(Instrument))}


def _signal(x: Signal, names: dict[int, Instrument]) -> dict:
    i = names[x.instrument_id]
    return {"id": x.id, "created_at": x.created_at, "bar_ts": x.bar_ts, "instrument": i.key, "name": i.name, "asset_class": i.asset_class,
            "strategy": x.strategy_key, "strategy_name": STRATEGIES[x.strategy_key].name if x.strategy_key in STRATEGIES else x.strategy_key,
            "accepted": x.accepted, "message": x.message, "proposal": x.proposal, "gates": x.gates, "expires_at": x.expires_at}


def _position(p: Position, names: dict[int, Instrument], mark: tuple[float, float] | None = None) -> dict:
    i = names[p.instrument_id]
    d = {k: getattr(p, k) for k in ("id", "venue", "status", "strategy_key", "qty", "planned_entry", "stop", "target", "entry_ts", "entry_price", "exit_ts",
                                    "exit_price", "exit_reason", "planned_risk", "costs", "pnl", "bars_held", "max_bars", "created_at")}
    d |= {"instrument": i.key, "currency": i.currency}
    if mark and p.status == "OFFEN":
        d["last"], d["open_pnl"] = mark[0], p.qty * (mark[0] * mark[1] - p.entry_price * p.entry_fx) - p.costs
    return d


def _performance(s: Session, venue: str, equity: float, start: float | None) -> dict:
    st = pfm.period_starts(s, venue, datetime.now(UTC).date())
    pct = lambda a: None if not a else (equity / a - 1) * 100  # noqa: E731
    return {"day": pct(st["day"]), "week": pct(st["week"]), "month": pct(st["month"]), "total": pct(start)}


@router.get("/dashboard")
def dashboard(s: Session = Depends(get_session)) -> dict:
    now, names = datetime.now(UTC), _names(s)
    v, cap, lim = pfm.paper_value(s), pfm.paper_capital(s), limits.current(s)
    pf = pfm.risk_portfolio(s, "PAPER", now.date())
    live = None
    if broker.connected():
        try:
            a = broker.account()
            live = {"equity": a.equity, "cash": a.cash, "currency": a.currency, "is_paper": a.is_paper, "performance": _performance(s, "LIVE", a.equity, None)}
        except BrokerError as e:
            live = {"error": str(e)}
    snap = store.get_value(s, "market")
    slim = [{k: m.get(k) for k in ("key", "name", "asset_class", "currency", "available", "close", "change", "regime", "ts")} | {"ok": m["quality"]["ok"]}
            for m in snap.get("markets", [])]
    st = safety.get(s)
    q = lambda acc: [_signal(x, names) for x in s.scalars(select(Signal).where(Signal.accepted == acc).order_by(Signal.id.desc()).limit(6))]  # noqa: E731
    return {
        "paper": {"equity": v["equity"], "cash": v["cash"], "start": cap["paper_start"], "performance": _performance(s, "PAPER", v["equity"], cap["paper_start"]),
                  "positions": [_position(p, names, (px, fx)) for p, _, px, fx in v["rows"]]},
        "live": live, "markets": slim, "markets_at": snap.get("at"),
        "news": [_news(n) for n in s.scalars(select(NewsItem).order_by(NewsItem.published_at.desc()).limit(6))],
        "accepted": q(True), "rejected": q(False),
        "ai": {"rules": "aktiv", "language_model": get_settings().ki_model if ai.available() else None,
               "strategies": [{"key": r.key, "name": STRATEGIES[r.key].name, "state": r.state, "reason": r.state_reason} for r in s.scalars(select(Strategy).order_by(Strategy.id)) if r.key in STRATEGIES],
               "last_cycle": store.get_value(s, "daily_cycle").get("at")},
        "risk": {"states": risk.loss_state(pf, lim), "open_risk_pct": sum(x.risk for x in pf.positions) / pf.equity * 100, "open_risk_limit": lim.open_risk_pct, "locks": pf.locks},
        "safety": _safety(s, st), "broker": asdict(broker.info()),
        "events": _dates(s, 21),
    }


def _dates(s: Session, days: int) -> list[dict]:
    today = datetime.now(UTC).date()
    ev = [{"day": e.day, "name": e.name, "region": e.region, "source": e.source, "importance": e.importance, "instrument": None} for e in calendar.upcoming(s, today, days)]
    return sorted(ev + earnings.upcoming(s, today, days), key=lambda e: e["day"])


def _news(n: NewsItem) -> dict:
    return {"id": n.id, "source": n.source, "primary": n.primary_source, "title": n.title, "summary": n.summary, "url": n.url,
            "published_at": n.published_at, "ki": n.ki}


def _safety(s: Session, st: safety.SafetyState) -> dict:
    return {"mode": st.mode.value, "kill": st.kill, "kill_reason": st.kill_reason, "kill_at": st.kill_at, "safe_reasons": st.safe_reasons,
            "server_allows_live": get_settings().allow_live_mode, "monitor": store.get_value(s, "monitor")}


# --- Märkte ---------------------------------------------------------------

@router.get("/markets")
def markets(s: Session = Depends(get_session)) -> dict:
    return store.get_value(s, "market", {"at": None, "markets": []})


def _instrument(s: Session, key: str) -> Instrument:
    i = s.scalar(select(Instrument).where(Instrument.key == key))
    if not i:
        raise HTTPException(404, "Instrument unbekannt.")
    return i


@router.get("/markets/{key}")
def market_detail(key: str, days: int = Query(260, ge=30, le=2000), s: Session = Depends(get_session)) -> dict:
    i = _instrument(s, key)
    df = data.load(s, i.id)
    out = {"analysis": journal.clean(market_mod.analyze(s, i)), "bars": [], "forecast": learning.regime_probability(df) if len(df) else None}
    # Aus dem letzten Tageslauf, damit Liste und Detailseite denselben Wert zeigen.
    row = next((m for m in store.get_value(s, "market").get("markets", []) if m["key"] == key), {})
    out["analysis"]["min_capital"] = row.get("min_capital")
    if len(df):
        c = df["close"]
        ov = {f"ema{n}": ind.ema(c, n) for n in (20, 50, 200)} | {"rsi": ind.rsi(c)}
        for ts, r in df.iloc[-days:].iterrows():
            out["bars"].append({"t": str(ts.date()), "o": r.open, "h": r.high, "l": r.low, "c": r.close, "v": None if r.volume != r.volume else r.volume}
                               | {k: None if x.loc[ts] != x.loc[ts] else float(x.loc[ts]) for k, x in ov.items()})
    if i.asset_class == "AKTIE":
        today = datetime.now(UTC).date()
        out["earnings"] = earnings.detail(s, i, df, today)
        out["fundamentals"] = earnings.fundamentals(s, i, float(df["close"].iloc[-1]) if len(df) else None, today)
    return out


class EarningsIn(BaseModel):
    day: date
    url: str = Field(max_length=500, pattern=r"^https://[^\s/]+\.[^\s]+$")


@router.post("/markets/{key}/earnings")
def earnings_add(key: str, body: EarningsIn, s: Session = Depends(get_session)) -> dict:
    """Vom Nutzer bestätigter Termin. Die Quelle ist Pflicht, damit der Eintrag nachprüfbar bleibt."""
    i, today = _instrument(s, key), datetime.now(UTC).date()
    if i.asset_class != "AKTIE":
        raise HTTPException(400, "Quartalszahlen gibt es nur bei Aktien.")
    if not today <= body.day <= today + timedelta(days=400):
        raise HTTPException(400, "Der Termin muss in den nächsten 400 Tagen liegen.")
    e = s.scalar(select(EarningsEvent).where(EarningsEvent.instrument_id == i.id, EarningsEvent.day == body.day, EarningsEvent.status == "BESTAETIGT"))
    if e:
        e.url = body.url
    else:
        s.add(EarningsEvent(instrument_id=i.id, day=body.day, status="BESTAETIGT", source="Von Ihnen eingetragen", url=body.url))
    journal.log(s, "DATEN", f"Termin für Quartalszahlen eingetragen: {key}", {"tag": body.day.isoformat(), "quelle": body.url})
    return {"ok": True}


@router.delete("/markets/{key}/earnings/{eid}")
def earnings_delete(key: str, eid: int, s: Session = Depends(get_session)) -> dict:
    i = _instrument(s, key)
    e = s.get(EarningsEvent, eid)
    if not e or e.instrument_id != i.id or e.status != "BESTAETIGT":
        raise HTTPException(404, "Termin nicht gefunden.")
    journal.log(s, "DATEN", f"Termin für Quartalszahlen entfernt: {key}", {"tag": e.day.isoformat(), "quelle": e.url})
    s.delete(e)
    return {"ok": True}


@router.post("/markets/{key}/import")
async def market_import(key: str, request: Request) -> dict:
    raw = await request.body()
    if len(raw) > 20_000_000:
        raise HTTPException(413, "Datei zu groß.")
    with session_scope() as s:
        i = _instrument(s, key)
        try:
            q = data.import_csv(s, i, raw)
        except (DataError, ValueError) as e:
            raise bad(e) from e
        journal.log(s, "DATEN", f"CSV-Import für {key}", {"kerzen": q["bars"], "probleme": q["issues"]})
        return q


# --- Signale und Vorlagen -------------------------------------------------

@router.get("/signals")
def signals(accepted: bool | None = None, limit: int = Query(100, le=500), s: Session = Depends(get_session)) -> list[dict]:
    q = select(Signal).order_by(Signal.id.desc()).limit(limit)
    if accepted is not None:
        q = q.where(Signal.accepted == accepted)
    names = _names(s)
    return [_signal(x, names) for x in s.scalars(q)]


def _ticket(t: OrderTicket) -> dict:
    return {k: getattr(t, k) for k in ("id", "created_at", "status", "data", "expires_at", "recheck", "broker", "broker_is_paper", "broker_ref")} | {
        "releasable": orders.releasable(t)}


@router.get("/tickets")
def tickets(s: Session = Depends(get_session)) -> list[dict]:
    return [_ticket(t) for t in strategy.open_tickets(s)]


@router.post("/tickets/{tid}/recheck")
def ticket_recheck(tid: int, s: Session = Depends(get_session)) -> dict:
    try:
        return _ticket(orders.recheck(s, tid))
    except ValueError as e:
        raise bad(e) from e


@router.post("/tickets/{tid}/approve")
def ticket_approve(tid: int) -> dict:
    """Einziger Weg zu einer Live-Order: der Klick auf „TRADE PRÜFEN UND FREIGEBEN“."""
    try:
        return _ticket(orders.approve(tid))
    except ValueError as e:
        raise bad(e, 409) from e


@router.post("/tickets/{tid}/reject")
def ticket_reject(tid: int, s: Session = Depends(get_session)) -> dict:
    t = s.get(OrderTicket, tid, with_for_update=True)
    if not t or t.status != "OFFEN":
        raise HTTPException(409, "Vorlage ist nicht offen.")
    t.status = "ABGELEHNT"
    journal.log(s, "ORDER", "Vorlage durch Nutzer abgelehnt", {"ticket": tid})
    return _ticket(t)


# --- Statistik und Strategien ---------------------------------------------

@router.get("/stats/{venue}")
def stats(venue: str, s: Session = Depends(get_session)) -> dict:
    if venue not in ("PAPER", "LIVE"):
        raise HTTPException(404, "Unbekannt.")
    names = _names(s)
    return venue_stats(s, venue) | {"positions": [_position(p, names) for p in s.scalars(select(Position).where(Position.venue == venue).order_by(Position.id.desc()).limit(200))]}


@router.get("/strategies")
def strategies(s: Session = Depends(get_session)) -> list[dict]:
    out = []
    for r in s.scalars(select(Strategy).order_by(Strategy.id)):
        d = STRATEGIES.get(r.key)
        if not d:
            continue
        run = strategy.latest_run(s, r.key)
        out.append({"key": r.key, "name": d.name, "thesis": d.thesis, "counter": d.counter, "state": r.state, "reason": r.state_reason, "params": r.params,
                    "paper_since": r.paper_since, "paper": strategy.paper_evidence(s, r),
                    "run": {"id": run.id, "created_at": run.created_at, "passed": run.passed, "stale": run.fingerprint != r.fingerprint, "report": run.report} if run else None,
                    "runs": s.scalar(select(func.count()).select_from(BacktestRun).where(BacktestRun.strategy_key == r.key))})
    return out


@router.post("/strategies/{key}/validate", status_code=202)
def validate(key: str, bg: BackgroundTasks) -> dict:
    if key not in STRATEGIES:
        raise HTTPException(404, "Unbekannte Strategie.")
    bg.add_task(pipeline.validate_all, [key])
    return {"ok": True}


class Pw(BaseModel):
    password: str = Field(min_length=1, max_length=200)


@router.post("/strategies/{key}/approve-live")
def approve_live(key: str, body: Pw, s: Session = Depends(get_session)) -> dict:
    check_password(s, body.password)
    try:
        return {"state": strategy.approve_live(s, key).state}
    except ValueError as e:
        raise bad(e, 409) from e


# --- Nachrichten, Berichte, Journal ----------------------------------------

@router.get("/news")
def news_list(source: str | None = None, limit: int = Query(80, le=300), s: Session = Depends(get_session)) -> dict:
    q = select(NewsItem).order_by(NewsItem.published_at.desc()).limit(limit)
    if source:
        q = q.where(NewsItem.source == source)
    return {"items": [_news(n) for n in s.scalars(q)], "status": store.get_value(s, "news_status"),
            "events": _dates(s, 120)}


@router.get("/reports")
def reports(s: Session = Depends(get_session)) -> list[date]:
    return list(s.scalars(select(DailyReport.day).order_by(DailyReport.day.desc()).limit(400)))


@router.get("/reports/{day}")
def report_get(day: date, s: Session = Depends(get_session)) -> dict:
    r = s.get(DailyReport, day)
    if not r:
        raise HTTPException(404, "Kein Bericht für diesen Tag.")
    return {"day": r.day, "created_at": r.created_at, "content": r.content}


def _entry(e: JournalEntry) -> dict:
    return {"id": e.id, "ts": e.ts, "category": e.category, "title": e.title, "payload": e.payload, "hash": e.hash}


@router.get("/journal")
def journal_list(category: str | None = None, before: int | None = None, limit: int = Query(100, le=500), s: Session = Depends(get_session)) -> dict:
    q = select(JournalEntry).order_by(JournalEntry.id.desc()).limit(limit)
    if category:
        q = q.where(JournalEntry.category == category)
    if before:
        q = q.where(JournalEntry.id < before)
    return {"items": [_entry(e) for e in s.scalars(q)], "categories": sorted(s.scalars(select(JournalEntry.category).distinct())), "check": store.get_value(s, "journal_check")}


@router.post("/journal/verify")
def journal_verify(s: Session = Depends(get_session)) -> dict:
    r = journal.verify_chain(s) | {"at": datetime.now(UTC).isoformat()}
    store.set_value(s, "journal_check", r)
    return r


@router.get("/journal/export")
def journal_export(s: Session = Depends(get_session)) -> Response:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Nr", "Zeit (UTC)", "Kategorie", "Titel", "Details", "Hash"])
    for e in s.scalars(select(JournalEntry).order_by(JournalEntry.id)):
        # Führende Formelzeichen entschärfen, damit Tabellenprogramme nichts ausführen.
        title = "'" + e.title if e.title[:1] in "=+-@" else e.title
        w.writerow([e.id, e.ts.isoformat(), e.category, title, str(e.payload), e.hash])
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=journal.csv"})


# --- Sicherheit und Risiko --------------------------------------------------

class KillBody(BaseModel):
    reason: str = Field("Manuell ausgelöst", max_length=300)


class PhraseBody(Pw):
    phrase: str = Field(max_length=100)
    reason: str = Field("", max_length=300)


@router.get("/safety")
def safety_get(s: Session = Depends(get_session)) -> dict:
    return _safety(s, safety.get(s))


@router.post("/safety/kill")
def kill(body: KillBody) -> dict:
    # Erst blockieren und festschreiben, dann erst mit dem Broker sprechen – der kann hängen.
    with session_scope() as s:
        out = _safety(s, safety.activate_kill(s, body.reason or "Manuell ausgelöst"))
    with session_scope() as s:
        out["orders"] = orders.review_pending(s)
    return out


@router.post("/safety/release")
def release(body: PhraseBody, s: Session = Depends(get_session)) -> dict:
    check_password(s, body.password)
    try:
        return _safety(s, safety.release_kill(s, body.phrase, body.reason))
    except ValueError as e:
        raise bad(e) from e


@router.post("/safety/mode-a")
def mode_a(s: Session = Depends(get_session)) -> dict:
    safety.to_mode_a(s, "Vom Nutzer gewählt")
    return _safety(s, safety.get(s))


@router.post("/safety/mode-b")
def mode_b(body: PhraseBody, s: Session = Depends(get_session)) -> dict:
    check_password(s, body.password)
    block = []
    if not s.scalar(select(Strategy.id).where(Strategy.state == "LIVE_FAEHIG").limit(1)):
        block.append("Keine Strategie hat alle Prüfstufen bestanden.")
    if not broker.connected() or not broker.can_trade:
        block.append("Kein handelsfähiger Broker verbunden.")
    try:
        return _safety(s, safety.enable_mode_b(s, body.phrase, block))
    except ValueError as e:
        raise bad(e, 409) from e


@router.get("/limits")
def limits_get(s: Session = Depends(get_session)) -> dict:
    pf = pfm.risk_portfolio(s, "PAPER", datetime.now(UTC).date())
    lim = limits.current(s)
    return {"limits": asdict(lim), "hard": limits.HARD, "pending": store.get_value(s, "limits_pending"), "states": risk.loss_state(pf, lim), "locks": pf.locks,
            "open_risk_pct": sum(x.risk for x in pf.positions) / pf.equity * 100, "capital": pfm.paper_capital(s)}


class LimitsBody(Pw):
    values: dict[str, float]


@router.put("/limits")
def limits_put(body: LimitsBody, s: Session = Depends(get_session)) -> dict:
    check_password(s, body.password)
    try:
        r = limits.change(s, body.values)
    except ValueError as e:
        raise bad(e) from e
    journal.log(s, "RISIKO", "Risikogrenzen vom Nutzer geändert", r)
    return r


class CapitalBody(BaseModel):
    amount: float = Field(ge=500, le=100_000_000)


@router.post("/capital")
def capital(body: CapitalBody, s: Session = Depends(get_session)) -> dict:
    try:
        paper.reset_capital(s, body.amount)
    except ValueError as e:
        raise bad(e, 409) from e
    return pfm.paper_capital(s)


# --- Broker und System --------------------------------------------------------

@router.get("/broker")
def broker_info() -> dict:
    out = {"info": asdict(broker.info()), "comparison": status_info.BROKERS, "research_date": status_info.RESEARCH_DATE}
    if broker.connected():
        try:
            out["holdings"], out["orders"] = [asdict(h) for h in broker.holdings()], [asdict(o) for o in broker.open_orders()]
        except BrokerError as e:
            out["error"] = str(e)
    return out


@router.post("/broker/connect")
def broker_connect(s: Session = Depends(get_session)) -> dict:
    try:
        broker.connect()
    except BrokerError as e:
        raise bad(e, 502) from e
    journal.log(s, "SYSTEM", "Broker verbunden", {"broker": broker.name})
    return asdict(broker.info())


@router.post("/broker/disconnect")
def broker_disconnect(s: Session = Depends(get_session)) -> dict:
    safety.to_mode_a(s, "Broker getrennt")
    broker.disconnect()
    return asdict(broker.info())


JOBS = {"tageslauf": pipeline.daily_cycle, "nachrichten": pipeline.news_cycle, "ueberwachung": pipeline.monitor_cycle, "backtests": pipeline.validate_all}


@router.post("/jobs/{name}", status_code=202)
def job(name: str, bg: BackgroundTasks) -> dict:
    if name not in JOBS:
        raise HTTPException(404, "Unbekannte Aufgabe.")
    bg.add_task(JOBS[name])
    return {"ok": True}


@router.get("/system")
def system(s: Session = Depends(get_session)) -> dict:
    names = _names(s)
    return {"jobs": store.get_value(s, "jobs"), "running": sorted(k for k, v in pipeline._running.items() if v.locked()),
            "providers": [{"name": p.name, "trust": p.trust, "available": p.available()[0], "detail": p.available()[1], "timeframes": p.timeframes} for p in PROVIDERS.values()],
            "data": [{"key": names[d.instrument_id].key, "timeframe": d.timeframe, "last_success": d.last_success, "last_error": d.last_error, "quality": d.quality,
                      "crosscheck_pct": d.crosscheck_pct, "source": names[d.instrument_id].active_source}
                     for d in s.scalars(select(DataStatus).where(DataStatus.timeframe == "1d").order_by(DataStatus.instrument_id))],
            "forecast": learning.forecast_quality(s), "ai": ai.available(), "features": status_info.FEATURES}


@router.get("/notifications")
def notifications(s: Session = Depends(get_session)) -> list[dict]:
    since = datetime.now(UTC) - timedelta(days=30)
    return [{k: getattr(n, k) for k in ("id", "ts", "level", "title", "body", "read", "delivery")}
            for n in s.scalars(select(Notification).where(Notification.ts > since).order_by(Notification.id.desc()).limit(50))]


@router.post("/notifications/read")
def notifications_read(s: Session = Depends(get_session)) -> dict:
    for n in s.scalars(select(Notification).where(Notification.read.is_(False))):
        n.read = True
    return {"ok": True}
