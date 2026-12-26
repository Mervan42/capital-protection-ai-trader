# Sicherheitskonzept

Grundregel: Was nicht geprüft werden kann, gilt als nicht bestanden.

## Drei Sperren vor echtem Geld

1. `ALLOW_LIVE_MODE=true` in der Serverkonfiguration. Standard ist `false`.
2. Modus B: Passwort, Bestätigungssatz, mindestens eine live-fähige Strategie und ein verbundener handelsfähiger Broker.
3. Klick auf „TRADE PRÜFEN UND FREIGEBEN“ bei jedem einzelnen Trade.

Neustart, NOT-AUS, sicherer Zustand und Trennen des Brokers führen zurück in Modus A. Modus B muss danach neu freigegeben werden.

## Weg einer Order

1. Der Tageslauf findet ein Signal, das alle Prüfungen besteht.
2. In Modus B entsteht eine Vorlage mit Kurs, Stop, Ziel, Größe, Risiko, Kosten und Gegenargumenten.
3. Sie lassen mit aktuellen Kursen prüfen. Nur wenn alles besteht, erscheint für fünf Minuten die Freigabe.
4. Nach dem Klick prüft der Server alles erneut mit Brokerdaten. Jede Abweichung führt zur Ablehnung.
5. Einstieg (Limit), Ziel und Stop gehen zusammen als Bracket-Order an den Broker.
6. Ist unklar, ob die Order ankam, löst die Plattform den NOT-AUS aus und sendet nichts erneut.

Vor dem ersten Trade mit echtem Geld muss mindestens ein Trade im Paper-Konto des Brokers vollständig gelaufen sein.

## Risikogrenzen (Standard)

| Grenze | Wert |
|---|---|
| Risiko pro Trade | 0,10 % |
| Verlust pro Tag / Woche / Monat | 0,25 % / 0,50 % / 1,00 % |
| Gesamtes offenes Risiko | 0,25 % |
| Größte Position / Anlageklasse / Fremdwährung | 10 % / 25 % / 30 % |
| Kosten höchstens | 20 % des geplanten Risikos |
| Kleinstes Chance-Risiko-Verhältnis nach Kosten | 1,5 |

Verschärfen wirkt sofort, Lockern nach 24 Stunden. Darüber liegen feste Höchstwerte in `backend/app/risk/limits.py`. Eine ausgelöste Verlustsperre bleibt bis zum Ende des Zeitraums, auch wenn sich das Konto erholt. Bestehende Positionen verkauft die Plattform dabei nicht überstürzt.

**Folge für kleine Konten:** Bei 10.000 € beträgt das Risiko 10 € pro Trade. Mindestgebühren zehren das schnell auf, deshalb lehnt die Prüfung viele Trades ab. Die Seite „Märkte“ zeigt je Instrument, ab welchem Kapital sich ein Trade rechnet.

## NOT-AUS

Blockiert sofort alle neuen Orders (auch Paper), wechselt in Modus A, storniert nicht ausgeführte Einstiege beim Broker, lässt Stop- und Zielorders stehen, protokolliert und benachrichtigt. Aufheben nur mit Passwort und Bestätigungssatz.

## Sicherer Zustand

Eine minütliche Prüfung sperrt neue Trades bei fehlenden oder schlechten Daten, starken Kursabweichungen zwischen Quellen, ausgefallenem Datenabruf, verlorener Brokerverbindung in Modus B, unklarem Konto, einer Live-Position ohne aktiven Stop oder beschädigtem Journal.

## Journal

Jeder Eintrag enthält die Prüfsumme des vorherigen. Die Datenbank verweigert Ändern und Löschen. Wer vollen Zugriff auf den Datenbankserver hat, kann diese Sperre ausschalten; die Prüfkette macht Eingriffe in einzelne Einträge dann sichtbar.

## Absichtlich nicht vorhanden

Hebel, Leerverkäufe, CFDs, Margin, Nachkaufen, Auszahlungen, Überweisungen, automatische Orders mit echtem Geld.

## Zugangsdaten

Broker-Passwörter bleiben in TWS, Gateway oder MT5-Terminal. API-Schlüssel stehen nur in `.env`, die Git ignoriert. Die Anmeldung nutzt scrypt, ein HttpOnly-Cookie mit SameSite=Strict, Schutz gegen fremde Formulare und eine Sperre nach fünf Fehlversuchen.
