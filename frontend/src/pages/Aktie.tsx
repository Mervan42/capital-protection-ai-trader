import { useState } from 'react'
import { api } from '../api'
import * as f from '../fmt'
import type { Earnings, Fundamentals } from '../types'
import { Delta, Panel, Stat, Status, Table, useAction } from '../ui'

const WORD: Record<string, string> = { BESTAETIGT: 'Bestätigt', GEMELDET: 'Gemeldet', GESCHAETZT: 'Geschätzt' }
const HINT: Record<string, string> = {
  BESTAETIGT: 'Von Ihnen mit Quelle eingetragen.', GEMELDET: 'Kalenderdienst; ob das Unternehmen den Termin bestätigt hat, sagt er nicht.', GESCHAETZT: 'Vorjahrestermin plus 364 Tage.',
}

export function Quartalszahlen({ id, e, done }: { id: string; e: Earnings; done: () => void }) {
  const a = useAction()
  const [day, setDay] = useState('')
  const [url, setUrl] = useState('')
  const path = `/markets/${encodeURIComponent(id)}/earnings`
  return (
    <Panel title="Quartalszahlen" note="Fünf Tage davor bis einen Tag danach sperrt der Termin neue Trades in dieser Aktie, bei unsicheren Terminen länger.">
      <Status tone={e.check.ok ? 'good' : 'warning'}>{e.check.text}</Status>
      {e.check.ok && !e.live.ok && <Status tone="warning">{e.live.text}</Status>}
      {e.error && <p className="muted small">Letzter Abruf fehlgeschlagen: {e.error}</p>}
      {!!e.next.length && <Table rows={e.next} rowKey={(n) => n.id} cols={[
        { head: 'Termin', cell: (n) => <span className="num">{f.day(n.day)}{n.margin ? ` ± ${n.margin} Tage` : ''}</span> },
        { head: 'Verlässlichkeit', cell: (n) => <>{WORD[n.status]}<br /><span className="muted small">{HINT[n.status]} {n.url && <a href={n.url} target="_blank" rel="noreferrer">Quelle</a>}</span></> },
      ]} />}
      {!!e.past.length && <><h3>Kurs rund um frühere Berichte</h3><Table rows={e.past} rowKey={(p) => p.day} cols={[
        { head: 'Bericht', cell: (p) => (p.url ? <a href={p.url} target="_blank" rel="noreferrer">{f.day(p.day)}</a> : f.day(p.day)) },
        { head: 'Vortag bis Folgetag', num: true, cell: (p) => <Delta v={p.move_pct} n={1} /> },
      ]} /></>}
      <details>
        <summary>Bestätigten Termin eintragen</summary>
        <form className="form" onSubmit={(ev) => { ev.preventDefault(); a.run(() => api(path, 'POST', { day, url }).then(() => { setDay(''); setUrl(''); done() }), 'Eingetragen.') }}>
          <label>Tag des Berichts<input type="date" required value={day} onChange={(ev) => setDay(ev.target.value)} /></label>
          <label>Link zum Finanzkalender des Unternehmens<input type="url" required pattern="https://.+" placeholder="https://" value={url} onChange={(ev) => setUrl(ev.target.value)} /></label>
          <div className="form-foot"><button className="primary" disabled={a.busy}>Termin eintragen</button>{a.view}</div>
        </form>
        {e.confirmed.map((c) => <p key={c.id} className="inline">{f.day(c.day)} <button disabled={a.busy} onClick={() => a.run(() => api(`${path}/${c.id}`, 'DELETE').then(done), 'Entfernt.')}>Entfernen</button></p>)}
      </details>
    </Panel>
  )
}

export function Fundamentaldaten({ d }: { d: Fundamentals }) {
  if (!d.available) return <Panel title="Fundamentaldaten"><p className="muted">{d.reason}</p></Panel>
  const c = d.currency
  return (
    <Panel title="Fundamentaldaten" note={`${d.annual ? 'Geschäftsjahr' : 'Zwölf Monate'} bis ${f.day(d.period_end)}, eingereicht am ${f.day(d.filed)}. Kein Kaufsignal, die Strategien nutzen diese Zahlen nicht.`}>
      {d.outdated && <Status tone="warning">Die letzten Zahlen sind alt. Es fehlt mindestens ein Bericht.</Status>}
      {d.notes.map((n) => <Status key={n} tone="warning">{n}</Status>)}
      <dl className="stats">
        <Stat label="Umsatz" value={f.big(d.revenue, c)} sub={d.revenue_growth_pct == null ? undefined : `${f.signed(d.revenue_growth_pct, 1)} zum Vorjahr`} />
        <Stat label="Gewinn" value={f.big(d.net_income, c)} sub={d.net_income_before == null ? undefined : `Vorjahr ${f.big(d.net_income_before, c)}`} />
        <Stat label="Gewinn je Aktie" value={d.eps == null ? f.DASH : `${f.num(d.eps)} ${c === 'EUR' ? '€' : '$'}`} />
        <Stat label="KGV" value={f.num(d.pe, 1)} sub={d.pe == null ? 'Nicht berechenbar' : 'Kurs durch Gewinn je Aktie'} />
        <Stat label="Nettomarge" value={f.pct(d.net_margin_pct, 1)} />
        <Stat label="Operative Marge" value={f.pct(d.operating_margin_pct, 1)} />
        <Stat label="Freier Cashflow" value={f.big(d.free_cash_flow, c)} />
        <Stat label="Eigenkapitalquote" value={f.pct(d.equity_ratio_pct, 1)} />
        <Stat label="Dividendenrendite" value={f.pct(d.dividend_yield_pct, 1)} />
        <Stat label="Börsenwert" value={f.big(d.market_cap, c)} />
      </dl>
      <Table rows={[...d.periods].reverse()} rowKey={(p) => p.end} cols={[
        { head: d.annual ? 'Geschäftsjahr bis' : 'Quartal bis', cell: (p) => f.day(p.end) },
        { head: 'Umsatz', num: true, cell: (p) => f.big(p.revenue, c) },
        { head: 'Gewinn', num: true, cell: (p) => f.big(p.net_income, c) },
      ]} />
      <p className="muted small">Quelle: {d.source}, abgerufen am {f.dateTime(d.fetched_at)} Uhr. Ein Strich heißt: vom Unternehmen so nicht gemeldet.</p>
    </Panel>
  )
}
