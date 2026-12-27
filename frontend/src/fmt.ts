import type { Num } from './types'

const TZ = 'Europe/Berlin'
const nf = (n: number, min = n) => new Intl.NumberFormat('de-DE', { minimumFractionDigits: min, maximumFractionDigits: n })
export const DASH = '–'

export const num = (x: Num, n = 2, min = n) => (x == null || !isFinite(x) ? DASH : nf(n, min).format(x).replace(/^-(?=[0,.]*$)/, '').replace('-', '−'))
export const eur = (x: Num, n = 2) => (x == null ? DASH : num(x, n) + ' €')
export const pct = (x: Num, n = 2) => (x == null ? DASH : num(x, n) + ' %')
export const signed = (x: Num, n = 2, unit = ' %') => (x == null ? DASH : (x > 0 ? '+' : '') + num(x, n) + unit)
export const ratio = (x: Num) => (x == null ? DASH : pct(x * 100, 0))
/** Kurse brauchen je nach Größenordnung unterschiedlich viele Nachkommastellen. */
export const price = (x: Num, cur?: string) =>
  x == null ? DASH : num(x, Math.abs(x) >= 1000 ? 0 : Math.abs(x) >= 10 ? 2 : 4) + (cur ? ` ${cur === 'EUR' ? '€' : cur === 'USD' ? '$' : cur}` : '')
/** Große Beträge in Mio., Mrd. oder Bio. */
export const big = (x: Num, cur: string) => {
  if (x == null) return DASH
  const [n, u] = Math.abs(x) >= 1e12 ? [1e12, 'Bio.'] : Math.abs(x) >= 1e9 ? [1e9, 'Mrd.'] : [1e6, 'Mio.']
  return `${num(x / n, Math.abs(x / n) >= 100 ? 0 : 1)} ${u} ${cur === 'EUR' ? '€' : cur === 'USD' ? '$' : cur}`
}
export const qty = (x: Num) => num(x, 6, 0)

const d = (o: Intl.DateTimeFormatOptions) => (s: string | null | undefined) => (s ? new Intl.DateTimeFormat('de-DE', { timeZone: TZ, ...o }).format(new Date(s)) : DASH)
export const dateTime = d({ day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' })
export const time = d({ hour: '2-digit', minute: '2-digit' })
export const weekday = d({ weekday: 'short', day: '2-digit', month: '2-digit' })
/** Reine Datumsangaben (Tageskerzen) nicht über Zeitzonen verschieben. */
export const day = (s: string | null | undefined) => (s ? s.slice(0, 10).split('-').reverse().join('.') : DASH)

export function ago(s: string | null | undefined) {
  if (!s) return DASH
  const m = Math.round((Date.now() - new Date(s).getTime()) / 60000)
  return m < 1 ? 'gerade eben' : m < 60 ? `vor ${m} Min.` : m < 1440 ? `vor ${Math.round(m / 60)} Std.` : `vor ${Math.round(m / 1440)} Tagen`
}

export const CLASS: Record<string, string> = {
  AKTIE: 'Aktien', ETF: 'ETFs', KRYPTO: 'Krypto', FOREX: 'Devisen', INDEX: 'Indizes', EDELMETALL: 'Edelmetalle', ROHSTOFF: 'Rohstoffe', FONDS: 'Fonds',
}
export const STATE: Record<string, string> = { GESPERRT: 'Gesperrt', PAPER: 'Paper-Phase', LIVE_FAEHIG: 'Live-fähig' }
export const STATUS: Record<string, string> = {
  ORDER: 'Order vorgemerkt', OFFEN: 'Offen', GESCHLOSSEN: 'Geschlossen', VERFALLEN: 'Verfallen', ABGELEHNT: 'Abgelehnt', GESENDET: 'Übermittelt',
  WIRD_GESENDET: 'Wird übermittelt', UNKLAR: 'Unklar',
}
export const LIMIT: Record<string, [string, string]> = {
  risk_per_trade_pct: ['Risiko pro Trade', '%'], daily_loss_pct: ['Verlustlimit pro Tag', '%'], weekly_loss_pct: ['Verlustlimit pro Woche', '%'],
  monthly_loss_pct: ['Verlustlimit pro Monat', '%'], open_risk_pct: ['Gesamtes offenes Risiko', '%'], max_position_pct: ['Größte Einzelposition', '%'],
  max_class_pct: ['Größter Anteil einer Anlageklasse', '%'], max_fx_pct: ['Größter Fremdwährungsanteil', '%'], max_correlation: ['Höchste Korrelation zu Bestand', ''],
  min_reward_risk: ['Kleinstes Chance-Risiko-Verhältnis', ''], max_cost_share: ['Kosten höchstens als Anteil am Risiko', ''], max_spread_bps: ['Größter Spread', 'bp'],
  max_adv_pct: ['Höchstens vom Tagesumsatz', '%'], max_gap_loss_pct: ['Verlust bei größter historischer Kurslücke', '%'], max_entry_drift_atr: ['Kursabweichung beim Einstieg', 'ATR'],
}
