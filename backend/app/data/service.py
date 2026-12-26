from datetime import UTC, datetime, timedelta

import pandas as pd
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.models import Bar, DataStatus, Instrument
from app.data.providers import COLS, PROVIDERS, TF_DELTA, DataError, Provider, usable_sources
from app.data.quality import assess

HISTORY_START = datetime(2005, 1, 1, tzinfo=UTC)
INTRADAY_DAYS = {"5m": 10, "1h": 60}
CROSSCHECK_MAX_PCT = 1.5


def upsert(s: Session, inst: Instrument, tf: str, df: pd.DataFrame, provider_name: str, trust: str) -> int:
    rows = [
        dict(instrument_id=inst.id, timeframe=tf, ts=ts.to_pydatetime(), open=r.open, high=r.high, low=r.low, close=r.close,
             volume=None if pd.isna(r.volume) else r.volume, source=provider_name, trust=trust)
        for ts, r in zip(df.index, df.itertuples(), strict=True)
    ]
    for i in range(0, len(rows), 2000):
        q = insert(Bar).values(rows[i : i + 2000])
        s.execute(q.on_conflict_do_update(
            index_elements=["instrument_id", "timeframe", "ts"],
            set_={k: q.excluded[k] for k in (*COLS, "source", "trust")} | {"fetched_at": func.now()},
        ))
    return len(rows)


def load(s: Session, instrument_id: int, tf: str = "1d", start: datetime | None = None) -> pd.DataFrame:
    q = select(Bar.ts, Bar.open, Bar.high, Bar.low, Bar.close, Bar.volume).where(
        Bar.instrument_id == instrument_id, Bar.timeframe == tf).order_by(Bar.ts)
    if start:
        q = q.where(Bar.ts >= start)
    df = pd.DataFrame(s.execute(q).all(), columns=["ts", *COLS])
    df["ts"] = pd.to_datetime(df["ts"], utc=True)
    return df.set_index("ts").astype(float)


def trust_of(s: Session, instrument_id: int) -> str | None:
    return s.scalar(select(Bar.trust).where(Bar.instrument_id == instrument_id, Bar.timeframe == "1d")
                    .order_by(Bar.ts.desc()).limit(1))


def status(s: Session, instrument_id: int, tf: str) -> DataStatus:
    st = s.get(DataStatus, (instrument_id, tf))
    if not st:
        st = DataStatus(instrument_id=instrument_id, timeframe=tf)
        s.add(st)
    return st


def _fetch_daily(s: Session, inst: Instrument, prov: Provider, symbol: str) -> pd.DataFrame:
    """Inkrementell mit Überlappung. Weicht die Überlappung ab (Split, Dividende, Quellwechsel), wird alles neu geladen."""
    old = load(s, inst.id, "1d")
    if len(old) and inst.active_source == prov.name:
        new = prov.fetch(symbol, "1d", old.index[-1].to_pydatetime() - timedelta(days=15))
        both = old.index.intersection(new.index)
        if len(both) and ((new.loc[both, "close"] / old.loc[both, "close"] - 1).abs() < 5e-4).all():
            return new
    full = prov.fetch(symbol, "1d", HISTORY_START)
    if full.empty:
        raise DataError(f"{prov.name}: leere Antwort für {symbol}")
    s.execute(delete(Bar).where(Bar.instrument_id == inst.id))
    inst.active_source = prov.name
    return full


