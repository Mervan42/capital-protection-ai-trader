"""Startkatalog. Auswahl heutiger, liquider Werte – daher mit Survivorship-Bias behaftet (wird im Audit ausgewiesen).

Kosten sind konservative Annahmen für Privatkunden, keine Broker-Zusage; in der Oberfläche/DB anpassbar.
US-ETFs/-Fonds sind reine Analyseobjekte: ohne PRIIPs-Basisinformationsblatt für EU-Privatkunden nicht kaufbar.
Indizes, Devisen und Futures-Kurse sind ebenfalls nicht handelbar (nur gehebelt bzw. über Derivate).
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.models import Instrument
from app.core.types import AssetClass as A


def _src(**kw: str) -> list[dict]:
    return [{"provider": p, "symbol": s} for p, s in kw.items()]


def _stock(symbol: str, exchange: str, currency: str) -> dict:
    return {"secType": "STK", "symbol": symbol, "exchange": "SMART", "primaryExchange": exchange, "currency": currency}


CRYPTO = dict(currency="EUR", trades_weekends=True, tradable=True, fractional=True, spread_bps=10, fee_bps=40, fee_min=0.0)
US = dict(currency="USD", tradable=True, spread_bps=4, fee_bps=5, fee_min=1.0)
DE = dict(currency="EUR", tradable=True, spread_bps=8, fee_bps=5, fee_min=3.0)
VIEW = dict(tradable=False)

CATALOG: list[dict] = [
    dict(key="BTC-EUR", name="Bitcoin", asset_class=A.KRYPTO, sources=_src(binance="BTCEUR", kraken="XBTEUR"), **CRYPTO),
    dict(key="ETH-EUR", name="Ethereum", asset_class=A.KRYPTO, sources=_src(binance="ETHEUR", kraken="ETHEUR"), **CRYPTO),
    dict(key="SOL-EUR", name="Solana", asset_class=A.KRYPTO, sources=_src(binance="SOLEUR", kraken="SOLEUR"), **CRYPTO),
    dict(key="XRP-EUR", name="XRP", asset_class=A.KRYPTO, sources=_src(binance="XRPEUR", kraken="XRPEUR"), **CRYPTO),
    dict(key="EUR-USD", name="Euro / US-Dollar", asset_class=A.FOREX, currency="USD", sources=_src(ecb="USD"), **VIEW),
    dict(key="EUR-GBP", name="Euro / Pfund", asset_class=A.FOREX, currency="GBP", sources=_src(ecb="GBP"), **VIEW),
    dict(key="EUR-CHF", name="Euro / Franken", asset_class=A.FOREX, currency="CHF", sources=_src(ecb="CHF"), **VIEW),
    dict(key="EUR-JPY", name="Euro / Yen", asset_class=A.FOREX, currency="JPY", sources=_src(ecb="JPY"), **VIEW),
    dict(key="SPX", name="S&P 500", asset_class=A.INDEX, currency="USD", sources=_src(fred="SP500", yahoo="^GSPC"), **VIEW),
    dict(key="NASDAQ", name="Nasdaq Composite", asset_class=A.INDEX, currency="USD", sources=_src(fred="NASDAQCOM", yahoo="^IXIC"), **VIEW),
    dict(key="VIX", name="Volatilitätsindex VIX", asset_class=A.INDEX, currency="USD", sources=_src(fred="VIXCLS", yahoo="^VIX"), **VIEW),
    dict(key="DAX", name="DAX", asset_class=A.INDEX, currency="EUR", sources=_src(yahoo="^GDAXI"), **VIEW),
    dict(key="STOXX50", name="Euro Stoxx 50", asset_class=A.INDEX, currency="EUR", sources=_src(yahoo="^STOXX50E"), **VIEW),
    dict(key="GLD", name="SPDR Gold Shares (Analyse)", asset_class=A.EDELMETALL, currency="USD", sources=_src(tiingo="GLD", yahoo="GLD"), **VIEW),
    dict(key="SLV", name="iShares Silver Trust (Analyse)", asset_class=A.EDELMETALL, currency="USD", sources=_src(tiingo="SLV", yahoo="SLV"), **VIEW),
    dict(key="4GLD", name="Xetra-Gold", asset_class=A.EDELMETALL, sources=_src(ibkr="4GLD", yahoo="4GLD.DE"), broker_contract=_stock("4GLD", "IBIS", "EUR"), **DE),
    dict(key="WTI", name="Rohöl WTI", asset_class=A.ROHSTOFF, currency="USD", sources=_src(fred="DCOILWTICO", yahoo="CL=F"), **VIEW),
    dict(key="BRENT", name="Rohöl Brent", asset_class=A.ROHSTOFF, currency="USD", sources=_src(fred="DCOILBRENTEU", yahoo="BZ=F"), **VIEW),
    dict(key="VWELX", name="Vanguard Wellington (US-Fonds, Analyse)", asset_class=A.FONDS, currency="USD", sources=_src(tiingo="VWELX", yahoo="VWELX"), **VIEW),
    dict(key="EUNL", name="iShares Core MSCI World UCITS", asset_class=A.ETF, sources=_src(ibkr="EUNL", yahoo="EUNL.DE"), broker_contract=_stock("EUNL", "IBIS", "EUR"), **DE),
    dict(key="SXR8", name="iShares Core S&P 500 UCITS", asset_class=A.ETF, sources=_src(ibkr="SXR8", yahoo="SXR8.DE"), broker_contract=_stock("SXR8", "IBIS", "EUR"), **DE),
    dict(key="EXS1", name="iShares Core DAX UCITS", asset_class=A.ETF, sources=_src(ibkr="EXS1", yahoo="EXS1.DE"), broker_contract=_stock("EXS1", "IBIS", "EUR"), **DE),
    dict(key="SPY", name="SPDR S&P 500 (US, Analyse)", asset_class=A.ETF, currency="USD", sources=_src(tiingo="SPY", yahoo="SPY"), **VIEW),
    dict(key="SAP", name="SAP", asset_class=A.AKTIE, sources=_src(ibkr="SAP", yahoo="SAP.DE"), broker_contract=_stock("SAP", "IBIS", "EUR"), **DE),
    dict(key="SIE", name="Siemens", asset_class=A.AKTIE, sources=_src(ibkr="SIE", yahoo="SIE.DE"), broker_contract=_stock("SIE", "IBIS", "EUR"), **DE),
    dict(key="ALV", name="Allianz", asset_class=A.AKTIE, sources=_src(ibkr="ALV", yahoo="ALV.DE"), broker_contract=_stock("ALV", "IBIS", "EUR"), **DE),
    *[
        dict(key=k, name=n, asset_class=A.AKTIE, sources=_src(tiingo=k, yahoo=k), broker_contract=_stock(k, x, "USD"), **US)
        for k, n, x in [
            ("AAPL", "Apple", "NASDAQ"), ("MSFT", "Microsoft", "NASDAQ"), ("JNJ", "Johnson & Johnson", "NYSE"),
            ("PG", "Procter & Gamble", "NYSE"), ("KO", "Coca-Cola", "NYSE"), ("XOM", "Exxon Mobil", "NYSE"),
            ("JPM", "JPMorgan Chase", "NYSE"),
        ]
    ],
]


def seed(s: Session) -> int:
    known = set(s.scalars(select(Instrument.key)))
    new = [Instrument(**c) for c in CATALOG if c["key"] not in known]
    s.add_all(new)
    s.flush()
    return len(new)
