import { api, useApi } from '../api'
import * as f from '../fmt'
import type { BrokerInfo } from '../types'
import { Load, Page, Panel, Status, Table, useAction } from '../ui'

interface Data {
  info: BrokerInfo; comparison: Record<string, string>[]; research_date: string; error?: string
  holdings?: { symbol: string; qty: number; avg_cost: number }[]; orders?: { ref: string; symbol: string; side: string; kind: string; qty: number; status: string; protective: boolean }[]
}
const ROWS: [string, string][] = [['regulierung', 'Regulierung'], ['api', 'Schnittstelle'], ['daten', 'Kursdaten'], ['gebuehren', 'Gebühren'], ['klassen', 'Anlageklassen'], ['orders', 'Orderarten'], ['sicherheit', 'Sicherheit'], ['paper', 'Paper-Konto'], ['deutschland', 'In Deutschland verfügbar']]

export function Broker() {
  const q = useApi<Data>('/broker')
  const a = useAction()
  return (
    <Page title="Broker" lead="Zugangsdaten bleiben in der Software Ihres Brokers. Die Plattform kennt sie nicht und kann nichts auszahlen.">
      <Load q={q}>
        {(d) => (
          <>
            <Panel title="Verbindung" actions={<span className="inline">{a.view}{d.info.enabled && <button disabled={a.busy} onClick={() => a.run(() => api(`/broker/${d.info.connected ? 'disconnect' : 'connect'}`, 'POST').finally(q.reload))}>{d.info.connected ? 'Trennen' : 'Verbinden'}</button>}</span>}>
              <Status tone={d.info.connected ? 'good' : 'neutral'}>{d.info.connected ? `Verbunden mit ${d.info.name}, ${d.info.is_paper ? 'Paper-Konto' : 'Echtgeldkonto'} ${d.info.account ?? ''}` : 'Kein Broker verbunden.'} {d.info.detail}</Status>
              {d.error && <Status tone="critical">{d.error}</Status>}
              {!d.info.enabled && <p className="muted">Analyse und Paper-Trading laufen ohne Broker. Die Anbindung von Interactive Brokers beschreibt docs/INSTALLATION.md.</p>}
              {d.holdings && <div><h3>Bestand beim Broker</h3><Table rows={d.holdings} rowKey={(h) => h.symbol} empty="Keine Positionen." cols={[{ head: 'Symbol', cell: (h) => h.symbol }, { head: 'Menge', num: true, cell: (h) => f.qty(h.qty) }, { head: 'Einstand', num: true, cell: (h) => f.price(h.avg_cost) }]} /></div>}
              {d.orders && <div><h3>Offene Orders beim Broker</h3><Table rows={d.orders} rowKey={(o) => o.ref} empty="Keine Orders." cols={[{ head: 'Symbol', cell: (o) => o.symbol }, { head: 'Seite', cell: (o) => (o.side === 'BUY' ? 'Kauf' : 'Verkauf') }, { head: 'Art', cell: (o) => `${o.kind}${o.protective ? ', Schutzorder' : ''}` }, { head: 'Menge', num: true, cell: (o) => f.qty(o.qty) }, { head: 'Status', cell: (o) => o.status }]} /></div>}
            </Panel>
            {d.comparison.map((b) => (
              <Panel key={b.name} title={b.name} note={b.status} actions={<a href={b.quelle} target="_blank" rel="noreferrer">Quelle</a>}>
                <Table rows={ROWS} rowKey={(r) => r[0]} cols={[{ head: 'Merkmal', cell: (r) => <span className="muted">{r[1]}</span> }, { head: `Stand ${f.day(d.research_date)}`, wide: true, cell: (r) => b[r[0]] }]} />
              </Panel>
            ))}
          </>
        )}
      </Load>
    </Page>
  )
}
