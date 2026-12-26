import { useState } from 'react'
import { api, useApi } from '../api'
import { Bars, LineChart } from '../charts'
import * as f from '../fmt'
import type { Groups, Position, Strategy, Summary, Tone, VenueStats } from '../types'
import { Dialog, Empty, Icon, Load, Page, Panel, PasswordForm, Stat, Status, Table, Tabs, useAction } from '../ui'

export const Kpis = ({ s }: { s: Summary }) => (
  <dl className="stats">
    <Stat label="Trades" value={s.trades} />
    <Stat label="Gewinnrate" value={f.ratio(s.win_rate)} sub={s.win_rate_ci ? `95 %: ${f.ratio(s.win_rate_ci[0])} bis ${f.ratio(s.win_rate_ci[1])}` : undefined} />
    <Stat label="Verlustrate" value={f.ratio(s.loss_rate)} />
    <Stat label="Profit Factor" value={f.num(s.profit_factor)} />
    <Stat label="Maximaler Drawdown" value={f.pct(s.max_drawdown_pct)} />
    <Stat label="Durchschnittlicher Gewinn" value={f.eur(s.avg_win)} />
    <Stat label="Durchschnittlicher Verlust" value={f.eur(s.avg_loss)} />
    <Stat label="Erwartungswert" value={s.expectancy_r == null ? f.DASH : `${f.num(s.expectancy_r, 3)} R`} sub="1 R ist das geplante Risiko" />
    <Stat label="Schlechtester Trade" value={s.worst_r == null ? f.DASH : `${f.num(s.worst_r)} R`} />
    <Stat label="Längste Verlustserie" value={s.loss_streak} />
    <Stat label="Ergebnis" value={f.eur(s.pnl)} />
    <Stat label="Gebühren, Spread, Slippage" value={f.eur(s.costs)} />
  </dl>
)

export const GroupTable = ({ g, head, name = (k) => k }: { g?: Groups; head: string; name?: (k: string) => string }) => (
  <Table rows={Object.entries(g ?? {})} rowKey={(r) => r[0]} empty="Keine abgeschlossenen Trades." cols={[
    { head, cell: (r) => name(r[0]) }, { head: 'Trades', num: true, cell: (r) => r[1].trades }, { head: 'Gewinnrate', num: true, cell: (r) => f.ratio(r[1].win_rate) },
    { head: 'Profit Factor', num: true, cell: (r) => f.num(r[1].profit_factor) }, { head: 'Erwartung', num: true, cell: (r) => (r[1].expectancy_r == null ? f.DASH : `${f.num(r[1].expectancy_r)} R`) }, { head: 'Ergebnis', num: true, cell: (r) => f.eur(r[1].pnl) }]} />
)
const month = (k: string) => `${k.slice(5)}/${k.slice(2, 4)}`

const PosTable = ({ rows }: { rows: Position[] }) => (
  <Table rows={rows} rowKey={(p) => p.id} empty="Noch keine Positionen." cols={[
    { head: 'Instrument', cell: (p) => p.instrument }, { head: 'Status', cell: (p) => f.STATUS[p.status] ?? p.status }, { head: 'Menge', num: true, cell: (p) => f.qty(p.qty) },
    { head: 'Einstieg', num: true, cell: (p) => f.price(p.entry_price ?? p.planned_entry, p.currency) }, { head: 'Stop', num: true, cell: (p) => f.price(p.stop) }, { head: 'Ziel', num: true, cell: (p) => f.price(p.target) },
    { head: 'Ausstieg', num: true, cell: (p) => f.price(p.exit_price) }, { head: 'Risiko', num: true, cell: (p) => f.eur(p.planned_risk) }, { head: 'Kosten', num: true, cell: (p) => f.eur(p.costs) },
    { head: 'Ergebnis', num: true, cell: (p) => f.eur(p.pnl) }, { head: 'Grund', wide: true, cell: (p) => p.exit_reason ?? f.DASH }]} />
)

