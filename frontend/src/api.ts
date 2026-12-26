import { useCallback, useEffect, useRef, useState } from 'react'

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message)
  }
}

/** Alle schreibenden Anfragen tragen x-cpt; ohne diesen Header lehnt der Server ab. */
export async function api<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  let r: Response
  try {
    r = await fetch('/api' + path, {
      method,
      headers: method === 'GET' ? {} : { 'x-cpt': '1', ...(body instanceof File ? {} : { 'content-type': 'application/json' }) },
      body: body === undefined ? undefined : body instanceof File ? body : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, 'Der Server ist nicht erreichbar.')
  }
  const text = await r.text()
  let data: unknown = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    /* Fehlerseite des Webservers */
  }
  if (!r.ok) {
    const d = (data as { detail?: unknown } | null)?.detail
    if (r.status === 401) window.dispatchEvent(new Event('abgemeldet'))
    throw new ApiError(r.status, typeof d === 'string' ? d : Array.isArray(d) ? 'Eingabe ungültig. Bitte Werte prüfen.' : `Serverfehler ${r.status}.`)
  }
  return data as T
}

// --- Echtzeit ---------------------------------------------------------------

type Listener = (topic: string) => void
const listeners = new Set<Listener>()
export let online = false

export function connectLive(onState: (v: boolean) => void): () => void {
  let ws: WebSocket | null = null
  let closed = false
  let timer = 0
  const open = () => {
    ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`)
    ws.onopen = () => {
      onState((online = true))
      listeners.forEach((l) => l('reconnect'))
    }
    ws.onmessage = (e) => {
      const t = JSON.parse(e.data).topic
      if (t !== 'ping') listeners.forEach((l) => l(t))
    }
    ws.onclose = () => {
      onState((online = false))
      if (!closed) timer = window.setTimeout(open, 4000)
    }
  }
  open()
  return () => {
    closed = true
    clearTimeout(timer)
    ws?.close()
  }
}

/** Lädt Daten, aktualisiert bei Serverereignissen und behält bei Fehlern den letzten Stand samt Fehlermeldung. */
export function useApi<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const seq = useRef(0)
  const reload = useCallback(async () => {
    if (!path) return
    const n = ++seq.current
    try {
      const d = await api<T>(path)
      if (n === seq.current) {
        setData(d)
        setError(null)
      }
    } catch (e) {
      if (n === seq.current) setError((e as Error).message)
    }
  }, [path])
  useEffect(() => {
    setData(null)
    reload()
    let t = 0
    const l: Listener = () => {
      clearTimeout(t)
      t = window.setTimeout(reload, 400)
    }
    listeners.add(l)
    const poll = window.setInterval(reload, 60_000)
    return () => {
      seq.current++
      listeners.delete(l)
      clearTimeout(t)
      clearInterval(poll)
    }
  }, [reload])
  return { data, error, reload }
}
