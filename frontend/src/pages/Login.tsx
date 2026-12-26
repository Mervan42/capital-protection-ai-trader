import { useState, type FormEvent } from 'react'
import { api } from '../api'
import { useAction } from '../ui'

export function Login({ setup, onDone }: { setup: boolean; onDone: () => void }) {
  const a = useAction()
  const [pw, setPw] = useState('')
  const [again, setAgain] = useState('')
  const [cap, setCap] = useState('10000')
  const go = (e: FormEvent) => {
    e.preventDefault()
    a.run(async () => {
      if (setup && pw !== again) throw new Error('Die Passwörter stimmen nicht überein.')
      await (setup ? api('/auth/setup', 'POST', { password: pw, paper_capital: Number(cap) }) : api('/auth/login', 'POST', { password: pw }))
      onDone()
    })
  }
  return (
    <div className="login">
      <div className="login-brand">
        <h1>Kein Trade ist besser als ein schlechter Trade.</h1>
        <p>Capital Protection AI Trader analysiert Märkte, prüft Strategien und simuliert Trades. Echtes Geld bewegt die Plattform nie von selbst.</p>
        <p>Verluste lassen sich an den Finanzmärkten nicht ausschließen. Die Plattform verspricht keinen Gewinn.</p>
      </div>
      <div>
        <h2>{setup ? 'Zugang einrichten' : 'Anmelden'}</h2>
        <form className="form" onSubmit={go}>
          <label>Passwort<input type="password" required minLength={setup ? 12 : 1} autoFocus autoComplete={setup ? 'new-password' : 'current-password'} value={pw} onChange={(e) => setPw(e.target.value)} />{setup && <small>Mindestens 12 Zeichen. Ein vergessenes Passwort lässt sich nur direkt am Server zurücksetzen.</small>}</label>
          {setup && <label>Passwort wiederholen<input type="password" required autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} /></label>}
          {setup && <label>Virtuelles Startkapital in Euro<input type="number" required min={500} max={100000000} step="any" value={cap} onChange={(e) => setCap(e.target.value)} /><small>Nur für die Simulation. Tragen Sie den Betrag ein, den Sie später wirklich einsetzen würden, sonst passen Gebühren und Positionsgrößen nicht.</small></label>}
          <div className="form-foot"><button className="primary" disabled={a.busy}>{setup ? 'Einrichten' : 'Anmelden'}</button>{a.view}</div>
        </form>
      </div>
    </div>
  )
}
