"""Datenqualität: lieber eine gute Reihe sperren als eine schlechte benutzen."""

from datetime import UTC, datetime

import numpy as np
import pandas as pd


def assess(df: pd.DataFrame, weekends: bool, now: datetime | None = None) -> dict:
    now = pd.Timestamp(now or datetime.now(UTC))
    if df.empty:
        return {"ok": False, "bars": 0, "issues": ["Keine Daten vorhanden."], "warnings": [], "fresh": False,
                "age_days": None, "first": None, "last": None}
    issues, warnings = [], []
    o, h, lo, c = (df[k] for k in ("open", "high", "low", "close"))
    if (df[["open", "high", "low", "close"]] <= 0).any().any():
        issues.append("Nicht-positive Kurse gefunden.")
    eps = c * 1e-6
    bad = ((h + eps < np.maximum(o, c)) | (lo - eps > np.minimum(o, c)) | (h + eps < lo)).sum()
    if bad > max(2, len(df) * 0.002):
        issues.append(f"{bad} Kerzen mit widersprüchlichem Hoch/Tief.")
    elif bad:
        warnings.append(f"{bad} Kerzen mit widersprüchlichem Hoch/Tief.")

    gaps = df.index.to_series().diff().dt.days.iloc[1:]
    max_gap = 2 if weekends else 6
    recent = gaps.iloc[-260:]
    if (recent > max_gap).any():
        issues.append(f"Datenlücke von {int(recent.max())} Tagen im letzten Jahr.")
    elif (gaps > max_gap).any():
        warnings.append(f"Größte historische Lücke: {int(gaps.max())} Tage.")

    r = np.log(c).diff().dropna()
    if len(r) > 60:
        # Sprung, der sofort vollständig zurückgenommen wird = typischer Datenfehler, kein Marktereignis.
        vol = r.abs().rolling(60, min_periods=20).median().shift(1)
        spike = (r.abs() > 15 * vol) & (r.abs() > 0.1) & ((r + r.shift(-1)).abs() < 0.15 * r.abs())
        # Stark erhöhter Umsatz an diesem Tag spricht für echten Handel (z. B. März 2020): Hinweis statt Sperre.
        usual = df["volume"].rolling(60, min_periods=20).median().shift(1).reindex(r.index)
        real = spike & (usual > 0) & (df["volume"].reindex(r.index) >= 2 * usual)
        for hit, target, text in ((spike & ~real, issues, "verdächtige Kursspitze(n)"), (real, warnings, "extreme Kursbewegung(en) mit hohem Umsatz")):
            if hit.any():
                target.append(f"{int(hit.sum())} {text}, zuletzt {hit[hit].index[-1].date()}.")

    age = (now - df.index[-1]).total_seconds() / 86400
    fresh = age <= (2.2 if weekends else 5.2)
    if not fresh:
        issues.append(f"Daten veraltet: letzte Kerze ist {age:.1f} Tage alt.")
    if df["volume"].isna().all():
        warnings.append("Quelle liefert kein Volumen – Liquidität nicht prüfbar.")
    return {"ok": not issues, "bars": len(df), "issues": issues, "warnings": warnings, "fresh": fresh,
            "age_days": round(age, 2), "first": df.index[0].isoformat(), "last": df.index[-1].isoformat()}
