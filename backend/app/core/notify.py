"""Benachrichtigungen: immer in der Oberfläche, zusätzlich E-Mail/Webhook falls konfiguriert."""

import smtplib
import threading
from email.message import EmailMessage

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.events import bus
from app.core.models import Notification


def _send(title: str, body: str) -> dict:
    c, out = get_settings(), {}
    if c.smtp_host and c.notify_email:
        try:
            m = EmailMessage()
            m["Subject"], m["From"], m["To"] = f"[Capital Protection] {title}", c.smtp_from or c.smtp_user, c.notify_email
            m.set_content(body)
            with smtplib.SMTP(c.smtp_host, c.smtp_port, timeout=15) as srv:
                srv.starttls()
                if c.smtp_user and c.smtp_password:
                    srv.login(c.smtp_user, c.smtp_password.get_secret_value())
                srv.send_message(m)
            out["email"] = "gesendet"
        except (OSError, smtplib.SMTPException) as e:
            out["email"] = f"Fehler: {type(e).__name__}"
    if c.notify_webhook_url:
        try:
            r = httpx.post(c.notify_webhook_url.get_secret_value(), content=f"{title}\n{body}".encode(), timeout=15)
            out["webhook"] = "gesendet" if r.is_success else f"Fehler: HTTP {r.status_code}"
        except httpx.HTTPError as e:
            out["webhook"] = f"Fehler: {type(e).__name__}"
    return out


def notify(s: Session, level: str, title: str, body: str) -> Notification:
    n = Notification(level=level, title=title, body=body)
    s.add(n)
    s.flush()
    bus.publish("notification", {"id": n.id, "level": level, "title": title, "body": body})
    if level != "INFO":
        nid = n.id

        # Versand blockiert nie einen Sicherheitsvorgang; das Ergebnis wird nachgetragen.
        def work() -> None:
            res = _send(title, body)
            if res:
                from app.core.db import session_scope

                with session_scope() as s2:
                    row = s2.get(Notification, nid)
                    if row:
                        row.delivery = res

        threading.Thread(target=work, daemon=True).start()
    return n
