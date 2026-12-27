"""Strategie-Engine: Freigabestatus der Strategien und strenge Signalprüfung."""

from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analysis import indicators as ind
from app.analysis import market
from app.backtest import metrics
from app.backtest.engine import Series, aligned_fx
from app.backtest.validate import validate
from app.core import safety
from app.core.models import BacktestRun, Instrument, OrderTicket, Position, Signal, Strategy
from app.core.notify import notify
from app.core.types import NO_TRADE, StrategyState, Trust
from app.data import service as data
from app.journal import service as journal
from app.news import calendar, earnings
from app.paper import portfolio as pfm
from app.paper.service import proposal_for
from app.risk import engine as risk
from app.risk import limits
from app.risk.costs import CostModel
from app.risk.engine import Check
from app.strategy.library import STRATEGIES, StrategyDef

PAPER_MIN_DAYS, PAPER_MIN_TRADES = 90, 30
MIN_CALIBRATION = 50


def sync(s: Session) -> None:
    """Geänderter Strategiecode verliert automatisch alle Nachweise und wird gesperrt."""
    for d in STRATEGIES.values():
        row = s.scalar(select(Strategy).where(Strategy.key == d.key))
        fp = d.fingerprint()
        if not row:
            s.add(Strategy(key=d.key, fingerprint=fp))
        elif row.fingerprint != fp:
            row.fingerprint, row.params, row.state, row.paper_since = fp, None, StrategyState.GESPERRT, None
            row.state_reason = "Regeln geändert – alle Prüfungen beginnen von vorn."
            journal.log(s, "STRATEGIE", f"{d.key}: Regeln geändert, Strategie gesperrt", {"fingerprint": fp})
    s.flush()


def universe(s: Session, sd: StrategyDef) -> tuple[list[Series], dict]:
    out, skipped, trust = [], {}, {}
    for i in s.scalars(select(Instrument).where(Instrument.active, Instrument.tradable, Instrument.asset_class.in_(sd.universe)).order_by(Instrument.key)):
        df = data.load(s, i.id)
        st = data.status(s, i.id, "1d")
        fx = data.fx_to_eur(s, i.currency)
        if len(df) < 400:
            skipped[i.key] = "zu wenig Historie"
        elif fx is None:
            skipped[i.key] = f"kein Wechselkurs EUR/{i.currency}"
        elif not (st.quality or {}).get("ok") and any("veraltet" not in x for x in (st.quality or {}).get("issues", ["ungeprüft"])):
            skipped[i.key] = "Datenqualität nicht ausreichend"
        elif not (df["volume"].iloc[-250:] > 0).mean() > 0.95:
            skipped[i.key] = "kein durchgängiges Volumen"
        else:
            afx = aligned_fx(fx, df.index)
            first = afx.first_valid_index()
            if first is None:
                skipped[i.key] = "Wechselkurs deckt den Zeitraum nicht ab"
                continue
            out.append(Series(i.key, i.asset_class, i.currency, i.fractional, CostModel.of(i), df.loc[first:], afx.loc[first:]))
            trust[i.key] = data.trust_of(s, i.id)
    return out, {"skipped": skipped, "trust": trust}


