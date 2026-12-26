"""Täglicher Bericht: zehn Abschnitte aus gemessenen Fakten, dazu optional ein geprüfter KI-Text."""

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import service as ai
from app.core import safety, store
from app.core.models import DailyReport, Instrument, NewsItem, Position, Signal
from app.core.types import NO_TRADE
from app.journal import service as journal
from app.learning import service as learning
from app.news import calendar, earnings
from app.paper import portfolio as pfm
from app.paper.stats import venue_stats


def _pick(m: dict) -> dict:
    return {k: m.get(k) for k in ("key", "name", "asset_class", "close", "currency", "regime", "atr_pct", "atr_rank", "volatility", "drawdown_1y", "structure", "rsi", "divergence")} | {
        "change": m.get("change")}


def build(s: Session, day: date | None = None) -> DailyReport:
    now = datetime.now(UTC)
    day = day or now.date()
    snap = store.get_value(s, "market")
    allm = snap.get("markets", [])
    mk = [m for m in allm if m.get("available")]
    good = [m for m in mk if m["quality"]["ok"]]
    up = [m for m in good if (m["regime"] or "").startswith("Aufwärtstrend")]
    risky = sorted([m for m in good if (m["atr_rank"] or 0) > 0.8 or (m["drawdown_1y"] or 0) < -20], key=lambda m: m["drawdown_1y"] or 0)
    interesting = [m for m in up if (m["atr_rank"] or 1) <= 0.8 and m["structure"].startswith("aufwärts")]
    since = now - timedelta(hours=26)
    sigs = s.scalars(select(Signal).where(Signal.created_at >= since).order_by(Signal.id)).all()
    names = {i.id: i.key for i in s.scalars(select(Instrument))}
    news = s.scalars(select(NewsItem).where(NewsItem.published_at >= now - timedelta(days=2)).order_by(NewsItem.published_at.desc()).limit(12)).all()
    v = pfm.paper_value(s)
    closed = s.scalars(select(Position).where(Position.venue == "PAPER", Position.status == "GESCHLOSSEN", Position.exit_ts >= since)).all()
    ins = learning.insights(s)
    st = safety.get(s)
    classes: dict[str, dict] = {}
    for m in good:
        c = classes.setdefault(m["asset_class"], {"markets": 0, "uptrend": 0})
        c["markets"] += 1
        c["uptrend"] += m in up
    c = {
        "globale_marktlage": {"markets_total": len(allm), "markets_ok": len(good), "uptrend": len(up), "classes": classes,
                              "vix": next((m["close"] for m in good if m["key"] == "VIX"), None)},
        "nachrichten": [{"id": n.id, "title": n.title, "source": n.source, "url": n.url, "at": n.published_at, "summary": (n.ki or {}).get("summary") or n.summary} for n in news],
        "marktbewegungen": [_pick(m) for m in sorted(good, key=lambda m: -abs(m["change"]["1d"] or 0))[:8]],
        "interessante_anlageklassen": [_pick(m) for m in interesting[:8]],
        "risikoanalyse": {"risky": [_pick(m) for m in risky[:8]], "safe_reasons": st.safe_reasons, "kill": st.kill, "mode": st.mode.value,
                          "events": sorted([{"day": e.day, "name": e.name, "source": e.source} for e in calendar.upcoming(s, day, 7)]
                                         + [{k: e[k] for k in ("day", "name", "source")} for e in earnings.upcoming(s, day, 7)], key=lambda e: e["day"]),
                          "data_problems": [{"key": m["key"], "issues": m["quality"].get("issues") or [m.get("error")]} for m in allm if not m["quality"]["ok"]]},
        "handelschancen": [{"id": x.id, "instrument": names[x.instrument_id], "strategy": x.strategy_key} for x in sigs if x.accepted],
        "abgelehnt": [{"id": x.id, "instrument": names[x.instrument_id], "strategy": x.strategy_key, "reasons": [g["label"] for g in x.gates if g["blocks"]]} for x in sigs if not x.accepted],
        "paper_trading": {"equity": v["equity"], "cash": v["cash"], "open": len(v["rows"]),
                          "closed_today": [{"instrument": names[p.instrument_id], "pnl": p.pnl, "reason": p.exit_reason} for p in closed],
                          "stats": venue_stats(s, "PAPER")["summary"]},
        "prognosen": learning.forecast_quality(s),
        "erkenntnisse": ins,
        "fazit": NO_TRADE if not any(x.accepted for x in sigs) else "Mindestens ein Signal hat alle Prüfungen bestanden – es bleibt eine Simulation, solange Modus A aktiv ist.",
    }
    facts = journal.clean({k: c[k] for k in ("globale_marktlage", "nachrichten", "marktbewegungen", "risikoanalyse", "handelschancen", "abgelehnt")} | {"datum": day.strftime("%d.%m.%Y")})
    c["ki"] = ai.narrative(facts) if good else {"available": False, "reason": "Keine geprüften Marktdaten vorhanden."}
    c = journal.clean(c)
    r = s.get(DailyReport, day)
    if r:
        r.content, r.created_at = c, now
    else:
        r = DailyReport(day=day, created_at=now, content=c)
        s.add(r)
    s.flush()
    journal.log(s, "BERICHT", f"Tagesbericht {day.strftime('%d.%m.%Y')} erstellt", {"signale": len(sigs), "ki_text": c["ki"]["available"]})
    return r
