"""Portfoliosicht für die Risiko-Engine: Paper aus der Datenbank, Live mit Kontowerten des Brokers."""

from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import store
from app.core.models import EquitySnapshot, Instrument, Position
from app.core.notify import notify
from app.data import service as data
from app.journal import service as journal
from app.risk import engine as risk
from app.risk.costs import CostModel
from app.risk.limits import RiskLimits

DEFAULT_CAPITAL = 10_000.0


def paper_capital(s: Session) -> dict:
    return store.get_value(s, "capital", {"paper_start": DEFAULT_CAPITAL, "configured": False})


def open_positions(s: Session, venue: str) -> list[Position]:
    return list(s.scalars(select(Position).where(Position.venue == venue, Position.status.in_(["ORDER", "OFFEN"])).order_by(Position.id)))


def _mark(s: Session, p: Position, inst: Instrument, at: datetime | None) -> tuple[float, float]:
    df = data.load(s, inst.id, "1d", start=(at or datetime.now(UTC)) - timedelta(days=30))
    if at is not None:
        df = df[df.index <= pd.Timestamp(at)]
    px = float(df["close"].iloc[-1]) if len(df) else (p.entry_price or p.planned_entry)
    fx = data.fx_at(data.fx_to_eur(s, inst.currency), at or datetime.now(UTC)) or p.entry_fx or 1.0
    return px, fx


def paper_value(s: Session, at: datetime | None = None) -> dict:
    start = paper_capital(s)["paper_start"]
    realized = sum(s.scalars(select(Position.pnl).where(Position.venue == "PAPER", Position.status == "GESCHLOSSEN")))
    cash, value, rows = start + realized, 0.0, []
    for p in open_positions(s, "PAPER"):
        inst = s.get(Instrument, p.instrument_id)
        px, fx = _mark(s, p, inst, at)
        if p.status == "OFFEN":
            cash -= p.qty * p.entry_price * p.entry_fx + p.costs
            value += p.qty * px * fx
        rows.append((p, inst, px, fx))
    return {"equity": cash + value, "cash": cash, "rows": rows}


def period_starts(s: Session, venue: str, today: date) -> dict[str, float | None]:
    """Letzter Stand vor Tages-, Wochen- und Monatsbeginn; ohne Vorgeschichte gilt der erste bekannte Stand."""
    def before(d: date) -> float | None:
        v = s.scalar(select(EquitySnapshot.equity).where(EquitySnapshot.venue == venue, EquitySnapshot.day < d)
                     .order_by(EquitySnapshot.day.desc()).limit(1))
        if v is None:
            v = s.scalar(select(EquitySnapshot.equity).where(EquitySnapshot.venue == venue).order_by(EquitySnapshot.day).limit(1))
        return v

    return {"day": before(today), "week": before(today - timedelta(days=today.weekday())), "month": before(today.replace(day=1))}


def _lock_until(kind: str, d: date) -> date:
    if kind == "tag":
        return d + timedelta(days=1)
    if kind == "woche":
        return d + timedelta(days=7 - d.weekday())
    return (d.replace(day=1) + timedelta(days=32)).replace(day=1)


def locks(s: Session, venue: str, today: date) -> dict[str, str]:
    v = store.get_value(s, f"locks_{venue}")
    return {k: x for k, x in v.items() if date.fromisoformat(x) > today}


def update_locks(s: Session, venue: str, pf: risk.Portfolio, lim: RiskLimits, today: date) -> dict[str, str]:
    """Ein ausgelöstes Limit sperrt bis zum Periodenende, auch wenn sich der Kontostand erholt."""
    cur = locks(s, venue, today)
    for k, v in risk.loss_state(pf, lim).items():
        if v["locked"] and k not in cur:
            cur[k] = _lock_until(k, today).isoformat()
            journal.log(s, "RISIKO", f"Verlustlimit erreicht: {k}", {"depot": venue, **v, "gesperrt_bis": cur[k]})
            notify(s, "KRITISCH", "Verlustlimit erreicht",
                   f"{venue}: {v['loss_pct']:.2f} % ({k}). Neue Trades sind bis {cur[k]} gesperrt. Offene Positionen behalten Stop und Ziel; "
                   "es gibt keine automatische Liquidation.")
    store.set_value(s, f"locks_{venue}", cur)
    pf.locks = cur
    return cur


def _returns(s: Session, iid: int) -> pd.Series:
    c = data.load(s, iid, "1d", start=datetime.now(UTC) - timedelta(days=400))["close"]
    return np.log(c).diff().dropna()


def risk_portfolio(s: Session, venue: str, today: date, exclude: int | None = None, equity: float | None = None,
                   cash: float | None = None, at: datetime | None = None) -> risk.Portfolio:
    if venue == "PAPER":
        v = paper_value(s, at)
        equity, cash = v["equity"], v["cash"]
    ops = []
    for p in open_positions(s, venue):
        if p.id == exclude:
            continue
        inst = s.get(Instrument, p.instrument_id)
        px, fx = _mark(s, p, inst, at)
        px = p.planned_entry if p.status == "ORDER" else px
        cm = CostModel.of(inst)
        # Restrisiko vom aktuellen Kurs bis zum Stop, mindestens das ursprünglich geplante Risiko.
        rest = p.qty * (px - cm.sell_stop(p.stop)) * fx + cm.fee(p.qty * p.stop * fx)
        n = p.qty * px * fx
        if p.status == "ORDER":
            cash -= n
        ops.append(risk.OpenPosition(inst.key, inst.asset_class, inst.currency, n, max(rest, p.planned_risk), _returns(s, inst.id)))
    st = period_starts(s, venue, today)
    return risk.Portfolio(equity, cash, st["day"], st["week"], st["month"], ops, locks(s, venue, today))


def snapshot(s: Session, venue: str, day: date, equity: float, cash: float) -> None:
    row = s.get(EquitySnapshot, (venue, day))
    if row:
        row.equity, row.cash = equity, cash
    else:
        s.add(EquitySnapshot(venue=venue, day=day, equity=equity, cash=cash))
    s.flush()
