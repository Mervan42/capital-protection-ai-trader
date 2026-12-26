from datetime import UTC, datetime, timedelta

import httpx
import numpy as np
import pandas as pd
import pytest
from conftest import make_df
from sqlalchemy import select

from app.ai.service import unbacked_numbers
from app.core.models import Instrument
from app.data import providers as pv
from app.data import service as data
from app.data.quality import assess
from app.news.service import parse_feed

NOW = datetime.now(UTC)


def fake(monkeypatch, handler):
    monkeypatch.setattr(pv, "http", lambda: httpx.Client(transport=httpx.MockTransport(handler)))


def kline(t, c=100.0):
    return [int(t.timestamp() * 1000), str(c), str(c + 1), str(c - 1), str(c), "12.5", 0, "0", 1, "0", "0", "0"]


def test_binance_blaettert_und_verwirft_laufende_kerze(monkeypatch):
    today = NOW.replace(hour=0, minute=0, second=0, microsecond=0)
    days = [today - timedelta(days=i) for i in range(1499, -1, -1)]

    def h(req):
        start = int(req.url.params["startTime"])
        return httpx.Response(200, json=[kline(d) for d in days if d.timestamp() * 1000 >= start][:1000])

    fake(monkeypatch, h)
    df = pv.PROVIDERS["binance"].fetch("BTCEUR", "1d", days[0])
    assert len(df) == 1499 and df.index[-1] == pd.Timestamp(today - timedelta(days=1))


def test_kraken_ecb_fred_tiingo_formate(monkeypatch, settings):
    from pydantic import SecretStr

    settings(fred_api_key=SecretStr("k"), tiingo_api_key=SecretStr("t"))
    seen = {}

    def h(req):
        seen[req.url.host] = req
        if "kraken" in req.url.host:
            return httpx.Response(200, json={"error": [], "result": {"XXBTZEUR": [[1700006400, "1", "3", "0.5", "2", "1.8", "9", 4]], "last": 1}})
        if "ecb" in req.url.host:
            return httpx.Response(200, text="KEY,FREQ,TIME_PERIOD,OBS_VALUE\nx,D,2024-01-02,1.0956\nx,D,2024-01-03,1.0919\n")
        if "stlouis" in req.url.host:
            return httpx.Response(200, json={"observations": [{"date": "2024-01-01", "value": "."}, {"date": "2024-01-02", "value": "13.2"}]})
        return httpx.Response(200, json=[{"date": "2024-01-02T00:00:00.000Z", "adjOpen": 1, "adjHigh": 2, "adjLow": 0.5, "adjClose": 1.5, "adjVolume": 10}])

    fake(monkeypatch, h)
    t0 = datetime(2023, 1, 1, tzinfo=UTC)
    assert pv.PROVIDERS["kraken"].fetch("XBTEUR", "1d", t0).iloc[0].tolist() == [1, 3, 0.5, 2, 9]
    assert pv.PROVIDERS["ecb"].fetch("USD", "1d", t0)["close"].tolist() == [1.0956, 1.0919]
    assert len(pv.PROVIDERS["fred"].fetch("VIXCLS", "1d", t0)) == 1
    assert pv.PROVIDERS["tiingo"].fetch("AAPL", "1d", t0)["close"].iloc[0] == 1.5
    assert seen["api.tiingo.com"].headers["authorization"] == "Token t"


def test_fehlende_schluessel_erzeugen_keine_daten(db):
    with db() as s:
        spy = s.scalar(select(Instrument).where(Instrument.key == "SPY"))
        st = data.ingest(s, spy)
        assert "TIINGO_API_KEY fehlt" in st.last_error and data.load(s, spy.id).empty and not st.quality["ok"]


def _serve(monkeypatch, df, name="binance", other=None):
    for n, d in ((name, df), ("kraken", other if other is not None else df)):
        monkeypatch.setattr(type(pv.PROVIDERS[n]), "fetch", lambda self, sym, tf, start, d=d: d[d.index >= pd.Timestamp(start)] if tf == "1d" else d.iloc[:0])


def recent(n=600, **kw):
    df = make_df(n, weekends=True, **kw)
    df.index = pd.date_range(end=pd.Timestamp(NOW).floor("D") - pd.Timedelta(days=1), periods=n, freq="D")
    return df


