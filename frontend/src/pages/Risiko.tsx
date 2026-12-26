import { useState } from 'react'
import { api, useApi } from '../api'
import * as f from '../fmt'
import type { Limits } from '../types'
import { Dialog, Load, LossMeters, Page, Panel, PasswordForm, Status, useAction, useSafety } from '../ui'

const parse = (s: string) => Number(s.trim().replace(/\.(?=\d{3}(\D|$))/g, '').replace(',', '.'))

function LimitForm({ d, reload }: { d: Limits; reload: () => void }) {
  const [v, setV] = useState<Record<string, string>>({})
  const [msg, setMsg] = useState<string | null>(null)
  const changed = Object.entries(v).filter(([k, x]) => x.trim() && parse(x) !== d.limits[k])
  return (
    <Panel title="Grenzen" note="Strengere Werte gelten sofort. Lockerere Werte gelten erst nach 24 Stunden, damit keine Grenze im Affekt fällt. Die festen Höchstwerte lassen sich hier nicht überschreiten.">
      <div className="limit-grid">
        {Object.entries(d.limits).map(([k, x]) => {
          const [name, unit] = f.LIMIT[k] ?? [k, '']
          const p = d.pending[k]
          return (
            <label key={k}>{name}
              <span className="unit"><input inputMode="decimal" value={v[k] ?? f.num(x, 4, 0)} onChange={(e) => setV({ ...v, [k]: e.target.value })} /><span className="muted">{unit}</span></span>
              <small className="muted">Zulässig {f.num(d.hard[k][0], 3, 0)} bis {f.num(d.hard[k][1], 3, 0)}{p ? `. Ab ${f.dateTime(p.effective_at)}: ${f.num(p.value, 4, 0)}` : ''}</small>
            </label>
          )
        })}
      </div>
      {!!changed.length && (
        <PasswordForm submit={`${changed.length} ${changed.length === 1 ? 'Änderung' : 'Änderungen'} speichern`} onSubmit={async (pw) => {
          if (changed.some(([, x]) => !isFinite(parse(x)))) throw new Error('Bitte nur Zahlen eingeben, zum Beispiel 0,10.')
          const r = await api<{ applied: object; pending: object }>('/limits', 'PUT', { password: pw.password, values: Object.fromEntries(changed.map(([k, x]) => [k, parse(x)])) })
          setMsg(`Gespeichert. Sofort wirksam: ${Object.keys(r.applied).length}. Mit Wartezeit: ${Object.keys(r.pending).length}.`)
          setV({})
          reload()
        }} />
      )}
      {msg && !changed.length && <span role="status"><Status tone="good">{msg}</Status></span>}
    </Panel>
  )
}

export function Risiko() {
  const q = useApi<Limits>('/limits')
  const { safety: s, reload } = useSafety()
  const [dlg, setDlg] = useState(false)
  const [cap, setCap] = useState('')
  const a = useAction()
  const c = useAction()
  return (
    <Page title="Risiko und Sicherheit" lead="Diese Regeln stehen über jeder Analyse. Die Plattform kann sie nicht selbst ändern.">
      <Load q={q}>
        {(d) => (
          <>
            <div className="cols">
              <Panel title="Betriebsmodus">
                {s && <>
                  <p className="verdict">{s.mode === 'A' ? 'Modus A: absoluter Kapitalschutz' : 'Modus B: Live-Handel mit Einzelfreigabe'}</p>
                  <p>{s.mode === 'A' ? 'Keine echten Orders, kein Hebel, keine CFDs, keine Leerverkäufe. Nur Analyse und Simulation.' : 'Jeder echte Trade braucht Ihre Freigabe. Ein Neustart, der NOT-AUS oder ein Datenfehler führt sofort zurück in Modus A.'}</p>
                  <div className="inline">
                    {s.mode === 'B' ? <button className="primary" disabled={a.busy} onClick={() => a.run(() => api('/safety/mode-a', 'POST').then(reload))}>Zurück zu Modus A</button> : <button onClick={() => setDlg(true)}>Modus B freigeben …</button>}{a.view}
                  </div>
                  {!s.server_allows_live && <p className="muted small">Der Server erlaubt Modus B derzeit nicht (ALLOW_LIVE_MODE ist aus).</p>}
                </>}
              </Panel>
              <Panel title="Verbrauchtes Risiko" note="Bei erreichter Grenze sind neue Trades bis zum Ende des Zeitraums gesperrt. Bestehende Positionen werden nicht überstürzt verkauft.">
                <LossMeters states={d.states} locks={d.locks} openRisk={d.open_risk_pct} openLimit={d.limits.open_risk_pct} />
              </Panel>
            </div>
            <LimitForm d={d} reload={q.reload} />
            <div className="cols">
              <Panel title="Fest eingebaute Verbote">
                <ul className="bullets">
                  {['Kein größeres Risiko nach Verlusten, kein Martingale, kein Nachkaufen', 'Kein Hebel, keine CFDs, keine Leerverkäufe, kein geliehenes Geld', 'Keine neuen Trades bei technischen Störungen, alten Kursen oder unklarer Risikoberechnung', 'Keine Auszahlungen und keine Überweisungen', 'Keine Order ohne Ihren Klick'].map((x) => <li key={x}>{x}</li>)}
                </ul>
              </Panel>
              <Panel title="Virtuelles Startkapital" note={`Derzeit ${f.eur(d.capital.paper_start)}. Nur änderbar, solange keine Paper-Position offen ist.`}>
                <form className="form" onSubmit={(e) => { e.preventDefault(); c.run(() => api('/capital', 'POST', { amount: parse(cap) }).then(() => { setCap(''); q.reload() }), 'Geändert.') }}>
                  <label>Neuer Betrag in Euro<input required inputMode="decimal" value={cap} onChange={(e) => setCap(e.target.value)} /></label>
                  <div className="form-foot"><button disabled={c.busy || !(parse(cap) >= 500)}>Startkapital ändern</button>{c.view}</div>
                </form>
              </Panel>
            </div>
          </>
        )}
      </Load>
      {dlg && (
        <Dialog title="Modus B freigeben" onClose={() => setDlg(false)}>
          <PasswordForm danger phrase="ICH GEBE MODUS B FREI" submit="Modus B aktivieren" onSubmit={(v) => api('/safety/mode-b', 'POST', v).then(() => { reload(); setDlg(false) })}>
            <p>In Modus B können echte Orders entstehen. Sie können Geld verlieren, auch mehr als geplant, zum Beispiel bei Kurslücken.</p>
            <ul className="bullets"><li>Der Server muss es erlauben (ALLOW_LIVE_MODE).</li><li>Mindestens eine Strategie muss Backtest und 90 Handelstage Paper-Trading bestanden haben.</li><li>Ein handelsfähiger Broker muss verbunden sein.</li><li>Jeder Trade braucht danach Ihre einzelne Freigabe.</li></ul>
          </PasswordForm>
        </Dialog>
      )}
    </Page>
  )
}
