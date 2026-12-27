import { useState } from 'react'
import { useApi } from '../api'
import * as f from '../fmt'
import type { EventItem, NewsItem } from '../types'
import { Empty, JobButton, Load, Page, Panel, Status, Table, Tabs } from '../ui'

export function Nachrichten() {
  const q = useApi<{ items: NewsItem[]; status: Record<string, { ok: boolean; detail: string; at: string | null }>; events: (EventItem & { importance: number })[] }>('/news')
  const [src, setSrc] = useState('ALLE')
  return (
    <Page title="Nachrichten-Center" lead="Nur amtliche Primärquellen: EZB, Federal Reserve und SEC-Pflichtmeldungen. Agenturmeldungen und geopolitische Nachrichten sind nicht angebunden." actions={<JobButton job="nachrichten">Nachrichten abrufen</JobButton>}>
      <Load q={q}>
        {(d) => {
          const sources = [...new Set(d.items.map((n) => n.source))]
          const items = d.items.filter((n) => src === 'ALLE' || n.source === src)
          return (
            <div className="cols wide-left">
              <Panel title="Meldungen" actions={sources.length > 1 ? <Tabs label="Quelle" value={src} onChange={setSrc} items={[['ALLE', 'Alle'], ...sources.map((s): [string, string] => [s, s])]} /> : undefined}>
                {items.length ? <ul className="list">{items.map((n) => (
                  <li key={n.id}>
                    <a href={n.url} target="_blank" rel="noreferrer">{n.title}</a>
                    {(n.ki?.summary || (n.summary && n.summary !== n.title)) && <span>{n.ki?.summary || n.summary}</span>}
                    <span className="muted small">{n.source}{n.primary ? ', Primärquelle' : ', nicht verifiziert'}, {f.dateTime(n.published_at)}{n.ki ? `. KI-Einordnung: Relevanz ${n.ki.relevanz}, Tonlage ${n.ki.stimmung}` : ''}</span>
                  </li>))}</ul> : <Empty>Noch keine Meldungen geladen.</Empty>}
              </Panel>
              <div className="stack">
                <Panel title="Quellen"><ul className="list">{Object.entries(d.status).map(([k, v]) => <li key={k}><h3>{k}</h3><Status tone={v.ok ? 'good' : 'warning'}>{v.detail}</Status>{v.at && <span className="muted small">{f.ago(v.at)}</span>}</li>)}</ul>{!Object.keys(d.status).length && <Empty>Noch kein Abruf.</Empty>}</Panel>
                <Panel title="Wichtige Termine" note="Notenbanktermine sperren alle neuen Trades ab zwei Tage davor, Quartalszahlen nur die jeweilige Aktie."><Table rows={d.events.slice(0, 20)} rowKey={(e) => e.day + e.name} empty="Keine Termine." cols={[{ head: 'Tag', cell: (e) => <span className="num">{f.day(e.day)}</span> }, { head: 'Termin', cell: (e) => <>{e.instrument ? <a href={`#/maerkte/${encodeURIComponent(e.instrument)}`}>{e.name}</a> : e.name}<br /><span className="muted small">{e.source}</span></> }]} /></Panel>
              </div>
            </div>
          )
        }}
      </Load>
    </Page>
  )
}