def test_ingest_gegenpruefung_und_neuladen_nach_split(db, monkeypatch):
    df = recent()
    _serve(monkeypatch, df)
    with db() as s:
        btc = s.scalar(select(Instrument).where(Instrument.key == "BTC-EUR"))
        st = data.ingest(s, btc)
        assert st.quality["ok"], st.quality
        assert st.crosscheck_pct == 0 and len(data.load(s, btc.id)) == 600
        half = df.copy()
        half[["open", "high", "low", "close"]] /= 2
        _serve(monkeypatch, half)
        data.ingest(s, btc)
        assert data.load(s, btc.id)["close"].iloc[0] == pytest.approx(df["close"].iloc[0] / 2)
        off = half.copy()
        off["close"] *= 1.04
        _serve(monkeypatch, half, other=off)
        st = data.ingest(s, btc)
        assert not st.quality["ok"] and "Zweitquelle" in st.quality["issues"][-1]


def test_anbieterfehler_behaelt_alte_daten_und_meldet(db, monkeypatch):
    _serve(monkeypatch, recent())
    with db() as s:
        btc = s.scalar(select(Instrument).where(Instrument.key == "BTC-EUR"))
        data.ingest(s, btc)
        fake(monkeypatch, lambda r: httpx.Response(500))
        monkeypatch.undo()
        fake(monkeypatch, lambda r: httpx.Response(500))
        st = data.ingest(s, btc)
        assert "HTTP 500" in st.last_error and len(data.load(s, btc.id)) == 600


def test_qualitaet():
    df = recent()
    assert assess(df, True)["ok"]
    assert not assess(df.iloc[:-5], True)["fresh"]
    assert not assess(df.drop(df.index[-40:-30]), True)["ok"]
    bad = df.copy()
    bad.iloc[-100, bad.columns.get_indexer(["open", "high", "low", "close"])] *= 3
    assert any("Kursspitze" in x for x in assess(bad, True)["issues"])
    neg = df.copy()
    neg.iloc[5, 3] = -1
    assert not assess(neg, True)["ok"]


def test_csv_import(db):
    df = recent(400).reset_index(names="date")
    with db() as s:
        i = s.scalar(select(Instrument).where(Instrument.key == "SAP"))
        data.import_csv(s, i, df.to_csv(index=False).encode())
        assert len(data.load(s, i.id)) == 400 and data.trust_of(s, i.id) == "IMPORT"
        with pytest.raises(pv.DataError):
            data.import_csv(s, i, b"a,b\n1,2\n")


def test_waehrung():
    fx = pd.Series([0.9, 0.95], index=pd.to_datetime(["2024-01-01", "2024-01-05"], utc=True))
    assert data.fx_at(fx, datetime(2024, 1, 4, tzinfo=UTC)) == 0.9
    assert data.fx_at(fx, datetime(2024, 3, 1, tzinfo=UTC)) is None
    assert data.fx_at(None, NOW) is None


def test_feeds_nur_mit_zeit_und_https():
    xml = """<rss><channel>
      <item><title>Zins &amp;amp; Rat</title><link>https://a.eu/1</link><pubDate>Thu, 18 Dec 2025 14:15:00 +0100</pubDate><description>&lt;b&gt;Text&lt;/b&gt;&lt;script&gt;x&lt;/script&gt;</description></item>
      <item><title>Ohne Zeit</title><link>https://a.eu/2</link></item>
      <item><title>Unsicher</title><link>javascript:alert(1)</link><pubDate>Thu, 18 Dec 2025 14:15:00 +0100</pubDate></item></channel></rss>"""
    r = parse_feed(xml)
    assert len(r) == 1 and r[0]["title"] == "Zins & Rat" and "<" not in r[0]["summary"] and r[0]["published_at"].hour == 13


def test_ki_text_mit_erfundenen_zahlen_faellt_durch():
    f = {"close": 5432.187, "chg": -1.234, "datum": "26.12.2026", "n": 12}
    assert unbacked_numbers("Der Index schloss bei 5.432,19 Punkten (−1,2 %), 12 Märkte, 26.12.2026.", f) == []
    assert unbacked_numbers("Der Index stieg um 3,7 %.", f) == [3.7]


def test_echter_crash_mit_hohem_umsatz_ist_nur_ein_hinweis():
    """JPMorgan sprang am 13.03.2020 um 18 % und fiel am nächsten Tag zurück: echter Handel, kein Datenfehler."""
    df = make_df(300, vol=0.005)
    df["volume"] = 1e7
    i = df.index[200]
    df.loc[i, ["open", "high", "low", "close"]] *= 1.3
    now = df.index[-1] + pd.Timedelta(days=1)
    assert any("Kursspitze" in x for x in assess(df, False, now)["issues"])
    df.loc[i, "volume"] = 4e7
    q = assess(df, False, now)
    assert not any("Kurs" in x for x in q["issues"]) and any("extreme Kursbewegung" in x for x in q["warnings"])


def test_numpy_werte_bleiben_zahlen():
    from app.journal.service import clean

    assert clean({"a": np.int64(6), "b": np.bool_(True), "c": np.float32(0.5)}) == {"a": 6, "b": True, "c": 0.5}
