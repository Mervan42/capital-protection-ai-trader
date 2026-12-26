"""Paper-Trading: dieselben Ausführungsregeln und dieselbe Risiko-Engine wie im Backtest, aber auf neu eintreffenden Kerzen."""

from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.analysis import indicators as ind
from app.backtest.execution import entry_rejection, exit_on_bar
from app.core import safety
from app.core.models import Instrument, Position
from app.data import service as data
from app.journal import service as journal
from app.paper import portfolio as pfm
from app.risk import engine as risk
from app.risk import limits
from app.risk.costs import CostModel


def proposal_for(inst: Instrument, df: pd.DataFrame, fx: float | None, entry: float, stop: float, target: float,
                 costs: CostModel | None = None, product: str = "KASSA") -> risk.Proposal:
    f = ind.features(df).iloc[-1]
    ok = lambda x: float(x) if np.isfinite(x) and x > 0 else None  # noqa: E731
    return risk.Proposal(inst.key, inst.asset_class, inst.currency, "LONG", entry, stop, target, fx, costs or CostModel.of(inst),
                         inst.fractional, ok(f["turnover20"]), ok(f["worst_gap"]), np.log(df["close"]).diff().dropna(),
                         product=product if inst.tradable else "NICHT HANDELBAR")


def _finish(s: Session, p: Position, inst: Instrument, status: str, title: str, payload: dict) -> None:
    p.status = status
    journal.log(s, "PAPER", title, {"position": p.id, "instrument": inst.key, "strategie": p.strategy_key, **payload})


def process(s: Session, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    todo: dict[pd.Timestamp, list[tuple[Position, Instrument, pd.Series]]] = {}
    frames: dict[int, pd.DataFrame] = {}
    for p in pfm.open_positions(s, "PAPER"):
        inst = s.get(Instrument, p.instrument_id)
        df = frames.setdefault(inst.id, data.load(s, inst.id))
        for ts, bar in df[df.index > pd.Timestamp(p.last_bar_ts or p.signal_ts)].iterrows():
            todo.setdefault(ts, []).append((p, inst, bar))
    stats = {"fills": 0, "exits": 0, "expired": 0}
    lim, allowed = limits.current(s, now), safety.get(s).new_orders_allowed
    for ts in sorted(todo):
        day = ts.date()
        for p, inst, bar in todo[ts]:
            p.last_bar_ts = ts.to_pydatetime()
            cm = CostModel.of(inst)
            fx = data.fx_at(data.fx_to_eur(s, inst.currency), ts.to_pydatetime())
            if p.status == "ORDER":
                why = None if allowed else "NOT-AUS oder sicherer Zustand aktiv"
                why = why or entry_rejection(bar.open, p.stop, p.max_entry)
                if not why:
                    hist = frames[inst.id].loc[: ts - pd.Timedelta(microseconds=1)]
                    # Bewertet wird mit dem Stand vor der Eröffnung, sonst flösse der heutige Schluss in die Entscheidung ein.
                    pf = pfm.risk_portfolio(s, "PAPER", day, exclude=p.id, at=(ts - timedelta(microseconds=1)).to_pydatetime())
                    d = risk.assess(proposal_for(inst, hist, fx, bar.open, p.stop, p.target), pf, lim)
                    if not d.approved:
                        why = "Risikoprüfung bei Ausführung: " + next(c.label for c in d.checks if c.blocks)
                if why:
                    stats["expired"] += 1
                    _finish(s, p, inst, "VERFALLEN", f"Paper-Order {inst.key} nicht ausgeführt", {"grund": why})
                    p.exit_reason = why[:40]
                    continue
                p.qty = min(p.qty, d.sizing.qty)
                p.entry_price, p.entry_fx, p.entry_ts, p.status = cm.buy(bar.open), fx, ts.to_pydatetime(), "OFFEN"
                p.costs = cm.fee(p.qty * p.entry_price * fx)
                p.planned_risk = (p.qty * (p.entry_price - cm.sell_stop(p.stop)) * fx + p.costs + cm.fee(p.qty * cm.sell_stop(p.stop) * fx))
                stats["fills"] += 1
                journal.log(s, "PAPER", f"Paper-Kauf {inst.key}", {"position": p.id, "menge": p.qty, "kurs": p.entry_price,
                            "risiko_eur": p.planned_risk, "zeit": str(ts)})
            if p.status != "OFFEN":
                continue
            p.bars_held += 1
            x = exit_on_bar(bar.open, bar.high, bar.low, bar.close, p.stop, p.target, p.bars_held, p.max_bars, cm)
            if x:
                efx = fx or p.entry_fx
                gross = p.qty * x.price * efx
                fee = cm.fee(gross)
                p.pnl = gross - fee - p.qty * p.entry_price * p.entry_fx - p.costs
                p.costs += fee
                p.exit_price, p.exit_fx, p.exit_ts, p.exit_reason = x.price, efx, ts.to_pydatetime(), x.reason
                stats["exits"] += 1
                _finish(s, p, inst, "GESCHLOSSEN", f"Paper-Verkauf {inst.key}: {x.reason}", {"kurs": x.price, "ergebnis_eur": p.pnl})
        s.flush()
        v = pfm.paper_value(s, ts.to_pydatetime())
        pfm.snapshot(s, "PAPER", day, v["equity"], v["cash"])
    v = pfm.paper_value(s)
    pfm.snapshot(s, "PAPER", now.date(), v["equity"], v["cash"])
    pfm.update_locks(s, "PAPER", pfm.risk_portfolio(s, "PAPER", now.date()), lim, now.date())
    return stats


def reset_capital(s: Session, amount: float) -> None:
    if pfm.open_positions(s, "PAPER"):
        raise ValueError("Solange Paper-Positionen offen sind, kann das virtuelle Kapital nicht geändert werden.")
    from app.core import store

    old = pfm.paper_capital(s)
    realized = pfm.paper_value(s)["equity"] - old["paper_start"]
    if realized:
        raise ValueError("Es gibt bereits Paper-Ergebnisse. Eine Änderung würde die Statistik verfälschen.")
    store.set_value(s, "capital", {"paper_start": amount, "configured": True})
    from sqlalchemy import delete

    from app.core.models import EquitySnapshot

    s.execute(delete(EquitySnapshot).where(EquitySnapshot.venue == "PAPER"))
    pfm.snapshot(s, "PAPER", datetime.now(UTC).date(), amount, amount)
    journal.log(s, "SYSTEM", "Virtuelles Kapital festgelegt", {"alt": old["paper_start"], "neu": amount})
