from sqlalchemy.orm import Session

from app.core.models import AppSetting


def get_value(s: Session, key: str, default: dict | None = None, lock: bool = False) -> dict:
    row = s.get(AppSetting, key, with_for_update=lock, populate_existing=lock)
    return dict(row.value) if row else dict(default or {})


def set_value(s: Session, key: str, value: dict) -> None:
    row = s.get(AppSetting, key)
    if row:
        row.value = value
    else:
        s.add(AppSetting(key=key, value=value))
    s.flush()