def audit(rep: dict) -> list[dict]:
    m = rep.get("meta", {})
    unofficial = [k for k, v in m.get("trust", {}).items() if v == Trust.INOFFIZIELL]
    uses = m.get("holdout_uses", 0)
    row = lambda a, b, c: {"label": a, "status": b, "detail": c}  # noqa: E731
    traded, skipped = rep.get("by_instrument") or {}, sum((rep.get("rejected") or {}).values())
    silent = [k for k in rep.get("instruments", []) if k not in traded]
    since = min((x["entry_ts"] for x in rep.get("trades") or []), default=None)
    return [
        row("Reichweite", "rot" if len(silent) > len(traded) else "gelb" if silent else "gruen",
            (f"Trades nur in {', '.join(sorted(traded))} seit {since[:4]}. " if since else "Keine Trades. ")
            + (f"{len(silent)} Instrumente ohne Trade, {skipped} Einstiege abgelehnt, meist wegen Kosten oder Stückelung bei "
               f"{f'{rep["capital"]:,.0f}'.replace(',', '.')} € Kapital. Für diese Märkte sagt der Test nichts aus." if silent else "Alle Instrumente wurden gehandelt.")),
        row("Kein Look-ahead", "gruen", "Signale nur aus abgeschlossenen Kerzen, Ausführung frühestens zur nächsten Eröffnung; durch Tests abgesichert."),
        row("Stop und Ziel in derselben Kerze", "gruen", "Es zählt immer der ungünstigere Fall (Stop)."),
        row("Kosten, Spread, Slippage", "gelb", "Berücksichtigt, aber als feste Annahme je Instrument, nicht aus historischen Orderbüchern."),
        row("Survivorship-Bias", "rot", "Der Katalog enthält heute erfolgreiche Werte. Ausgeschiedene Unternehmen fehlen, Ergebnisse sind dadurch zu gut."),
        row("Unberührtes Holdout", "gruen" if uses == 0 else "gelb" if uses < 3 else "rot",
            "Holdout zum ersten Mal ausgewertet." if uses == 0 else f"Holdout wurde mit diesen Regeln bereits {uses}-mal ausgewertet und verliert an Beweiskraft."),
        row("Mehrfachtests", "gelb", f"{rep['configs_tested']} Varianten × {rep['strategies_tested']} Strategien geprüft; Signifikanzniveau entsprechend verschärft."),
        row("Datenquelle", "rot" if unofficial else "gruen", f"Inoffizielle Quelle bei: {', '.join(unofficial)}." if unofficial else "Dokumentierte Schnittstellen oder Import."),
        row("Ereignisfilter", "gelb", "Historische Termine werden im Backtest nicht nachgebildet; live und im Paper-Trading sperren sie."),
        row("Handelsstopps, Teilausführungen", "unbekannt", "In Tageskerzen nicht erkennbar."),
        row("Steuern", "unbekannt", "Nicht enthalten."),
    ]


def run_validation(s: Session, key: str) -> BacktestRun:
    sd = STRATEGIES[key]
    row = s.scalar(select(Strategy).where(Strategy.key == key))
    series, meta = universe(s, sd)
    meta["holdout_uses"] = s.scalar(select(func.count()).select_from(BacktestRun).where(
        BacktestRun.strategy_key == key, BacktestRun.fingerprint == sd.fingerprint()))
    rep = validate(sd, series, pfm.paper_capital(s)["paper_start"], limits.current(s), meta)
    rep["audit"] = audit(rep)
    run = BacktestRun(strategy_key=key, fingerprint=sd.fingerprint(), passed=rep["passed"], report=journal.clean(rep))
    s.add(run)
    failed = [h["label"] for h in rep["hurdles"] if h["ok"] is not True]
    if rep["passed"]:
        # Andere Parameter bedeuten eine andere Strategie: die Paper-Phase beginnt neu.
        if row.state == StrategyState.GESPERRT or row.params != rep["params"]:
            row.state, row.paper_since = StrategyState.PAPER, datetime.now(UTC).date()
        row.params = rep["params"]
        row.state_reason = "Alle Backtest-Hürden bestanden. Paper-Phase läuft."
    else:
        row.params, row.state, row.paper_since = rep["params"], StrategyState.GESPERRT, None
        row.state_reason = "Nicht bestanden: " + "; ".join(failed)
    row.updated_at = datetime.now(UTC)
    s.flush()
    journal.log(s, "BACKTEST", f"{sd.name}: {'bestanden' if rep['passed'] else 'nicht bestanden'}",
                {"lauf": run.id, "parameter": rep["params"], "nicht_bestanden": failed})
    return run


def paper_evidence(s: Session, row: Strategy) -> dict:
    ps = [p for p in s.scalars(select(Position).where(Position.venue == "PAPER", Position.strategy_key == row.key,
          Position.fingerprint == row.fingerprint, Position.status == "GESCHLOSSEN")) if row.paper_since and p.created_at.date() >= row.paper_since]
    days = int(np.busday_count(row.paper_since, datetime.now(UTC).date())) if row.paper_since else 0
    wins, losses = sum(p.pnl for p in ps if p.pnl > 0), -sum(p.pnl for p in ps if p.pnl <= 0)
    pf = wins / losses if losses > 0 else None
    r = [p.pnl / p.planned_risk for p in ps]
    checks = [
        {"label": f"Mindestens {PAPER_MIN_DAYS} Handelstage", "ok": days >= PAPER_MIN_DAYS, "detail": f"{days}"},
        {"label": f"Mindestens {PAPER_MIN_TRADES} abgeschlossene Trades", "ok": len(ps) >= PAPER_MIN_TRADES, "detail": f"{len(ps)}"},
        {"label": "Profit Factor ≥ 1,1", "ok": pf is not None and pf >= 1.1, "detail": "–" if pf is None else f"{pf:.2f}".replace(".", ",")},
        {"label": "Positiver Erwartungswert", "ok": bool(r) and float(np.mean(r)) > 0, "detail": "–" if not r else f"{np.mean(r):.3f} R".replace(".", ",")},
    ]
    return {"checks": checks, "passed": row.state != StrategyState.GESPERRT and all(c["ok"] for c in checks)}


