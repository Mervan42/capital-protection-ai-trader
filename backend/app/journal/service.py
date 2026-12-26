"""Protokollierung: unveränderliches, hash-verkettetes Journal."""

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

import numpy as np
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.events import bus
from app.core.models import JournalEntry

GENESIS = "0" * 64
_LOCK = 724_001


def _digest(prev: str, ts: datetime, category: str, title: str, payload: dict) -> str:
    raw = json.dumps(
        [prev, ts.astimezone(UTC).isoformat(), category, title, payload], sort_keys=True, ensure_ascii=False
    )
    return hashlib.sha256(raw.encode()).hexdigest()


def clean(value: Any) -> Any:
    """Auf JSON-Grundtypen reduzieren, damit Hash vor und nach dem Speichern identisch ist."""
    return json.loads(json.dumps(value, default=lambda o: o.item() if isinstance(o, np.generic) else str(o), allow_nan=False))


def log(s: Session, category: str, title: str, payload: dict | None = None) -> JournalEntry:
    # Der Transaktions-Lock serialisiert Schreiber, sonst könnten zwei Einträge denselben Vorgänger haben.
    s.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _LOCK})
    last = s.scalar(select(JournalEntry).order_by(JournalEntry.id.desc()).limit(1))
    prev = last.hash if last else GENESIS
    ts = datetime.now(UTC)
    data = clean(payload or {})
    e = JournalEntry(
        id=(last.id + 1) if last else 1,
        ts=ts,
        category=category,
        title=title,
        payload=data,
        prev_hash=prev,
        hash=_digest(prev, ts, category, title, data),
    )
    s.add(e)
    s.flush()
    bus.publish("journal", {"id": e.id, "category": category, "title": title})
    return e


def verify_chain(s: Session) -> dict:
    prev, n = GENESIS, 0
    for e in s.scalars(select(JournalEntry).order_by(JournalEntry.id)).yield_per(1000):
        n += 1
        if e.id != n or e.prev_hash != prev or e.hash != _digest(prev, e.ts, e.category, e.title, e.payload):
            return {"ok": False, "entries": n, "broken_at": e.id}
        prev = e.hash
    return {"ok": True, "entries": n, "broken_at": None}
