"""Ein-Nutzer-Anmeldung: scrypt-Hash, Sitzungscookie (HttpOnly, SameSite=Strict), Pflicht-Header gegen CSRF."""

import base64
import hashlib
import hmac
import secrets
import time
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core import store
from app.core.config import get_settings
from app.core.db import get_session
from app.core.models import UserSession
from app.journal import service as journal

COOKIE = "cpt_session"
router = APIRouter(prefix="/api/auth", tags=["Anmeldung"])
_fails: list[float] = []


def _hash(pw: str, salt: bytes) -> str:
    return base64.b64encode(hashlib.scrypt(pw.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024 * 1024)).decode()


def check_password(s: Session, pw: str) -> None:
    now = time.monotonic()
    _fails[:] = [t for t in _fails if now - t < 300]
    if len(_fails) >= 5:
        raise HTTPException(429, "Zu viele Fehlversuche. Bitte fünf Minuten warten.")
    v = store.get_value(s, "auth")
    if not v or not hmac.compare_digest(_hash(pw, base64.b64decode(v["salt"])), v["hash"]):
        _fails.append(now)
        raise HTTPException(403, "Passwort falsch.")
    _fails.clear()


def session_valid(s: Session, token: str | None) -> bool:
    if not token:
        return False
    row = s.get(UserSession, hashlib.sha256(token.encode()).hexdigest())
    return bool(row and row.expires_at > datetime.now(UTC))


def require_user(request: Request, s: Session = Depends(get_session)) -> None:
    if not session_valid(s, request.cookies.get(COOKIE)):
        raise HTTPException(401, "Bitte anmelden.")


def _login(s: Session, r: Response) -> None:
    token, h = secrets.token_urlsafe(32), get_settings().session_hours
    s.execute(delete(UserSession).where(UserSession.expires_at < datetime.now(UTC)))
    s.add(UserSession(token_hash=hashlib.sha256(token.encode()).hexdigest(), expires_at=datetime.now(UTC) + timedelta(hours=h)))
    r.set_cookie(COOKIE, token, max_age=h * 3600, httponly=True, samesite="strict", secure=get_settings().cookie_secure)


class Password(BaseModel):
    password: str = Field(min_length=1, max_length=200)


class Setup(BaseModel):
    password: str = Field(min_length=12, max_length=200)
    paper_capital: float = Field(ge=500, le=100_000_000)


@router.get("/state")
def state(request: Request, s: Session = Depends(get_session)) -> dict:
    return {"setup_needed": not store.get_value(s, "auth"), "logged_in": session_valid(s, request.cookies.get(COOKIE))}


@router.post("/setup")
def setup(body: Setup, r: Response, s: Session = Depends(get_session)) -> dict:
    from app.paper.service import reset_capital

    if store.get_value(s, "auth"):
        raise HTTPException(409, "Bereits eingerichtet.")
    salt = secrets.token_bytes(16)
    store.set_value(s, "auth", {"salt": base64.b64encode(salt).decode(), "hash": _hash(body.password, salt)})
    reset_capital(s, body.paper_capital)
    journal.log(s, "SYSTEM", "Zugang eingerichtet", {})
    _login(s, r)
    return {"ok": True}


@router.post("/login")
def login(body: Password, r: Response, s: Session = Depends(get_session)) -> dict:
    check_password(s, body.password)
    _login(s, r)
    return {"ok": True}


@router.post("/logout")
def logout(request: Request, r: Response, s: Session = Depends(get_session)) -> dict:
    if t := request.cookies.get(COOKIE):
        s.execute(delete(UserSession).where(UserSession.token_hash == hashlib.sha256(t.encode()).hexdigest()))
    r.delete_cookie(COOKIE)
    return {"ok": True}
