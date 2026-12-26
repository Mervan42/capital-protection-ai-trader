import { createContext, useContext, useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { api } from './api'
import * as f from './fmt'
import type { Gate, LossState, Safety, Tone } from './types'

export const SafetyCtx = createContext<{ safety: Safety | null; reload: () => void }>({ safety: null, reload: () => {} })
export const useSafety = () => useContext(SafetyCtx)

const PATHS: Record<Tone, string> = {
  good: 'M3.5 8.5l3 3 6-7',
  warning: 'M8 4v5M8 11.6v.4',
  critical: 'M4.5 4.5l7 7M11.5 4.5l-7 7',
  neutral: 'M4 8h8',
}
export function Icon({ tone }: { tone: Tone }) {
  return (
    <svg className={`icon t-${tone}`} viewBox="0 0 16 16" aria-hidden="true">
      <circle cx="8" cy="8" r="8" />
      <path d={PATHS[tone]} />
    </svg>
  )
}

/** Zustand immer mit Symbol und Wort, nie nur über Farbe. */
export const Status = ({ tone, children }: { tone: Tone; children: ReactNode }) => (
  <span className="status"><Icon tone={tone} />{children}</span>
)

export const Page = ({ title, lead, actions, children }: { title: string; lead?: ReactNode; actions?: ReactNode; children: ReactNode }) => (
  <>
    <header className="page-head">
      <div><h1>{title}</h1>{lead && <p>{lead}</p>}</div>
      {actions && <div className="actions">{actions}</div>}
    </header>
    {children}
  </>
)

export const Panel = ({ title, note, actions, children, className = '' }: { title?: string; note?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) => (
  <section className={`panel ${className}`}>
    {(title || actions) && (
      <div className="panel-head">
        <div>{title && <h2>{title}</h2>}{note && <p>{note}</p>}</div>
        {actions}
      </div>
    )}
    {children}
  </section>
)

export const Empty = ({ children }: { children: ReactNode }) => <p className="empty">{children}</p>

/** Einheitliche Lade- und Fehleranzeige; alte Daten bleiben sichtbar, aber gekennzeichnet. */
export function Load<T>({ q, children }: { q: { data: T | null; error: string | null; reload: () => void }; children: (d: T) => ReactNode }) {
  if (!q.data) return q.error ? <div className="note critical" role="alert"><Status tone="critical">{q.error}</Status><button onClick={q.reload}>Erneut laden</button></div> : <p className="empty">Wird geladen …</p>
  return (
    <>
      {q.error && <div className="note warning" role="alert"><Status tone="warning">Aktualisierung fehlgeschlagen: {q.error} Angezeigt wird der letzte bekannte Stand.</Status></div>}
      {children(q.data)}
    </>
  )
}

export const Stat = ({ label, value, sub, tone }: { label: string; value: ReactNode; sub?: ReactNode; tone?: Tone }) => (
  <div className="stat"><dt>{label}</dt><dd>{tone && <Icon tone={tone} />}{value}</dd>{sub && <small>{sub}</small>}</div>
)

export const Delta = ({ v, n = 2, unit = ' %' }: { v: number | null | undefined; n?: number; unit?: string }) => (
  <span className={v == null || v === 0 ? 'num' : v > 0 ? 'num up' : 'num down'}>{f.signed(v, n, unit)}</span>
)

export interface Col<T> { head: string; cell: (r: T) => ReactNode; num?: boolean; wide?: boolean }
export function Table<T>({ rows, cols, rowKey, onRow, empty = 'Keine Einträge.' }: { rows: T[]; cols: Col<T>[]; rowKey: (r: T) => string | number; onRow?: (r: T) => void; empty?: string }) {
  if (!rows.length) return <Empty>{empty}</Empty>
  return (
    <div className="scroll" tabIndex={0}>
      <table>
        <thead><tr>{cols.map((c) => <th key={c.head} className={c.num ? 'r' : ''}>{c.head}</th>)}</tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={rowKey(r)} className={onRow ? 'click' : ''} onClick={onRow && (() => onRow(r))}>
              {cols.map((c, i) => (
                <td key={c.head} className={`${c.num ? 'r num' : ''} ${c.wide ? 'wide' : ''}`}>
                  {onRow && i === 0 ? <button className="link" onClick={(e) => { e.stopPropagation(); onRow(r) }}>{c.cell(r)}</button> : c.cell(r)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function Tabs({ items, value, onChange, label }: { items: [string, string][]; value: string; onChange: (v: string) => void; label: string }) {
  return (
    <div className="tabs" role="group" aria-label={label}>
      {items.map(([k, t]) => <button key={k} aria-pressed={k === value} onClick={() => onChange(k)}>{t}</button>)}
    </div>
  )
}

/** Verbrauchter Anteil eines Verlustlimits. */
export function Meter({ label, value, limit, locked, until }: { label: string; value: number | null | undefined; limit: number; locked?: boolean; until?: string }) {
  const share = value == null ? 0 : Math.min(1, value / limit)
  const tone: Tone = locked || share >= 1 ? 'critical' : share >= 0.6 ? 'warning' : 'good'
  return (
    <div className="meter">
      <div className="meter-row"><span>{label}</span><span className="num">{f.pct(value)} <i>von {f.pct(limit)}</i></span></div>
      <div className="track" role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={limit} aria-valuenow={value ?? 0}><span className={`fill t-${tone}`} style={{ width: `${share * 100}%` }} /></div>
      {(tone !== 'good' || value == null) && (
        <small><Status tone={value == null ? 'neutral' : tone}>{value == null ? 'Noch kein Vergleichswert' : tone === 'critical' ? `Gesperrt${until ? ` bis ${f.day(until)}` : ''}` : 'Grenze nähert sich'}</Status></small>
      )}
    </div>
  )
}
export const LossMeters = ({ states, locks, openRisk, openLimit }: { states: Record<string, LossState>; locks: Record<string, string>; openRisk: number; openLimit: number }) => (
  <div className="meters">
    {([['tag', 'Verlust heute'], ['woche', 'Verlust diese Woche'], ['monat', 'Verlust diesen Monat']] as const).map(([k, l]) => (
      <Meter key={k} label={l} value={states[k].loss_pct} limit={states[k].limit_pct} locked={states[k].locked} until={locks[k]} />
    ))}
    <Meter label="Offenes Risiko" value={openRisk} limit={openLimit} />
  </div>
)

export function Gates({ gates }: { gates: Gate[] }) {
  const order = (g: Gate) => (g.blocks ? 0 : g.ok ? 2 : 1)
  return (
    <ul className="gates">
      {[...gates].sort((a, b) => order(a) - order(b)).map((g, i) => (
        <li key={g.code + i}>
          <Icon tone={g.blocks ? 'critical' : g.ok ? 'good' : 'warning'} />
          <div><strong>{g.label}</strong><span>{g.blocks && g.ok == null ? 'Nicht prüfbar, gilt als nicht bestanden. ' : ''}{!g.blocks && !g.ok ? 'Hinweis, im Paper-Modus nicht sperrend. ' : ''}{g.detail}</span></div>
        </li>
      ))}
    </ul>
  )
}

export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null)
  const id = useId()
  useEffect(() => ref.current?.showModal(), [])
  return (
    <dialog ref={ref} aria-labelledby={id} onClose={onClose} onClick={(e) => e.target === ref.current && ref.current.close()}>
      <div className="dialog-body">
        <div className="panel-head"><h2 id={id}>{title}</h2><button onClick={() => ref.current?.close()}>Schließen</button></div>
        {children}
      </div>
    </dialog>
  )
}

/** Startet eine Aktion, sperrt die Schaltfläche währenddessen und zeigt Fehler direkt daneben. */
export function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState<string | null>(null)
  const run = async (fn: () => Promise<unknown>, ok?: string) => {
    setBusy(true)
    setError(null)
    setDone(null)
    try {
      await fn()
      setDone(ok ?? null)
      return true
    } catch (e) {
      setError((e as Error).message)
      return false
    } finally {
      setBusy(false)
    }
  }
  const view = error ? <span role="alert"><Status tone="critical">{error}</Status></span> : done ? <span role="status"><Status tone="good">{done}</Status></span> : null
  return { busy, run, view }
}

export function PasswordForm({ phrase, submit, danger, onSubmit, children }: { phrase?: string; submit: string; danger?: boolean; onSubmit: (v: { password: string; phrase: string; reason: string }) => Promise<unknown>; children?: ReactNode }) {
  const a = useAction()
  const [password, setPassword] = useState('')
  const [typed, setTyped] = useState('')
  const go = (e: FormEvent) => {
    e.preventDefault()
    a.run(() => onSubmit({ password, phrase: typed, reason: '' }))
  }
  return (
    <form className="form" onSubmit={go}>
      {children}
      <label>Passwort<input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></label>
      {phrase && <label>Zur Bestätigung „{phrase}“ eintippen<input required autoComplete="off" value={typed} onChange={(e) => setTyped(e.target.value)} /></label>}
      <div className="form-foot"><button className={danger ? 'danger' : 'primary'} disabled={a.busy || (!!phrase && typed !== phrase)}>{submit}</button>{a.view}</div>
    </form>
  )
}

export function JobButton({ job, children, ok = 'Gestartet. Das Ergebnis erscheint automatisch.' }: { job: string; children: ReactNode; ok?: string }) {
  const a = useAction()
  return <span className="inline">{a.view}<button disabled={a.busy} onClick={() => a.run(() => api(`/jobs/${job}`, 'POST'), ok)}>{children}</button></span>
}
