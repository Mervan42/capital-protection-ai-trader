import { api, useApi } from '../api'
import * as f from '../fmt'
import type { Tone } from '../types'
import { JobButton, Load, Page, Panel, Status, Table, useAction } from '../ui'

interface Data {
  jobs: Record<string, { ok: boolean; detail: string; finished: string }>; running: string[]
  providers: { name: string; trust: string; available: boolean; detail: string; timeframes: string[] }[]
  data: { key: string; last_success: string | null; last_error: string | null; quality: { ok: boolean; bars: number; issues: string[] } | null; source: string | null }[]
  forecast: { text: string; bins?: { predicted: number; observed: number; n: number }[] }; features: { name: string; status: string; note: string }[]
}
interface Note { id: number; ts: string; level: string; title: string; body: string; read: boolean; delivery: Record<string, string> | null }
const LEVEL: Record<string, Tone> = { INFO: 'neutral', WARNUNG: 'warning', KRITISCH: 'critical' }
const FEAT: Record<string, [Tone, string]> = { fertig: ['good', 'Fertig'], teilweise: ['warning', 'Teilweise'], offen: ['neutral', 'Nicht vorhanden'] }

export function System() {
  const q = useApi<Data>('/system')
  const n = useApi<Note[]>('/notifications')
  const a = useAction()
  return (
    <Page title="System" lead="Was läuft, was fehlt und was noch nicht umgesetzt ist." actions={<><JobButton job="tageslauf">Tageslauf starten</JobButton><JobButton job="backtests" ok="Gestartet. Das dauert einige Minuten.">Alle Strategien prüfen</JobButton></>}>
      <Load q={q}>
        {(d) => (
          <>
            {!!d.running.length && <div className="note"><Status tone="neutral">Läuft gerade: {d.running.join(', ')}</Status></div>}
            <Panel title="Umsetzungsstand"><Table rows={d.features} rowKey={(x) => x.name} cols={[{ head: 'Funktion', cell: (x) => x.name, wide: true }, { head: 'Stand', cell: (x) => <Status tone={FEAT[x.status][0]}>{FEAT[x.status][1]}</Status> }, { head: 'Hinweis', wide: true, cell: (x) => x.note }]} /></Panel>
            <div className="cols">
              <Panel title="Datenquellen"><Table rows={d.providers} rowKey={(p) => p.name} cols={[{ head: 'Quelle', cell: (p) => p.name }, { head: 'Bereit', cell: (p) => <Status tone={p.available ? 'good' : 'neutral'}>{p.available ? 'Eingerichtet' : 'Aus'}</Status> }, { head: 'Hinweis', wide: true, cell: (p) => <span className="muted">{p.detail}</span> }]} /></Panel>
              <Panel title="Letzte Aufgaben"><Table rows={Object.entries(d.jobs).sort((x, y) => y[1].finished.localeCompare(x[1].finished))} rowKey={(j) => j[0]} empty="Noch keine Aufgabe gelaufen." cols={[{ head: 'Aufgabe', cell: (j) => <Status tone={j[1].ok ? 'good' : 'critical'}>{j[0]}</Status> }, { head: 'Beendet', cell: (j) => <span className="num">{f.ago(j[1].finished)}</span> }, { head: 'Ergebnis', wide: true, cell: (j) => <span className="muted small">{j[1].detail}</span> }]} /></Panel>
            </div>
            <Panel title="Kursdaten"><Table rows={d.data} rowKey={(x) => x.key} empty="Noch keine Kursdaten abgerufen." cols={[{ head: 'Instrument', cell: (x) => x.key }, { head: 'Zustand', cell: (x) => <Status tone={x.quality?.ok ? 'good' : 'warning'}>{x.quality?.ok ? 'Geprüft' : 'Nicht nutzbar'}</Status> }, { head: 'Kerzen', num: true, cell: (x) => f.num(x.quality?.bars, 0) }, { head: 'Quelle', cell: (x) => x.source ?? f.DASH }, { head: 'Letzter Abruf', cell: (x) => f.ago(x.last_success) }, { head: 'Problem', wide: true, cell: (x) => <span className="muted small">{x.last_error ?? x.quality?.issues.join(' ')}</span> }]} /></Panel>
            <Panel title="Prognosegüte" note="Jede Prognose wird gespeichert und nach fünf Handelstagen mit dem Kurs verglichen."><p>{d.forecast.text}</p>{!!d.forecast.bins?.length && <Table rows={d.forecast.bins} rowKey={(b) => b.predicted} cols={[{ head: 'Vorhergesagt', num: true, cell: (b) => f.ratio(b.predicted) }, { head: 'Eingetreten', num: true, cell: (b) => f.ratio(b.observed) }, { head: 'Fälle', num: true, cell: (b) => b.n }]} />}</Panel>
          </>
        )}
      </Load>
      <Panel title="Benachrichtigungen" actions={n.data?.some((x) => !x.read) ? <button disabled={a.busy} onClick={() => a.run(() => api('/notifications/read', 'POST').then(n.reload))}>Alle als gelesen markieren</button> : undefined}>
        <Load q={n}>{(d) => <Table rows={d} rowKey={(x) => x.id} empty="Keine Benachrichtigungen." cols={[{ head: 'Meldung', wide: true, cell: (x) => <Status tone={LEVEL[x.level] ?? 'neutral'}><span>{x.read ? x.title : <b>{x.title}</b>}<br /><span className="muted small">{x.body}</span></span></Status> }, { head: 'Zeit', cell: (x) => <span className="num">{f.dateTime(x.ts)}</span> }, { head: 'Versand', cell: (x) => <span className="muted small">{x.delivery ? Object.entries(x.delivery).map(([k, v]) => `${k}: ${v}`).join(', ') : f.DASH}</span> }]} />}</Load>
      </Panel>
    </Page>
  )
}
