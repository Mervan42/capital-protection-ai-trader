import { useApi } from '../api'
import { LineChart } from '../charts'
import * as f from '../fmt'
import type { Dashboard, MarketSlim, Perf, Signal, VenueStats } from '../types'
import { Delta, Empty, JobButton, Load, LossMeters, Page, Panel, Stat, Status, Table, useSafety } from '../ui'
import { SignalDialog } from './Signale'
import { useState } from 'react'

const PerfStats = ({ p }: { p: Perf }) => (
  <dl className="stats">
    {([['day', 'Heute'], ['week', 'Diese Woche'], ['month', 'Dieser Monat'], ['total', 'Gesamt']] as const).map(([k, l]) => <Stat key={k} label={l} value={<Delta v={p[k]} />} />)}
  </dl>
)

export const TREND_TONE = (r?: string | null) => (r?.startsWith('Aufwärts') ? 'Aufwärts' : r?.startsWith('Abwärts') ? 'Abwärts' : r ? 'Seitwärts' : f.DASH)

function MarketOverview({ markets }: { markets: MarketSlim[] }) {
  const ok = markets.filter((m) => m.available)
  if (!ok.length) return <Empty>Noch keine Marktdaten. Starten Sie den Tageslauf oder prüfen Sie unter „System“, welche Datenquellen erreichbar sind.</Empty>
  const classes = [...new Set(ok.map((m) => m.asset_class))]
  return (
    <div className="scroll" tabIndex={0}>
      <table>
        <thead><tr><th>Markt</th><th className="r">Kurs</th><th className="r">1 Tag</th><th className="r">1 Woche</th><th className="r">1 Jahr</th><th>Trend</th><th>Daten</th></tr></thead>
        {classes.map((c) => (
          <tbody key={c}>
            <tr className="group"><td colSpan={7}>{f.CLASS[c] ?? c}</td></tr>
            {ok.filter((m) => m.asset_class === c).map((m) => (
              <tr key={m.key}>
                <td><a href={`#/maerkte/${encodeURIComponent(m.key)}`}>{m.name}</a></td>
                <td className="r num">{f.price(m.close, m.currency)}</td>
                {['1d', '1w', '1y'].map((k) => <td key={k} className="r"><Delta v={m.change?.[k]} n={1} /></td>)}
                <td>{TREND_TONE(m.regime)}</td>
                <td>{m.ok ? <span className="muted">{f.day(m.ts)}</span> : <Status tone="warning">Unzureichend</Status>}</td>
              </tr>
            ))}
          </tbody>
        ))}
      </table>
    </div>
  )
}

