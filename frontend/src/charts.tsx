import { useEffect, useMemo, useRef, useState, type PointerEvent, type ReactNode } from 'react'
import * as f from './fmt'
import type { Bar, Num } from './types'
import { Empty } from './ui'

function useWidth() {
  const ref = useRef<HTMLDivElement>(null)
  const [w, setW] = useState(0)
  useEffect(() => {
    const o = new ResizeObserver(([e]) => setW(Math.round(e.contentRect.width)))
    if (ref.current) o.observe(ref.current)
    return () => o.disconnect()
  }, [])
  return [ref, w] as const
}

/** Runde Achsenschritte: 1, 2, 2,5 oder 5 mal Zehnerpotenz. */
function ticks(lo: number, hi: number, n: number): number[] {
  if (!(hi > lo)) return [lo]
  const raw = (hi - lo) / n
  const p = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * p).find((s) => s >= raw)!
  const out = []
  for (let v = Math.ceil(lo / step - 1e-9) * step; v <= hi + step * 1e-9; v += step) out.push(Math.abs(v) < step * 1e-9 ? 0 : v)
  return out
}
/** So viele Nachkommastellen, dass kein Achsenwert gerundet wird. */
const decimals = (t: number[]) => [0, 1, 2, 3, 4, 5].find((n) => t.every((v) => Math.abs(v - +v.toFixed(n)) < 1e-9 + Math.abs(v) * 1e-9)) ?? 6

function dateTicks(dates: string[], w: number) {
  const n = Math.max(2, Math.min(7, Math.floor(w / 110)))
  const idx = Array.from({ length: n }, (_, i) => Math.round((i * (dates.length - 1)) / (n - 1)))
  const long = dates.length > 1 && +dates.at(-1)!.slice(0, 4) - +dates[0].slice(0, 4) >= 2
  return [...new Set(idx)].map((i) => ({ i, text: long ? `${dates[i].slice(5, 7)}/${dates[i].slice(0, 4)}` : f.day(dates[i]).slice(0, 6) }))
}

function path(vals: Num[], x: (i: number) => number, y: (v: number) => number) {
  let d = ''
  let pen = false
  vals.forEach((v, i) => {
    if (v == null) pen = false
    else {
      d += `${pen ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`
      pen = true
    }
  })
  return d
}

export interface Serie { name: string; color: string; values: Num[]; dashed?: boolean }
const Legend = ({ items }: { items: { name: string; color: string; dashed?: boolean }[] }) => (
  <ul className="legend">{items.map((s) => <li key={s.name}><svg width="18" height="8" aria-hidden="true"><line x1="1" x2="17" y1="4" y2="4" stroke={s.color} strokeWidth="2" strokeLinecap="round" strokeDasharray={s.dashed ? '4 3' : undefined} /></svg>{s.name}</li>)}</ul>
)

export function Figure({ children, table }: { children: ReactNode; table: { head: string[]; rows: (string | number)[][] } }) {
  const [t, setT] = useState(false)
  return (
    <figure>
      {t ? (
        <div className="scroll tall" tabIndex={0}><table><thead><tr>{table.head.map((h, i) => <th key={h} className={i ? 'r' : ''}>{h}</th>)}</tr></thead>
          <tbody>{table.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className={j ? 'r num' : ''}>{c}</td>)}</tr>)}</tbody></table></div>
      ) : children}
      <button className="link small" aria-pressed={t} onClick={() => setT(!t)}>{t ? 'Als Diagramm anzeigen' : 'Als Tabelle anzeigen'}</button>
    </figure>
  )
}

function useHover(n: number, x0: number, inner: number) {
  const [i, setI] = useState<number | null>(null)
  return {
    i: i != null && i < n ? i : null,
    on: {
      onPointerMove: (e: PointerEvent<SVGSVGElement>) => {
        const px = e.clientX - e.currentTarget.getBoundingClientRect().left - x0
        setI(Math.max(0, Math.min(n - 1, Math.round((px / inner) * (n - 1)))))
      },
      onPointerLeave: () => setI(null),
    },
  }
}
const Tip = ({ x, w, children }: { x: number; w: number; children: ReactNode }) => (
  <div className="tip" style={x > w / 2 ? { right: w - x + 12 } : { left: x + 12 }}>{children}</div>
)

