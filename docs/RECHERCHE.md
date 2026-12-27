# Recherche: Broker, Daten, Regeln

Stand 26.12.2026. Gebühren und Verfügbarkeit ändern sich, bitte vor einer Kontoeröffnung selbst prüfen.

## Broker

| | Interactive Brokers | MetaTrader 5 | Trading 212 | Saxo Bank | Alpaca |
|---|---|---|---|---|---|
| Regulierung | IBIE, Zentralbank von Irland ([C423427](https://www.afme.eu/financial-transaction-taxes-ftt-protocols/afme-french-ftt-indemnity-protocol/interactive-brokers-ireland-limited)) | nur Software, abhängig vom Broker | [Trading 212 EU GmbH, BaFin](https://www.trading212.com/imprint) | dänische Bank | [EU-Einheit seit 2026](https://alpaca.markets/blog/alpaca-expands-into-europe-and-launches-european-equities-trading/), für Partnerbroker |
| Schnittstelle | [TWS-API und Web API](https://www.interactivebrokers.com/docs) | [Python, nur Windows](https://www.mql5.com/en/docs/python_metatrader5) | [REST, Beta](https://docs.trading212.com/api) | [OpenAPI](https://www.developer.saxo/openapi/learn/environments) | REST, WebSocket |
| Klassen | Aktien, ETFs, Fonds, Anleihen, Derivate | meist CFDs und Forex | Aktien, ETFs | Aktien, ETFs, Fonds, Derivate | US-Aktien, ETFs, Krypto |
| Stop und Limit über API | ja | ja | live nur Marktorders | ja | ja |
| Paper-Konto | ja | Demokonto | Demo | Simulation | ja |
| Für Privatkunden in Deutschland | ja | je nach Broker | ja | nicht abschließend geklärt | nicht belegt |
| Hier umgesetzt | ja | nur lesend | nein | nein | nein |

**Entscheidung:** Interactive Brokers. Der Broker bietet Einstieg, Ziel und Stop als verbundene Order, ein Paper-Konto und Zugang für deutsche Kunden. Bei Trading 212 fehlt live der Stop über die API, und eine wiederholte Anfrage kann eine zweite Order auslösen. MetaTrader 5 dient meist CFDs, die hier verboten sind.

IBKR verlangt bei europäischen Aktien eine Mindestgebühr, je nach Preismodell ab etwa 1,25 € oder 3 € ([Preisseite](https://www.interactivebrokers.ie/de/pricing/commissions-stocks-europe.php)). Die Plattform rechnet vorsichtig mit 3 €.

## Marktdaten

| Quelle | Bewertung |
|---|---|
| [Binance, nur Marktdaten](https://developers.binance.com/docs/binance-spot-api-docs/faqs/market_data_only) | dokumentiert, ohne Schlüssel |
| [Kraken](https://docs.kraken.com/api/docs/rest-api/get-ohlc-data) | höchstens 720 Kerzen, deshalb nur zur Gegenprüfung |
| EZB | amtlich, ein Kurs je Werktag |
| FRED | amtlich, kostenloser Schlüssel |
| Tiingo | dokumentiert, kostenloser Schlüssel |
| [SEC EDGAR](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) | amtlich, ohne Schlüssel, verlangt eine Kontaktangabe und höchstens zehn Abrufe pro Sekunde |
| [Alpha Vantage, Quartalskalender](https://www.alphavantage.co/documentation/#earnings-calendar) | dokumentiert, kostenloser Schlüssel, nur US-Kürzel („ALV“ ist dort Autoliv, nicht Allianz) |
| Stooq | verlangt inzwischen Schlüssel und Captcha ([Meldung](https://github.com/pydata/pandas-datareader/issues/1012)), nicht verwendet |
| TradingView | [keine Datenschnittstelle](https://www.tradingview.com/support/solutions/43000474413-i-need-access-to-your-api-in-order-to-get-data-or-indicator-values/); die [Nutzungsbedingungen](https://www.tradingview.com/policies/) erlauben Kurse nur zur Anzeige, nicht für Handelsprogramme. Deshalb nur ein Link je Markt |
| Yahoo Finance | keine offizielle API, nur auf Wunsch und nie für echte Trades |

## Regeln

- Hebel bei CFDs ist für Privatkunden je nach Basiswert auf 30:1 bis 2:1 begrenzt ([BaFin](https://www.bafin.de/ref/19618250)). Hier gibt es keinen Hebel.
- US-ETFs ohne EU-Basisinformationsblatt sind für Privatkunden in der EU nicht kaufbar. Sie dienen hier nur der Analyse.
- Notenbanktermine 2027: [Fed](https://www.federalreserve.gov/newsevents/pressreleases/monetary20261112a.htm), [EZB](https://www.ecb.europa.eu/press/calendars/mgcgc/html/index.en.html). Am 26.12.2026 mit den Originalkalendern abgeglichen. Bitte jährlich ergänzen (`backend/app/news/calendar.py`).
