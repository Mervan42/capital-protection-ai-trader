import { useState } from 'react'
import { api, useApi } from '../api'
import * as f from '../fmt'
import { Dialog, Load, Page, Panel, Status, Table, useAction } from '../ui'

interface Entry { id: number; ts: string; category: string; title: string; payload: Record<string, unknown>; hash: string }
interface Data { items: Entry[]; categories: string[]; check: { ok?: boolean; at?: string; count?: number; broken_at?: number | null } }

const show = (v: unknown): string => (v == null ? f.DASH : Array.isArray(v) ? v.map(show).join('\n') || f.DASH : typeof v === 'object' ? JSON.stringify(v, null, 2) : typeof v === 'number' ? f.num(v, 4, 0) : typeof v === 'boolean' ? (v ? 'ja' : 'nein') : String(v))

export function Journal() {
  const [cat, setCat] = useState('')
  const [pages, setPages] = useState<number[]>([])
  const before = pages.at(-1)
  const q = useApi<Data>(`/journal?limit=100${cat ? `&category=${encodeURIComponent(cat)}` : ''}${before ? `&before=${before}` : ''}`)
  const [entry, setEntry] = useState<Entry | null>(null)
  const a = useAction()
  return (
    <Page title="Trading-Journal" lead="Jede Analyse, jede Ablehnung, jeder Trade und jeder Eingriff. Einträge lassen sich nachträglich weder ändern noch löschen."
      actions={<>{a.view}<button disabled={a.busy} onClick={() => a.run(() => api('/journal/verify', 'POST').then(q.reload))}>Unversehrtheit prüfen</button><a href="/api/journal/export">Als CSV exportieren</a></>}>
      <Load q={q}>
        {(d) => (
          <Panel title={cat || 'Alle Einträge'} actions={<select aria-label="Kategorie" value={cat} onChange={(e) => { setCat(e.target.value); setPages([]) }} style={{ width: 'auto' }}><option value="">Alle Kategorien</option>{d.categories.map((c) => <option key={c}>{c}</option>)}</select>}>
            {d.check.ok != null && <Status tone={d.check.ok ? 'good' : 'critical'}>{d.check.ok ? `Prüfkette unversehrt, geprüft ${f.dateTime(d.check.at)}` : `Prüfkette ab Eintrag ${d.check.broken_at} beschädigt. Neue Trades sind gesperrt.`}</Status>}
            <Table rows={d.items} rowKey={(e) => e.id} onRow={setEntry} cols={[{ head: 'Ereignis', wide: true, cell: (e) => e.title }, { head: 'Kategorie', cell: (e) => e.category }, { head: 'Zeit', cell: (e) => <span className="num">{f.dateTime(e.ts)}</span> }, { head: 'Nr.', num: true, cell: (e) => e.id }]} />
            <div className="inline">{!!pages.length && <button onClick={() => setPages(pages.slice(0, -1))}>Neuere</button>}{d.items.length === 100 && <button onClick={() => setPages([...pages, d.items.at(-1)!.id])}>Ältere</button>}</div>
          </Panel>
        )}
      </Load>
      {entry && (
        <Dialog title={entry.title} onClose={() => setEntry(null)}>
          <p className="muted">Eintrag {entry.id}, {entry.category}, {f.dateTime(entry.ts)} Uhr</p>
          <Table rows={Object.entries(entry.payload)} rowKey={(r) => r[0]} empty="Keine weiteren Angaben." cols={[{ head: 'Feld', cell: (r) => r[0].replaceAll('_', ' ') }, { head: 'Wert', wide: true, cell: (r) => <span style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{show(r[1])}</span> }]} />
          <p className="muted small" style={{ overflowWrap: 'anywhere' }}>Prüfsumme {entry.hash}</p>
        </Dialog>
      )}
    </Page>
  )
}