def ingest(s: Session, inst: Instrument, intraday: bool = True) -> DataStatus:
    """Lädt eine Reihe, prüft Qualität und vergleicht mit einer zweiten Quelle. Fehler landen im Status, nicht im Nirwana."""
    st = status(s, inst.id, "1d")
    st.last_attempt = datetime.now(UTC)
    srcs = usable_sources(inst.sources)
    # Eine funktionierende Hauptquelle bleibt Hauptquelle, damit Reihen nicht zwischen Anbietern springen.
    if inst.active_source == "import" and not srcs:
        st.quality = assess(load(s, inst.id), inst.trades_weekends)
        return st
    if not srcs:
        st.last_error = "Keine Quelle verfügbar: " + "; ".join(
            f"{x['provider']}: {PROVIDERS[x['provider']].available()[1]}" for x in inst.sources if x["provider"] in PROVIDERS)
        st.quality = assess(load(s, inst.id), inst.trades_weekends)
        return st
    prov, symbol = srcs[0]
    try:
        with s.begin_nested():
            upsert(s, inst, "1d", _fetch_daily(s, inst, prov, symbol), prov.name, prov.trust)
        st.last_success, st.last_error = datetime.now(UTC), None
    except (DataError, KeyError, ValueError, TypeError) as e:
        st.last_error = str(e) or type(e).__name__
    df = load(s, inst.id)
    st.quality = assess(df, inst.trades_weekends)

    st.crosscheck_pct = None
    if len(srcs) > 1 and len(df):
        p2, sym2 = srcs[1]
        try:
            other = p2.fetch(sym2, "1d", datetime.now(UTC) - timedelta(days=12))
            both = df.index.intersection(other.index)
            if len(both):
                st.crosscheck_pct = float((df.loc[both, "close"] / other.loc[both, "close"] - 1).abs().max() * 100)
                st.crosscheck_at = datetime.now(UTC)
        except (DataError, KeyError, ValueError, TypeError) as e:
            st.quality = {**st.quality, "warnings": [*st.quality["warnings"], f"Gegenprüfung nicht möglich: {e}"]}
    if st.crosscheck_pct is not None and st.crosscheck_pct > CROSSCHECK_MAX_PCT:
        st.quality = {**st.quality, "ok": False, "issues": [
            *st.quality["issues"], f"Abweichung zur Zweitquelle {p2.name}: {st.crosscheck_pct:.2f} %."]}

    if intraday:
        for tf, days in INTRADAY_DAYS.items():
            if tf not in prov.timeframes:
                continue
            sti = status(s, inst.id, tf)
            sti.last_attempt = datetime.now(UTC)
            try:
                bars = prov.fetch(symbol, tf, datetime.now(UTC) - timedelta(days=days))
                with s.begin_nested():
                    upsert(s, inst, tf, bars, prov.name, prov.trust)
                sti.last_success, sti.last_error = datetime.now(UTC), None
            except (DataError, KeyError, ValueError, TypeError) as e:
                sti.last_error = str(e) or type(e).__name__
    s.flush()
    return st


def import_csv(s: Session, inst: Instrument, raw: bytes) -> dict:
    """CSV mit Spalten date,open,high,low,close[,volume]. Ersetzt die Tagesreihe vollständig."""
    import io

    df = pd.read_csv(io.BytesIO(raw))
    df.columns = [c.strip().lower() for c in df.columns]
    missing = {"date", "open", "high", "low", "close"} - set(df.columns)
    if missing:
        raise DataError(f"Spalten fehlen: {', '.join(sorted(missing))}")
    if "volume" not in df:
        df["volume"] = None
    from app.data.providers import frame

    clean = frame(df[["date", *COLS]].values.tolist(), "1d")
    if clean.empty:
        raise DataError("Datei enthält keine gültigen Zeilen.")
    q = assess(clean, inst.trades_weekends)
    s.execute(delete(Bar).where(Bar.instrument_id == inst.id))
    upsert(s, inst, "1d", clean, "import", "IMPORT")
    inst.active_source = "import"
    st = status(s, inst.id, "1d")
    st.last_success, st.last_error, st.quality = datetime.now(UTC), None, q
    return q


def resample(df: pd.DataFrame, tf: str) -> pd.DataFrame:
    """Nur vollständige Zielkerzen (Kerzenbeginn als Zeitstempel)."""
    out = df.resample({"15m": "15min", "4h": "4h"}[tf]).agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}).dropna(subset=["close"])
    end = df.index[-1] + (df.index[1] - df.index[0]) if len(df) > 1 else df.index[-1]
    return out[out.index + TF_DELTA[tf] <= end]


def fx_to_eur(s: Session, currency: str) -> pd.Series | None:
    """EUR je 1 Einheit Fremdwährung aus EZB-Referenzkursen; None wenn nicht vorhanden."""
    if currency == "EUR":
        return pd.Series(dtype=float)
    inst = s.scalar(select(Instrument).where(Instrument.key == f"EUR-{currency}"))
    if not inst:
        return None
    df = load(s, inst.id)
    return 1 / df["close"] if len(df) else None


def fx_at(series: pd.Series | None, ts: datetime, max_age_days: int = 7) -> float | None:
    if series is None:
        return None
    if series.empty:
        return 1.0
    cut = series.loc[: pd.Timestamp(ts)]
    if cut.empty or (pd.Timestamp(ts) - cut.index[-1]).days > max_age_days:
        return None
    return float(cut.iloc[-1])
