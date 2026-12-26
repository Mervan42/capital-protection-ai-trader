# Capital Protection AI Trader

Analyse, Backtest, Paper-Trading und – nur nach mehreren Freigaben – einzeln bestätigte Orders. Kapitalschutz geht vor Rendite.

**Es gibt keine Gewinnzusage.** Verluste lassen sich nicht ausschließen, und ein Stop-Loss ist keine garantierte Verlustgrenze. Das ist keine Anlageberatung.

## Start

Voraussetzung: Docker mit Compose. Windows-Nutzer führen die Befehle in WSL oder Git Bash aus.

```bash
./ops/einrichten.sh
docker compose up -d --build
```

Danach <http://localhost:8080> öffnen, Passwort und virtuelles Startkapital festlegen. Kryptokurse und EZB-Devisenkurse kommen ohne Schlüssel. Alles Weitere steht in [docs/INSTALLATION.md](docs/INSTALLATION.md).

## Was beim ersten Start gilt

- Modus A (absoluter Kapitalschutz) ist aktiv. Echte Orders sind technisch gesperrt.
- Alle Strategien sind gesperrt, bis sie ihren Backtest auf Ihren Daten bestehen. Das ist normal und kann so bleiben.
- „KEIN HANDEL – KAPITALSCHUTZ HAT PRIORITÄT.“ ist das häufigste Ergebnis.

## Dokumentation

| Datei | Inhalt |
|---|---|
| [docs/INSTALLATION.md](docs/INSTALLATION.md) | Einrichtung, Datenquellen, Broker, Sicherung, Passwort |
| [docs/SICHERHEIT.md](docs/SICHERHEIT.md) | Modi, Grenzen, NOT-AUS, Weg einer Order |
| [docs/ARCHITEKTUR.md](docs/ARCHITEKTUR.md) | Module, Datenfluss, Backtest-Methode |
| [docs/RECHERCHE.md](docs/RECHERCHE.md) | Broker- und Datenquellenvergleich mit Quellen |
| [docs/ERGEBNISSE.md](docs/ERGEBNISSE.md) | Erste Backtests mit echten Kursen |
| [docs/STAND.md](docs/STAND.md) | Was fehlt, was nie gegen echte Dienste getestet wurde |
