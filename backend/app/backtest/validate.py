"""Prüfpipeline: Walk-Forward → unberührtes Holdout → Stresstests → feste Hürden.

Die Hürden stehen im Code, nicht in der Oberfläche: Wer sie nach Ansicht der Ergebnisse senkt, überanpasst.
"""

from collections import Counter
from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.backtest import metrics as m
from app.backtest.engine import Result, Series, Trade, run
from app.risk.limits import RiskLimits
from app.strategy.library import STRATEGIES, StrategyDef

TRAIN_YEARS, TEST_YEARS, HOLDOUT = 3, 1, 0.2
MIN_YEARS, MIN_WF_TRADES, MIN_HOLDOUT_TRADES = 5.0, 50, 15


@dataclass
class Hurdle:
    label: str
    ok: bool | None
    detail: str

    def __post_init__(self) -> None:
        self.ok = None if self.ok is None else bool(self.ok)


def _f(x: float | None, n: int = 2) -> str:
    return "–" if x is None else f"{x:.{n}f}".replace(".", ",")


def _score(r: Result) -> float:
    """Auswahlkriterium im Training: Erwartungswert in R, bei wenigen Trades zur Null geschrumpft."""
    n = len(r.trades)
    return float(np.mean([t.r for t in r.trades]) * n / (n + 20)) if n else -1e9


def _best(sd: StrategyDef, data: list[Series], cap: float, lim: RiskLimits, a, b) -> tuple[dict, list[float]]:
    scores = [_score(run(sd, data, p, cap, lim, a, b)) for p in sd.combos()]
    return sd.combos()[int(np.argmax(scores))], scores


def buy_and_hold(data: list[Series], a: pd.Timestamp, b: pd.Timestamp) -> dict | None:
    cols = {s.key: (s.df["close"] * s.fx).loc[(s.df.index >= a) & (s.df.index < b)] for s in data}
    d = pd.DataFrame({k: v / v.dropna().iloc[0] for k, v in cols.items() if v.notna().sum() > 1}).ffill()
    if d.empty:
        return None
    eq = d.mean(axis=1)
    return {"return_pct": float((eq.iloc[-1] / eq.iloc[0] - 1) * 100), "max_drawdown_pct": m.drawdown(eq)}


def _mean_r(r: Result) -> float | None:
    return float(np.mean([t.r for t in r.trades])) if r.trades else None


