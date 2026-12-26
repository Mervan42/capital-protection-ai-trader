import { useState } from 'react'
import { api, useApi } from '../api'
import * as f from '../fmt'
import type { Proposal, Signal, Sizing, Ticket } from '../types'
import { Dialog, Empty, Gates, Load, Page, Panel, Stat, Status, Table, Tabs, useAction, useSafety } from '../ui'

function ProposalView({ p, z, children }: { p: Proposal; z: Sizing | null | undefined; children?: React.ReactNode }) {
  return (
    <>
      <dl className="stats">
        <Stat label="Anlageklasse" value={f.CLASS[p.asset_class] ?? p.asset_class} />
        <Stat label="Richtung" value="Kauf (long)" />
        <Stat label="Einstieg" value={f.price(p.entry, p.currency)} sub={`höchstens ${f.price(p.max_entry, p.currency)}`} />
        <Stat label="Stop-Loss" value={f.price(p.stop, p.currency)} sub={f.signed((p.stop / p.entry - 1) * 100)} />
        <Stat label="Take-Profit" value={f.price(p.target, p.currency)} sub={f.signed((p.target / p.entry - 1) * 100)} />
        <Stat label="Positionsgröße" value={z ? `${f.qty(z.qty)} Stück` : f.DASH} sub={z ? f.eur(z.notional) : 'nicht berechenbar'} />
        <Stat label="Geplantes Risiko" value={f.eur(z?.planned_risk)} sub="inklusive Kosten" />
        <Stat label="Verlust bei Kurslücke" value={f.eur(z?.gap_loss)} sub="wie die größte der letzten zwei Jahre" />
        <Stat label="Chance-Risiko-Verhältnis" value={z ? f.num(z.reward_risk) : f.DASH} sub="nach Kosten" />
        <Stat label="Kosten gesamt" value={f.eur(z?.costs)} sub="Gebühren, Spread, Slippage" />
        {children}
      </dl>
      <p className="muted small">Der Stop-Loss ist keine Garantie. Bei Kurslücken oder fehlender Liquidität kann der Verlust deutlich größer ausfallen als geplant.</p>
      <div className="cols">
        <div className="prose"><h3>Analyse</h3><p>{p.thesis}</p><h3>Historische Vergleichswerte</h3><p>{p.probability.text}</p></div>
        <div><h3>Was dagegen spricht</h3><ul className="bullets">{p.counter.map((c) => <li key={c}>{c}</li>)}</ul></div>
      </div>
    </>
  )
}

export function SignalDialog({ signal: s, onClose }: { signal: Signal; onClose: () => void }) {
  return (
    <Dialog title={`${s.name} (${s.instrument}), ${s.strategy_name}`} onClose={onClose}>
      <p className="verdict">{s.message}</p>
      <ProposalView p={s.proposal} z={s.proposal.sizing} />
      <div><h3>Prüfungen</h3><Gates gates={s.gates} /></div>
      <p className="muted small">Tageskerze vom {f.day(s.bar_ts)}, erstellt {f.dateTime(s.created_at)}, gültig bis {f.dateTime(s.expires_at)}.</p>
    </Dialog>
  )
}

function TicketView({ t, reload }: { t: Ticket; reload: () => void }) {
  const a = useAction()
  const { safety } = useSafety()
  const p = t.data
  const live = p.live
  const real = live.account && !live.account.is_paper
  const post = (what: string, ok?: string) => a.run(() => api(`/tickets/${t.id}/${what}`, 'POST').finally(reload), ok)
  const show = t.releasable && safety?.mode === 'B' && !safety.kill && !safety.safe_reasons.length
  return (
    <Panel title={`${p.name} (${p.instrument})`} note={`${p.strategy_name}. Gültig bis ${f.dateTime(t.expires_at)}.`} actions={<Status tone={t.status === 'GESENDET' ? 'good' : t.status === 'UNKLAR' ? 'critical' : 'neutral'}>{f.STATUS[t.status]}</Status>}>
      <div className="ticket">
        <ProposalView p={p} z={live.sizing ?? p.sizing}>
          <Stat label="Geld / Brief" value={live.quote ? `${f.price(live.quote.bid)} / ${f.price(live.quote.ask)}` : f.DASH} sub={live.quote ? `Spread ${f.num(live.quote.spread_bps, 1)} bp` : 'kein aktueller Kurs'} />
          <Stat label="Limit der Order" value={f.price(live.limit, p.currency)} />
          <Stat label="Gebühr laut Broker" value={live.preview?.commission == null ? f.DASH : `${f.num(live.preview.commission)} ${live.preview.commission_currency}`} />
        </ProposalView>
        {t.status === 'OFFEN' || t.status === 'ABGELEHNT' ? <div><h3>Prüfungen{p.checked_at ? `, Stand ${f.dateTime(p.checked_at)}` : ''}</h3><Gates gates={t.recheck} /></div> : null}
        {p.error && <Status tone="critical">{p.error}</Status>}
        {t.status === 'OFFEN' && (
          <div className="release">
            {show && <button className={real ? 'danger' : 'primary'} disabled={a.busy} onClick={() => post('approve')}>TRADE PRÜFEN UND FREIGEBEN</button>}
            <button disabled={a.busy} onClick={() => post('recheck', 'Neu geprüft.')}>Mit aktuellen Kursen prüfen</button>
            <button disabled={a.busy} onClick={() => post('reject')}>Ablehnen</button>
            {a.view}
            <p className="muted small">{show ? `${real ? 'Achtung, echtes Geld.' : 'Geht an das Paper-Konto des Brokers.'} Nach dem Klick wird alles noch einmal mit aktuellen Kursen geprüft. Weicht etwas ab, wird keine Order gesendet.` : 'Die Freigabe erscheint erst, wenn alle Prüfungen mit aktuellen Kursen bestanden sind. Sie gilt fünf Minuten.'}</p>
          </div>
        )}
      </div>
    </Panel>
  )
}

