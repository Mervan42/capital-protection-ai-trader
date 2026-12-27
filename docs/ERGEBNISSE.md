# Erste Backtests mit echten Kursen

Lauf vom 26.12.2026. Daten: Binance (Krypto) und Yahoo (Aktien, ETFs, Gold; inoffizielle Quelle), Tageskurse seit 2005 bzw. Handelsstart. Kosten, Spread und Slippage sind enthalten, Steuern nicht. Ergebnisse der Vergangenheit sagen nichts Sicheres über die Zukunft.

**Keine der drei Strategien besteht. Alle sind gesperrt.**

R ist das geplante Risiko eines Trades. 0,1 R heißt: im Mittel ein Zehntel des eingesetzten Risikos gewonnen.

## Mit 10.000 € Kapital

| Strategie | Trades Walk-Forward | Mittel | Trades Holdout | Mittel | Ergebnis |
|---|---|---|---|---|---|
| Rücksetzer im Aufwärtstrend | 3 | +0,50 R | 18 | −0,40 R | gesperrt |
| Ausbruch auf neues Hoch | 15 | +0,33 R | 17 | +0,20 R | gesperrt, zu wenige Trades |
| Kurzfristige Umkehr | 12 | +0,24 R | 3 | −0,17 R | gesperrt |

Gehandelt wurde nur Krypto, seit 2020. Bei Aktien und ETFs fressen die Mindestgebühren zu viel vom Risikobudget (10 € pro Trade). Für diese Märkte sagt der Test mit 10.000 € nichts aus.

## Gegenprobe mit 100.000 €

| Strategie | Trades Walk-Forward | Mittel | Trades Holdout | Mittel | Ergebnis |
|---|---|---|---|---|---|
| Rücksetzer im Aufwärtstrend | 135 | +0,01 R | 45 | −0,05 R | gesperrt |
| Ausbruch auf neues Hoch | 139 | +0,32 R | 48 | +0,19 R | gesperrt |
| Kurzfristige Umkehr | 156 | +0,03 R | 70 | −0,13 R | gesperrt |

Die Ausbruch-Strategie nahm in dieser Gegenprobe zunächst alle damaligen Hürden. Rund 80 % der Trades stammen aber aus zehn heute erfolgreichen Aktien. Deshalb kam die Hürde „Trägt auch ohne Einzelaktien“ hinzu. Daran scheitert sie mit 41 statt 50 Trades. Im Holdout brachte sie in gut vier Jahren insgesamt 0,9 %.

Rücksetzer und Umkehr wurden vor zwei Korrekturen gerechnet (JPMorgan war noch gesperrt, die neue Hürde fehlte). Am Urteil ändert das nichts.

## Ab welchem Kapital sich ein Trade rechnet

Näherung mit den Standardgrenzen, Stand 26.12.2026: Krypto rund 1.000 €, US-Aktien 12.000 bis 14.000 €, deutsche Aktien und ETFs 37.000 bis 45.000 €.

# Was hätte Ertrag gebracht?

Rechnung vom 26.12.2026 mit 10.000 €. Die Varianten wurden vor der Rechnung festgelegt und danach nicht verändert. Umschichtung zum Monatsende, wenn der Anteil um mehr als zwei Punkte abweicht; je Order mindestens 3 € plus Spread. Steuern fehlen. Geldmarkt: EONIA, ab Oktober 2019 €STR (EZB), abzüglich 0,10 % Kosten im Jahr. Aktien: MSCI-World-ETF EUNL in Euro (Yahoo). Gold: SPDR Gold in Euro. „Schlechtester Monat“ und „größter Rückgang“ beziehen sich auf Monatsendwerte, dazwischen lag das Depot zeitweise tiefer.

## Januar 2010 bis November 2026

| Aufteilung | Ertrag pro Jahr | Größter Rückgang | Schlechtester Monat | Monate schlechter als −1 % |
|---|---|---|---|---|
| 100 % Geldmarkt | 0,5 % | −3,8 % | −0,1 % | 0 |
| 90 % Geldmarkt, 10 % Aktien | 1,7 % | −2,1 % | −1,1 % | 1 |
| 80 % Geldmarkt, 10 % Aktien, 10 % Gold | 2,7 % | −2,4 % | −1,3 % | 4 |
| 80 % Geldmarkt, 20 % Aktien | 2,9 % | −4,1 % | −2,2 % | 13 |
| 50 % Geldmarkt, 50 % Aktien | 6,5 % | −9,5 % | −5,2 % | 32 |
| 100 % Aktien | 12,3 % | −18,8 % | −10,8 % | 46 |

Dieser Zeitraum war für Aktien ungewöhnlich gut und enthält die Finanzkrise nicht. Mit dem S&P 500 ab Februar 2005 fielen reine Aktien zeitweise um 47 %, die Aufteilung 80/20 um 6,8 %. Ein Trendfilter (Kurs über dem Zehnmonatsschnitt) halbierte bei der Aufteilung 50/50 seit 2005 den größten Rückgang von 24 % auf 12 %, kostete aber einen Prozentpunkt Ertrag im Jahr. Seit 2010 half er kaum: 7,0 % statt 9,5 % Rückgang bei fast zwei Punkten weniger Ertrag. In den ersten Monaten fehlt ihm die Vorgeschichte, dort bleibt er im Geldmarkt.

## Einordnung

- Kein Weg war ohne Verlustphasen. Selbst der Geldmarkt verlor zwischen Juni 2014 und August 2022 durch niedrige und negative Zinsen samt Kosten insgesamt 3,8 %.
- Der Ertrag kam aus Zinsen und breit gestreuten Aktien, nicht aus häufigem Handeln. Die drei Handelsstrategien bestehen ihre Prüfung weiterhin nicht.
- Die EZB hat ihren Einlagenzins am 23.12.2026 auf 2,75 % angehoben, der €STR liegt seitdem bei 2,70 % (vorher rund 2,45 %). Auf 10.000 € wären das nach Fondskosten etwa 260 € im Jahr, vor Steuern und nur, solange der Zins so bleibt.
- Mit der Monatsgrenze von 1 % Verlust passen nur etwa 10 % Aktienanteil zusammen, und selbst dann nicht in jedem Monat.

Das ist eine Auswertung der Vergangenheit, keine Anlageberatung und kein Versprechen.
