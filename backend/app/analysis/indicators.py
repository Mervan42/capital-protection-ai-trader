"""Technische Indikatoren. Alle Funktionen sind kausal: Zeile t verwendet nur Daten bis einschließlich t."""

import numpy as np
import pandas as pd


def ema(x: pd.Series, n: int) -> pd.Series:
    return x.ewm(span=n, adjust=False, min_periods=n).mean()


def _wilder(x: pd.Series, n: int) -> pd.Series:
    return x.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def rsi(c: pd.Series, n: int = 14) -> pd.Series:
    d = c.diff()
    up, down = _wilder(d.clip(lower=0), n), _wilder(-d.clip(upper=0), n)
    out = 100 - 100 / (1 + up / down.replace(0, np.nan))
    return out.mask((down == 0) & (up > 0), 100.0).mask((down == 0) & (up == 0), 50.0)


def macd(c: pd.Series) -> pd.DataFrame:
    line = ema(c, 12) - ema(c, 26)
    sig = line.ewm(span=9, adjust=False, min_periods=9).mean()
    return pd.DataFrame({"macd": line, "signal": sig, "hist": line - sig})


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)
    return _wilder(tr.where(pc.notna()), n)


def bollinger(c: pd.Series, n: int = 20, k: float = 2.0) -> pd.DataFrame:
    mid, sd = c.rolling(n).mean(), c.rolling(n).std(ddof=0)
    return pd.DataFrame({"mid": mid, "upper": mid + k * sd, "lower": mid - k * sd, "width": 2 * k * sd / mid})


def vwap_rolling(df: pd.DataFrame, n: int = 20) -> pd.Series:
    """Rollierender VWAP für Tageskerzen (ein Sitzungs-VWAP ist auf Tagesbasis nicht definiert)."""
    tp = (df["high"] + df["low"] + df["close"]) / 3
    vol = df["volume"].rolling(n).sum()
    return (tp * df["volume"]).rolling(n).sum() / vol.where(vol > 0)


def vwap_session(df: pd.DataFrame) -> pd.Series:
    tp = (df["high"] + df["low"] + df["close"]) / 3
    day = df.index.floor("D")
    v = df["volume"].groupby(day).cumsum()
    return (tp * df["volume"]).groupby(day).cumsum() / v.where(v > 0)


def pivots(df: pd.DataFrame, k: int = 5) -> tuple[pd.Series, pd.Series]:
    """Wendepunkte, eingetragen erst am Bestätigungstag (k Kerzen später) – sonst wäre es Look-ahead."""
    h, lo, w = df["high"], df["low"], 2 * k + 1
    ph = h.shift(k).where(h.shift(k) == h.rolling(w).max())
    pl = lo.shift(k).where(lo.shift(k) == lo.rolling(w).min())
    return ph, pl


def structure(df: pd.DataFrame, k: int = 5) -> str:
    ph, pl = pivots(df, k)
    hs, ls = ph.dropna().iloc[-2:], pl.dropna().iloc[-2:]
    if len(hs) < 2 or len(ls) < 2:
        return "unklar"
    if hs.iloc[1] > hs.iloc[0] and ls.iloc[1] > ls.iloc[0]:
        return "aufwärts (höhere Hochs und Tiefs)"
    if hs.iloc[1] < hs.iloc[0] and ls.iloc[1] < ls.iloc[0]:
        return "abwärts (tiefere Hochs und Tiefs)"
    return "seitwärts / gemischt"


def levels(df: pd.DataFrame, k: int = 5, lookback: int = 250) -> dict:
    """Unterstützungen/Widerstände: bestätigte Wendepunkte, innerhalb von 0,75 ATR zusammengefasst."""
    d = df.iloc[-lookback:]
    a = atr(df).iloc[-1]
    price = d["close"].iloc[-1]
    if not np.isfinite(a) or a <= 0:
        return {"support": [], "resistance": []}
    ph, pl = pivots(d, k)
    pts = sorted([*ph.dropna(), *pl.dropna()])
    groups: list[list[float]] = []
    for p in pts:
        if groups and p - np.mean(groups[-1]) <= 0.75 * a:
            groups[-1].append(p)
        else:
            groups.append([p])
    lv = [{"price": float(np.mean(g)), "touches": len(g)} for g in groups]
    return {
        "support": sorted([x for x in lv if x["price"] < price], key=lambda x: -x["price"])[:3],
        "resistance": sorted([x for x in lv if x["price"] >= price], key=lambda x: x["price"])[:3],
    }


