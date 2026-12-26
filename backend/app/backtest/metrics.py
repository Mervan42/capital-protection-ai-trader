from __future__ import annotations

import numpy as np
import pandas as pd


def drawdown(eq: pd.Series) -> float:
    return float((1 - eq / eq.cummax()).max() * 100) if len(eq) else 0.0


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    if n == 0:
        return None
    p, d = k / n, 1 + z * z / n
    mid, half = (p + z * z / (2 * n)) / d, z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return float(mid - half), float(mid + half)


def bootstrap_lower(r: np.ndarray, blocks: np.ndarray, alpha: float, n: int = 3000, seed: int = 7) -> float | None:
    """Untere Schranke des Erwartungswerts (R). Gezogen werden ganze Monate, da gleichzeitige Trades nicht unabhängig sind."""
    if len(r) < 10:
        return None
    df = pd.DataFrame({"r": r, "b": blocks}).groupby("b")["r"].agg(["sum", "count"]).to_numpy()
    if len(df) < 5:
        return None
    pick = np.random.default_rng(seed).integers(0, len(df), (n, len(df)))
    s = df[pick]
    return float(np.quantile(s[..., 0].sum(1) / s[..., 1].sum(1), alpha))


def summarize(trades: list, eq: pd.Series | None = None) -> dict:
    """trades: Objekte mit pnl, r, costs. Ohne Trades gibt es keine Quoten, nur None."""
    n = len(trades)
    pnl = np.array([t.pnl for t in trades], dtype=float)
    r = np.array([t.r for t in trades], dtype=float)
    win, loss = pnl[pnl > 0], pnl[pnl <= 0]
    streak = worst = 0
    for x in pnl:
        streak = streak + 1 if x <= 0 else 0
        worst = max(worst, streak)
    out = {
        "trades": n,
        "win_rate": float(len(win) / n) if n else None,
        "loss_rate": float(len(loss) / n) if n else None,
        "win_rate_ci": wilson(len(win), n),
        "profit_factor": float(win.sum() / -loss.sum()) if len(loss) and loss.sum() < 0 else None,
        "expectancy_r": float(r.mean()) if n else None,
        "avg_win": float(win.mean()) if len(win) else None,
        "avg_loss": float(loss.mean()) if len(loss) else None,
        "payoff": float(win.mean() / -loss.mean()) if len(win) and len(loss) and loss.mean() < 0 else None,
        "worst_r": float(r.min()) if n else None,
        "loss_streak": worst,
        "pnl": float(pnl.sum()),
        "costs": float(sum(t.costs for t in trades)),
        "r_hist": np.histogram(np.clip(r, -3, 5), bins=np.arange(-3, 5.5, 0.5))[0].tolist() if n else None,
    }
    if eq is not None and len(eq) > 1:
        years = max((eq.index[-1] - eq.index[0]).days / 365.25, 1e-9)
        total = eq.iloc[-1] / eq.iloc[0] - 1
        out |= {"return_pct": float(total * 100), "max_drawdown_pct": drawdown(eq),
                "cagr_pct": float(((1 + total) ** (1 / years) - 1) * 100) if years >= 1 else None}
    return out


def by(trades: list, attr: str) -> dict[str, dict]:
    groups: dict[str, list] = {}
    for t in trades:
        groups.setdefault(getattr(t, attr), []).append(t)
    keep = ("trades", "win_rate", "profit_factor", "expectancy_r", "pnl")
    return {k: {m: v for m, v in summarize(g).items() if m in keep} for k, g in sorted(groups.items())}


def periods(eq: pd.Series, freq: str) -> dict[str, float]:
    last = eq.groupby(eq.index.tz_localize(None).to_period(freq)).last()
    prev = last.shift(1)
    prev.iloc[0] = eq.iloc[0]
    return {str(k): float((a / b - 1) * 100) for k, a, b in zip(last.index, last, prev, strict=True)}
