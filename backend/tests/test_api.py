import pytest
from fastapi.testclient import TestClient

from app.api import auth
from app.main import app

H = {"x-cpt": "1"}
PW = "ein-langes-passwort"


@pytest.fixture
def client(db):
    auth._fails.clear()
    with TestClient(app) as c:
        yield c


@pytest.fixture
def user(client):
    assert client.post("/api/auth/setup", json={"password": PW, "paper_capital": 25000}, headers=H).status_code == 200
    return client


def test_ohne_anmeldung_kein_zugriff(client):
    for r in app.routes:
        for path in [getattr(r, "path", "")]:
            if path.startswith("/api/") and "auth" not in path and path != "/api/health" and "GET" in getattr(r, "methods", ()):
                assert client.get(path.replace("{day}", "2026-01-01").replace("{key}", "X").replace("{venue}", "PAPER")).status_code == 401, path
    assert client.post("/api/safety/kill", json={}, headers=H).status_code == 401


def test_csrf_und_einrichtung_nur_einmal(user):
    assert user.post("/api/safety/kill", json={}).status_code == 403
    assert user.post("/api/auth/setup", json={"password": PW, "paper_capital": 1000}, headers=H).status_code == 409


def test_fehlversuche_werden_gebremst(user):
    codes = [user.post("/api/auth/login", json={"password": "x"}, headers=H).status_code for _ in range(6)]
    assert codes == [403] * 5 + [429]


def test_alle_seiten_ohne_marktdaten(user):
    """Eine frische Installation zeigt leere Zustände – keine Platzhalterzahlen."""
    d = user.get("/api/dashboard").json()
    assert d["safety"]["mode"] == "A" and d["paper"]["equity"] == 25000 and d["live"] is None and d["markets"] == []
    assert d["paper"]["performance"]["total"] == 0 and d["broker"]["connected"] is False
    s = user.get("/api/stats/PAPER").json()["summary"]
    assert s["trades"] == 0 and s["win_rate"] is None and s["profit_factor"] is None
    for p in ("markets", "markets/BTC-EUR", "signals", "tickets", "strategies", "news", "reports", "journal", "limits", "broker", "system", "notifications", "stats/LIVE"):
        assert user.get(f"/api/{p}").status_code == 200, p


def test_not_aus_ueber_api(user):
    r = user.post("/api/safety/kill", json={"reason": "Test"}, headers=H).json()
    assert r["kill"] and r["orders"]["checked"] is False
    assert user.post("/api/safety/release", json={"password": "falsch", "phrase": "NOT-AUS AUFHEBEN"}, headers=H).status_code == 403
    assert user.post("/api/safety/release", json={"password": PW, "phrase": "NOT-AUS AUFHEBEN"}, headers=H).json()["kill"] is False


def test_modus_b_standardmaessig_unmoeglich(user):
    r = user.post("/api/safety/mode-b", json={"password": PW, "phrase": "ICH GEBE MODUS B FREI"}, headers=H)
    assert r.status_code == 409 and "ALLOW_LIVE_MODE" in r.json()["detail"]
    assert user.post("/api/strategies/AUSBRUCH/approve-live", json={"password": PW}, headers=H).status_code == 409


def test_websocket_nur_angemeldet(client, user):
    from starlette.websockets import WebSocketDisconnect

    with user.websocket_connect("/ws", headers={"origin": "http://testserver"}) as ws:
        user.post("/api/safety/kill", json={"reason": "WS"}, headers=H)
        assert ws.receive_json()["topic"] in ("safety", "journal", "notification")
    with pytest.raises(WebSocketDisconnect), user.websocket_connect("/ws", headers={"origin": "http://boese.example"}):
        pass


def test_bericht_ohne_daten_ist_ehrlich(user, db):
    from app.learning import report

    with db() as s:
        c = report.build(s).content
    assert c["fazit"].startswith("KEIN HANDEL") and c["globale_marktlage"]["markets_ok"] == 0 and not c["ki"]["available"]
