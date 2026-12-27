import { useRef, useState } from 'react'
import { api, useApi } from '../api'
import { PriceChart } from '../charts'
import * as f from '../fmt'
import type { Market, MarketDetail } from '../types'
import { Delta, Load, Page, Panel, Stat, Status, Table, Tabs, useAction } from '../ui'
import { Fundamentaldaten, Quartalszahlen } from './Aktie'
import { TREND_TONE } from './Start'

const TF: [string, string][] = [['5m', '5 Minuten'], ['15m', '15 Minuten'], ['1h', '1 Stunde'], ['4h', '4 Stunden'], ['1d', 'Täglich'], ['1w', 'Wöchentlich']]

/** Nur ein Link: TradingView erlaubt die Anzeige, aber nicht die Nutzung seiner Kurse in Handelsprogrammen. */
const TV: Record<string, string> = {
  AAPL: 'NASDAQ:AAPL', MSFT: 'NASDAQ:MSFT', JNJ: 'NYSE:JNJ', PG: 'NYSE:PG', KO: 'NYSE:KO', XOM: 'NYSE:XOM', JPM: 'NYSE:JPM', SAP: 'XETR:SAP', SIE: 'XETR:SIE', ALV: 'XETR:ALV',
  'BTC-EUR': 'BINANCE:BTCEUR', 'ETH-EUR': 'BINANCE:ETHEUR', 'SOL-EUR': 'BINANCE:SOLEUR', 'XRP-EUR': 'BINANCE:XRPEUR',
  'EUR-USD': 'FX_IDC:EURUSD', 'EUR-GBP': 'FX_IDC:EURGBP', 'EUR-CHF': 'FX_IDC:EURCHF', 'EUR-JPY': 'FX_IDC:EURJPY',
  EUNL: 'XETR:EUNL', SXR8: 'XETR:SXR8', EXS1: 'XETR:EXS1', '4GLD': 'XETR:4GLD', SPY: 'AMEX:SPY', GLD: 'AMEX:GLD', SLV: 'AMEX:SLV',
  DAX: 'XETR:DAX', SPX: 'SP:SPX', NASDAQ: 'NASDAQ:IXIC', VIX: 'TVC:VIX', WTI: 'TVC:USOIL', BRENT: 'TVC:UKOIL',
}

function Import({ m, done }: { m: Market; done: () => void }) {
  const ref = useRef<HTMLInputElement>(null)
  const a = useAction()
  return (
    <span className="inline">
      {a.view}
      <input ref={ref} type="file" accept=".csv,text/csv" hidden onChange={(e) => { const file = e.target.files?.[0]; if (file) a.run(() => api(`/markets/${encodeURIComponent(m.key)}/import`, 'POST', file).then(done), 'Importiert.'); e.target.value = '' }} />
      <button disabled={a.busy} title="Spalten: date, open, high, low, close, volume" onClick={() => ref.current?.click()}>CSV importieren</button>
    </span>
  )
}

