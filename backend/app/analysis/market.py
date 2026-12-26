"""Marktanalyse je Instrument über mehrere Zeitebenen."""

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.analysis import indicators as ind
from app.core.models import Instrument
from app.data import service as data


def _n(x) -> float | None:
    return None if x is None or not np.isfinite(x) else round(float(x), 6)


def trend_of(df: pd.DataFrame) -> dict | None:
    if len(df) < 60:
        return None
    c = df["close"]
    e20, e50 = ind.ema(c, 20).iloc[-1], ind.ema(c, 50).iloc[-1]
    p = c.iloc[-1]
    d = "aufwärts" if p > e20 > e50 else "abwärts" if p < e20 < e50 else "seitwärts"
    return {"trend": d, "rsi": _n(ind.rsi(c).iloc[-1]), "close": _n(p), "ts": df.index[-1].isoformat()}


def timeframes(s: Session, inst: Instrument, daily: pd.DataFrame) -> dict:
    out: dict = {k: None for k in ("5m", "15m", "1h", "4h", "1d", "1w")}
    m5, h1 = data.load(s, inst.id, "5m"), data.load(s, inst.id, "1h")
    if len(m5):
        out["5m"], out["15m"] = trend_of(m5), trend_of(data.resample(m5, "15m"))
    if len(h1):
        out["1h"], out["4h"] = trend_of(h1), trend_of(data.resample(h1, "4h"))
    out["1d"] = trend_of(daily)
    w = daily.resample("W-SUN").agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}).dropna()
    # Die letzte Woche ist erst mit Ablauf des Sonntags vollständig.
    w = w[w.index + pd.Timedelta(days=1) <= pd.Timestamp.now(tz="UTC")]
    out["1w"] = trend_of(w)
    return out


def analyze(s: Session, inst: Instrument) -> dict:
    st = data.status(s, inst.id, "1d")
    q = st.quality or {"ok": False, "issues": ["Noch keine Daten geladen."], "warnings": [], "bars": 0}
    base = {"id": inst.id, "key": inst.key, "name": inst.name, "asset_class": inst.asset_class, "currency": inst.currency,
            "tradable": inst.tradable, "source": inst.active_source, "quality": q, "error": st.last_error,
            "crosscheck_pct": st.crosscheck_pct}
    df = data.load(s, inst.id)
    if len(df) < 60:
        return base | {"available": False}
    f = ind.features(df)
    c, last = df["close"], f.iloc[-1]
    m, bb = ind.macd(c).iloc[-1], ind.bollinger(c).iloc[-1]
    has_vol = df["volume"].notna().any() and (df["volume"].iloc[-20:] > 0).any()
    hv = np.log(c).diff().iloc[-20:].std() * np.sqrt(365 if inst.trades_weekends else 252)

    def chg(n: int) -> float | None:
        return _n((c.iloc[-1] / c.iloc[-1 - n] - 1) * 100) if len(c) > n else None

    year = c[c.index >= c.index[-1] - pd.Timedelta(days=365)]
    reg = ind.regime(f, c).iloc[-1]
    return base | {
        "available": True, "ts": df.index[-1].isoformat(), "close": _n(c.iloc[-1]),
        "change": {"1d": chg(1), "1w": chg(7 if inst.trades_weekends else 5), "1m": chg(30 if inst.trades_weekends else 21),
                   "1y": chg(365 if inst.trades_weekends else 252)},
        "regime": reg if isinstance(reg, str) else None,
        "drawdown_1y": _n((c.iloc[-1] / year.max() - 1) * 100),
        "ema": {str(n): _n(last[f"ema{n}"]) for n in (20, 50, 100, 200)},
        "rsi": _n(last["rsi14"]), "macd": {k: _n(m[k]) for k in ("macd", "signal", "hist")},
        "atr_pct": _n(last["atr_pct"] * 100), "atr_rank": _n(last["atr_rank"]), "volatility": _n(hv * 100),
        "bollinger": {k: _n(bb[k]) for k in ("upper", "mid", "lower")},
        "vwap20": _n(ind.vwap_rolling(df).iloc[-1]) if has_vol else None,
        "turnover20": _n(last["turnover20"]) if has_vol else None, "volume_ratio": _n(last["vol_ratio"]) if has_vol else None,
        "levels": ind.levels(df), "fibonacci": ind.fibonacci(df), "structure": ind.structure(df),
        "divergence": ind.divergence(df), "momentum_63d": _n(last["mom63"] * 100),
        "breakout_55d": bool(c.iloc[-1] > last["hh55"]) if np.isfinite(last["hh55"]) else None,
        "timeframes": timeframes(s, inst, df),
    }
