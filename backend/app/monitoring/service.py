"""Sicherheitsüberwachung: prüft minütlich, ob der Betrieb vertretbar ist, und wechselt sonst in den sicheren Zustand."""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.brokers.base import BrokerError
from app.brokers.manager import broker
from app.core import safety, store
from app.core.models import DataStatus, Instrument
from app.core.types import Mode
from app.orders import service as orders

log = logging.getLogger("cpt.monitor")
HARD_DEVIATION_PCT = 5.0


def findings(s: Session, now: datetime) -> list[str]:
    out: list[str] = []
    rows = s.execute(select(Instrument, DataStatus).join(DataStatus, DataStatus.instrument_id == Instrument.id)
                     .where(DataStatus.timeframe == "1d", Instrument.active, Instrument.tradable, Instrument.active_source.is_not(None))).all()
    if not rows:
        out.append("Keine Marktdaten geladen.")
    else:
        bad = [i.key for i, d in rows if not (d.quality or {}).get("ok")]
        if len(bad) * 2 > len(rows):
            out.append(f"Datenfehler bei {len(bad)} von {len(rows)} handelbaren Instrumenten.")
        dev = [i.key for i, d in rows if (d.crosscheck_pct or 0) > HARD_DEVIATION_PCT]
        if dev:
            out.append(f"Ungewöhnliche Kursabweichung zwischen Quellen: {', '.join(dev)}.")
        if max((d.last_attempt for _, d in rows if d.last_attempt), default=now) < now - timedelta(hours=30):
            out.append("Datenabruf seit über 30 Stunden ausgefallen.")
    if store.get_value(s, "journal_check", {"ok": True}).get("ok") is False:
        out.append("Journal-Kette beschädigt.")
    st = safety.get(s)
    if st.mode is Mode.B:
        if not broker.connected():
            out.append("Broker-Verbindung im Modus B verloren.")
        else:
            try:
                broker.account()
            except BrokerError as e:
                out.append(f"Kontozustand unklar: {e}")
    return out + orders.sync_live(s, now)


def run(s: Session, now: datetime | None = None) -> list[str]:
    now = now or datetime.now(UTC)
    try:
        f = findings(s, now)
    except Exception as e:
        log.exception("Sicherheitsprüfung fehlgeschlagen")
        s.rollback()
        f = [f"Sicherheitsprüfung fehlgeschlagen: {type(e).__name__}"]
    safety.set_safe_reasons(s, f)
    store.set_value(s, "monitor", {"at": now.isoformat(), "findings": f})
    return f
