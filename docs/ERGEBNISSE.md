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