export function LineChart({ dates, series, fmt, refLine, height = 240 }: { dates: string[]; series: Serie[]; fmt: (v: Num) => string; refLine?: { value: number; label: string }; height?: number }) {
  const [box, w] = useWidth()
  const M = { t: 12, r: 8, b: 24, l: 64 }
  const inner = Math.max(1, w - M.l - M.r)
  const h = useHover(dates.length, M.l, inner)
  if (dates.length < 2) return <Empty>Noch zu wenige Werte für ein Diagramm.</Empty>
  const all = [...series.flatMap((s) => s.values), refLine?.value].filter((v): v is number => v != null)
  let [lo, hi] = [Math.min(...all), Math.max(...all)]
  const pad = (hi - lo || Math.abs(hi) * 0.02 || 1) * 0.08
  ;[lo, hi] = [lo - pad, hi + pad]
  const x = (i: number) => M.l + (i / (dates.length - 1)) * inner
  const y = (v: number) => M.t + (1 - (v - lo) / (hi - lo)) * (height - M.t - M.b)
  const ty = ticks(lo, hi, 4)
  const dec = decimals(ty)
  return (
    <Figure table={{ head: ['Datum', ...series.map((s) => s.name)], rows: dates.map((d, i) => [f.day(d), ...series.map((s) => fmt(s.values[i]))]).reverse() }}>
      {series.length > 1 && <Legend items={series} />}
      <div className="chart" ref={box} style={{ height }}>
        {w > 0 && (
          <svg width={w} height={height} role="img" aria-label={`Verlauf: ${series.map((s) => s.name).join(', ')}`} {...h.on}>
            {ty.map((v) => <g key={v}><line className="grid" x1={M.l} x2={w - M.r} y1={y(v)} y2={y(v)} /><text x={M.l - 8} y={y(v) + 4} textAnchor="end">{f.num(v, dec)}</text></g>)}
            {dateTicks(dates, inner).map((t, k, a) => <text key={t.i} x={x(t.i)} y={height - 6} textAnchor={k === 0 ? 'start' : k === a.length - 1 ? 'end' : 'middle'}>{t.text}</text>)}
            {refLine && <g><line className="ref" x1={M.l} x2={w - M.r} y1={y(refLine.value)} y2={y(refLine.value)} /><text x={M.l + 6} y={y(refLine.value) - 6} className="halo">{refLine.label}</text></g>}
            {series.map((s) => <path key={s.name} d={path(s.values, x, y)} fill="none" stroke={s.color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" strokeDasharray={s.dashed ? '5 4' : undefined} />)}
            {h.i != null && <g><line className="cross" x1={x(h.i)} x2={x(h.i)} y1={M.t} y2={height - M.b} />{series.map((s) => s.values[h.i!] != null && <circle key={s.name} cx={x(h.i!)} cy={y(s.values[h.i!]!)} r={4.5} fill={s.color} className="dot" />)}</g>}
          </svg>
        )}
        {h.i != null && <Tip x={x(h.i)} w={w}><b>{f.day(dates[h.i])}</b>{series.map((s) => <span key={s.name}><i style={{ background: s.color }} />{s.name}<em>{fmt(s.values[h.i!])}</em></span>)}</Tip>}
      </div>
    </Figure>
  )
}

/** Balken mit Vorzeichen: Blau über, Rot unter null. */
export function Bars({ data, fmt, height = 200, single, name = 'Wert' }: { data: [string, number][]; fmt: (v: Num) => string; height?: number; single?: boolean; name?: string }) {
  const [box, w] = useWidth()
  const [i, setI] = useState<number | null>(null)
  if (!data.length) return <Empty>Noch keine Werte.</Empty>
  const M = { t: 10, r: 4, b: 24, l: 52 }
  const lo = Math.min(0, ...data.map((d) => d[1]))
  const hi = Math.max(0, ...data.map((d) => d[1])) || (lo < 0 ? 0 : 1)
  const step = Math.max(1, w - M.l - M.r) / data.length
  const bw = Math.min(24, Math.max(1.5, step - 2))
  const y = (v: number) => M.t + (1 - (v - lo) / (hi - lo)) * (height - M.t - M.b)
  const ty = ticks(lo, hi, 4)
  const dec = decimals(ty)
  const every = Math.ceil(data.length / Math.max(1, Math.floor((w - M.l) / 62)))
  return (
    <Figure table={{ head: ['Zeitraum', name], rows: data.map(([k, v]) => [k, fmt(v)]) }}>
      <div className="chart" ref={box} style={{ height }}>
        {w > 0 && (
          <svg width={w} height={height} role="img" aria-label={name} onPointerLeave={() => setI(null)}>
            {ty.map((v) => <g key={v}><line className={v === 0 ? 'axis' : 'grid'} x1={M.l} x2={w - M.r} y1={y(v)} y2={y(v)} /><text x={M.l - 8} y={y(v) + 4} textAnchor="end">{f.num(v, dec)}</text></g>)}
            {data.map(([k, v], n) => {
              const cx = M.l + step * (n + 0.5)
              const [a, b] = [y(0), y(v)]
              const r = Math.min(4, bw / 2, Math.abs(a - b))
              const s = v >= 0 ? 1 : -1
              return (
                <g key={k} onPointerEnter={() => setI(n)}>
                  <rect x={cx - step / 2} y={M.t} width={step} height={height - M.t - M.b} fill="transparent" />
                  <path d={`M${cx - bw / 2},${a}V${b + s * r}Q${cx - bw / 2},${b} ${cx - bw / 2 + r},${b}H${cx + bw / 2 - r}Q${cx + bw / 2},${b} ${cx + bw / 2},${b + s * r}V${a}Z`} fill={single || v >= 0 ? 'var(--c1)' : 'var(--c8)'} opacity={i == null || i === n ? 1 : 0.55} />
                  {n % every === 0 && <text x={cx} y={height - 6} textAnchor="middle">{k}</text>}
                </g>
              )
            })}
          </svg>
        )}
        {i != null && data[i] && <Tip x={M.l + step * (i + 0.5)} w={w}><b>{data[i][0]}</b><span>{name}<em>{fmt(data[i][1])}</em></span></Tip>}
      </div>
    </Figure>
  )
}

const EMAS = [['ema20', 'EMA 20', 'var(--c2)'], ['ema50', 'EMA 50', 'var(--c7)'], ['ema200', 'EMA 200', 'var(--c3)']] as const

export function PriceChart({ bars, currency, levels }: { bars: Bar[]; currency: string; levels: { price: number; label: string }[] }) {
  const [box, w] = useWidth()
  const H = 340, RH = 96
  const M = { t: 12, r: 8, b: 24, l: 64 }
  const inner = Math.max(1, w - M.l - M.r)
  const h = useHover(bars.length, M.l, inner)
  const dates = useMemo(() => bars.map((b) => b.t), [bars])
  if (bars.length < 2) return <Empty>Keine Kursdaten geladen.</Empty>
  const flat = bars.every((b) => b.h === b.l) // Referenzkurse haben nur einen Wert je Tag
  const vals = bars.flatMap((b) => [b.h, b.l, b.ema20, b.ema50, b.ema200]).filter((v): v is number => v != null)
  let [lo, hi] = [Math.min(...vals), Math.max(...vals)]
  const pad = (hi - lo) * 0.05 || 1
  ;[lo, hi] = [lo - pad, hi + pad]
  const x = (i: number) => M.l + (i / (bars.length - 1)) * inner
  const y = (v: number) => M.t + (1 - (v - lo) / (hi - lo)) * (H - M.t - M.b)
  const ry = (v: number) => 8 + (1 - v / 100) * (RH - 16)
  const bw = Math.max(1, Math.min(12, (inner / bars.length) * 0.65))
  const ty = ticks(lo, hi, 5)
  const dec = decimals(ty)
  const b = h.i != null ? bars[h.i] : null
  const items = [...(flat ? [{ name: 'Kurs', color: 'var(--c1)' }] : []), ...EMAS.map(([, name, color]) => ({ name, color }))]
  return (
    <Figure table={{ head: ['Datum', 'Eröffnung', 'Hoch', 'Tief', 'Schluss', 'EMA 20', 'EMA 50', 'EMA 200', 'RSI 14'], rows: bars.map((q) => [f.day(q.t), ...[q.o, q.h, q.l, q.c, q.ema20, q.ema50, q.ema200].map((v) => f.price(v)), f.num(q.rsi, 0)]).reverse() }}>
      <div className="inline spread"><Legend items={items} />{!flat && <span className="muted small">Kerze blau: Schluss über Eröffnung. Rot: darunter.</span>}</div>
      <div className="chart" ref={box} style={{ height: H + RH }}>
        {w > 0 && (
          <svg width={w} height={H + RH} role="img" aria-label="Kursverlauf mit gleitenden Durchschnitten und RSI" {...h.on}>
            {ty.map((v) => <g key={v}><line className="grid" x1={M.l} x2={w - M.r} y1={y(v)} y2={y(v)} /><text x={M.l - 8} y={y(v) + 4} textAnchor="end">{f.num(v, dec)}</text></g>)}
            {levels.filter((l) => l.price > lo && l.price < hi).map((l, i) => <g key={i}><line className="ref" x1={M.l} x2={w - M.r} y1={y(l.price)} y2={y(l.price)} /><text x={M.l + 6} y={y(l.price) - 5} className="halo">{l.label} {f.price(l.price)}</text></g>)}
            {flat ? <path d={path(bars.map((q) => q.c), x, y)} fill="none" stroke="var(--c1)" strokeWidth={2} /> : bars.map((q, i) => (
              <g key={q.t} stroke={q.c >= q.o ? 'var(--c1)' : 'var(--c8)'} fill={q.c >= q.o ? 'var(--c1)' : 'var(--c8)'}>
                <line x1={x(i)} x2={x(i)} y1={y(q.h)} y2={y(q.l)} strokeWidth={1} />
                <rect x={x(i) - bw / 2} width={bw} y={y(Math.max(q.o, q.c))} height={Math.max(1, Math.abs(y(q.o) - y(q.c)))} stroke="none" />
              </g>
            ))}
            {EMAS.map(([k, , c]) => <path key={k} d={path(bars.map((q) => q[k]), x, y)} fill="none" stroke={c} strokeWidth={2} strokeLinejoin="round" />)}
            {dateTicks(dates, inner).map((t, k, a) => <text key={t.i} x={x(t.i)} y={H - 6} textAnchor={k === 0 ? 'start' : k === a.length - 1 ? 'end' : 'middle'}>{t.text}</text>)}
            <g transform={`translate(0 ${H})`}>
              <text x={0} y={14}>RSI 14</text>
              {[30, 70].map((v) => <g key={v}><line className="ref" x1={M.l} x2={w - M.r} y1={ry(v)} y2={ry(v)} /><text x={M.l - 8} y={ry(v) + 4} textAnchor="end">{v}</text></g>)}
              <path d={path(bars.map((q) => q.rsi), x, ry)} fill="none" stroke="var(--ink-2)" strokeWidth={2} strokeLinejoin="round" />
            </g>
            {h.i != null && <line className="cross" x1={x(h.i)} x2={x(h.i)} y1={M.t} y2={H + RH - 8} />}
          </svg>
        )}
        {b && <Tip x={x(h.i!)} w={w}><b>{f.day(b.t)}</b>{(flat ? [['Kurs', b.c]] : [['Eröffnung', b.o], ['Hoch', b.h], ['Tief', b.l], ['Schluss', b.c]]).map(([k, v]) => <span key={k as string}>{k}<em>{f.price(v as number, currency)}</em></span>)}{EMAS.map(([k, n, c]) => <span key={k}><i style={{ background: c }} />{n}<em>{f.price(b[k])}</em></span>)}<span>RSI<em>{f.num(b.rsi, 0)}</em></span></Tip>}
      </div>
    </Figure>
  )
}