def validate(sd: StrategyDef, data: list[Series], capital: float, lim: RiskLimits, meta: dict | None = None) -> dict:
    data = [s for s in data if len(s.df) >= 400]
    base = {"strategy": sd.key, "fingerprint": sd.fingerprint(), "capital": capital, "configs_tested": len(sd.combos()),
            "strategies_tested": len(STRATEGIES), "instruments": [s.key for s in data], "meta": meta or {}}
    if not data:
        return base | {"passed": False, "params": None, "hurdles": [
            vars(Hurdle("Ausreichende Datenlage", False, "Keine Reihe mit mindestens 400 Tageskerzen in geprüfter Qualität."))]}
    first, last = min(s.df.index[0] for s in data), max(s.df.index[-1] for s in data) + pd.Timedelta(days=1)
    years = (last - first).days / 365.25
    if years < MIN_YEARS:
        return base | {"passed": False, "params": None, "hurdles": [
            vars(Hurdle("Ausreichende Datenlage", False, f"{_f(years, 1)} Jahre vorhanden, mindestens {_f(MIN_YEARS, 0)} nötig."))]}
    hold = first + (last - first) * (1 - HOLDOUT)
    hold = hold.normalize()

    # 1) Walk-Forward auf dem Entwicklungsteil
    windows, wf_trades, rejected = [], [], Counter()
    a = first
    while a + pd.DateOffset(years=TRAIN_YEARS) + pd.DateOffset(months=6) <= hold:
        b = a + pd.DateOffset(years=TRAIN_YEARS)
        c = min(b + pd.DateOffset(years=TEST_YEARS), hold)
        p, _ = _best(sd, data, capital, lim, a, b)
        r = run(sd, data, p, capital, lim, b, c)
        wf_trades += r.trades
        rejected += r.rejected
        windows.append({"from": str(b.date()), "to": str(c.date()), "params": p, "trades": len(r.trades), "expectancy_r": _mean_r(r),
                        "pnl": float(sum(t.pnl for t in r.trades)), "return_pct": float((r.equity.iloc[-1] / capital - 1) * 100) if len(r.equity) else 0.0})
        a += pd.DateOffset(years=TEST_YEARS)

    # 2) Endgültige Parameter auf dem Entwicklungsteil, dann genau ein Lauf auf dem Holdout
    params, scores = _best(sd, data, capital, lim, first, hold)
    dev = run(sd, data, params, capital, lim, first, hold)
    ho = run(sd, data, params, capital, lim, hold, last)
    full = run(sd, data, params, capital, lim, first, last)
    # 3) Stress, bewusst nur auf dem Entwicklungsteil: das Holdout wird nicht mehrfach befragt
    dbl = run(sd, data, params, capital, lim, first, hold, cost_factor=2.0)
    late = run(sd, data, params, capital, lim, first, hold, delay=2)

    wf = m.summarize(wf_trades)
    hos = m.summarize(ho.trades, ho.equity)
    alpha = 0.05 / len(STRATEGIES)  # Bonferroni über die parallel geprüften Strategien
    lower = m.bootstrap_lower(np.array([t.r for t in wf_trades]), np.array([str(t.entry_ts)[:7] for t in wf_trades]), alpha)
    pos_w = [w for w in windows if w["trades"]]
    share = sum(w["pnl"] > 0 for w in pos_w) / len(pos_w) if pos_w else None
    stable = sum(x > 0 for x in scores) / len(scores)
    top3 = sorted((t.r for t in wf_trades), reverse=True)[:3]
    wo_top = (sum(t.r for t in wf_trades) - sum(top3)) if len(wf_trades) > 3 else None
    reg = m.by(wf_trades, "regime")
    weak = [k for k, v in reg.items() if v["trades"] >= 15 and v["expectancy_r"] < -0.1]

    no_stock = [t for t in [*wf_trades, *ho.trades] if t.asset_class != "AKTIE"]

    def gt(x: float | None, y: float) -> bool | None:
        return None if x is None else x > y

    h = [
        Hurdle("Ausreichende Datenlage", True, f"{_f(years, 1)} Jahre, {len(data)} Instrumente"),
        Hurdle("Genügend Trades im Walk-Forward", wf["trades"] >= MIN_WF_TRADES, f"{wf['trades']} von mindestens {MIN_WF_TRADES}"),
        Hurdle("Genügend Trades im Holdout", hos["trades"] >= MIN_HOLDOUT_TRADES, f"{hos['trades']} von mindestens {MIN_HOLDOUT_TRADES}"),
        Hurdle("Profit Factor Walk-Forward ≥ 1,2", None if wf["profit_factor"] is None else wf["profit_factor"] >= 1.2, _f(wf["profit_factor"])),
        Hurdle("Erwartungswert statistisch über null", gt(lower, 0), f"Mittel {_f(wf['expectancy_r'], 3)} R, untere Schranke {_f(lower, 3)} R (Niveau {_f(alpha * 100, 1)} %)"),
        Hurdle("Holdout bestätigt (Profit Factor ≥ 1,1)", None if hos["profit_factor"] is None else hos["profit_factor"] >= 1.1,
               f"PF {_f(hos['profit_factor'])}, Mittel {_f(hos['expectancy_r'], 3)} R"),
        Hurdle("Mehrheit der Zeitfenster positiv (≥ 60 %)", None if share is None else share >= 0.6, "–" if share is None else f"{share * 100:.0f} %"),
        Hurdle("Parameter stabil (≥ 70 % der Varianten positiv)", stable >= 0.7, f"{stable * 100:.0f} %"),
        Hurdle("Übersteht doppelte Kosten", gt(_mean_r(dbl), 0), f"{_f(_mean_r(dbl), 3)} R"),
        Hurdle("Übersteht einen Tag Verzögerung", gt(_mean_r(late), 0), f"{_f(_mean_r(late), 3)} R"),
        Hurdle("Nicht von drei Einzeltrades abhängig", gt(wo_top, 0), f"Summe ohne die besten drei: {_f(wo_top, 1)} R"),
        # Der Aktienkatalog enthält nur heute erfolgreiche Unternehmen, und Einzelaktien sind live gesperrt.
        Hurdle("Trägt auch ohne Einzelaktien", len(no_stock) >= MIN_WF_TRADES and float(np.mean([t.r for t in no_stock])) > 0,
               f"{len(no_stock)} von mindestens {MIN_WF_TRADES} Trades" + (f", Mittel {_f(float(np.mean([t.r for t in no_stock])), 3)} R" if no_stock else "")),
        Hurdle("Keine Marktphase mit klarem Verlust", None if not wf_trades else not weak, ", ".join(weak) or "keine"),
        Hurdle("Maximaler Drawdown ≤ 3 %", m.drawdown(full.equity) <= 3.0, f"{_f(m.drawdown(full.equity))} %"),
    ]
    eq = full.equity
    step = max(1, len(eq) // 400)
    thin = eq.iloc[::step]
    return base | {
        "passed": all(x.ok is True for x in h), "params": params, "hurdles": [vars(x) for x in h],
        "period": {"from": str(first.date()), "holdout_from": str(hold.date()), "to": str(last.date())},
        "walk_forward": wf | {"windows": windows, "lower_bound_r": lower}, "development": m.summarize(dev.trades, dev.equity),
        "holdout": hos, "full": m.summarize(full.trades, eq) | {"exposure": full.exposure},
        "benchmark": {"name": "Gleichgewichtetes Kaufen und Halten derselben Instrumente (ohne Kosten)",
                      "full": buy_and_hold(data, first, last), "holdout": buy_and_hold(data, hold, last)},
        "by_class": m.by(full.trades, "asset_class"), "by_regime": reg, "by_instrument": m.by(full.trades, "key"),
        "by_exit": m.by(full.trades, "reason"), "years": m.periods(eq, "Y"), "months": m.periods(eq, "M"),
        "rejected": dict((full.rejected).most_common(12)),
        "equity": [[str(t.date()), round(float(v), 2)] for t, v in thin.items()],
        "trades": [_trade(t) for t in full.trades[-200:]],
        "calibration": {"wins": int(sum(t.pnl > 0 for t in [*wf_trades, *ho.trades])), "n": len(wf_trades) + len(ho.trades)},
    }


def _trade(t: Trade) -> dict:
    return {"key": t.key, "entry_ts": str(t.entry_ts.date()), "exit_ts": str(t.exit_ts.date()), "qty": t.qty, "entry": t.entry,
            "exit": t.exit, "pnl": round(t.pnl, 2), "r": round(t.r, 3), "reason": t.reason, "regime": t.regime}
