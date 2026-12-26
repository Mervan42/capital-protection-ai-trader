import { useApi } from '../api'
import * as f from '../fmt'
import type { Market } from '../types'
import { Delta, Empty, JobButton, Load, Page, Panel, Stat, Status, Table } from '../ui'

interface Row { id: number; instrument: string; strategy: string; reasons?: string[] }
interface Content {
  globale_marktlage: { markets_total: number; markets_ok: number; uptrend: number; classes: Record<string, { markets: number; uptrend: number }>; vix: number | null }
  nachrichten: { id: number; title: string; source: string; url: string; at: string; summary: string }[]
  marktbewegungen: Market[]; interessante_anlageklassen: Market[]
  risikoanalyse: { risky: Market[]; safe_reasons: string[]; kill: boolean; events: { day: string; name: string }[]; data_problems: { key: string; issues: (string | null)[] }[] }
  handelschancen: Row[]; abgelehnt: Row[]
  paper_trading: { equity: number; cash: number; open: number; closed_today: { instrument: string; pnl: number; reason: string }[]; stats: { trades: number } }
  prognosen: { available: boolean; text: string; pending: number }
  erkenntnisse: { findings: string[]; proposals: string[] }
  fazit: string
  ki: { available: boolean; reason?: string; lage?: string; risiken?: string; einschaetzung?: string }
}

const Movers = ({ rows, empty }: { rows: Market[]; empty: string }) => (
  <Table rows={rows} rowKey={(m) => m.key} empty={empty} cols={[
    { head: 'Markt', cell: (m) => <a href={`#/maerkte/${encodeURIComponent(m.key)}`}>{m.name}</a> }, { head: '1 Tag', num: true, cell: (m) => <Delta v={m.change?.['1d']} n={1} /> },
    { head: '1 Monat', num: true, cell: (m) => <Delta v={m.change?.['1m']} n={1} /> }, { head: 'Marktphase', cell: (m) => m.regime ?? f.DASH }]} />
)

