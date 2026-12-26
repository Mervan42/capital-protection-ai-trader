import { useCallback, useEffect, useState } from 'react'
import { api, connectLive, useApi } from './api'
import * as f from './fmt'
import { Broker } from './pages/Broker'
import { Journal } from './pages/Journal'
import { Ki } from './pages/Ki'
import { Login } from './pages/Login'
import { Maerkte } from './pages/Maerkte'
import { Nachrichten } from './pages/Nachrichten'
import { Risiko } from './pages/Risiko'
import { Signale } from './pages/Signale'
import { Start } from './pages/Start'
import { Statistik } from './pages/Statistik'
import { System } from './pages/System'
import type { Safety, Ticket } from './types'
import { Dialog, Icon, PasswordForm, SafetyCtx, Status, useAction } from './ui'

const NAV: [string, string][] = [
  ['start', 'Übersicht'], ['maerkte', 'Märkte'], ['signale', 'Signale und Freigabe'], ['ki', 'KI-Analyse'], ['statistik', 'Statistik'],
  ['nachrichten', 'Nachrichten'], ['journal', 'Trading-Journal'], ['risiko', 'Risiko und Sicherheit'], ['broker', 'Broker'], ['system', 'System'],
]

function useRoute(): [string, string | undefined] {
  const get = () => location.hash.replace(/^#\/?/, '').split('/')
  const [r, set] = useState(get)
  useEffect(() => {
    const h = () => { set(get()); scrollTo(0, 0) }
    addEventListener('hashchange', h)
    return () => removeEventListener('hashchange', h)
  }, [])
  return [NAV.some(([k]) => k === r[0]) ? r[0] : 'start', r[1] && decodeURIComponent(r[1])]
}

export function App() {
  const [auth, setAuth] = useState<{ setup_needed: boolean; logged_in: boolean } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const check = useCallback(() => api<{ setup_needed: boolean; logged_in: boolean }>('/auth/state').then((a) => { setAuth(a); setError(null) }, (e) => setError(e.message)), [])
  useEffect(() => {
    check()
    addEventListener('abgemeldet', check)
    return () => removeEventListener('abgemeldet', check)
  }, [check])
  if (!auth) return <main>{error ? <div className="note critical" role="alert"><Status tone="critical">{error}</Status><button onClick={check}>Erneut versuchen</button></div> : null}</main>
  return auth.logged_in ? <Shell onLogout={check} /> : <Login setup={auth.setup_needed} onDone={check} />
}

function Shell({ onLogout }: { onLogout: () => void }) {
  const [route, arg] = useRoute()
  const [live, setLive] = useState(false)
  const safety = useApi<Safety>('/safety')
  const tickets = useApi<Ticket[]>('/tickets')
  const [releasing, setReleasing] = useState(false)
  const kill = useAction()
  useEffect(() => connectLive(setLive), [])
  const s = safety.data
  const open = tickets.data?.filter((t) => t.status === 'OFFEN').length ?? 0
  const theme = () => {
    const dark = document.documentElement.dataset.theme ? document.documentElement.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches
    document.documentElement.dataset.theme = dark ? 'light' : 'dark'
    localStorage.setItem('thema', dark ? 'light' : 'dark')
  }
  const PAGES: Record<string, () => React.ReactNode> = {
    start: () => <Start />, maerkte: () => <Maerkte selected={arg} />, signale: () => <Signale />, ki: () => <Ki day={arg} />, statistik: () => <Statistik />,
    nachrichten: () => <Nachrichten />, journal: () => <Journal />, risiko: () => <Risiko />, broker: () => <Broker />, system: () => <System />,
  }
  return (
    <SafetyCtx.Provider value={{ safety: s, reload: safety.reload }}>
      <div className="shell">
        <aside className="side">
          <div className="logo"><img src="/icon.svg" alt="" /><span>Capital Protection AI Trader</span></div>
          <nav aria-label="Hauptnavigation">
            {NAV.map(([k, t]) => <a key={k} href={`#/${k}`} aria-current={k === route ? 'page' : undefined}>{t}{k === 'signale' && open > 0 && <span className="badge" aria-label={`${open} offene Vorlagen`}>{open}</span>}</a>)}
          </nav>
          <div className="side-foot">
            <span>{live ? 'Live-Aktualisierung aktiv' : 'Live-Aktualisierung getrennt'}</span>
            <button onClick={theme}>Hell / Dunkel</button>
            <button onClick={() => api('/auth/logout', 'POST').then(onLogout, onLogout)}>Abmelden</button>
          </div>
        </aside>
        <div>
          <div className={`top ${s?.mode === 'B' ? 'mode-b' : ''}`}>
            <div className="mode">
              <Icon tone={!s ? 'neutral' : s.kill ? 'critical' : s.mode === 'B' || s.safe_reasons.length ? 'warning' : 'good'} />
              <b>{!s ? 'Status wird geladen' : s.kill ? 'NOT-AUS aktiv' : `Modus ${s.mode}`}</b>
              {s && <span>{s.kill ? 'Alle neuen Orders sind blockiert.' : s.mode === 'A' ? 'Absoluter Kapitalschutz: nur Analyse und Simulation.' : 'Live-Handel nur mit Ihrer Freigabe jedes einzelnen Trades.'}</span>}
            </div>
            <div className="right">
              {kill.view}
              {s?.kill
                ? <button key="auf" onClick={() => setReleasing(true)}>NOT-AUS aufheben</button>
                : <button key="aus" className="danger kill" disabled={kill.busy} onClick={() => kill.run(() => api('/safety/kill', 'POST', { reason: 'Manuell ausgelöst' }).then(safety.reload))}>NOT-AUS</button>}
            </div>
          </div>
          <main>
            {safety.error && <div className="note critical" role="alert"><Status tone="critical">Sicherheitsstatus nicht abrufbar: {safety.error} Keine Trades freigeben.</Status></div>}
            {s?.kill && <div className="note critical" role="alert"><Status tone="critical">NOT-AUS seit {f.dateTime(s.kill_at)}. Grund: {s.kill_reason}</Status></div>}
            {!s?.kill && !!s?.safe_reasons.length && (
              <div className="note warning" role="status"><Status tone="warning"><span><b>Sicherer Zustand: keine neuen Trades.</b><ul>{s.safe_reasons.map((r) => <li key={r}>{r}</li>)}</ul></span></Status></div>
            )}
            {PAGES[route]()}
          </main>
        </div>
      </div>
      {releasing && (
        <Dialog title="NOT-AUS aufheben" onClose={() => setReleasing(false)}>
          <PasswordForm phrase="NOT-AUS AUFHEBEN" submit="NOT-AUS aufheben" onSubmit={(v) => api('/safety/release', 'POST', v).then(() => { safety.reload(); setReleasing(false) })}>
            <p>Danach gilt weiterhin Modus A. Prüfen Sie vorher die Ursache: {s?.kill_reason}</p>
          </PasswordForm>
        </Dialog>
      )}
    </SafetyCtx.Provider>
  )
}
