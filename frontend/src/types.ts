export type Num = number | null | undefined
export type Tone = 'good' | 'warning' | 'critical' | 'neutral'

export interface Safety {
  mode: 'A' | 'B'
  kill: boolean
  kill_reason: string | null
  kill_at: string | null
  safe_reasons: string[]
  server_allows_live: boolean
  monitor: { at?: string }
}
export interface Gate { code: string; label: string; ok: boolean | null; detail: string; essential: boolean; blocks: boolean }
export interface Sizing { qty: number; notional: number; planned_risk: number; costs: number; reward: number; reward_risk: number; gap_loss: Num; capped_by: string | null }
export interface Proposal {
  instrument: string; name: string; asset_class: string; currency: string; strategy: string; strategy_name: string
  entry: number; max_entry: number; stop: number; target: number; sizing: Sizing | null; thesis: string; counter: string[]
  probability: { available: boolean; text: string }
}
export interface Signal {
  id: number; created_at: string; bar_ts: string; instrument: string; name: string; asset_class: string; strategy_name: string
  accepted: boolean; message: string; proposal: Proposal; gates: Gate[]; expires_at: string
}
export interface Position {
  id: number; venue: string; status: string; strategy_key: string; instrument: string; currency: string; qty: number
  planned_entry: number; stop: number; target: number; entry_ts: string | null; entry_price: Num; exit_ts: string | null; exit_price: Num
  exit_reason: string | null; planned_risk: number; costs: number; pnl: Num; bars_held: number; max_bars: number; open_pnl?: number; last?: number
}
export interface Perf { day: Num; week: Num; month: Num; total: Num }
export interface MarketSlim {
  key: string; name: string; asset_class: string; currency: string; available: boolean; close?: number; change?: Record<string, Num>; regime?: string | null; ts?: string; ok: boolean
}
export interface NewsItem {
  id: number; source: string; primary: boolean; title: string; summary: string; url: string; published_at: string
  ki: { summary: string; relevanz: string; stimmung: string } | null
}
export interface EventItem { day: string; name: string; region: string; source: string; instrument: string | null }
export interface LossState { loss_pct: Num; limit_pct: number; locked: boolean }
export interface BrokerInfo { name: string; enabled: boolean; connected: boolean; detail: string; account: string | null; is_paper: boolean | null; can_trade: boolean }
export interface Dashboard {
  paper: { equity: number; cash: number; start: number; performance: Perf; positions: Position[] }
  live: { equity: number; cash: number; currency: string; is_paper: boolean; performance: Perf; error?: string } | null
  markets: MarketSlim[]; markets_at: string | null; news: NewsItem[]; accepted: Signal[]; rejected: Signal[]
  ai: { rules: string; language_model: string | null; strategies: { key: string; name: string; state: string; reason: string }[]; last_cycle?: string }
  risk: { states: Record<string, LossState>; open_risk_pct: number; open_risk_limit: number; locks: Record<string, string> }
  safety: Safety; broker: BrokerInfo; events: EventItem[]
}
export interface Trend { trend: string; rsi: Num; close: Num; ts: string }
export interface Level { price: number; touches: number }
export interface Market extends Omit<MarketSlim, 'ok'> {
  tradable: boolean; source: string | null; quality: { ok: boolean; issues: string[]; warnings?: string[]; bars: number }; error: string | null; crosscheck_pct: Num
  drawdown_1y?: Num; ema?: Record<string, Num>; rsi?: Num; macd?: Record<string, Num>; atr_pct?: Num; atr_rank?: Num; volatility?: Num
  bollinger?: Record<string, Num>; vwap20?: Num; volume_ratio?: Num; levels?: { support: Level[]; resistance: Level[] }
  fibonacci?: { direction: string; high: number; low: number; levels: Record<string, number> } | null; structure?: string; divergence?: string | null
  momentum_63d?: Num; breakout_55d?: boolean | null; timeframes?: Record<string, Trend | null>; min_capital?: Num
}
export interface Bar { t: string; o: number; h: number; l: number; c: number; v: Num; ema20: Num; ema50: Num; ema200: Num; rsi: Num }
export interface Earnings {
  check: { ok: boolean | null; text: string }; live: { ok: boolean | null; text: string }
  next: { id: number; day: string; status: string; source: string; url: string | null; margin: number }[]
  confirmed: { id: number; day: string; url: string }[]
  past: { day: string; url: string | null; move_pct: Num }[]
  official: boolean; error: string | null
}
export type Fundamentals = { available: false; reason: string } | {
  available: true; source: string; fetched_at: string; outdated: boolean; currency: string; period_end: string; filed: string; annual: boolean; notes: string[]
  revenue: Num; revenue_growth_pct: Num; net_income: Num; net_income_before: Num; eps: Num; dividends_per_share: Num; operating_margin_pct: Num; net_margin_pct: Num
  free_cash_flow: Num; equity_ratio_pct: Num; pe: Num; market_cap: Num; dividend_yield_pct: Num
  periods: { end: string; revenue: Num; net_income: Num }[]
}
export interface MarketDetail { analysis: Market; bars: Bar[]; forecast: { regime: string; prob: number; base: number; n: number } | null; earnings?: Earnings; fundamentals?: Fundamentals }
export interface Summary {
  trades: number; win_rate: Num; loss_rate: Num; win_rate_ci: [number, number] | null; profit_factor: Num; expectancy_r: Num; avg_win: Num; avg_loss: Num
  payoff: Num; worst_r: Num; loss_streak: number; pnl: number; costs: number; r_hist: number[] | null; return_pct?: Num; max_drawdown_pct?: Num; cagr_pct?: Num
}
export type Groups = Record<string, { trades: number; win_rate: Num; profit_factor: Num; expectancy_r: Num; pnl: number }>
export interface VenueStats {
  summary: Summary; by_class: Groups; by_strategy: Groups; months: Record<string, number>; years: Record<string, number>; equity: [string, number][]; positions: Position[]
}
export interface Report {
  passed: boolean; params: Record<string, number> | null; hurdles: { label: string; ok: boolean | null; detail: string }[]
  audit: { label: string; status: string; detail: string }[]; configs_tested: number; instruments: string[]; meta: { skipped?: Record<string, string> }
  period?: { from: string; holdout_from: string; to: string }
  walk_forward?: Summary & { lower_bound_r: Num; windows: { from: string; to: string; trades: number; expectancy_r: Num; return_pct: number }[] }
  holdout?: Summary; full?: Summary & { exposure: number }; benchmark?: { name: string; full: { return_pct: number; max_drawdown_pct: number } | null; holdout: { return_pct: number; max_drawdown_pct: number } | null }
  by_class?: Groups; by_regime?: Groups; by_instrument?: Groups; by_exit?: Groups; years?: Record<string, number>; months?: Record<string, number>
  rejected?: Record<string, number>; equity?: [string, number][]
}
export interface Strategy {
  key: string; name: string; thesis: string; counter: string; state: string; reason: string; params: Record<string, number> | null; paper_since: string | null
  paper: { checks: { label: string; ok: boolean; detail: string }[]; passed: boolean }; runs: number
  run: { id: number; created_at: string; passed: boolean; stale: boolean; report: Report } | null
}
export interface Ticket {
  id: number; created_at: string; status: string; expires_at: string; recheck: Gate[]; broker: string; broker_is_paper: boolean | null; releasable: boolean
  data: Proposal & { checked_at?: string; error?: string; live: {
    account?: { is_paper: boolean; equity: number; cash: number }; quote?: { bid: number; ask: number; ts: string; spread_bps: number }
    sizing?: Sizing | null; limit?: number; preview?: { commission: Num; commission_currency: string; warning: string | null } } }
}
export interface Limits {
  limits: Record<string, number>; hard: Record<string, [number, number]>; pending: Record<string, { value: number; effective_at: string }>
  states: Record<string, LossState>; locks: Record<string, string>; open_risk_pct: number; capital: { paper_start: number }
}
