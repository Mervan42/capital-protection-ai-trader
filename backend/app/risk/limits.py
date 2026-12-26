"""Verlust- und Risikogrenzen. Verschärfen gilt sofort, Lockern erst nach 24 Stunden – und nie über die festen Obergrenzen."""

from dataclasses import asdict, dataclass, fields
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.core import store

COOLING_OFF = timedelta(hours=24)


@dataclass(frozen=True)
class RiskLimits:
    risk_per_trade_pct: float = 0.10
    daily_loss_pct: float = 0.25
    weekly_loss_pct: float = 0.50
    monthly_loss_pct: float = 1.00
    open_risk_pct: float = 0.25
    max_position_pct: float = 10.0
    max_class_pct: float = 25.0
    max_fx_pct: float = 30.0
    max_correlation: float = 0.70
    min_reward_risk: float = 1.5
    max_cost_share: float = 0.20  # Kosten als Anteil am geplanten Risiko
    max_spread_bps: float = 20.0
    max_adv_pct: float = 0.5  # Position als Anteil am mittleren Tagesumsatz
    max_gap_loss_pct: float = 0.50  # Verlust bei Wiederholung der größten historischen Kurslücke
    max_entry_drift_atr: float = 0.25


# (Untergrenze, Obergrenze): im Code fest, über die Oberfläche nicht verschiebbar.
HARD = {
    "risk_per_trade_pct": (0.01, 1.0), "daily_loss_pct": (0.05, 2.0), "weekly_loss_pct": (0.05, 4.0),
    "monthly_loss_pct": (0.1, 6.0), "open_risk_pct": (0.01, 2.0), "max_position_pct": (0.5, 25.0),
    "max_class_pct": (1.0, 60.0), "max_fx_pct": (0.0, 100.0), "max_correlation": (0.2, 0.9),
    "min_reward_risk": (1.0, 10.0), "max_cost_share": (0.01, 0.5), "max_spread_bps": (1.0, 60.0),
    "max_adv_pct": (0.01, 2.0), "max_gap_loss_pct": (0.05, 2.0), "max_entry_drift_atr": (0.05, 1.0),
}
HIGHER_IS_STRICTER = {"min_reward_risk"}
NAMES = {f.name for f in fields(RiskLimits)}


def current(s: Session, now: datetime | None = None) -> RiskLimits:
    now = now or datetime.now(UTC)
    v = store.get_value(s, "limits")
    pend = store.get_value(s, "limits_pending")
    due = {k: p["value"] for k, p in pend.items() if datetime.fromisoformat(p["effective_at"]) <= now}
    if due:
        v |= due
        store.set_value(s, "limits", v)
        store.set_value(s, "limits_pending", {k: p for k, p in pend.items() if k not in due})
    return RiskLimits(**{k: float(x) for k, x in v.items() if k in NAMES})


def change(s: Session, new: dict[str, float], now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    cur = asdict(current(s, now))
    applied, pending = {}, store.get_value(s, "limits_pending")
    for k, x in new.items():
        if k not in NAMES:
            raise ValueError(f"Unbekannte Grenze: {k}")
        lo, hi = HARD[k]
        if not lo <= x <= hi:
            raise ValueError(f"{k} muss zwischen {lo} und {hi} liegen.")
    merged = cur | new
    if not merged["risk_per_trade_pct"] <= merged["open_risk_pct"]:
        raise ValueError("Risiko pro Trade darf das gesamte offene Risiko nicht übersteigen.")
    if not merged["daily_loss_pct"] <= merged["weekly_loss_pct"] <= merged["monthly_loss_pct"]:
        raise ValueError("Es muss gelten: Tageslimit ≤ Wochenlimit ≤ Monatslimit.")
    for k, x in new.items():
        if x == cur[k]:
            pending.pop(k, None)
        elif (x > cur[k]) if k in HIGHER_IS_STRICTER else (x < cur[k]):
            applied[k] = x
            pending.pop(k, None)
        else:
            pending[k] = {"value": x, "effective_at": (now + COOLING_OFF).isoformat()}
    store.set_value(s, "limits", cur | applied)
    store.set_value(s, "limits_pending", pending)
    return {"applied": applied, "pending": pending}
