"""Portfolio-Backtest auf Tageskerzen. Jede Order läuft durch dieselbe Risiko-Engine wie Paper und Live."""

from collections import Counter
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from app.analysis import indicators as ind
from app.backtest.execution import entry_rejection, exit_on_bar
from app.risk import engine as risk
from app.risk.costs import CostModel
from app.risk.limits import RiskLimits
from app.strategy.library import StrategyDef


@dataclass
class Series:
    """Ein Instrument, aufbereitet für den Backtest."""

    key: str
    asset_class: str
    currency: str
    fractional: bool
    costs: CostModel
    df: pd.DataFrame
    fx: pd.Series  # EUR je Einheit, auf df.index ausgerichtet
    f: pd.DataFrame = field(default=None)
    regime: pd.Series = field(default=None)
    returns: pd.Series = field(default=None)

    def __post_init__(self):
        self.f = ind.features(self.df)
        self.regime = ind.regime(self.f, self.df["close"])
        self.returns = np.log(self.df["close"]).diff()


@dataclass
class Trade:
    key: str
    asset_class: str
    entry_ts: pd.Timestamp
    exit_ts: pd.Timestamp
    qty: float
    entry: float
    exit: float
    pnl: float
    r: float
    costs: float
    bars: int
    reason: str
    regime: str


@dataclass
class Result:
    trades: list[Trade]
    equity: pd.Series
    rejected: Counter
    exposure: float


@dataclass
class _Pos:
    s: Series
    qty: float
    entry: float
    entry_fx: float
    fee_in: float
    stop: float
    target: float
    max_bars: int
    risk: float
    ts: pd.Timestamp
    regime: str
    held: int = 0
    last: float = 0.0
    last_fx: float = 1.0


def aligned_fx(fx: pd.Series | None, idx: pd.DatetimeIndex) -> pd.Series | None:
    if fx is None:
        return None
    if fx.empty:
        return pd.Series(1.0, index=idx)
    return fx.reindex(fx.index.union(idx)).ffill(limit=7).reindex(idx)


def signals(sd: StrategyDef, s: Series, params: dict) -> pd.Series:
    return sd.entries(s.df, s.f, params).fillna(False).astype(bool)