def approve_live(s: Session, key: str) -> Strategy:
    row = s.scalar(select(Strategy).where(Strategy.key == key).with_for_update())
    if not row:
        raise ValueError("Unbekannte Strategie.")
    ev = paper_evidence(s, row)
    if not ev["passed"]:
        raise ValueError("Nicht möglich: " + "; ".join(c["label"] for c in ev["checks"] if not c["ok"]) if row.state != "GESPERRT" else "Strategie ist gesperrt.")
    row.state, row.state_reason = StrategyState.LIVE_FAEHIG, "Vom Nutzer nach bestandener Paper-Phase bestätigt."
    journal.log(s, "STRATEGIE", f"{key}: vom Nutzer als live-fähig bestätigt", ev)
    return row


def latest_run(s: Session, key: str) -> BacktestRun | None:
    return s.scalar(select(BacktestRun).where(BacktestRun.strategy_key == key).order_by(BacktestRun.id.desc()).limit(1))


def probability(rep: dict | None) -> dict:
    """Trefferquote nur aus Out-of-Sample-Trades mit Konfidenzintervall, sonst ausdrücklich keine Angabe."""
    c = (rep or {}).get("calibration") or {"wins": 0, "n": 0}
    if c["n"] < MIN_CALIBRATION:
        return {"available": False, "n": c["n"], "text": f"Keine Angabe: nur {c['n']} unabhängige Vergleichsfälle (mindestens {MIN_CALIBRATION})."}
    lo, hi = metrics.wilson(c["wins"], c["n"])
    return {"available": True, "n": c["n"], "rate": c["wins"] / c["n"], "low": lo, "high": hi,
            "text": f"Historische Trefferquote außerhalb der Stichprobe {c['wins'] / c['n'] * 100:.0f} % (95-%-Intervall {lo * 100:.0f}–{hi * 100:.0f} %, n={c['n']}). Keine Zusage für diesen Trade."}


