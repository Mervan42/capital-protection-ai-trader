"""Passwort am Server zurücksetzen: python -m app.passwort. Beendet alle Sitzungen und protokolliert den Vorgang."""

import base64
import getpass
import secrets
import sys

from sqlalchemy import delete

from app.api.auth import _hash
from app.core import store
from app.core.db import session_scope
from app.core.models import UserSession
from app.journal import service as journal


def reset(password: str) -> None:
    if len(password) < 12:
        raise ValueError("Mindestens 12 Zeichen.")
    salt = secrets.token_bytes(16)
    with session_scope() as s:
        store.set_value(s, "auth", {"salt": base64.b64encode(salt).decode(), "hash": _hash(password, salt)})
        s.execute(delete(UserSession))
        journal.log(s, "SYSTEM", "Passwort am Server zurückgesetzt", {})


if __name__ == "__main__":
    pw = getpass.getpass("Neues Passwort (mindestens 12 Zeichen): ")
    if pw != getpass.getpass("Wiederholen: "):
        sys.exit("Die Eingaben stimmen nicht überein.")
    try:
        reset(pw)
    except ValueError as e:
        sys.exit(str(e))
    print("Geändert. Bitte neu anmelden.")