def run(sd: StrategyDef, series: list[Series], params: dict, capital: float, lim: RiskLimits,
        start: pd.Timestamp | None = None, end: pd.Timestamp | None = None, cost_factor: float = 1.0, delay: int = 1) -> Result:
    cal = sorted(set().union(*[s.df.index for s in series]))
    cal = [t for t in cal if (start is None or t >= start) and (end is None or t < end)]
    pre = []
    for s in series:
        sig = signals(sd, s, params)
        pre.append((s, {t: i for i, t in enumerate(s.df.index)}, s.df[["open", "high", "low", "close"]].to_numpy(),
                    sig.to_numpy(), s.f["atr"].to_numpy(), s.fx.to_numpy(), s.f["turnover20"].to_numpy(),
                    s.f["worst_gap"].to_numpy(), s.f["mom63"].to_numpy(), s.regime.to_numpy(), s.costs.scaled(cost_factor)))
    cash, pos, pending = capital, {}, {}
    trades: list[Trade] = []
    rejected: Counter = Counter()
    curve, invested = [], 0
    marks: dict = {"d": capital, "w": capital, "m": capital}
    locks: dict = {}
    prev_t, eq = None, capital

    for t in cal:
        # Periodenwechsel: Startwerte und Sperren zurücksetzen
        if prev_t is not None:
            marks["d"] = eq
            locks.pop("tag", None)
            if t.isocalendar()[:2] != prev_t.isocalendar()[:2]:
                marks["w"] = eq
                locks.pop("woche", None)
            if (t.year, t.month) != (prev_t.year, prev_t.month):
                marks["m"] = eq
                locks.pop("monat", None)
        prev_t = t

        order = sorted(pre, key=lambda x: x[0].key)
        ready = []
        for row in order:
            s, idx = row[0], row[1]
            i = idx.get(t)
            if i is None or s.key not in pending:
                continue
            o = pending[s.key]
            o["wait"] -= 1
            if o["wait"] > 0:
                continue
            ready.append((-(o["mom"] if np.isfinite(o["mom"]) else -9), s.key, row, i, pending.pop(s.key)))
        for _, _, row, i, o in sorted(ready, key=lambda x: x[:2]):
            s, px, fxv, cm = row[0], row[2][i], row[5][i], row[10]
            why = entry_rejection(px[0], o["stop"], o["max_entry"])
            if why:
                rejected[why] += 1
                continue
            pf = risk.Portfolio(eq, cash, marks["d"], marks["w"], marks["m"], [
                risk.OpenPosition(k, p.s.asset_class, p.s.currency, p.qty * p.last * p.last_fx, p.risk,
                                  p.s.returns.iloc[max(0, i2 - 130):i2]) for k, p in pos.items()
                for i2 in [p.s.df.index.searchsorted(t)]], locks)
            gap = row[7][i - 1]
            prop = risk.Proposal(s.key, s.asset_class, s.currency, "LONG", px[0], o["stop"], o["target"],
                                 fxv if np.isfinite(fxv) else None, cm, s.fractional,
                                 row[6][i - 1] if np.isfinite(row[6][i - 1]) else None, gap if np.isfinite(gap) else None,
                                 s.returns.iloc[max(0, i - 130):i])
            d = risk.assess(prop, pf, lim)
            if not d.approved:
                rejected.update([next(c.label for c in d.checks if c.blocks)])
                continue
            q, fill = d.sizing.qty, cm.buy(px[0])
            fee = cm.fee(q * fill * fxv)
            cash -= q * fill * fxv + fee
            pos[s.key] = _Pos(s, q, fill, fxv, fee, o["stop"], o["target"], params["max_bars"], d.sizing.planned_risk, t, o["regime"],
                              last=px[0], last_fx=fxv)

        for row in order:
            s, idx = row[0], row[1]
            i = idx.get(t)
            p = pos.get(s.key)
            if i is None or p is None:
                continue
            p.held += 1
            px, fxv, cm = row[2][i], row[5][i], row[10]
            if np.isfinite(fxv):
                p.last_fx = fxv
            p.last = px[3]
            x = exit_on_bar(*px, p.stop, p.target, p.held, p.max_bars, cm)
            if x:
                gross = p.qty * x.price * p.last_fx
                fee = cm.fee(gross)
                cash += gross - fee
                pnl = gross - fee - p.qty * p.entry * p.entry_fx - p.fee_in
                trades.append(Trade(s.key, s.asset_class, p.ts, t, p.qty, p.entry, x.price, pnl, pnl / p.risk,
                                    p.fee_in + fee, p.held, x.reason, p.regime))
                del pos[s.key]

        eq = cash + sum(p.qty * p.last * p.last_fx for p in pos.values())
        invested += bool(pos)
        for k, m, lm in (("tag", "d", lim.daily_loss_pct), ("woche", "w", lim.weekly_loss_pct), ("monat", "m", lim.monthly_loss_pct)):
            if (marks[m] - eq) / marks[m] * 100 >= lm:
                locks[k] = str(t)
        curve.append((t, eq))

        for row in order:
            s, idx = row[0], row[1]
            i = idx.get(t)
            if i is None or not row[3][i] or s.key in pos or s.key in pending:
                continue
            c, a = row[2][i][3], row[4][i]
            if not np.isfinite(a) or a <= 0:
                continue
            stop = c - params["stop_atr"] * a
            if stop <= 0:
                continue
            pending[s.key] = {"stop": stop, "target": c + params["rr"] * (c - stop), "max_entry": c + lim.max_entry_drift_atr * a,
                              "mom": row[8][i], "regime": row[9][i] if isinstance(row[9][i], str) else "unbekannt", "wait": delay}
    # Am Fensterende offene Positionen zum letzten Kurs bewerten und als solche kennzeichnen.
    for k, p in pos.items():
        cm = p.s.costs.scaled(cost_factor)
        px = cm.sell(p.last)
        gross = p.qty * px * p.last_fx
        fee = cm.fee(gross)
        pnl = gross - fee - p.qty * p.entry * p.entry_fx - p.fee_in
        trades.append(Trade(k, p.s.asset_class, p.ts, cal[-1], p.qty, p.entry, px, pnl, pnl / p.risk, p.fee_in + fee, p.held,
                            "Testende", p.regime))
    e = pd.Series(dict(curve), dtype=float)
    return Result(trades, e, rejected, invested / len(cal) if cal else 0.0)
