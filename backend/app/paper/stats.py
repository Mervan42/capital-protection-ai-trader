from dataclasses import dataclass

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.backtest import metrics
from app.core.models import EquitySnapshot, Instrument, Position


@dataclass
class _T:
    pnl: float
    r: float
    costs: float
    asset_class: str
    strategy: str


def equity_series(s: Session, venue: str) -> pd.Series:
    rows = s.execute(select(EquitySnapshot.day, EquitySnapshot.equity).where(EquitySnapshot.venue == venue).order_by(EquitySnapshot.day)).all()
    return pd.Series([r[1] for r in rows], index=pd.to_datetime([r[0] for r in rows], utc=True), dtype=float)


def venue_stats(s: Session, venue: str) -> dict:
    ts = [_T(p.pnl, p.pnl / p.planned_risk if p.planned_risk else 0.0, p.costs, i.asset_class, p.strategy_key)
          for p, i in s.execute(select(Position, Instrument).join(Instrument).where(Position.venue == venue, Position.status == "GESCHLOSSEN").order_by(Position.exit_ts))]
    eq = equity_series(s, venue)
    return {"venue": venue, "summary": metrics.summarize(ts, eq), "by_class": metrics.by(ts, "asset_class"), "by_strategy": metrics.by(ts, "strategy"),
            "months": metrics.periods(eq, "M") if len(eq) else {}, "years": metrics.periods(eq, "Y") if len(eq) else {},
            "equity": [[str(t.date()), v] for t, v in eq.items()]}