function Venue({ venue }: { venue: 'PAPER' | 'LIVE' }) {
  const q = useApi<VenueStats>(`/stats/${venue}`)
  const strat = useApi<Strategy[]>('/strategies')
  const name = (k: string) => strat.data?.find((s) => s.key === k)?.name ?? k
  return (
    <Load q={q}>
      {(d) => (
        <>
          <Panel title={venue === 'PAPER' ? 'Paper-Trading' : 'Echter Handel'} note={venue === 'PAPER' ? 'Simulierte Trades mit virtuellem Geld, inklusive Kosten.' : 'Nur Trades, die Sie einzeln freigegeben haben. Enthält auch das Paper-Konto des Brokers.'}>
            <Kpis s={d.summary} />
            {!d.summary.trades && <Empty>Noch keine abgeschlossenen Trades. Quoten erscheinen erst, wenn es etwas zu messen gibt.</Empty>}
          </Panel>
          <Panel title="Kapitalverlauf"><LineChart dates={d.equity.map((e) => e[0])} series={[{ name: 'Kapital', color: 'var(--c1)', values: d.equity.map((e) => e[1]) }]} fmt={(v) => f.eur(v)} /></Panel>
          <div className="cols">
            <Panel title="Ergebnis je Monat in Prozent"><Bars name="Ergebnis" data={Object.entries(d.months).map(([k, v]) => [month(k), v])} fmt={(v) => f.signed(v)} /></Panel>
            <Panel title="Ergebnis je Jahr in Prozent"><Bars name="Ergebnis" data={Object.entries(d.years)} fmt={(v) => f.signed(v)} /></Panel>
            <Panel title="Je Anlageklasse"><GroupTable g={d.by_class} head="Anlageklasse" name={(k) => f.CLASS[k] ?? k} /></Panel>
            <Panel title="Je Strategie"><GroupTable g={d.by_strategy} head="Strategie" name={name} /></Panel>
          </div>
          <Panel title="Positionen"><PosTable rows={d.positions} /></Panel>
        </>
      )}
    </Load>
  )
}

const AUDIT: Record<string, [Tone, string]> = { gruen: ['good', 'In Ordnung'], gelb: ['warning', 'Eingeschränkt'], rot: ['critical', 'Schwachstelle'], unbekannt: ['neutral', 'Unbekannt'] }