def fibonacci(df: pd.DataFrame, lookback: int = 120) -> dict | None:
    d = df.iloc[-lookback:]
    if len(d) < 20:
        return None
    hi, lo = d["high"].max(), d["low"].min()
    if hi <= lo:
        return None
    up = d["low"].idxmin() < d["high"].idxmax()
    r = hi - lo
    return {"direction": "aufwärts" if up else "abwärts", "high": float(hi), "low": float(lo),
            "levels": {str(q): float(hi - r * q if up else lo + r * q) for q in (0.236, 0.382, 0.5, 0.618, 0.786)}}


def divergence(df: pd.DataFrame, k: int = 5, max_age: int = 30) -> str | None:
    """RSI-Divergenz zwischen den letzten zwei bestätigten Wendepunkten."""
    r = rsi(df["close"]).shift(k)
    ph, pl = pivots(df, k)
    for p, name in ((pl, "bullisch"), (ph, "bärisch")):
        x = p.dropna().iloc[-2:]
        if len(x) < 2 or len(df) - df.index.get_loc(x.index[1]) > max_age:
            continue
        r0, r1 = r.loc[x.index[0]], r.loc[x.index[1]]
        if name == "bullisch" and x.iloc[1] < x.iloc[0] and r1 > r0 + 2:
            return name
        if name == "bärisch" and x.iloc[1] > x.iloc[0] and r1 < r0 - 2:
            return name
    return None


def weekly_trend_up(df: pd.DataFrame) -> pd.Series:
    """Wochentrend auf Tage abgebildet; eine Woche zählt erst ab der ersten Kerze der Folgewoche."""
    week = df.index.tz_localize(None).to_period("W-SUN")
    wc = df["close"].groupby(week).last()
    e = ema(wc, 20)
    ok = ((wc > e) & (e > e.shift(4))).astype(float).where(e.shift(4).notna())
    return pd.Series(ok.shift(1).reindex(week).to_numpy(), index=df.index)


def features(df: pd.DataFrame) -> pd.DataFrame:
    """Merkmale für Strategien und Gates auf Tagesbasis."""
    c = df["close"]
    f = pd.DataFrame(index=df.index)
    for n in (20, 50, 100, 200):
        f[f"ema{n}"] = ema(c, n)
    f["rsi14"], f["rsi3"] = rsi(c, 14), rsi(c, 3)
    f["atr"] = atr(df)
    f["atr_pct"] = f["atr"] / c
    f["atr_rank"] = f["atr_pct"].rolling(252, min_periods=126).rank(pct=True)
    f["mom63"] = c.pct_change(63)
    f["weekly_up"] = weekly_trend_up(df)
    f["ema200_slope"] = f["ema200"] / f["ema200"].shift(20) - 1
    f["turnover20"] = (c * df["volume"]).rolling(20).median()
    f["vol_ratio"] = df["volume"] / df["volume"].rolling(20).mean().shift(1)
    for n in (20, 55, 100):
        f[f"hh{n}"] = df["high"].rolling(n).max().shift(1)
    f["gap_down"] = (df["open"] / c.shift(1) - 1).clip(upper=0).abs()
    f["worst_gap"] = f["gap_down"].rolling(500, min_periods=120).max()
    return f


def regime(f: pd.DataFrame, c: pd.Series) -> pd.Series:
    """Vier Marktphasen: Trend (über/unter steigender EMA 200) × Volatilität (über/unter eigenem Median)."""
    trend = pd.Series(np.where((c > f["ema200"]) & (f["ema200_slope"] > 0), "Aufwärtstrend", "Kein Aufwärtstrend"), index=c.index)
    vol = pd.Series(np.where(f["atr_rank"] > 0.5, "hohe Volatilität", "niedrige Volatilität"), index=c.index)
    return (trend + ", " + vol).where(f["ema200_slope"].notna() & f["atr_rank"].notna())
