"""Lernen heißt hier: Prognosen festhalten, später abgleichen, Erkenntnisse vorschlagen. Es ändert nie selbst eine Strategie."""

from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.analysis import indicators as ind
from app.core.models import Forecast, Instrument, Position, Signal
from app.data import service as data
from app.journal import service as journal

HORIZON, SHRINK, MIN_BARS = 5, 20, 500


def regime_probability(df: pd.DataFrame, horizon: int = HORIZON) -> dict | None:
    """Anteil steigender 5-Tage-Fenster in gleicher Marktphase, zur Grundrate geschrumpft.

    Gezählt werden nur nicht überlappende Fenster, da sonst eine Scheingenauigkeit entstünde."""
    if len(df) < MIN_BARS:
        return None
    reg = ind.regime(ind.features(df), df["close"])
    cur = reg.iloc[-1]
    if not isinstance(cur, str):
        return None
    up = (df["close"].shift(-horizon) > df["close"]).astype(float).where(df["close"].shift(-horizon).notna())
    d = pd.DataFrame({"up": up, "reg": reg}).dropna().iloc[::-horizon]
    base = d["up"].mean()
    same = d.loc[d["reg"] == cur, "up"]
    return {"regime": cur, "prob": float((same.sum() + SHRINK * base) / (len(same) + SHRINK)), "base": float(base), "n": int(len(same))}


def make_forecasts(s: Session) -> int:
    n = 0
    for inst in s.scalars(select(Instrument).where(Instrument.active, Instrument.key != "VIX")):
        q = data.status(s, inst.id, "1d").quality or {}
        if not q.get("ok"):
            continue
        df = data.load(s, inst.id)
        r = regime_probability(df)
        if r:
            new = s.scalar(insert(Forecast).values(
                instrument_id=inst.id, made_for=df.index[-1].to_pydatetime(), horizon=HORIZON, regime=r["regime"], prob_up=r["prob"],
                base_rate=r["base"], n_obs=r["n"], ref_close=float(df["close"].iloc[-1]),
            ).on_conflict_do_nothing(index_elements=["instrument_id", "made_for", "horizon"]).returning(Forecast.id))
            n += new is not None
    return n


def evaluate_forecasts(s: Session) -> int:
    n = 0
    for f in s.scalars(select(Forecast).where(Forecast.outcome.is_(None))):
        df = data.load(s, f.instrument_id, start=f.made_for)
        if len(df) <= f.horizon or df.index[0] != pd.Timestamp(f.made_for):
            continue
        # Bezug ist die Reihe selbst, nicht ref_close: nachträgliche Dividendenbereinigung verschiebt beide Werte gemeinsam.
        f.realized_return = float(df["close"].iloc[f.horizon] / df["close"].iloc[0] - 1)
        f.outcome, f.evaluated_at = f.realized_return > 0, datetime.now(UTC)
        n += 1
    return n


def forecast_quality(s: Session) -> dict:
    rows = s.execute(select(Forecast.prob_up, Forecast.base_rate, Forecast.outcome).where(Forecast.outcome.is_not(None))).all()
    pending = len(s.scalars(select(Forecast.id).where(Forecast.outcome.is_(None))).all())
    if len(rows) < 30:
        return {"n": len(rows), "pending": pending, "available": False, "text": f"Erst {len(rows)} ausgewertete Prognosen – ab 30 wird die Güte ausgewiesen."}
    p, b, y = (np.array(x, dtype=float) for x in zip(*rows, strict=True))
    bs, bb = float(np.mean((p - y) ** 2)), float(np.mean((b - y) ** 2))
    skill = 1 - bs / bb if bb else 0.0
    bins = []
    for lo in np.arange(0.3, 0.8, 0.1):
        m = (p >= lo) & (p < lo + 0.1)
        if m.sum() >= 5:
            bins.append({"predicted": float(p[m].mean()), "observed": float(y[m].mean()), "n": int(m.sum())})
    return {"n": len(rows), "pending": pending, "available": True, "brier": bs, "brier_base": bb, "skill": skill, "bins": bins,
            "text": "Prognosen sind besser als die Grundrate." if skill > 0.01 else "Prognosen sind nicht besser als die Grundrate und sollten nicht als Entscheidungshilfe dienen."}


def insights(s: Session, days: int = 30) -> dict:
    """Vorschläge zur menschlichen Prüfung, aus gezählten Fakten."""
    since = datetime.now(UTC) - timedelta(days=days)
    sigs = s.scalars(select(Signal).where(Signal.created_at >= since)).all()
    reasons: dict[str, int] = {}
    for x in sigs:
        for g in x.gates:
            if g["blocks"]:
                reasons[g["label"]] = reasons.get(g["label"], 0) + 1
    closed = s.scalars(select(Position).where(Position.venue == "PAPER", Position.status == "GESCHLOSSEN", Position.exit_ts >= since)).all()
    out, props = [], []
    if reasons:
        k, n = max(reasons.items(), key=lambda x: x[1])
        out.append(f"In den letzten {days} Tagen am häufigsten nicht erfüllt: {k} ({n} von {len(sigs)} Kandidaten).")
        if k.startswith("Kosten"):
            props.append("Kosten verhindern die meisten Trades: größeres Kapital, günstigere Instrumente oder weitere Stops untersuchen – nicht die Kostengrenze lockern.")
    gap = [p for p in closed if p.exit_reason and "Kurslücke" in p.exit_reason]
    if gap:
        out.append(f"{len(gap)} Paper-Ausstieg(e) durch Kurslücken schlechter als der Stop.")
        props.append("Instrumente mit Kurslücken-Ausstiegen auf Quartalstermine prüfen.")
    if not out:
        out.append("Keine auswertbaren Ereignisse im Zeitraum.")
    q = forecast_quality(s)
    out.append(q["text"])
    if q["available"] and q["skill"] <= 0.01:
        props.append("Marktphasen-Prognose bringt keinen Mehrwert: Merkmale überarbeiten und mit neuem Fingerprint vollständig neu prüfen.")
    return {"findings": out, "proposals": props, "rejections": dict(sorted(reasons.items(), key=lambda x: -x[1]))}


def daily_review(s: Session) -> dict:
    n = evaluate_forecasts(s)
    i = insights(s)
    journal.log(s, "LERNEN", "Tagesauswertung", {"ausgewertete_prognosen": n, **i})
    return i
