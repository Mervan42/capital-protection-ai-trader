"""Strategien: wenige, einfache, begründbare Long-Regeln auf Tagesbasis mit kleinem Parameterraum.

Ein Signal entsteht mit dem Tagesschluss t und wird frühestens zur Eröffnung t+1 ausgeführt.
"""

import hashlib
import inspect
import itertools
import json
from collections.abc import Callable
from dataclasses import dataclass

import pandas as pd

from app.core.types import AssetClass as A

UNIVERSE = (A.AKTIE, A.ETF, A.KRYPTO, A.EDELMETALL)


@dataclass(frozen=True)
class StrategyDef:
    key: str
    name: str
    thesis: str
    counter: str
    grid: dict[str, tuple]
    entries: Callable[[pd.DataFrame, pd.DataFrame, dict], pd.Series]
    universe: tuple[A, ...] = UNIVERSE

    def combos(self) -> list[dict]:
        return [dict(zip(self.grid, v, strict=True)) for v in itertools.product(*self.grid.values())]

    def fingerprint(self) -> str:
        """Ändert sich Code, gemeinsamer Filter oder Parameterraum, verfallen alle bisherigen Nachweise."""
        src = inspect.getsource(self.entries) + inspect.getsource(_uptrend) + json.dumps(self.grid, sort_keys=True)
        return hashlib.sha256(src.encode()).hexdigest()


def _uptrend(df: pd.DataFrame, f: pd.DataFrame) -> pd.Series:
    return (df["close"] > f["ema200"]) & (f["ema50"] > f["ema200"]) & (f["ema200_slope"] > 0) & (f["weekly_up"] == 1)


def _pullback(df: pd.DataFrame, f: pd.DataFrame, p: dict) -> pd.Series:
    c = df["close"]
    dipped = f["rsi14"].rolling(5).min() < p["rsi_dip"]
    reclaim = (c > f["ema20"]) & (c.shift(1) <= f["ema20"].shift(1))
    return _uptrend(df, f) & dipped & reclaim


def _breakout(df: pd.DataFrame, f: pd.DataFrame, p: dict) -> pd.Series:
    c, hh = df["close"], f[f"hh{p['lookback']}"]
    return _uptrend(df, f) & (c > hh) & (c.shift(1) <= hh.shift(1)) & (f["vol_ratio"] > 1.2) & (f["atr_rank"] < 0.8)


def _reversion(df: pd.DataFrame, f: pd.DataFrame, p: dict) -> pd.Series:
    c = df["close"]
    return _uptrend(df, f) & (f["rsi3"].shift(1) < p["rsi_low"]) & (c > df["high"].shift(1)) & (f["atr_rank"] < 0.9)


STRATEGIES: dict[str, StrategyDef] = {d.key: d for d in (
    StrategyDef("TREND_RUECKSETZER", "Rücksetzer im Aufwärtstrend",
                "Nach einer Schwächephase im intakten Tages- und Wochentrend holt der Kurs die EMA 20 zurück.",
                "Der Rücksetzer kann der Beginn einer Trendwende sein; Trendfilter reagieren verzögert.",
                {"rsi_dip": (40, 45), "stop_atr": (2.0, 3.0), "rr": (2.0, 3.0), "max_bars": (40,)}, _pullback),
    StrategyDef("AUSBRUCH", "Ausbruch auf neues Hoch",
                "Neues Mehrmonatshoch mit erhöhtem Volumen bei nicht überhitzter Volatilität.",
                "Viele Ausbrüche scheitern; Gewinne stammen oft aus wenigen Trades, Verlustserien sind normal.",
                {"lookback": (55, 100), "stop_atr": (2.0, 3.0), "rr": (2.0, 3.0), "max_bars": (60,)}, _breakout),
    StrategyDef("KURZFRIST_UMKEHR", "Kurzfristige Umkehr im Trend",
                "Kurze Überverkauftheit im Aufwärtstrend löst sich mit Schluss über dem Vortageshoch.",
                "Kleine Bewegungen reagieren empfindlich auf Kosten; fallende Märkte setzen sich gelegentlich fort.",
                {"rsi_low": (15, 25), "stop_atr": (1.5, 2.5), "rr": (1.8, 2.5), "max_bars": (15,)}, _reversion),
)}
