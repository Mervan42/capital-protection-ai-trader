"""Datenerfassung. Jeder Anbieter liefert ausschließlich abgeschlossene Kerzen im UTC-Index.

Ein Anbieter ohne Schlüssel oder Freischaltung meldet sich als nicht verfügbar – es gibt keinen Ersatz durch erfundene Daten.
"""

from __future__ import annotations

import io
from datetime import UTC, datetime, timedelta

import httpx
import pandas as pd

from app.core.config import get_settings
from app.core.types import Trust

COLS = ["open", "high", "low", "close", "volume"]
TF_DELTA = {
    "5m": timedelta(minutes=5), "15m": timedelta(minutes=15), "1h": timedelta(hours=1),
    "4h": timedelta(hours=4), "1d": timedelta(days=1),
}


class DataError(RuntimeError):
    pass


def http() -> httpx.Client:
    return httpx.Client(timeout=30, follow_redirects=True, headers={"User-Agent": "capital-protection-trader/0.1"})


def _get(url: str, params: dict | None = None, headers: dict | None = None) -> httpx.Response:
    try:
        with http() as c:
            r = c.get(url, params=params, headers=headers)
    except httpx.HTTPError as e:
        raise DataError(f"Netzwerkfehler bei {httpx.URL(url).host}: {type(e).__name__}") from e
    if r.status_code != 200:
        raise DataError(f"{httpx.URL(url).host} antwortete mit HTTP {r.status_code}")
    return r


def frame(rows: list, tf: str, now: datetime | None = None) -> pd.DataFrame:
    """rows: (ts, o, h, l, c, v). Entfernt die laufende, noch nicht abgeschlossene Kerze."""
    df = pd.DataFrame(rows, columns=["ts", *COLS])
    df["ts"] = pd.to_datetime(df["ts"], utc=True)
    df[COLS] = df[COLS].apply(pd.to_numeric, errors="coerce").astype(float)
    df = df.dropna(subset=["open", "high", "low", "close"]).drop_duplicates("ts", keep="last").set_index("ts").sort_index()
    return df[df.index + TF_DELTA[tf] <= pd.Timestamp(now or datetime.now(UTC))]


def _ms(ts: int) -> datetime:
    return datetime.fromtimestamp(ts / 1000, UTC)


class Provider:
    name: str
    trust: Trust
    timeframes: tuple[str, ...] = ("1d",)
    close_only = False

    def available(self) -> tuple[bool, str]:
        return True, "bereit"

    def fetch(self, symbol: str, tf: str, start: datetime) -> pd.DataFrame:
        raise NotImplementedError


class Binance(Provider):
    """Öffentlicher, reiner Marktdaten-Endpunkt (kein Konto, kein Handel)."""

    name, trust, timeframes = "binance", Trust.OFFIZIELL, ("5m", "15m", "1h", "4h", "1d")
    url = "https://data-api.binance.vision/api/v3/klines"

    def available(self):
        ok = get_settings().binance_enabled
        return ok, "bereit" if ok else "deaktiviert"

    def fetch(self, symbol, tf, start):
        rows, cursor = [], int(start.timestamp() * 1000)
        while True:
            data = _get(self.url, {"symbol": symbol, "interval": tf, "startTime": cursor, "limit": 1000}).json()
            rows += [(_ms(k[0]), *k[1:6]) for k in data]
            if len(data) < 1000:
                return frame(rows, tf)
            cursor = data[-1][0] + 1


class Kraken(Provider):
    """Öffentliches OHLC; liefert höchstens die letzten 720 Kerzen."""

    name, trust, timeframes = "kraken", Trust.OFFIZIELL, ("5m", "15m", "1h", "4h", "1d")
    minutes = {"5m": 5, "15m": 15, "1h": 60, "4h": 240, "1d": 1440}

    def available(self):
        ok = get_settings().kraken_enabled
        return ok, "bereit" if ok else "deaktiviert"

    def fetch(self, symbol, tf, start):
        body = _get("https://api.kraken.com/0/public/OHLC", {
            "pair": symbol, "interval": self.minutes[tf], "since": int(start.timestamp()),
        }).json()
        if body.get("error"):
            raise DataError("Kraken: " + "; ".join(body["error"]))
        data = next(v for k, v in body["result"].items() if k != "last")
        return frame([(datetime.fromtimestamp(k[0], UTC), k[1], k[2], k[3], k[4], k[6]) for k in data], tf)


