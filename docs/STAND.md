# Umsetzungsstand

Dieselbe Liste zeigt die Oberfläche unter „System“.

## Nie gegen echte Dienste getestet

- FRED, Tiingo und SEC-Meldungen: nur mit nachgestellten Antworten im dokumentierten Format getestet, da Schlüssel oder Kennung fehlen.
- Interactive Brokers: Orderablauf nur mit einem nachgestellten Broker getestet, nie mit TWS oder Gateway.
- MetaTrader 5: gar nicht ausgeführt.
- Sprachmodell: Aufruf nie ausgeführt, nur die Zahlenprüfung ist getestet.
- E-Mail und Webhook: nie versendet.

## Teilweise umgesetzt

- Zeitebenen unter einem Tag: nur Analyse, sofern die Quelle sie liefert. Alle Strategien arbeiten auf Tagesbasis.
- Nachrichten: nur EZB, Fed und SEC. Keine Agenturen, keine geopolitische Quelle.
- Marktstimmung: nur Einordnung einzelner Meldungen durch das Sprachmodell, ohne Einfluss auf Signale.
- Historische Vergleiche: nach Marktphase, nicht nach einzelnen Krisen oder Zinsentscheiden.
- Haltedauer bei echten Trades: Sie werden benachrichtigt, verkauft wird nicht automatisch.

## Nicht umgesetzt

- Fundamentaldaten wie Bewertung und Gewinne.
- Termine von Quartalszahlen. Deshalb sind einzelne Aktien im echten Handel derzeit immer gesperrt.
- Kurse ausgeschiedener Unternehmen. Backtests mit Aktien fallen dadurch zu gut aus.
- Echter Kryptohandel, Saxo, Alpaca, Trading 212.
- Steuern.
- Mehrere Benutzer.

## Absichtlich nicht vorhanden

Hebel, Leerverkäufe, CFDs, Margin, Auszahlungen, automatische Orders mit echtem Geld.

## Geprüft

- Datenabruf am 26.12.2026 mit echten Kursen: Binance, Kraken, EZB und Yahoo, zusammen 33 Märkte. Binance und Kraken wichen höchstens 0,16 % voneinander ab. WTI (negative Kurse 2020) und Brent (widersprüchliche Kerzen) aus Yahoo sperrt die Qualitätsprüfung.
- Meldungen von EZB und Fed, Zinstermine 2027 an den Originalkalendern.
- Backtests mit echten Kursen, siehe [ERGEBNISSE.md](ERGEBNISSE.md).
- 114 automatische Tests für Risiko-Engine, Backtest, Paper-Trading, Freigabeablauf, NOT-AUS, Journal, Datenqualität und API.
- Bedienung im Browser, hell, dunkel und in Handybreite.
- Docker-Stack: Start, Einrichtung, Echtzeitkanal, Sicherung und Wiederherstellung.