def context_gates(s: Session, inst: Instrument, df: pd.DataFrame, f: pd.DataFrame, row: Strategy, rep: dict | None, today: date, live: bool) -> list[Check]:
    """Alle Fragen, die nicht die Positionsgröße betreffen."""
    g: list[Check] = []
    last, c = f.iloc[-1], df["close"].iloc[-1]
    st = safety.get(s)
    g.append(Check("SICHERHEIT", "System im Normalzustand", st.new_orders_allowed, st.kill_reason if st.kill else "; ".join(st.safe_reasons) or "Kein NOT-AUS, kein sicherer Zustand."))
    q = data.status(s, inst.id, "1d")
    ql = q.quality or {}
    g.append(Check("DATEN", "Datenqualität ausreichend", bool(ql.get("ok")), "; ".join(ql.get("issues", ["ungeprüft"])) or f"{ql.get('bars')} Kerzen, Quelle {inst.active_source}"))
    cc = q.crosscheck_pct
    g.append(Check("GEGENPRUEFUNG", "Kurs durch zweite Quelle bestätigt", None if cc is None else cc <= data.CROSSCHECK_MAX_PCT,
                   "Keine zweite Quelle verfügbar." if cc is None else f"Größte Abweichung {cc:.2f} %".replace(".", ","), essential=live or cc is not None))
    tr = data.trust_of(s, inst.id)
    g.append(Check("QUELLE", "Quelle für Live-Entscheidungen zulässig", tr in (Trust.BROKER, Trust.OFFIZIELL), f"Vertrauensstufe {tr}", essential=live))
    trend = bool(c > last["ema200"] and last["ema50"] > last["ema200"] and last["ema200_slope"] > 0)
    stru = ind.structure(df)
    g.append(Check("TREND", "Trend eindeutig", trend and not stru.startswith("abwärts"), f"Marktstruktur {stru}, Kurs {'über' if c > last['ema200'] else 'unter'} EMA 200"))
    tf = market.timeframes(s, inst, df)
    known = {k: v["trend"] for k, v in tf.items() if v}
    bad = [k for k in ("4h", "1d") if known.get(k) == "abwärts"]
    g.append(Check("ZEITEBENEN", "Zeitebenen stimmen überein", bool(last["weekly_up"] == 1) and known.get("1w") == "aufwärts" and not bad,
                   ", ".join(f"{k}: {v}" for k, v in known.items())))
    ar = last["atr_rank"]
    g.append(Check("VOLATILITAET", "Volatilität geeignet", None if not np.isfinite(ar) else bool(0.05 <= ar <= 0.90), f"ATR-Rang {ar * 100:.0f} % der letzten 12 Monate" if np.isfinite(ar) else "Zu wenig Historie."))
    move = abs(df["close"].diff().iloc[-1]) / last["atr"] if last["atr"] > 0 else np.inf
    g.append(Check("SCHOCK", "Keine ungewöhnliche Kursbewegung", bool(move < 3), f"Letzte Kerze {move:.1f} ATR".replace(".", ",")))
    ev = calendar.check(s, today)
    g.append(Check("EREIGNISSE", "Keine wichtigen Termine in den nächsten 2 Tagen", False if ev["blocking"] else (True if ev["covered"] else None),
                   "; ".join(ev["blocking"]) or ("Keine Notenbanktermine." if ev["covered"] else "Kalender deckt den Zeitraum nicht ab.")))
    g.append(Check("US_DATEN", "US-Konjunkturtermine geprüft", ev["us_data"] or None, "FRED-Kalender aktuell." if ev["us_data"] else "FRED_API_KEY fehlt oder Kalender veraltet.", essential=live))
    if inst.asset_class == "AKTIE":
        ok, why = earnings.check(s, inst, today, live)
        # Ein bekannter naher Termin sperrt immer, ein unbekannter nur echtes Geld.
        g.append(Check("QUARTALSZAHLEN", "Kein Quartalsbericht unmittelbar bevorstehend", ok, why, essential=live or ok is not None))
    ok = row.state == StrategyState.LIVE_FAEHIG or (not live and row.state == StrategyState.PAPER)
    g.append(Check("STRATEGIE", "Strategie hat alle Prüfstufen bestanden", ok, row.state_reason))
    reg = ind.regime(f, df["close"]).iloc[-1]
    hist = ((rep or {}).get("by_regime") or {}).get(reg)
    enough = bool(hist and hist["trades"] >= 15)
    g.append(Check("MARKTPHASE", "Strategie in vergleichbarer Marktphase bewährt", hist["expectancy_r"] > 0 if enough else None,
                   f"{reg}: {hist['trades']} Trades, {hist['expectancy_r']:.2f} R".replace(".", ",") if enough else f"{reg}: zu wenige Vergleichsfälle", essential=live or enough))
    return g


def evaluate(s: Session, inst: Instrument, sd: StrategyDef, row: Strategy, rep: dict | None, now: datetime) -> Signal | None:
    df = data.load(s, inst.id)
    if len(df) < 300:
        return None
    f = ind.features(df)
    params = row.params or sd.combos()[0]
    if not bool(sd.entries(df, f, params).fillna(False).iloc[-1]):
        return None
    ts = df.index[-1].to_pydatetime()
    if s.scalar(select(Signal.id).where(Signal.bar_ts == ts, Signal.instrument_id == inst.id, Signal.strategy_key == sd.key)):
        return None
    lim, today = limits.current(s, now), now.date()
    entry, atr = float(df["close"].iloc[-1]), float(f["atr"].iloc[-1])
    stop = entry - params["stop_atr"] * atr
    target = entry + params["rr"] * (entry - stop)
    fx = data.fx_at(data.fx_to_eur(s, inst.currency), ts)
    prop = proposal_for(inst, df, fx, entry, stop, target)
    dec = risk.assess(prop, pfm.risk_portfolio(s, "PAPER", today), lim)
    gates = [*context_gates(s, inst, df, f, row, rep, today, live=False), *dec.checks]
    ok = not any(c.blocks for c in gates)
    blocked = [c for c in gates if c.blocks]
    proposal = {"instrument": inst.key, "name": inst.name, "asset_class": inst.asset_class, "currency": inst.currency, "direction": "LONG",
                "strategy": sd.key, "strategy_name": sd.name, "params": params, "entry": entry, "max_entry": entry + lim.max_entry_drift_atr * atr,
                "stop": stop, "target": target, "atr": atr, "fx": fx, "sizing": dec.sizing.dict() if dec.sizing else None,
                "thesis": sd.thesis, "counter": counterarguments(sd, df, f, inst) + earnings.warnings(s, inst, today), "probability": probability(rep)}
    sig = Signal(created_at=now, bar_ts=ts, instrument_id=inst.id, strategy_key=sd.key, accepted=ok, proposal=journal.clean(proposal),
                 gates=journal.clean([vars(c) | {"blocks": c.blocks} for c in gates]),
                 message="Alle Prüfungen bestanden – Paper-Order vorgemerkt." if ok else NO_TRADE, expires_at=now + timedelta(hours=24))
    s.add(sig)
    s.flush()
    journal.log(s, "SIGNAL" if ok else "ABLEHNUNG", f"{inst.key} · {sd.name}: {sig.message}",
                {"signal": sig.id, "gruende": [f"{c.label}: {c.detail}" for c in blocked]})
    if ok:
        s.add(Position(venue="PAPER", status="ORDER", instrument_id=inst.id, strategy_key=sd.key, fingerprint=row.fingerprint, signal_id=sig.id,
                       signal_ts=ts, qty=dec.sizing.qty, planned_entry=entry, max_entry=proposal["max_entry"], stop=stop, target=target,
                       max_bars=params["max_bars"], planned_risk=dec.sizing.planned_risk))
        s.flush()
        notify(s, "INFO", f"Neues Paper-Signal: {inst.key}", f"{sd.name}. Virtuelle Order zur nächsten Eröffnung.")
    return sig


