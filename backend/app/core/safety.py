"""Betriebsmodus, NOT-AUS und sicherer Zustand.

Jeder Zweifel führt zu Modus A: fehlende oder unlesbare Einträge, NOT-AUS, Neustart, sicherer Zustand.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core import store
from app.core.config import get_settings
from app.core.events import bus
from app.core.notify import notify
from app.core.types import Mode
from app.journal import service as journal

KEY = "safety"
CONFIRM_LIVE = "ICH GEBE MODUS B FREI"
CONFIRM_RELEASE = "NOT-AUS AUFHEBEN"


@dataclass
class SafetyState:
    mode: Mode = Mode.A
    kill: bool = False
    kill_reason: str | None = None
    kill_at: str | None = None
    safe_reasons: list[str] = field(default_factory=list)

    @property
    def new_orders_allowed(self) -> bool:
        """Gilt für Paper und Live."""
        return not self.kill and not self.safe_reasons

    @property
    def live_allowed(self) -> bool:
        return self.new_orders_allowed and self.mode is Mode.B and get_settings().allow_live_mode


def get(s: Session, lock: bool = False) -> SafetyState:
    v = store.get_value(s, KEY, lock=lock)
    try:
        return SafetyState(Mode(v.get("mode", "A")), bool(v.get("kill", False)), v.get("kill_reason"), v.get("kill_at"),
                           list(v.get("safe_reasons", [])))
    except (ValueError, TypeError):
        return SafetyState(safe_reasons=["Sicherheitszustand unlesbar"])


def _save(s: Session, st: SafetyState) -> None:
    store.set_value(s, KEY, {"mode": st.mode.value, "kill": st.kill, "kill_reason": st.kill_reason, "kill_at": st.kill_at,
                             "safe_reasons": st.safe_reasons})
    bus.publish("safety", {"mode": st.mode.value, "kill": st.kill, "safe_reasons": st.safe_reasons})


def to_mode_a(s: Session, reason: str) -> None:
    st = get(s, lock=True)
    if st.mode is Mode.A:
        return
    st.mode = Mode.A
    _save(s, st)
    journal.log(s, "SICHERHEIT", "Rückkehr in Modus A (absoluter Kapitalschutz)", {"grund": reason})
    notify(s, "WARNUNG", "Modus A aktiv", f"Der Live-Handel wurde beendet: {reason}")


def activate_kill(s: Session, reason: str) -> SafetyState:
    st = get(s, lock=True)
    st.kill, st.kill_reason, st.kill_at, st.mode = True, reason, datetime.now(UTC).isoformat(), Mode.A
    _save(s, st)
    journal.log(s, "SICHERHEIT", "NOT-AUS ausgelöst", {"grund": reason})
    notify(s, "KRITISCH", "NOT-AUS ausgelöst", f"Neue Orders sind blockiert, Modus A ist aktiv. Grund: {reason}")
    return st


def release_kill(s: Session, phrase: str, reason: str) -> SafetyState:
    if phrase != CONFIRM_RELEASE:
        raise ValueError(f"Bitte exakt „{CONFIRM_RELEASE}“ eingeben.")
    st = get(s, lock=True)
    st.kill, st.kill_reason, st.kill_at = False, None, None
    _save(s, st)
    journal.log(s, "SICHERHEIT", "NOT-AUS aufgehoben – Modus A bleibt aktiv", {"grund": reason})
    return st


def set_safe_reasons(s: Session, reasons: list[str]) -> SafetyState:
    """Vom Sicherheitsmonitor gesetzt. Leert er die Liste, sind Paper-Orders wieder möglich – Modus B bleibt aus."""
    st = get(s, lock=True)
    if sorted(reasons) == sorted(st.safe_reasons):
        return st
    was, st.safe_reasons = st.safe_reasons, reasons
    if reasons:
        st.mode = Mode.A
    _save(s, st)
    if reasons:
        journal.log(s, "SICHERHEIT", "Sicherer Zustand aktiv", {"gruende": reasons})
        if not was:
            notify(s, "KRITISCH", "Sicherer Zustand aktiv", "Neue Orders sind blockiert: " + "; ".join(reasons))
    else:
        journal.log(s, "SICHERHEIT", "Sicherer Zustand beendet", {"vorher": was})
    return st


def enable_mode_b(s: Session, phrase: str, blockers: list[str]) -> SafetyState:
    if phrase != CONFIRM_LIVE:
        raise ValueError(f"Bitte exakt „{CONFIRM_LIVE}“ eingeben.")
    st = get(s, lock=True)
    if st.kill:
        blockers = ["NOT-AUS ist aktiv.", *blockers]
    if st.safe_reasons:
        blockers = [*st.safe_reasons, *blockers]
    if not get_settings().allow_live_mode:
        blockers = ["ALLOW_LIVE_MODE ist in der Serverkonfiguration nicht gesetzt.", *blockers]
    if blockers:
        raise ValueError("Modus B nicht möglich: " + " ".join(blockers))
    st.mode = Mode.B
    _save(s, st)
    journal.log(s, "SICHERHEIT", "Modus B vom Nutzer freigegeben", {})
    notify(s, "WARNUNG", "Modus B aktiv", "Echtgeldorders sind möglich – jede einzelne nur nach Ihrer Freigabe.")
    return st
