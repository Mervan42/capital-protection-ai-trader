"""Künstliche Kurse gibt es ausschließlich hier in den Tests, nie in der Anwendung."""

import os

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://cpt@127.0.0.1:55432/cpt_test")
# Parallele Testprozesse (pytest -n) bekommen je eine eigene Datenbank.
if w := os.environ.get("PYTEST_XDIST_WORKER"):
    import psycopg

    base, name = os.environ["DATABASE_URL"].rsplit("/", 1)
    with psycopg.connect(base.replace("+psycopg", "") + "/" + name, autocommit=True) as _c:
        if not _c.execute("SELECT 1 FROM pg_database WHERE datname = %s", [f"{name}_{w}"]).fetchone():
            _c.execute(f'CREATE DATABASE "{name}_{w}"')
    os.environ["DATABASE_URL"] = f"{base}/{name}_{w}"
os.environ["SCHEDULER_ENABLED"] = "false"
for k in ("ALLOW_LIVE_MODE", "ANTHROPIC_API_KEY", "FRED_API_KEY", "TIINGO_API_KEY", "IBKR_ENABLED", "SEC_USER_AGENT"):
    os.environ.pop(k, None)

import numpy as np
import pandas as pd
import pytest
from alembic.config import Config
from sqlalchemy import text

from alembic import command
from app.brokers.manager import broker
from app.core.config import get_settings
from app.core.db import engine, session_scope


def make_df(n=1500, seed=1, drift=0.0004, vol=0.015, start="2015-01-01", weekends=False, volume=1e7, price=100.0):
    rng = np.random.default_rng(seed)
    idx = pd.date_range(start, periods=n, freq="D" if weekends else "B", tz="UTC")
    c = price * np.exp(np.cumsum(rng.normal(drift, vol, n)))
    o = np.r_[price, c[:-1]] * np.exp(rng.normal(0, vol / 5, n))
    h = np.maximum(o, c) * (1 + np.abs(rng.normal(0, vol / 3, n)))
    lo = np.minimum(o, c) * (1 - np.abs(rng.normal(0, vol / 3, n)))
    return pd.DataFrame({"open": o, "high": h, "low": lo, "close": c, "volume": volume * np.exp(rng.normal(0, 0.4, n))}, index=idx)


@pytest.fixture
def db():
    engine.dispose()
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    command.upgrade(Config("alembic.ini"), "head")
    from app import pipeline

    pipeline.bootstrap()
    broker.use(None)
    yield session_scope
    broker.use(None)


@pytest.fixture
def settings(monkeypatch):
    """Einstellungen für einen Test ändern: settings(allow_live_mode=True)"""
    def change(**kw):
        for k, v in kw.items():
            monkeypatch.setattr(get_settings(), k, v)
    return change
