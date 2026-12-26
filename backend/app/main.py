import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app import pipeline
from app.api import auth, routes
from app.core import store
from app.core.config import get_settings
from app.core.db import session_scope
from app.core.events import bus

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)  # httpx protokolliert volle URLs, FRED erwartet den Schlüssel in der URL


def make_scheduler() -> BackgroundScheduler:
    sch = BackgroundScheduler(timezone="UTC", job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 3600})
    now = datetime.now(UTC)
    sch.add_job(pipeline.monitor_cycle, "interval", minutes=1, next_run_time=now + timedelta(seconds=20))
    sch.add_job(pipeline.news_cycle, "interval", minutes=20, next_run_time=now + timedelta(minutes=5))
    sch.add_job(pipeline.crypto_cycle, "interval", minutes=15, next_run_time=now + timedelta(minutes=10))
    # Kurz nach UTC-Mitternacht sind alle Tageskerzen des Vortags abgeschlossen (22:00 New York liegt davor).
    sch.add_job(pipeline.daily_cycle, CronTrigger(hour=0, minute=20))
    sch.add_job(pipeline.daily_cycle, CronTrigger(hour=6, minute=10))  # zweiter Versuch für verspätete Quellen
    sch.add_job(pipeline.validate_all, CronTrigger(day_of_week="sun", hour=3))
    with session_scope() as s:
        last = store.get_value(s, "daily_cycle").get("at")
    if not last or now - datetime.fromisoformat(last) > timedelta(hours=20):
        sch.add_job(pipeline.daily_cycle, next_run_time=now + timedelta(seconds=3))
    return sch


@asynccontextmanager
async def lifespan(_: FastAPI):
    bus.attach(asyncio.get_running_loop())
    await asyncio.to_thread(pipeline.bootstrap)
    sch = None
    if get_settings().scheduler_enabled:
        sch = await asyncio.to_thread(make_scheduler)
        sch.start()
    yield
    if sch:
        sch.shutdown(wait=False)


app = FastAPI(title="Capital Protection AI Trader", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(routes.router)


@app.middleware("http")
async def guard(request: Request, call_next):
    # Browser können diesen Header nicht seitenübergreifend ohne CORS-Freigabe senden, und eine solche gibt es hier nicht.
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("x-cpt") != "1":
        return JSONResponse({"detail": "Ungültige Anfrage."}, 403)
    r = await call_next(request)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Cache-Control"] = "no-store"
    return r


@app.get("/api/health")
def health() -> dict:
    with session_scope() as s:
        s.execute(text("SELECT 1"))
    return {"ok": True}


def _ws_ok(ws: WebSocket) -> bool:
    origin = ws.headers.get("origin", "")
    host = ws.headers.get("host", "")
    allowed = [o.strip() for o in get_settings().allowed_origins.split(",")]
    if origin not in allowed and origin.split("://")[-1] != host:
        return False
    with session_scope() as s:
        return auth.session_valid(s, ws.cookies.get(auth.COOKIE))


@app.websocket("/ws")
async def ws(sock: WebSocket) -> None:
    if not await asyncio.to_thread(_ws_ok, sock):
        await sock.close(code=4401)
        return
    await sock.accept()
    q = bus.subscribe()

    async def pump() -> None:
        while True:
            try:
                await sock.send_json(await asyncio.wait_for(q.get(), 25))
            except TimeoutError:
                await sock.send_json({"topic": "ping", "data": None})

    task = asyncio.create_task(pump())
    try:
        while True:
            await sock.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        task.cancel()
        bus.unsubscribe(q)
