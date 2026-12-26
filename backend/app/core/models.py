from datetime import date, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

TS = DateTime(timezone=True)


class Instrument(Base):
    __tablename__ = "instruments"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    asset_class: Mapped[str] = mapped_column(String(20), index=True)
    currency: Mapped[str] = mapped_column(String(3))
    # Geordnete Liste {provider, symbol}; die erste verfügbare Quelle wird Hauptquelle, die nächste dient der Gegenprüfung.
    sources: Mapped[list] = mapped_column(JSON)
    active_source: Mapped[str | None] = mapped_column(String(20))
    trades_weekends: Mapped[bool] = mapped_column(Boolean, default=False)
    # Nur vollständig bezahlbare Produkte sind handelbar; Indizes, FX-Referenzkurse usw. sind reine Analyseobjekte.
    tradable: Mapped[bool] = mapped_column(Boolean, default=False)
    fractional: Mapped[bool] = mapped_column(Boolean, default=False)
    spread_bps: Mapped[float] = mapped_column(Float, default=5.0)
    fee_bps: Mapped[float] = mapped_column(Float, default=5.0)
    fee_min: Mapped[float] = mapped_column(Float, default=0.0)
    broker_contract: Mapped[dict | None] = mapped_column(JSON)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Bar(Base):
    """Zeitreihe; mit TimescaleDB als Hypertable angelegt (siehe Migration)."""

    __tablename__ = "bars"
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"), primary_key=True)
    timeframe: Mapped[str] = mapped_column(String(4), primary_key=True)
    ts: Mapped[datetime] = mapped_column(TS, primary_key=True)
    open: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    low: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)
    volume: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(20))
    trust: Mapped[str] = mapped_column(String(12))
    fetched_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class DataStatus(Base):
    __tablename__ = "data_status"
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"), primary_key=True)
    timeframe: Mapped[str] = mapped_column(String(4), primary_key=True)
    last_attempt: Mapped[datetime | None] = mapped_column(TS)
    last_success: Mapped[datetime | None] = mapped_column(TS)
    last_error: Mapped[str | None] = mapped_column(Text)
    quality: Mapped[dict | None] = mapped_column(JSON)
    crosscheck_pct: Mapped[float | None] = mapped_column(Float)
    crosscheck_at: Mapped[datetime | None] = mapped_column(TS)


class NewsItem(Base):
    __tablename__ = "news"
    id: Mapped[int] = mapped_column(primary_key=True)
    uid: Mapped[str] = mapped_column(String(64), unique=True)
    source: Mapped[str] = mapped_column(String(60))
    primary_source: Mapped[bool] = mapped_column(Boolean, default=True)
    title: Mapped[str] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    summary_by: Mapped[str] = mapped_column(String(20), default="QUELLE")
    url: Mapped[str] = mapped_column(Text)
    published_at: Mapped[datetime] = mapped_column(TS, index=True)
    fetched_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    ki: Mapped[dict | None] = mapped_column(JSON)


class EconEvent(Base):
    __tablename__ = "econ_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    name: Mapped[str] = mapped_column(String(160))
    region: Mapped[str] = mapped_column(String(8))
    importance: Mapped[int] = mapped_column(Integer)  # 3 = handelssperrend
    source: Mapped[str] = mapped_column(String(80))
    __table_args__ = (UniqueConstraint("day", "name"),)


class EarningsEvent(Base):
    """Termine von Quartalszahlen. Vergangene stammen von der SEC, künftige tragen ihre Verlässlichkeit im Status."""

    __tablename__ = "earnings_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"))
    day: Mapped[date] = mapped_column(Date, index=True)
    status: Mapped[str] = mapped_column(String(16))  # VEROEFFENTLICHT | BESTAETIGT | GEMELDET | GESCHAETZT
    source: Mapped[str] = mapped_column(String(80))
    url: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    __table_args__ = (UniqueConstraint("instrument_id", "day", "status"),)


class Fundamentals(Base):
    """Letzter Stand der Geschäftszahlen je Aktie, berechnet aus amtlichen Meldungen."""

    __tablename__ = "fundamentals"
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"), primary_key=True)
    accession: Mapped[str] = mapped_column(String(30))  # Bericht, auf dem der Stand beruht
    report: Mapped[dict] = mapped_column(JSON)
    fetched_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class Strategy(Base):
    __tablename__ = "strategies"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(40), unique=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    params: Mapped[dict | None] = mapped_column(JSON)
    state: Mapped[str] = mapped_column(String(20), default="GESPERRT")
    state_reason: Mapped[str] = mapped_column(Text, default="Noch nicht geprüft.")
    paper_since: Mapped[date | None] = mapped_column(Date)
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())


class BacktestRun(Base):
    __tablename__ = "backtest_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    strategy_key: Mapped[str] = mapped_column(String(40), index=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    passed: Mapped[bool] = mapped_column(Boolean)
    report: Mapped[dict] = mapped_column(JSON)


