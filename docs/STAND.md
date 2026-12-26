# Umsetzungsstand

Dieselbe Liste zeigt die Oberfläche unter „System“.

## Nie gegen echte Dienste getestet

- FRED und Tiingo: nur mit nachgestellten Antworten im dokumentierten Format getestet, da Schlüssel fehlen.
- Alpha Vantage: Kalender mit dem öffentlichen Demo-Schlüssel und drei Monaten Vorschau geprüft. Die Plattform fragt sechs Monate ab, das ging mit dem Demo-Schlüssel nicht.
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

- Fundamentaldaten: sieben US-Aktien je Quartal, SAP nur einmal im Jahr. Siemens und Allianz haben keine freie amtliche Quelle. Die Zahlen dienen der Information, keine Strategie nutzt sie, und der Backtest kennt sie nicht.
- Quartalstermine: Siemens und Allianz nur durch eigene Eingabe. Alpha Vantage sagt nicht, ob ein Termin vom Unternehmen bestätigt ist.

## Nicht umgesetzt

- Kurse ausgeschiedener Unternehmen. Backtests mit Aktien fallen dadurch zu gut aus.
- Echter Kryptohandel, Saxo, Alpaca, Trading 212.
- Steuern.
- Mehrere Benutzer.

## Absichtlich nicht vorhanden

Hebel, Leerverkäufe, CFDs, Margin, Auszahlungen, automatische Orders mit echtem Geld.

## Geprüft

- Datenabruf am 26.12.2026 mit echten Kursen: Binance, Kraken, EZB und Yahoo, zusammen 33 Märkte. Binance und Kraken wichen höchstens 0,16 % voneinander ab. WTI (negative Kurse 2020) und Brent (widersprüchliche Kerzen) aus Yahoo sperrt die Qualitätsprüfung.
- Geschäftszahlen aller acht SEC-Firmen am 26.12.2026 aus den Originaldaten. Stichprobe: Johnson & Johnson stimmt mit der Pressemitteilung überein. Dabei fiel auf, dass Exxon seit Juli 2026 unter einer neuen Firmennummer meldet; das ist berücksichtigt.
- Schätzung der Quartalstermine an 151 echten Terminen von sieben US-Firmen: höchstens 15 Tage daneben.
- Meldungen von EZB, Fed und SEC, Zinstermine 2027 an den Originalkalendern.
- Backtests mit echten Kursen, siehe [ERGEBNISSE.md](ERGEBNISSE.md).
- 136 automatische Tests für Risiko-Engine, Backtest, Paper-Trading, Freigabeablauf, NOT-AUS, Journal, Datenqualität und API.
- Bedienung im Browser, hell, dunkel und in Handybreite.
- Docker-Stack: Start, Einrichtung, Echtzeitkanal, Sicherung und Wiederherstellung.
