"""Orderverwaltung für Modus B.

Eine Order entsteht ausschließlich aus einem Klick auf „TRADE PRÜFEN UND FREIGEBEN“. Kein Zeitplan, keine KI und kein
Hintergrunddienst ruft approve() auf. Vor der Übermittlung wird alles mit aktuellen Brokerdaten neu geprüft.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis import indicators as ind
from app.brokers.base import BrokerError, BrokerUnclear, OpenOrder
from app.brokers.manager import broker
from app.core import safety
from app.core.config import get_settings
from app.core.db import session_scope
from app.core.models import Instrument, OrderTicket, Position, Signal, Strategy
from app.core.notify import notify
from app.core.types import NO_TRADE
from app.data import service as data
from app.journal import service as journal
from app.paper import portfolio as pfm
from app.paper.service import proposal_for
from app.risk import engine as risk
from app.risk import limits
from app.risk.costs import CostModel
from app.risk.engine import Check

TICKET_HOURS, QUOTE_MAX_AGE, MAX_LAST_DEVIATION = 18, 20, 0.05


def _live_checks(s: Session, inst: Instrument, sig: Signal, now: datetime, qty: float | None, exclude_ticket: int | None = None) -> tuple[list[Check], dict]:
    from app.strategy.service import context_gates, latest_run

    ch, info, p = [], {}, sig.proposal
    st = safety.get(s)
    ch.append(Check("MODUS", "Modus B aktiv, kein NOT-AUS", st.live_allowed, f"Modus {st.mode.value}"))
    if not inst.broker_contract:
        ch.append(Check("KONTRAKT", "Beim Broker handelbar", False, "Für dieses Instrument ist kein Broker-Kontrakt hinterlegt."))
        return ch, info
    try:
        acc, holds, orders = broker.account(), broker.holdings(), broker.open_orders()
        ch.append(Check("KONTO", "Kontozustand eindeutig", acc.currency == "EUR" and acc.cash >= 0,
                        f"{'Paper-Konto' if acc.is_paper else 'Echtgeldkonto'}, Kontowährung {acc.currency}" + ("" if acc.cash >= 0 else ", negativer Barbestand")))
        info["account"] = {"is_paper": acc.is_paper, "equity": acc.equity, "cash": acc.cash}
        if not acc.is_paper:
            proven = s.scalar(select(OrderTicket.id).where(OrderTicket.status == "GESENDET", OrderTicket.broker_is_paper,
                              OrderTicket.position_id.in_(select(Position.id).where(Position.status == "GESCHLOSSEN"))).limit(1))
            ch.append(Check("PAPER_ERPROBT", "Orderweg im Broker-Paper-Konto vollständig erprobt", proven is not None,
                            "Erprobt." if proven else "Mindestens ein Trade muss zuerst im Paper-Konto des Brokers eröffnet und geschlossen worden sein."))
        sym = inst.broker_contract["symbol"]
        dup = [h for h in holds if h.symbol == sym and h.qty] or [o for o in orders if o.symbol == sym]
        ch.append(Check("BESTAND", "Keine bestehende Position oder Order beim Broker", not dup, "Vorhanden – kein Nachkauf." if dup else "Keine."))
        known = {x.broker_contract["symbol"] for x in (s.get(Instrument, q.instrument_id) for q in pfm.open_positions(s, "LIVE")) if x.broker_contract}
        foreign = sorted({h.symbol for h in holds if h.qty and h.symbol not in known})
        short = [h.symbol for h in holds if h.qty < 0]
        ch.append(Check("ABGLEICH", "Bestand stimmt mit der Plattform überein", not foreign and not short,
                        f"Unbekannte Positionen: {', '.join(foreign)}. Deren Risiko ist nicht berechenbar." if foreign else "Stimmt überein."))
        q = broker.quote(inst.broker_contract)
    except BrokerError as e:
        ch.append(Check("BROKER", "Aktuelle Brokerdaten", None, str(e)))
        return ch, info
    age = (now - q.ts).total_seconds()
    ch.append(Check("KURS", "Echtzeitkurs aktuell", not q.delayed and -5 <= age <= QUOTE_MAX_AGE, f"{age:.0f} Sekunden alt" + (", verzögert" if q.delayed else "")))
    df = data.load(s, inst.id)
    dev = abs(q.mid / df["close"].iloc[-1] - 1)
    ch.append(Check("PLAUSIBEL", "Kurs plausibel zum letzten Tagesschluss", bool(dev <= MAX_LAST_DEVIATION), f"Abweichung {dev * 100:.2f} %".replace(".", ",")))
    ch.append(Check("EINSTIEG", "Einstiegspreis noch aktuell", p["stop"] < q.ask <= p["max_entry"],
                    f"Briefkurs {q.ask:g}, zulässig bis {p['max_entry']:.4g}, Stop {p['stop']:.4g}"))
    fresh = df.index[-1].to_pydatetime() == sig.bar_ts
    ch.append(Check("SIGNAL", "Signal stammt von der letzten Tageskerze", fresh, "Aktuell." if fresh else "Inzwischen liegt eine neuere Kerze vor."))
    strat = s.scalar(select(Strategy).where(Strategy.key == sig.strategy_key))
    run = latest_run(s, sig.strategy_key)
    ch += context_gates(s, inst, df, ind.features(df), strat, run.report if run else None, now.date(), live=True)

    pf = pfm.risk_portfolio(s, "LIVE", now.date(), equity=acc.equity, cash=acc.cash)
    pfm.update_locks(s, "LIVE", pf, limits.current(s, now), now.date())
    base = CostModel.of(inst)
    costs = CostModel(max(q.spread_bps, 0.1), base.fee_bps, base.fee_min)
    fx = data.fx_at(data.fx_to_eur(s, inst.currency), now)
    dec = risk.assess(proposal_for(inst, df, fx, q.mid, p["stop"], p["target"], costs), pf, limits.current(s, now), fixed_qty=qty)
    ch += dec.checks
    info |= {"quote": {"bid": q.bid, "ask": q.ask, "ts": q.ts.isoformat(), "spread_bps": q.spread_bps},
             "sizing": dec.sizing.dict() if dec.sizing else None, "limit": round(min(q.ask * 1.0005, p["max_entry"]), 4)}
    if dec.sizing and dec.sizing.qty > 0:
        try:
            info["preview"] = broker.preview(inst.broker_contract, qty or dec.sizing.qty, info["limit"])
            com = info["preview"]["commission"]
            est = costs.fee(dec.sizing.notional)
            ok = None if com is None else info["preview"]["commission_currency"] in ("EUR", inst.currency) and com * (fx if info["preview"]["commission_currency"] != "EUR" else 1) <= est * 1.5
            ch.append(Check("GEBUEHR", "Gebühr laut Broker im erwarteten Rahmen", ok, f"Broker: {com} {info['preview']['commission_currency']}, kalkuliert {est:.2f} EUR"))
        except BrokerError as e:
            ch.append(Check("VORPRUEFUNG", "Vorprüfung durch den Broker", False, str(e)))
    return ch, info


def _dump(ch: list[Check]) -> list[dict]:
    return journal.clean([vars(c) | {"blocks": c.blocks} for c in ch])


def create_ticket(s: Session, sig: Signal, now: datetime | None = None) -> OrderTicket | None:
    now = now or datetime.now(UTC)
    if s.scalar(select(OrderTicket.id).where(OrderTicket.signal_id == sig.id)):
        return None
    inst = s.get(Instrument, sig.instrument_id)
    ch, info = _live_checks(s, inst, sig, now, None)
    # Kurse gelten nur zum Freigabezeitpunkt; außerhalb der Handelszeit fehlt der Echtzeitkurs regelmäßig.
    timing = {"BROKER", "KURS", "EINSTIEG"}
    hard = [c for c in ch if c.blocks and c.code not in timing]
    t = OrderTicket(signal_id=sig.id, status="OFFEN" if not hard else "ABGELEHNT", recheck=_dump(ch), expires_at=now + timedelta(hours=TICKET_HOURS),
                    data=journal.clean(sig.proposal | {"live": info}), broker=broker.name)
    s.add(t)
    s.flush()
    journal.log(s, "ORDER", f"Entscheidungsvorlage {inst.key}: {t.status}", {"ticket": t.id, "gruende": [f"{c.label}: {c.detail}" for c in hard]})
    if not hard:
        notify(s, "INFO", f"Trade-Vorschlag {inst.key}", "Eine Entscheidungsvorlage wartet auf Ihre Prüfung. Ohne Ihre Freigabe passiert nichts.")
    return t


def recheck(s: Session, ticket_id: int, now: datetime | None = None) -> OrderTicket:
    now = now or datetime.now(UTC)
    t = s.get(OrderTicket, ticket_id, with_for_update=True)
    if not t:
        raise ValueError("Vorlage nicht gefunden.")
    if t.status == "OFFEN":
        if now >= t.expires_at:
            t.status = "VERFALLEN"
        else:
            sig = s.get(Signal, t.signal_id)
            ch, info = _live_checks(s, s.get(Instrument, sig.instrument_id), sig, now, None)
            t.recheck, t.data = _dump(ch), journal.clean(t.data | {"live": info, "checked_at": now})
    return t


def releasable(t: OrderTicket, now: datetime | None = None) -> bool:
    now = now or datetime.now(UTC)
    at = t.data.get("checked_at")
    return (t.status == "OFFEN" and now < t.expires_at and bool(t.recheck) and not any(c["blocks"] for c in t.recheck)
            and bool(at) and now - datetime.fromisoformat(at) < timedelta(minutes=5))


def approve(ticket_id: int, now: datetime | None = None) -> OrderTicket:
    """Nur vom API-Endpunkt nach Nutzerklick aufgerufen. Arbeitet in getrennten Transaktionen, damit ein Absturz
    zwischen Senden und Bestätigen als „WIRD_GESENDET“ sichtbar bleibt und niemals doppelt gesendet wird."""
    now = now or datetime.now(UTC)
    with session_scope() as s:
        t = s.get(OrderTicket, ticket_id, with_for_update=True)
        if not t:
            raise ValueError("Vorlage nicht gefunden.")
        if not releasable(t, now):
            raise ValueError("Nicht freigabefähig: Bitte zuerst neu prüfen.")
        shown = t.data["live"]["sizing"]["qty"]
        sig = s.get(Signal, t.signal_id)
        inst = s.get(Instrument, sig.instrument_id)
        ch, info = _live_checks(s, inst, sig, now, shown)
        t.recheck, t.data = _dump(ch), journal.clean(t.data | {"live": info, "checked_at": now})
        blocked = [c for c in ch if c.blocks]
        if blocked:
            t.status = "ABGELEHNT"
            journal.log(s, "ORDER", f"Freigabe {inst.key} abgelehnt. {NO_TRADE}", {"ticket": t.id, "gruende": [f"{c.label}: {c.detail}" for c in blocked]})
            return t
        t.status, t.broker_is_paper = "WIRD_GESENDET", info["account"]["is_paper"]
        args = (inst.broker_contract, info["sizing"]["qty"], info["limit"], sig.proposal["target"], sig.proposal["stop"], f"CPT-{t.id}")
        journal.log(s, "ORDER", f"Freigabe durch Nutzer: {inst.key}", {"ticket": t.id, "menge": args[1], "limit": args[2], "stop": args[4], "ziel": args[3],
                    "konto": "PAPER" if t.broker_is_paper else "ECHTGELD"})

    placed, err, unclear = None, None, False
    with session_scope() as s:
        # Letzte Schranke: Der Zeilen-Lock hält einen gleichzeitig gedrückten NOT-AUS zurück, bis die Order draußen oder verworfen ist.
        if not safety.get(s, lock=True).live_allowed or not get_settings().allow_live_mode:
            err = "NOT-AUS oder Moduswechsel während der Freigabe."
        else:
            try:
                placed = broker.place_bracket(*args)
            except BrokerUnclear as e:
                err, unclear = str(e), True
            except BrokerError as e:
                err = str(e)
            except Exception as e:  # noqa: BLE001 – unbekannter Fehler beim Senden heißt: Zustand unklar
                err, unclear = f"{type(e).__name__}", True

    with session_scope() as s:
        t = s.get(OrderTicket, ticket_id, with_for_update=True)
        sig = s.get(Signal, t.signal_id)
        if placed:
            z = t.data["live"]["sizing"]
            pos = Position(venue="LIVE", status="ORDER", instrument_id=sig.instrument_id, strategy_key=sig.strategy_key,
                           fingerprint=s.scalar(select(Strategy.fingerprint).where(Strategy.key == sig.strategy_key)), signal_id=sig.id, signal_ts=sig.bar_ts,
                           qty=z["qty"], planned_entry=args[2], max_entry=sig.proposal["max_entry"], stop=args[4], target=args[3],
                           max_bars=sig.proposal["params"]["max_bars"], planned_risk=z["planned_risk"])
            s.add(pos)
            s.flush()
            t.status, t.broker_ref, t.position_id = "GESENDET", placed.refs, pos.id
            journal.log(s, "ORDER", f"Order übermittelt: {sig.proposal['instrument']}", {"ticket": t.id, "refs": placed.refs, "status": placed.status})
        elif unclear:
            t.status = "UNKLAR"
            journal.log(s, "FEHLER", "Orderstatus unklar", {"ticket": t.id, "fehler": err})
            safety.activate_kill(s, f"Orderstatus unklar bei Vorlage {t.id}: {err}")
        else:
            t.status = "ABGELEHNT"
            journal.log(s, "ORDER", "Order nicht übermittelt", {"ticket": t.id, "grund": err})
            t.data = t.data | {"error": err}
        return t


def review_pending(s: Session) -> dict:
    """Teil des NOT-AUS: nicht ausgeführte Einstiege stornieren, Stop- und Zielorders bestehender Positionen unbedingt behalten."""
    if not broker.connected():
        return {"checked": False, "detail": "Kein Broker verbunden."}
    cancelled, kept, errors = [], [], []
    try:
        orders: list[OpenOrder] = broker.open_orders()
    except BrokerError as e:
        return {"checked": False, "detail": str(e)}
    for o in orders:
        if o.protective or o.side != "BUY":
            kept.append(o.ref)
            continue
        try:
            broker.cancel(o.ref)
            cancelled.append(o.ref)
        except BrokerError as e:
            errors.append(f"{o.ref}: {e}")
    out = {"checked": True, "cancelled": cancelled, "kept": kept, "errors": errors}
    journal.log(s, "SICHERHEIT", "Offene Brokerorders überprüft", out)
    return out


def sync_live(s: Session, now: datetime | None = None) -> list[str]:
    """Gleicht Live-Positionen mit dem Broker ab. Liefert Unstimmigkeiten, die in den sicheren Zustand führen."""
    now, problems = now or datetime.now(UTC), []
    for t in s.scalars(select(OrderTicket).where(OrderTicket.status == "WIRD_GESENDET")):
        if now - datetime.fromisoformat(t.data["checked_at"]) > timedelta(minutes=2):
            problems.append(f"Vorlage {t.id} hängt beim Senden – bitte in TWS prüfen.")
    live = pfm.open_positions(s, "LIVE")
    if not broker.connected() or not broker.can_trade:
        return problems + (["Broker nicht verbunden, obwohl Live-Positionen offen sind."] if live else [])
    for p in live:
        t = s.scalar(select(OrderTicket).where(OrderTicket.position_id == p.id))
        inst = s.get(Instrument, p.instrument_id)
        fx = data.fx_at(data.fx_to_eur(s, inst.currency), now) or p.entry_fx
        try:
            st = broker.order_state(t.broker_ref)
        except BrokerError as e:
            problems.append(str(e))
            continue
        e = st.get("entry")
        if not e:
            problems.append(f"{inst.key}: Order beim Broker nicht auffindbar.")
            continue
        if p.status == "ORDER" and e["filled"]:
            p.status, p.qty, p.entry_price, p.entry_fx = "OFFEN", e["filled"], e["avg_price"], fx
            p.entry_ts, p.costs = datetime.fromisoformat(e["ts"]), (e["commission"] or 0) * fx
            journal.log(s, "LIVE", f"Kauf ausgeführt: {inst.key}", {"position": p.id, **e})
        elif p.status == "ORDER" and e["status"] in ("Cancelled", "ApiCancelled", "Inactive"):
            p.status, p.exit_reason = "VERFALLEN", "Einstieg nicht ausgeführt"
            journal.log(s, "LIVE", f"Einstieg verfallen: {inst.key}", {"position": p.id})
        elif p.status == "OFFEN" and e["filled"] > p.qty:  # weitere Teilausführung
            p.qty, p.entry_price, p.costs = e["filled"], e["avg_price"], (e["commission"] or 0) * p.entry_fx
        if p.status != "OFFEN":
            continue
        done = next((x for k in ("target", "stop") if (x := st.get(k)) and x["filled"] >= p.qty > 0), None)
        if done:
            fee = (done["commission"] or 0) * fx
            p.pnl = p.qty * done["avg_price"] * fx - fee - p.qty * p.entry_price * p.entry_fx - p.costs
            p.costs += fee
            p.status, p.exit_price, p.exit_fx, p.exit_ts = "GESCHLOSSEN", done["avg_price"], fx, datetime.fromisoformat(done["ts"])
            p.exit_reason = "Ziel" if done is st.get("target") else "Stop"
            journal.log(s, "LIVE", f"Verkauf ausgeführt: {inst.key} ({p.exit_reason})", {"position": p.id, "ergebnis_eur": p.pnl})
        elif not st.get("stop") or st["stop"]["status"] not in ("PreSubmitted", "Submitted"):
            problems.append(f"{inst.key}: Position ohne aktiven Stop beim Broker!")
    try:
        a = broker.account()
        pfm.snapshot(s, "LIVE", now.date(), a.equity, a.cash)
        pfm.update_locks(s, "LIVE", pfm.risk_portfolio(s, "LIVE", now.date(), equity=a.equity, cash=a.cash), limits.current(s, now), now.date())
    except BrokerError as e:
        problems.append(f"Kontozustand unklar: {e}")
    return problems