function Detail({ id }: { id: string }) {
  const [days, setDays] = useState('260')
  const q = useApi<MarketDetail>(`/markets/${encodeURIComponent(id)}?days=${days}`)
  return (
    <Load q={q}>
      {({ analysis: m, bars, forecast, earnings, fundamentals }) => {
        const p = (v: number | null | undefined) => f.price(v, m.currency)
        const macd = m.macd?.hist
        return (
          <Page title={m.name} lead={`${m.key}, ${f.CLASS[m.asset_class]}${m.tradable ? '' : '. Nur Analyse, hier nicht handelbar.'}`} actions={<>{TV[m.key] && <a href={`https://www.tradingview.com/chart/?symbol=${encodeURIComponent(TV[m.key])}`} target="_blank" rel="noreferrer">Bei TradingView ansehen</a>}<Import m={m} done={q.reload} /><button onClick={() => (location.hash = '#/maerkte')}>Alle Märkte</button></>}>
            {!m.quality.ok && <div className="note warning"><Status tone="warning"><span><b>Datenqualität reicht nicht für Entscheidungen.</b> {[...m.quality.issues, m.error].filter(Boolean).join(' ')}</span></Status></div>}
            {m.available && (
              <>
                <Panel actions={<Tabs label="Zeitraum" value={days} onChange={setDays} items={[['90', '3 Monate'], ['260', '1 Jahr'], ['780', '3 Jahre']]} />} title={`${p(m.close)} am ${f.day(m.ts)}`}>
                  <PriceChart bars={bars} currency={m.currency} levels={[...(m.levels?.support.slice(0, 1).map((l) => ({ price: l.price, label: 'Unterstützung' })) ?? []), ...(m.levels?.resistance.slice(0, 1).map((l) => ({ price: l.price, label: 'Widerstand' })) ?? [])]} />
                </Panel>
                {earnings && fundamentals && <div className="cols"><Fundamentaldaten d={fundamentals} /><Quartalszahlen id={m.key} e={earnings} done={q.reload} /></div>}
                <div className="cols">
                  <Panel title="Technische Lage">
                    <dl className="stats">
                      <Stat label="Marktphase" value={m.regime ?? f.DASH} />
                      <Stat label="RSI 14" value={f.num(m.rsi, 0)} sub={m.rsi == null ? undefined : m.rsi > 70 ? 'überkauft' : m.rsi < 30 ? 'überverkauft' : 'neutral'} />
                      <Stat label="MACD-Histogramm" value={f.num(macd, 3)} sub={macd == null ? undefined : macd > 0 ? 'Schwung positiv' : 'Schwung negativ'} />
                      <Stat label="ATR" value={f.pct(m.atr_pct)} sub={`Rang ${f.ratio(m.atr_rank)} im Jahr`} />
                      <Stat label="Volatilität pro Jahr" value={f.pct(m.volatility, 0)} />
                      <Stat label="Abstand zum Jahreshoch" value={f.pct(m.drawdown_1y, 1)} />
                      <Stat label="Momentum 3 Monate" value={<Delta v={m.momentum_63d} n={1} />} />
                      <Stat label="Divergenz" value={m.divergence ?? 'keine'} />
                      <Stat label="55-Tage-Ausbruch" value={m.breakout_55d == null ? f.DASH : m.breakout_55d ? 'ja' : 'nein'} />
                      <Stat label="Volumen zum Schnitt" value={m.volume_ratio == null ? f.DASH : `${f.num(m.volume_ratio, 1)} ×`} />
                    </dl>
                    <p className="muted">Marktstruktur: {m.structure}</p>
                  </Panel>
                  <Panel title="Zeitebenen">
                    <Table rows={TF} rowKey={(t) => t[0]} cols={[{ head: 'Ebene', cell: (t) => t[1] }, { head: 'Trend', cell: (t) => m.timeframes?.[t[0]]?.trend ?? <span className="muted">Keine Daten</span> }, { head: 'RSI', num: true, cell: (t) => f.num(m.timeframes?.[t[0]]?.rsi, 0) }, { head: 'Stand', cell: (t) => f.day(m.timeframes?.[t[0]]?.ts) }]} />
                  </Panel>
                  <Panel title="Kursmarken">
                    <Table rowKey={(r) => r[0]} rows={([
                      ...(m.levels?.resistance.map((l, i) => [`Widerstand ${i + 1}`, l.price, `${l.touches} ${l.touches === 1 ? 'Berührung' : 'Berührungen'}`]).reverse() ?? []),
                      ...(m.levels?.support.map((l, i) => [`Unterstützung ${i + 1}`, l.price, `${l.touches} ${l.touches === 1 ? 'Berührung' : 'Berührungen'}`]) ?? []),
                      ['Bollinger oben', m.bollinger?.upper, ''], ['Bollinger unten', m.bollinger?.lower, ''], ['VWAP 20 Tage', m.vwap20, m.vwap20 == null ? 'Kein Volumen' : ''],
                      ...['20', '50', '100', '200'].map((n) => [`EMA ${n}`, m.ema?.[n], '']),
                      ...Object.entries(m.fibonacci?.levels ?? {}).map(([k, v]) => [`Fibonacci ${f.num(+k * 100, 1)} %`, v, '']),
                    ] as [string, number, string][])} cols={[{ head: 'Marke', cell: (r) => r[0] }, { head: 'Kurs', num: true, cell: (r) => p(r[1]) }, { head: 'Abstand', num: true, cell: (r) => (r[1] && m.close ? f.signed((r[1] / m.close - 1) * 100, 1) : f.DASH) }, { head: '', cell: (r) => <span className="muted small">{r[2]}</span> }]} />
                  </Panel>
                  <Panel title="Einordnung">
                    <ul className="list">
                      <li><h3>Historischer Vergleich</h3><span>{forecast ? `In der Marktphase „${forecast.regime}“ stieg der Kurs in ${f.ratio(forecast.prob)} der 5-Tage-Fenster, über alle Phasen in ${f.ratio(forecast.base)}. Grundlage: ${forecast.n} unabhängige Fenster. Das ist eine Häufigkeit aus der Vergangenheit, keine Prognosegarantie.` : 'Zu wenig Historie für einen Vergleich.'}</span></li>
                      {m.tradable && <li><h3>Kapital, ab dem sich ein Trade rechnet</h3><span>{m.min_capital ? `Rund ${f.eur(m.min_capital, 0)}. Darunter fressen die Mindestgebühren zu viel vom erlaubten Risiko, und die Prüfung lehnt ab.` : 'Mit den aktuellen Grenzen nicht erreichbar oder nicht berechenbar.'}</span></li>}
                      <li><h3>Daten</h3><span>{m.quality.bars} Tageskerzen, Quelle {m.source ?? 'keine'}. {m.crosscheck_pct == null ? 'Keine zweite Quelle zum Abgleich.' : `Größte Abweichung zur Zweitquelle ${f.pct(m.crosscheck_pct)}.`}</span></li>
                    </ul>
                  </Panel>
                </div>
              </>
            )}
          </Page>
        )
      }}
    </Load>
  )
}

