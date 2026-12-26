# Architektur

Backend: Python, FastAPI, SQLAlchemy, PostgreSQL mit TimescaleDB für Kurse. Frontend: React, TypeScript, Vite, eigene SVG-Diagramme. Echtzeit über WebSocket. Betrieb mit Docker Compose.

## Module (`backend/app`)

| Modul | Aufgabe |
|---|---|
| `data` | Kurse laden, Qualität prüfen, zweite Quelle vergleichen, CSV-Import |
| `analysis` | Indikatoren, Marktphase, Zeitebenen, Kursmarken |
| `news` | EZB, Fed, SEC, Terminkalender |
| `strategy` | Regeln, Prüffragen vor jedem Signal, Freigabestufen |
| `risk` | Positionsgröße, Limits, Kosten; ohne Datenbank und einzeln testbar |
| `backtest` | Simulation, Walk-Forward, Holdout, Stresstests |
| `paper` | virtuelles Konto, Statistik |
| `brokers`, `orders` | Broker-Adapter, Freigabe und Übermittlung |
| `learning` | Prognosen abgleichen, Vorschläge, Tagesbericht |
| `ai` | optionales Sprachmodell für Texte |
| `monitoring` | sicherer Zustand |
| `journal` | unveränderliches Protokoll |

Backtest, Paper-Trading und echter Handel benutzen dieselbe Risiko-Engine und dasselbe Kostenmodell.

## Tageslauf

Daten → Kalender → Nachrichten → Journalprüfung → Sicherheitsprüfung → Paper-Ausführung → Marktanalyse → Signale → Prognosen → Lernen → Bericht. Jeder Schritt läuft für sich, Fehler landen im Journal.

## Wie eine Strategie geprüft wird

1. Mindestens fünf Jahre geprüfte Tagesdaten.
2. Walk-Forward: Parameter nur aus der Vergangenheit wählen, im nächsten Zeitfenster testen.
3. Holdout: Der jüngste Abschnitt bleibt bis zum Schluss unberührt. Jede weitere Auswertung wird gezählt und mindert die Beweiskraft.
4. Stresstests: doppelte Kosten, ein Tag Verzögerung, ohne die drei besten Trades, benachbarte Parameter.
5. Statistische Untergrenze des Erwartungswerts über null, verschärft für die Zahl der getesteten Strategien.
6. Die Strategie muss auch ohne Einzelaktien tragen, mit mindestens 50 Trades. Der Katalog enthält nur heute erfolgreiche Unternehmen, Aktienergebnisse sind daher geschönt.
7. Danach mindestens 90 Handelstage und 30 abgeschlossene Paper-Trades, dann Ihre Bestätigung.

Signale entstehen nur aus abgeschlossenen Kerzen, ausgeführt wird frühestens zur nächsten Eröffnung. Liegen Stop und Ziel in derselben Kerze, zählt der Stop. Ändert sich der Code einer Strategie, verfallen alle Nachweise.

## Lernen

Die Plattform speichert Prognosen, vergleicht sie später mit dem Kurs und macht Vorschläge. Sie ändert nie selbst eine Strategie oder eine Grenze.