export function Signale() {
  const tickets = useApi<Ticket[]>('/tickets')
  const [filter, setFilter] = useState('alle')
  const q = useApi<Signal[]>(`/signals${filter === 'alle' ? '' : `?accepted=${filter === 'an'}`}`)
  const [sig, setSig] = useState<Signal | null>(null)
  const { safety } = useSafety()
  return (
    <Page title="Signale und Freigabe" lead="Jeder Kandidat durchläuft alle Prüfungen. Fehlt eine wesentliche Antwort, gibt es keinen Trade.">
      <Load q={tickets}>
        {(ts) => {
          const open = ts.filter((t) => t.status === 'OFFEN' || t.status === 'UNKLAR' || t.status === 'WIRD_GESENDET')
          const old = ts.filter((t) => !open.includes(t))
          return (
            <>
              {open.map((t) => <TicketView key={t.id} t={t} reload={tickets.reload} />)}
              {!open.length && <Panel title="Vorlagen für echte Trades"><Empty>{safety?.mode === 'B' ? 'Derzeit wartet keine Vorlage auf Ihre Entscheidung.' : 'In Modus A entstehen keine Vorlagen für echte Trades.'}</Empty></Panel>}
              {!!old.length && <Panel title="Frühere Vorlagen"><Table rows={old} rowKey={(t) => t.id} cols={[{ head: 'Instrument', cell: (t) => t.data.name }, { head: 'Erstellt', cell: (t) => f.dateTime(t.created_at) }, { head: 'Status', cell: (t) => f.STATUS[t.status] }, { head: 'Konto', cell: (t) => (t.broker_is_paper == null ? f.DASH : t.broker_is_paper ? 'Paper' : 'Echtgeld') }, { head: 'Grund', wide: true, cell: (t) => t.data.error ?? t.recheck.filter((g) => g.blocks).map((g) => g.label).join(', ') }]} /></Panel>}
            </>
          )
        }}
      </Load>
      <Panel title="Geprüfte Kandidaten" actions={<Tabs label="Signale filtern" value={filter} onChange={setFilter} items={[['alle', 'Alle'], ['an', 'Angenommen'], ['ab', 'Abgelehnt']]} />}>
        <Load q={q}>
          {(d) => (
            <Table rows={d} rowKey={(s) => s.id} onRow={setSig} empty="Noch keine Kandidaten. Signale entstehen im Tageslauf, sobald geprüfte Kursdaten vorliegen."
              cols={[
                { head: 'Instrument', cell: (s) => s.name },
                { head: 'Tag', cell: (s) => <span className="num">{f.day(s.bar_ts)}</span> },
                { head: 'Strategie', cell: (s) => s.strategy_name },
                { head: 'Ergebnis', cell: (s) => <Status tone={s.accepted ? 'good' : 'neutral'}>{s.accepted ? 'Paper-Order' : 'Kein Handel'}</Status> },
                { head: 'Nicht erfüllt', wide: true, cell: (s) => <span className="muted">{s.gates.filter((g) => g.blocks).map((g) => g.label).join(', ') || f.DASH}</span> },
              ]} />
          )}
        </Load>
      </Panel>
      {sig && <SignalDialog signal={sig} onClose={() => setSig(null)} />}
    </Page>
  )
}