export function Maerkte({ selected }: { selected?: string }) {
  return selected ? <Detail key={selected} id={selected} /> : <List />
}

function List() {
  const q = useApi<{ at: string | null; markets: Market[] }>('/markets')
  const [cls, setCls] = useState('ALLE')
  return (
    <Page title="Märkte" lead="Jeder Markt wird einzeln ausgewertet. Kurse ohne ausreichende Qualität fließen in keine Entscheidung ein.">
      <Load q={q}>
        {(d) => {
          const classes = [...new Set(d.markets.map((m) => m.asset_class))]
          return (
            <Panel title={d.at ? `Stand ${f.dateTime(d.at)} Uhr` : 'Noch kein Tageslauf'} actions={classes.length ? <Tabs label="Anlageklasse" value={cls} onChange={setCls} items={[['ALLE', 'Alle'], ...classes.map((c): [string, string] => [c, f.CLASS[c] ?? c])]} /> : undefined}>
              <Table rows={d.markets.filter((m) => cls === 'ALLE' || m.asset_class === cls)} rowKey={(m) => m.key} onRow={(m) => (location.hash = `#/maerkte/${encodeURIComponent(m.key)}`)} empty="Noch keine Auswertung. Sie entsteht beim nächsten Tageslauf."
                cols={[
                  { head: 'Markt', cell: (m) => m.name },
                  { head: 'Kurs', num: true, cell: (m) => f.price(m.close, m.currency) },
                  { head: '1 Tag', num: true, cell: (m) => <Delta v={m.change?.['1d']} n={1} /> },
                  { head: '1 Monat', num: true, cell: (m) => <Delta v={m.change?.['1m']} n={1} /> },
                  { head: 'Trend', cell: (m) => TREND_TONE(m.regime) },
                  { head: 'RSI', num: true, cell: (m) => f.num(m.rsi, 0) },
                  { head: 'ATR', num: true, cell: (m) => f.pct(m.atr_pct, 1) },
                  { head: 'Kapital nötig', num: true, cell: (m) => (m.tradable ? f.eur(m.min_capital, 0) : <span className="muted">Nur Analyse</span>) },
                  { head: 'Daten', cell: (m) => <Status tone={m.quality.ok ? 'good' : m.available ? 'warning' : 'neutral'}>{m.quality.ok ? 'Geprüft' : m.available ? 'Unzureichend' : 'Keine'}</Status> },
                ]} />
            </Panel>
          )
        }}
      </Load>
    </Page>
  )
}