function StrategyView({ s, reload }: { s: Strategy; reload: () => void }) {
  const a = useAction()
  const [confirm, setConfirm] = useState(false)
  const r = s.run?.report
  return (
    <>
      <Panel title={s.name} note={s.thesis} actions={<span className="inline">{a.view}<button disabled={a.busy} onClick={() => a.run(() => api(`/strategies/${s.key}/validate`, 'POST'), 'Prüfung gestartet. Sie dauert einige Minuten.')}>Neu prüfen</button></span>}>
        <Status tone={s.state === 'GESPERRT' ? 'critical' : 'good'}><span><b>{f.STATE[s.state]}.</b> {s.reason}</span></Status>
        <p className="muted">Gegenargument: {s.counter}</p>
        {s.state !== 'GESPERRT' && (
          <div><h3>Nachweis im Paper-Trading seit {f.day(s.paper_since)}</h3>
            <ul className="gates">{s.paper.checks.map((c) => <li key={c.label}><Icon tone={c.ok ? 'good' : 'neutral'} /><div><strong>{c.label}</strong><span>Bisher: {c.detail}</span></div></li>)}</ul>
            {s.state === 'PAPER' && s.paper.passed && <button className="primary" onClick={() => setConfirm(true)}>Als live-fähig bestätigen</button>}
          </div>
        )}
      </Panel>
      {!r && <Panel><Empty>Noch kein Backtest gelaufen. Er startet automatisch sonntags oder über „Neu prüfen“, sobald genügend Kursdaten vorliegen.</Empty></Panel>}
      {r && (
        <>
          <div className="cols">
            <Panel title="Hürden" note={`Lauf ${s.run!.id} vom ${f.dateTime(s.run!.created_at)}${s.run!.stale ? '. Veraltet, die Regeln wurden seitdem geändert.' : ''}`}>
              <ul className="gates">{r.hurdles.map((h) => <li key={h.label}><Icon tone={h.ok ? 'good' : 'critical'} /><div><strong>{h.label}</strong><span>{h.ok == null ? 'Nicht prüfbar. ' : ''}{h.detail}</span></div></li>)}</ul>
            </Panel>
            <Panel title="Wie belastbar ist der Test?">
              <ul className="gates">{r.audit?.map((x) => <li key={x.label}><Icon tone={AUDIT[x.status][0]} /><div><strong>{x.label}: {AUDIT[x.status][1]}</strong><span>{x.detail}</span></div></li>)}</ul>
            </Panel>
          </div>
          {r.full && r.period && (
            <>
              <Panel title="Gesamter Zeitraum" note={`${f.day(r.period.from)} bis ${f.day(r.period.to)}, ${r.instruments.length} Instrumente. Ergebnisse der Vergangenheit sagen nichts Sicheres über die Zukunft.`}>
                <Kpis s={r.full} />
                <LineChart dates={(r.equity ?? []).map((e) => e[0])} series={[{ name: 'Strategie', color: 'var(--c1)', values: (r.equity ?? []).map((e) => e[1]) }]} fmt={(v) => f.eur(v)} />
              </Panel>
              <Panel title="Vergleich mit Kaufen und Halten" note={r.benchmark?.name}>
                <Table rowKey={(x) => x[0]} rows={[
                  ['Strategie, gesamt', r.full.return_pct, r.full.max_drawdown_pct], ['Kaufen und Halten, gesamt', r.benchmark?.full?.return_pct, r.benchmark?.full?.max_drawdown_pct],
                  ['Strategie, Holdout', r.holdout?.return_pct, r.holdout?.max_drawdown_pct], ['Kaufen und Halten, Holdout', r.benchmark?.holdout?.return_pct, r.benchmark?.holdout?.max_drawdown_pct],
                ] as [string, number, number][]} cols={[{ head: '', cell: (x) => x[0] }, { head: 'Rendite', num: true, cell: (x) => f.signed(x[1], 1) }, { head: 'Größter Rückgang', num: true, cell: (x) => f.pct(x[2], 1) }]} />
                <p className="muted small">Bei 0,10 % Risiko pro Trade ist nur ein kleiner Teil des Kapitals investiert (im Mittel {f.ratio(r.full.exposure)}). Eine niedrigere Rendite als beim Halten ist deshalb zu erwarten.</p>
              </Panel>
              <Panel title="Walk-Forward" note="Parameter werden nur auf der Vergangenheit gewählt und im jeweils nächsten Zeitfenster geprüft.">
                <Table rows={r.walk_forward?.windows ?? []} rowKey={(w) => w.from} cols={[{ head: 'Von', cell: (w) => f.day(w.from) }, { head: 'Bis', cell: (w) => f.day(w.to) }, { head: 'Trades', num: true, cell: (w) => w.trades }, { head: 'Erwartung', num: true, cell: (w) => (w.expectancy_r == null ? f.DASH : `${f.num(w.expectancy_r)} R`) }, { head: 'Rendite', num: true, cell: (w) => f.signed(w.return_pct) }]} />
              </Panel>
              <Panel title={`Unberührtes Holdout ab ${f.day(r.period.holdout_from)}`}>{r.holdout && <Kpis s={r.holdout} />}</Panel>
              <div className="cols">
                <Panel title="Rendite je Jahr in Prozent"><Bars name="Rendite" data={Object.entries(r.years ?? {})} fmt={(v) => f.signed(v)} /></Panel>
                <Panel title="Rendite je Monat in Prozent"><Bars name="Rendite" data={Object.entries(r.months ?? {}).map(([k, v]) => [month(k), v])} fmt={(v) => f.signed(v)} /></Panel>
                <Panel title="Je Marktphase" note="Nur Trades aus dem Walk-Forward."><GroupTable g={r.by_regime} head="Marktphase" /></Panel>
                <Panel title="Je Anlageklasse"><GroupTable g={r.by_class} head="Anlageklasse" name={(k) => f.CLASS[k] ?? k} /></Panel>
                <Panel title="Je Instrument"><GroupTable g={r.by_instrument} head="Instrument" /></Panel>
                <Panel title="Warum Einstiege abgelehnt wurden"><Table rows={Object.entries(r.rejected ?? {})} rowKey={(x) => x[0]} empty="Keine Ablehnungen." cols={[{ head: 'Prüfung', cell: (x) => x[0] }, { head: 'Anzahl', num: true, cell: (x) => f.num(x[1], 0) }]} /></Panel>
              </div>
            </>
          )}
          {!!Object.keys(r.meta?.skipped ?? {}).length && <Panel title="Nicht einbezogen"><Table rows={Object.entries(r.meta.skipped!)} rowKey={(x) => x[0]} cols={[{ head: 'Instrument', cell: (x) => x[0] }, { head: 'Grund', wide: true, cell: (x) => x[1] }]} /></Panel>}
        </>
      )}
      {confirm && (
        <Dialog title={`${s.name} als live-fähig bestätigen`} onClose={() => setConfirm(false)}>
          <PasswordForm submit="Bestätigen" onSubmit={(v) => api(`/strategies/${s.key}/approve-live`, 'POST', { password: v.password }).then(() => { reload(); setConfirm(false) })}><p>Damit darf die Strategie in Modus B Vorlagen für echte Trades erzeugen. Jeder Trade braucht weiterhin Ihre einzelne Freigabe.</p></PasswordForm>
        </Dialog>
      )}
    </>
  )
}

function Backtests() {
  const q = useApi<Strategy[]>('/strategies')
  const [key, setKey] = useState<string | null>(null)
  return (
    <Load q={q}>
      {(d) => {
        const s = d.find((x) => x.key === key) ?? d[0]
        return s ? <><div><Tabs label="Strategie" value={s.key} onChange={setKey} items={d.map((x) => [x.key, x.name])} /></div><StrategyView key={s.key} s={s} reload={q.reload} /></> : <Empty>Keine Strategien.</Empty>
      }}
    </Load>
  )
}

export function Statistik() {
  const [tab, setTab] = useState('BACKTEST')
  return (
    <Page title="Statistik" lead="Backtest, Paper-Trading und echter Handel stehen getrennt und werden nie vermischt." actions={<Tabs label="Bereich" value={tab} onChange={setTab} items={[['BACKTEST', 'Backtesting'], ['PAPER', 'Paper-Trading'], ['LIVE', 'Echter Handel']]} />}>
      {tab === 'BACKTEST' ? <Backtests /> : <Venue key={tab} venue={tab as 'PAPER' | 'LIVE'} />}
    </Page>
  )
}