class Signal(Base):
    """Jeder Kandidat – freigegeben oder abgelehnt – mit vollständigem Prüfprotokoll."""

    __tablename__ = "signals"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now(), index=True)
    bar_ts: Mapped[datetime] = mapped_column(TS)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"))
    strategy_key: Mapped[str] = mapped_column(String(40))
    accepted: Mapped[bool] = mapped_column(Boolean)
    message: Mapped[str] = mapped_column(Text)
    proposal: Mapped[dict | None] = mapped_column(JSON)
    gates: Mapped[list] = mapped_column(JSON)
    expires_at: Mapped[datetime | None] = mapped_column(TS)
    __table_args__ = (UniqueConstraint("bar_ts", "instrument_id", "strategy_key"),)


class Position(Base):
    """Paper- oder Live-Position von der Order bis zum Abschluss."""

    __tablename__ = "positions"
    id: Mapped[int] = mapped_column(primary_key=True)
    venue: Mapped[str] = mapped_column(String(8), index=True)
    status: Mapped[str] = mapped_column(String(12), index=True)  # ORDER, OFFEN, GESCHLOSSEN, VERFALLEN
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"))
    strategy_key: Mapped[str] = mapped_column(String(40))
    fingerprint: Mapped[str] = mapped_column(String(64))
    signal_id: Mapped[int | None] = mapped_column(ForeignKey("signals.id"))
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    signal_ts: Mapped[datetime] = mapped_column(TS)
    qty: Mapped[float] = mapped_column(Float)
    planned_entry: Mapped[float] = mapped_column(Float)
    max_entry: Mapped[float] = mapped_column(Float)
    stop: Mapped[float] = mapped_column(Float)
    target: Mapped[float] = mapped_column(Float)
    max_bars: Mapped[int] = mapped_column(Integer)
    bars_held: Mapped[int] = mapped_column(Integer, default=0)
    last_bar_ts: Mapped[datetime | None] = mapped_column(TS)
    entry_ts: Mapped[datetime | None] = mapped_column(TS)
    entry_price: Mapped[float | None] = mapped_column(Float)
    entry_fx: Mapped[float | None] = mapped_column(Float)
    exit_ts: Mapped[datetime | None] = mapped_column(TS)
    exit_price: Mapped[float | None] = mapped_column(Float)
    exit_fx: Mapped[float | None] = mapped_column(Float)
    exit_reason: Mapped[str | None] = mapped_column(String(40))
    planned_risk: Mapped[float] = mapped_column(Float)
    costs: Mapped[float] = mapped_column(Float, default=0.0)
    pnl: Mapped[float | None] = mapped_column(Float)


class EquitySnapshot(Base):
    __tablename__ = "equity"
    venue: Mapped[str] = mapped_column(String(8), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    equity: Mapped[float] = mapped_column(Float)
    cash: Mapped[float] = mapped_column(Float)


class Forecast(Base):
    __tablename__ = "forecasts"
    id: Mapped[int] = mapped_column(primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id"))
    made_for: Mapped[datetime] = mapped_column(TS)
    horizon: Mapped[int] = mapped_column(Integer)
    regime: Mapped[str] = mapped_column(String(40))
    prob_up: Mapped[float] = mapped_column(Float)
    base_rate: Mapped[float] = mapped_column(Float)
    n_obs: Mapped[int] = mapped_column(Integer)
    ref_close: Mapped[float] = mapped_column(Float)
    outcome: Mapped[bool | None] = mapped_column(Boolean)
    realized_return: Mapped[float | None] = mapped_column(Float)
    evaluated_at: Mapped[datetime | None] = mapped_column(TS)
    __table_args__ = (UniqueConstraint("instrument_id", "made_for", "horizon"),)


class DailyReport(Base):
    __tablename__ = "daily_reports"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    content: Mapped[dict] = mapped_column(JSON)


class JournalEntry(Base):
    """Nur anfügbar: UPDATE/DELETE blockiert ein Datenbank-Trigger, Einträge sind per Hash verkettet."""

    __tablename__ = "journal"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    ts: Mapped[datetime] = mapped_column(TS, index=True)
    category: Mapped[str] = mapped_column(String(24), index=True)
    title: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSON)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    level: Mapped[str] = mapped_column(String(10))  # INFO, WARNUNG, KRITISCH
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    delivery: Mapped[dict | None] = mapped_column(JSON)


class OrderTicket(Base):
    """Entscheidungsvorlage für genau eine Live-Order. Wird nur durch Klick des Nutzers zur Order."""

    __tablename__ = "order_tickets"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    signal_id: Mapped[int] = mapped_column(ForeignKey("signals.id"), unique=True)
    status: Mapped[str] = mapped_column(String(16), index=True)
    # OFFEN, WIRD_GESENDET, GESENDET, ABGELEHNT, VERFALLEN, UNKLAR
    data: Mapped[dict] = mapped_column(JSON)
    expires_at: Mapped[datetime] = mapped_column(TS)
    recheck: Mapped[list | None] = mapped_column(JSON)
    broker: Mapped[str | None] = mapped_column(String(20))
    broker_is_paper: Mapped[bool | None] = mapped_column(Boolean)
    broker_ref: Mapped[dict | None] = mapped_column(JSON)
    position_id: Mapped[int | None] = mapped_column(ForeignKey("positions.id"))


class AppSetting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(TS, server_default=func.now(), onupdate=func.now())


class UserSession(Base):
    __tablename__ = "user_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(TS)


Index("ix_positions_open", Position.venue, Position.status)