export function Ki({ day }: { day?: string }) {
  const days = useApi<string[]>('/reports')
  const cur = day ?? days.data?.[0]
  const q = useApi<{ day: string; created_at: string; content: Content }>(cur ? `/reports/${cur}` : null)
  return (
    <Page title="KI-Analyse" lead="Täglicher Bericht aus berechneten Fakten. Das Sprachmodell formuliert nur und trifft keine Handelsentscheidung."
      actions={<>{!!days.data?.length && <select aria-label="Bericht auswählen" value={cur} onChange={(e) => (location.hash = `#/ki/${e.target.value}`)} style={{ width: 'auto' }}>{days.data.map((d) => <option key={d} value={d}>{f.day(d)}</option>)}</select>}<JobButton job="tageslauf">Tageslauf starten</JobButton></>}>
      {days.data && !days.data.length && <Panel><Empty>Noch kein Bericht. Der erste entsteht mit dem nächsten Tageslauf.</Empty></Panel>}
      {cur && (
        <Load q={q}>
          {({ content: c, created_at }) => (
            <>
              <Panel title={`Fazit für den ${f.day(cur)}`} note={`Erstellt ${f.dateTime(created_at)} Uhr`}>
                <p className="verdict">{c.fazit}</p>
                {c.ki.available ? <div className="prose"><p>{c.ki.lage}</p><p>{c.ki.risiken}</p><p>{c.ki.einschaetzung}</p><p className="muted small">Von einem Sprachmodell formuliert. Texte mit Zahlen, die nicht in den Fakten stehen, werden verworfen.</p></div> : <p className="muted">Kein KI-Text: {c.ki.reason}</p>}
              </Panel>
              <div className="flow">
                <Panel title="Globale Marktlage">
                  <dl className="stats">
                    <Stat label="Märkte mit geprüften Daten" value={`${c.globale_marktlage.markets_ok} von ${c.globale_marktlage.markets_total}`} />
                    <Stat label="Im Aufwärtstrend" value={c.globale_marktlage.uptrend} />
                    <Stat label="Volatilitätsindex VIX" value={f.num(c.globale_marktlage.vix, 1)} />
                  </dl>
                  <Table rows={Object.entries(c.globale_marktlage.classes)} rowKey={(r) => r[0]} empty="Keine geprüften Daten." cols={[{ head: 'Anlageklasse', cell: (r) => f.CLASS[r[0]] }, { head: 'Märkte', num: true, cell: (r) => r[1].markets }, { head: 'Aufwärtstrend', num: true, cell: (r) => r[1].uptrend }]} />
                </Panel>
                <Panel title="Nachrichten">
                  {c.nachrichten.length ? <ul className="list">{c.nachrichten.slice(0, 8).map((n) => <li key={n.id}><a href={n.url} target="_blank" rel="noreferrer">{n.title}</a><span className="muted small">{n.source}, {f.dateTime(n.at)}</span></li>)}</ul> : <Empty>Keine Meldungen der letzten zwei Tage.</Empty>}
                </Panel>
                <Panel title="Größte Marktbewegungen"><Movers rows={c.marktbewegungen} empty="Keine geprüften Daten." /></Panel>
                <Panel title="Interessante Anlageklassen" note="Aufwärtstrend, intakte Struktur, normale Schwankung. Keine Kaufempfehlung."><Movers rows={c.interessante_anlageklassen} empty="Derzeit erfüllt kein Markt die Bedingungen." /></Panel>
                <Panel title="Risikoanalyse">
                  <h3>Riskante Märkte</h3><Movers rows={c.risikoanalyse.risky} empty="Kein Markt auffällig." />
                  {!!c.risikoanalyse.events.length && <div><h3>Termine der nächsten sieben Tage</h3><ul className="bullets">{c.risikoanalyse.events.map((e) => <li key={e.day + e.name}>{f.weekday(e.day)}: {e.name}</li>)}</ul></div>}
                  {!!c.risikoanalyse.safe_reasons.length && <div><h3>Sicherer Zustand</h3><ul className="bullets">{c.risikoanalyse.safe_reasons.map((r) => <li key={r}>{r}</li>)}</ul></div>}
                  {!!c.risikoanalyse.data_problems.length && <p className="muted small">Ohne ausreichende Daten: {c.risikoanalyse.data_problems.map((d) => d.key).join(', ')}.</p>}
                </Panel>
                <Panel title="Paper-Trading und Lernen">
                  <dl className="stats"><Stat label="Virtuelles Kapital" value={f.eur(c.paper_trading.equity)} /><Stat label="Offene Positionen" value={c.paper_trading.open} /><Stat label="Abgeschlossene Trades" value={c.paper_trading.stats.trades} /></dl>
                  {c.paper_trading.closed_today.map((t, i) => <p key={i}>{t.instrument}: {t.reason}, {f.eur(t.pnl)}</p>)}
                  <div><h3>Erkenntnisse</h3><ul className="bullets">{c.erkenntnisse.findings.map((x) => <li key={x}>{x}</li>)}</ul></div>
                  {!!c.erkenntnisse.proposals.length && <div><h3>Vorschläge zur Prüfung durch Sie</h3><ul className="bullets">{c.erkenntnisse.proposals.map((x) => <li key={x}>{x}</li>)}</ul></div>}
                  <p className="muted small">Die Plattform ändert Strategien nie selbst.</p>
                </Panel>
              </div>
              <Panel title="Handelschancen und Ablehnungen">
                <Table rows={[...c.handelschancen, ...c.abgelehnt]} rowKey={(r) => r.id} empty="Kein Muster gefunden." cols={[{ head: 'Instrument', cell: (r) => r.instrument }, { head: 'Ergebnis', cell: (r) => <Status tone={r.reasons ? 'neutral' : 'good'}>{r.reasons ? 'Abgelehnt' : 'Paper-Signal'}</Status> }, { head: 'Nicht erfüllte Prüfungen', wide: true, cell: (r) => <span className="muted">{r.reasons?.join(', ') ?? 'Keine'}</span> }]} />
              </Panel>
            </>
          )}
        </Load>
      )}
    </Page>
  )
}