class Ecb(Provider):
    """EZB-Referenzkurse: ein Kurs je Werktag, keine Handelskurse, kein Volumen."""

    name, trust, close_only = "ecb", Trust.OFFIZIELL, True

    def available(self):
        ok = get_settings().ecb_enabled
        return ok, "bereit" if ok else "deaktiviert"

    def fetch(self, symbol, tf, start):
        r = _get(f"https://data-api.ecb.europa.eu/service/data/EXR/D.{symbol}.EUR.SP00.A",
                 {"startPeriod": start.date().isoformat(), "format": "csvdata"})
        if not r.text.strip():
            raise DataError("EZB lieferte keine Daten")
        d = pd.read_csv(io.StringIO(r.text))
        return frame([(t, v, v, v, v, None) for t, v in zip(d["TIME_PERIOD"], d["OBS_VALUE"], strict=True)], tf)


class Fred(Provider):
    name, trust, close_only = "fred", Trust.OFFIZIELL, True

    def available(self):
        ok = get_settings().fred_api_key is not None
        return ok, "bereit" if ok else "FRED_API_KEY fehlt"

    def fetch(self, symbol, tf, start):
        obs = _get("https://api.stlouisfed.org/fred/series/observations", {
            "series_id": symbol, "observation_start": start.date().isoformat(), "file_type": "json",
            "api_key": get_settings().fred_api_key.get_secret_value(),
        }).json()["observations"]
        return frame([(o["date"], *[o["value"]] * 4, None) for o in obs if o["value"] != "."], tf)


class Tiingo(Provider):
    """Tagesschluss, um Splits und Dividenden bereinigt."""

    name, trust = "tiingo", Trust.OFFIZIELL

    def available(self):
        ok = get_settings().tiingo_api_key is not None
        return ok, "bereit" if ok else "TIINGO_API_KEY fehlt"

    def fetch(self, symbol, tf, start):
        data = _get(f"https://api.tiingo.com/tiingo/daily/{symbol}/prices",
                    {"startDate": start.date().isoformat(), "format": "json"},
                    {"Authorization": f"Token {get_settings().tiingo_api_key.get_secret_value()}"}).json()
        return frame([(d["date"][:10], d["adjOpen"], d["adjHigh"], d["adjLow"], d["adjClose"], d["adjVolume"]) for d in data], tf)


class Yahoo(Provider):
    """Inoffizielle Schnittstelle ohne Zusicherung; standardmäßig aus und nie live-tauglich."""

    name, trust, timeframes = "yahoo", Trust.INOFFIZIELL, ("5m", "1h", "1d")

    def available(self):
        ok = get_settings().yahoo_research_enabled
        return ok, "bereit (inoffiziell, nur Research)" if ok else "deaktiviert (YAHOO_RESEARCH_ENABLED)"

    def fetch(self, symbol, tf, start):
        now = datetime.now(UTC)
        limit = {"5m": 58, "1h": 700}.get(tf)
        if limit:
            start = max(start, now - timedelta(days=limit))
        body = _get(f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}", {
            "period1": int(start.timestamp()), "period2": int(now.timestamp()), "interval": tf,
        }, {"User-Agent": "Mozilla/5.0"}).json()
        res = (body["chart"].get("result") or [None])[0]
        if not res or "timestamp" not in res:
            raise DataError(f"Yahoo lieferte keine Daten für {symbol}")
        q = res["indicators"]["quote"][0]
        adj = res["indicators"].get("adjclose", [{}])[0].get("adjclose") or q["close"]
        off = res["meta"].get("gmtoffset", 0)
        rows = []
        for i, t in enumerate(res["timestamp"]):
            c = q["close"][i]
            if not c or adj[i] is None:
                continue
            f = adj[i] / c
            # Tageskerzen auf das Börsendatum normieren, Intraday bleibt in echter UTC-Zeit.
            ts = datetime.fromtimestamp(t + off, UTC).replace(hour=0, minute=0, second=0) if tf == "1d" else datetime.fromtimestamp(t, UTC)
            rows.append((ts, *[q[k][i] * f if q[k][i] else None for k in ("open", "high", "low")], adj[i], q["volume"][i]))
        return frame(rows, tf)


class Ibkr(Provider):
    name, trust, timeframes = "ibkr", Trust.BROKER, ("5m", "1h", "1d")

    def available(self):
        from app.brokers.manager import broker

        ok = broker.name == "ibkr" and broker.connected()
        return ok, "bereit" if ok else "Interactive Brokers nicht verbunden"

    def fetch(self, symbol, tf, start):
        from app.brokers.manager import broker

        return frame(broker.history(symbol, tf, start), tf)


PROVIDERS: dict[str, Provider] = {p.name: p for p in (Binance(), Kraken(), Ecb(), Fred(), Tiingo(), Yahoo(), Ibkr())}


def usable_sources(sources: list[dict]) -> list[tuple[Provider, str]]:
    return [(PROVIDERS[x["provider"]], x["symbol"]) for x in sources
            if x["provider"] in PROVIDERS and PROVIDERS[x["provider"]].available()[0]]