def counterarguments(sd: StrategyDef, df: pd.DataFrame, f: pd.DataFrame, inst: Instrument) -> list[str]:
    out, last = [sd.counter], f.iloc[-1]
    if last["rsi14"] > 70:
        out.append(f"RSI bei {last['rsi14']:.0f}: kurzfristig überkauft.")
    if ind.divergence(df) == "bärisch":
        out.append("Bärische RSI-Divergenz.")
    res = ind.levels(df)["resistance"]
    if res and (res[0]["price"] - df["close"].iloc[-1]) < last["atr"]:
        out.append(f"Widerstand bei {res[0]['price']:.2f} weniger als eine ATR entfernt.".replace(".", ",", 1))
    if np.isfinite(last["worst_gap"]) and last["worst_gap"] > 0.05:
        out.append(f"Größte Kurslücke nach unten in zwei Jahren: {last['worst_gap'] * 100:.1f} %. Der Stop kann deutlich schlechter ausgeführt werden.")
    if inst.currency != "EUR":
        out.append(f"Währungsrisiko: Kurs in {inst.currency}, Konto in EUR.")
    return out


def scan(s: Session, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    rows = {r.key: r for r in s.scalars(select(Strategy))}
    reps = {k: (r.report if (r := latest_run(s, k)) and r.fingerprint == rows[k].fingerprint else None) for k in rows}
    checked, acc, rej = 0, [], []
    for inst in s.scalars(select(Instrument).where(Instrument.active, Instrument.tradable).order_by(Instrument.key)):
        for sd in STRATEGIES.values():
            if inst.asset_class not in sd.universe:
                continue
            checked += 1
            sig = evaluate(s, inst, sd, rows[sd.key], reps[sd.key], now)
            if sig:
                (acc if sig.accepted else rej).append(sig.id)
                if sig.accepted and safety.get(s).live_allowed and rows[sd.key].state == StrategyState.LIVE_FAEHIG:
                    from app.orders.service import create_ticket

                    create_ticket(s, sig, now)
    if not acc and not rej:
        journal.log(s, "SIGNAL", f"Kein Muster in {checked} Prüfungen. {NO_TRADE}", {"geprueft": checked})
    return {"checked": checked, "accepted": acc, "rejected": rej}


def min_capital(inst: Instrument, atr_pct: float, fx: float | None, lim: limits.RiskLimits, stop_atr: float = 2.5) -> float | None:
    """Kapital, ab dem die Kosten den erlaubten Anteil am Risiko nicht mehr überschreiten (Näherung per Suche)."""
    if fx is None or not np.isfinite(atr_pct) or atr_pct <= 0:
        return None
    c, stop = CostModel.of(inst), 100 * (1 - stop_atr * atr_pct)
    if stop <= 0:
        return None
    for cap in (1e3 * 1.1**i for i in range(90)):
        p = risk.Proposal(inst.key, inst.asset_class, inst.currency, "LONG", 100, stop, 300, 1.0, c, True, None, None)
        z = risk.size_position(p, risk.Portfolio(cap, cap, cap, cap, cap), lim)
        if z and z.qty > 0 and z.costs / z.planned_risk <= lim.max_cost_share:
            return float(cap)
    return None


def open_tickets(s: Session) -> list[OrderTicket]:
    return list(s.scalars(select(OrderTicket).order_by(OrderTicket.id.desc()).limit(50)))