export function Start() {
  const q = useApi<Dashboard>('/dashboard')
  const stats = useApi<VenueStats>('/stats/PAPER')
  const { safety } = useSafety()
  const [sig, setSig] = useState<Signal | null>(null)
  return (
    <Page title="Übersicht" actions={<JobButton job="tageslauf">Daten jetzt aktualisieren</JobButton>}>
      <Load q={q}>
        {(d) => {
          const today = [...d.accepted, ...d.rejected].sort((a, b) => b.id - a.id)
          const eq = stats.data?.equity ?? []
          return (
            <>
              <div className="cols wide-left">
                <Panel>
                  <div className="hero">
                    <div><div className="hero-label">Gesamtkapital, simuliert</div><div className="hero-value num">{f.eur(d.paper.equity)}</div><div className="muted">Davon verfügbar {f.eur(d.paper.cash)}</div></div>
                    <PerfStats p={d.paper.performance} />
                  </div>
                  <LineChart height={210} dates={eq.map((e) => e[0])} series={[{ name: 'Kapital', color: 'var(--c1)', values: eq.map((e) => e[1]) }]} fmt={(v) => f.eur(v)} refLine={{ value: d.paper.start, label: `Start ${f.eur(d.paper.start, 0)}` }} />
                </Panel>
                <Panel title="Risikostatus" actions={<a href="#/risiko">Grenzen ansehen</a>}>
                  <LossMeters states={d.risk.states} locks={d.risk.locks} openRisk={d.risk.open_risk_pct} openLimit={d.risk.open_risk_limit} />
                </Panel>
              </div>

              {d.live && (d.live.error ? <div className="note critical"><Status tone="critical">Brokerkonto nicht lesbar: {d.live.error}</Status></div> : (
                <Panel title={d.live.is_paper ? 'Brokerkonto (Paper-Konto des Brokers)' : 'Brokerkonto (echtes Geld)'} note="Gelesen, nicht simuliert.">
                  <div className="hero"><div><div className="hero-label">Kontowert</div><div className="hero-value num">{f.num(d.live.equity)} {d.live.currency}</div><div className="muted">Verfügbar {f.num(d.live.cash)} {d.live.currency}</div></div><PerfStats p={d.live.performance} /></div>
                </Panel>
              ))}

              <div className="cols">
                <Panel title="Entscheidung" actions={<a href="#/signale">Alle Signale</a>}>
                  <p className="verdict">{today[0]?.accepted && !safety?.kill && !safety?.safe_reasons.length ? 'Mindestens ein Paper-Signal hat alle Prüfungen bestanden.' : 'KEIN HANDEL – KAPITALSCHUTZ HAT PRIORITÄT.'}</p>
                  <SignalList title="Neue Handelssignale" items={d.accepted} empty="Kein Kandidat hat alle Prüfungen bestanden." onOpen={setSig} />
                  <SignalList title="Abgelehnte Signale" items={d.rejected} empty="Noch keine Kandidaten abgelehnt." onOpen={setSig} />
                </Panel>
                <Panel title="Systemstatus">
                  <ul className="list">
                    <li><h3>KI-Engine</h3><span>Regelwerk {d.ai.rules}. Sprachmodell {d.ai.language_model ? 'verbunden' : 'nicht eingerichtet'}. Letzter Tageslauf: {f.ago(d.ai.last_cycle)}</span></li>
                    <li><h3>Strategien</h3>{d.ai.strategies.map((s) => <span key={s.key}><Status tone={s.state === 'GESPERRT' ? 'neutral' : 'good'}>{s.name}: {f.STATE[s.state]}</Status></span>)}</li>
                    <li><h3>Broker-Verbindung</h3><Status tone={d.broker.connected ? 'good' : 'neutral'}>{d.broker.connected ? `Verbunden: ${d.broker.name}` : 'Nicht verbunden'}. {d.broker.detail}</Status></li>
                    <li><h3>Sicherheitsprüfung</h3><Status tone={safety?.kill ? 'critical' : safety?.safe_reasons.length ? 'warning' : 'good'}>{safety?.kill ? 'NOT-AUS aktiv' : safety?.safe_reasons.length ? 'Sicherer Zustand' : 'Normalbetrieb'}, geprüft {f.ago(safety?.monitor.at)}</Status></li>
                  </ul>
                </Panel>
              </div>

              <Panel title="Marktübersicht" note={d.markets_at ? `Stand ${f.dateTime(d.markets_at)} Uhr, Tagesschlusskurse` : undefined}><MarketOverview markets={d.markets} /></Panel>

              <div className="cols">
                <Panel title="Wichtige Nachrichten" actions={<a href="#/nachrichten">Nachrichten-Center</a>}>
                  {d.news.length ? <ul className="list">{d.news.map((n) => <li key={n.id}><a href={n.url} target="_blank" rel="noreferrer">{n.title}</a><span className="muted small">{n.source}, {f.dateTime(n.published_at)}</span></li>)}</ul> : <Empty>Keine Meldungen geladen.</Empty>}
                </Panel>
                <Panel title="Termine der nächsten drei Wochen" note="Notenbanktermine sperren alle neuen Trades, Quartalszahlen nur die jeweilige Aktie.">
                  <Table rows={d.events} rowKey={(e) => e.day + e.name} cols={[{ head: 'Tag', cell: (e) => f.weekday(e.day) }, { head: 'Termin', cell: (e) => e.name, wide: true }, { head: 'Region', cell: (e) => e.region }]} empty="Keine Termine im Kalender." />
                </Panel>
              </div>
            </>
          )
        }}
      </Load>
      {sig && <SignalDialog signal={sig} onClose={() => setSig(null)} />}
    </Page>
  )
}

const SignalList = ({ title, items, empty, onOpen }: { title: string; items: Signal[]; empty: string; onOpen: (s: Signal) => void }) => (
  <div>
    <h3>{title}</h3>
    {items.length ? <ul className="list">{items.slice(0, 4).map((s) => {
      const b = s.gates.filter((g) => g.blocks)
      return <li key={s.id}><button className="link" onClick={() => onOpen(s)}>{s.name}, {s.strategy_name}</button><span className="muted small">{f.day(s.bar_ts)}{b.length ? `. ${b[0].label}: nicht erfüllt${b.length > 1 ? ` (und ${b.length - 1} weitere)` : ''}` : ''}</span></li>
    })}</ul> : <Empty>{empty}</Empty>}
  </div>
)
