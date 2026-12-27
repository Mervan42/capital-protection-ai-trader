# Installation und Betrieb

## 1. Starten

```bash
./ops/einrichten.sh
docker compose up -d --build
```

`einrichten.sh` legt `.env` mit einem zufälligen Datenbankpasswort an. Die Oberfläche läuft unter <http://localhost:8080> und ist nur von diesem Rechner erreichbar. Nach jeder Änderung an `.env`:

```bash
docker compose up -d
```

## 2. Datenquellen

| Märkte | Quelle | Nötig |
|---|---|---|
| Krypto | Binance, Kraken zur Gegenprüfung | nichts |
| Devisen | EZB-Referenzkurse | nichts |
| US-Aktien, US-ETFs, Gold, Silber, Fonds | Tiingo | `TIINGO_API_KEY` (kostenlos) |
| Indizes, Öl, US-Konjunkturtermine | FRED | `FRED_API_KEY` (kostenlos) |
| Deutsche Aktien, UCITS-ETFs, Xetra-Gold | Interactive Brokers oder CSV-Import | Konto oder Datei |
| Künftige Quartalstermine (US-Aktien, SAP) | Alpha Vantage | `ALPHA_VANTAGE_API_KEY` (kostenlos), ein Abruf je Tageslauf |
| SEC-Pflichtmeldungen, Geschäftszahlen, frühere Quartalstermine | SEC EDGAR | `SEC_USER_AGENT` mit Name und E-Mail; die Angabe geht an die SEC |

`YAHOO_RESEARCH_ENABLED=true` schaltet eine inoffizielle Quelle für fast alle Märkte frei. Kurse daraus sind nie für echte Trades zugelassen, und die Nutzungsbedingungen müssen Sie selbst prüfen.

Siemens und Allianz stehen in keiner dieser Quellen. Öffnen Sie den Markt und tragen Sie den Termin unter „Quartalszahlen“ mit einem Link zum Finanzkalender des Unternehmens ein.

CSV-Import: Markt öffnen, „CSV importieren“. Spalten `date,open,high,low,close,volume`, eine Zeile je Handelstag.

Der Tageslauf startet um 00:20 und 06:10 Uhr UTC, die Strategieprüfung sonntags um 03:00 Uhr UTC. Beides geht auch über die Schaltflächen unter „System“.

## 3. Interactive Brokers

1. TWS oder IB Gateway installieren und mit dem **Paper-Konto** anmelden. Benutzername und Passwort gehören nur dorthin, nie in `.env`.
2. API-Zugriff einschalten und die IP der Docker-Umgebung als vertrauenswürdig eintragen. Solange Sie nur lesen wollen, dort „Read-Only API“ aktiv lassen.
3. In `.env`: `IBKR_ENABLED=true` und den Port setzen (4002 Gateway-Paper, 7497 TWS-Paper).
4. Unter „Broker“ verbinden.

Der Adapter wurde bisher nur gegen nachgestellte Antworten getestet. Erproben Sie jeden Schritt zuerst im Paper-Konto.

## 4. MetaTrader 5

Das offizielle Python-Paket gibt es nur für Windows, es läuft also nicht im Docker-Container. Der Adapter liest nur. Dafür das Backend unter Windows ohne Docker starten (Abschnitt 8), das Extra `mt5` installieren und `MT5_ENABLED=true` setzen.

## 5. KI-Texte (optional)

`ANTHROPIC_API_KEY` in `.env` eintragen. Den Schlüssel erstellen Sie in der Claude Console. Das Modell formuliert Berichte und fasst Nachrichten zusammen, entscheidet aber nichts. Es entstehen Kosten beim Anbieter. Das voreingestellte Modell setzt voraus, dass Ihre Organisation 30 Tage Datenspeicherung erlaubt; ein anderes Modell wählen Sie über `KI_MODEL`. Lehnt das Modell eine Anfrage ab, übernimmt automatisch ein Ersatzmodell desselben Anbieters.

## 6. Sicherung

Der Dienst `sicherung` schreibt beim Start und dann alle 24 Stunden nach `sicherungen/` und behält die 30 neuesten Dateien. Kopieren Sie den Ordner regelmäßig auf ein anderes Gerät. Er enthält Ihr Journal und den Passwort-Hash.

Sofort sichern:

```bash
docker compose exec sicherung sh /ops/sicherung.sh
```

Wiederherstellen (der alte Stand bleibt als eigene Datenbank erhalten):

```bash
./ops/wiederherstellen.sh sicherungen/cpt-JJJJMMTT-HHMMSS.dump
```

## 7. Passwort vergessen

```bash
docker compose exec backend python -m app.passwort
```

## 8. Entwicklung ohne Docker

Benötigt Python 3.12+, Node 22 und PostgreSQL. `DATABASE_URL` auf eine leere Datenbank setzen.

```bash
cd backend && python -m venv .venv && .venv/bin/pip install -e '.[dev,ibkr,ki]' && .venv/bin/alembic upgrade head && .venv/bin/uvicorn app.main:app
```

```bash
cd frontend && npm ci && npm run dev
```

Tests brauchen eine Datenbank, deren Name auf `_test` endet:

```bash
cd backend && TEST_DATABASE_URL=postgresql+psycopg://cpt@127.0.0.1/cpt_test .venv/bin/python -m pytest -n auto
```

## 9. Zugriff von außen

Nicht vorgesehen. Wenn nötig, nur über VPN oder einen eigenen Proxy mit HTTPS. Dann `COOKIE_SECURE=true` und `ALLOWED_ORIGINS` auf Ihre Adresse setzen.
