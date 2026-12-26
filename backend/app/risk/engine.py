"""Eigenständige Risiko-Engine. Reine Funktionen ohne Datenbank, damit jede Regel einzeln testbar ist.

Grundsatz: Was nicht berechnet werden kann, gilt als nicht bestanden.
"""

import math
from dataclasses import asdict, dataclass, field

import pandas as pd

from app.risk.costs import CostModel
from app.risk.limits import RiskLimits


@dataclass
class Check:
    code: str
    label: str
    ok: bool | None  # None = nicht prüfbar, zählt wie nicht bestanden
    detail: str
    essential: bool = True

    def __post_init__(self) -> None:
        # numpy-Wahrheitswerte sind nicht identisch mit True/False und würden sonst als „nicht prüfbar“ gelten.
        self.ok = None if self.ok is None else bool(self.ok)

    @property
    def blocks(self) -> bool:
        return self.essential and self.ok is not True


@dataclass
class OpenPosition:
    key: str
    asset_class: str
    currency: str
    notional: float  # EUR
    risk: float  # EUR bis zum Stop inkl. Kosten
    returns: pd.Series | None = None


@dataclass
class Portfolio:
    equity: float
    cash: float
    day_start: float | None
    week_start: float | None
    month_start: float | None
    positions: list[OpenPosition] = field(default_factory=list)
    locks: dict[str, str] = field(default_factory=dict)  # bereits ausgelöste Verlustsperren


@dataclass
class Proposal:
    key: str
    asset_class: str
    currency: str
    direction: str
    entry: float
    stop: float
    target: float
    fx: float | None  # EUR je Einheit Handelswährung
    costs: CostModel
    fractional: bool
    turnover: float | None  # mittlerer Tagesumsatz in Handelswährung
    worst_gap: float | None  # größte historische Eröffnungslücke nach unten (Anteil)
    returns: pd.Series | None = None
    leverage: float = 1.0
    product: str = "KASSA"


@dataclass
class Sizing:
    qty: float
    notional: float
    planned_risk: float
    costs: float
    reward: float
    reward_risk: float
    gap_loss: float | None
    capped_by: str | None

    def dict(self) -> dict:
        return asdict(self)


@dataclass
class RiskDecision:
    approved: bool
    sizing: Sizing | None
    checks: list[Check]


def size_position(p: Proposal, pf: Portfolio, lim: RiskLimits) -> Sizing | None:
    """Fixgebühren zuerst vom Risikobudget abziehen, dann abrunden. Nie größer als Budget, Bargeld, Positions- und Umsatzgrenze."""
    if p.fx is None or not all(math.isfinite(x) and x > 0 for x in (p.entry, p.stop, p.target, p.fx, pf.equity)):
        return None
    if not p.stop < p.entry < p.target:
        return None
    c = p.costs
    budget = pf.equity * lim.risk_per_trade_pct / 100
    entry, stop, target = c.buy(p.entry), c.sell_stop(p.stop), c.sell(p.target)
    unit_risk = (entry - stop) * p.fx + (entry + stop) * p.fx * c.fee_bps / 1e4
    left = budget - 2 * c.fee_min
    caps = {
        "Risikobudget": left / unit_risk if left > 0 else 0.0,
        "Positionsgrenze": pf.equity * lim.max_position_pct / 100 / (entry * p.fx),
        "Verfügbares Kapital": max(0.0, pf.cash - c.fee_min) / (entry * p.fx * (1 + c.fee_bps / 1e4)),
    }
    if p.turnover is not None:
        caps["Marktliquidität"] = p.turnover * lim.max_adv_pct / 100 / p.entry
    name = min(caps, key=caps.get)
    qty = caps[name]
    qty = math.floor(qty * 1e6) / 1e6 if p.fractional else float(math.floor(qty))
    if qty <= 0:
        return Sizing(0, 0, 0, 0, 0, 0, None, name)
    n_in, n_stop, n_tgt = (qty * x * p.fx for x in (entry, stop, target))
    risk = n_in - n_stop + c.fee(n_in) + c.fee(n_stop)
    reward = n_tgt - n_in - c.fee(n_in) - c.fee(n_tgt)
    mid_loss = qty * (p.entry - p.stop) * p.fx
    gap = None
    if p.worst_gap is not None:
        # Szenario: Die größte bisherige Lücke öffnet genau am Stop.
        px = c.sell_stop(p.stop * (1 - p.worst_gap)) * qty * p.fx
        gap = n_in - px + c.fee(n_in) + c.fee(px)
    return Sizing(qty, n_in, risk, risk - mid_loss, reward, reward / risk, gap, name if name != "Risikobudget" else None)


def loss_state(pf: Portfolio, lim: RiskLimits) -> dict[str, dict]:
    out = {}
    for k, start, limit in (("tag", pf.day_start, lim.daily_loss_pct), ("woche", pf.week_start, lim.weekly_loss_pct),
                            ("monat", pf.month_start, lim.monthly_loss_pct)):
        loss = None if not start else max(0.0, (start - pf.equity) / start * 100)
        out[k] = {"loss_pct": loss, "limit_pct": limit, "locked": k in pf.locks or (loss is not None and loss >= limit - 1e-9)}
    return out


def correlation(a: pd.Series | None, b: pd.Series | None) -> float | None:
    if a is None or b is None:
        return None
    j = pd.concat([a, b], axis=1, join="inner").dropna().iloc[-120:]
    if len(j) < 60 or j.iloc[:, 0].std() == 0 or j.iloc[:, 1].std() == 0:
        return None
    return float(j.iloc[:, 0].corr(j.iloc[:, 1]))


def _e(x: float) -> str:
    return f"{x:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def _p(x: float, n: int = 2) -> str:
    return f"{x:.{n}f} %".replace(".", ",")


def assess(p: Proposal, pf: Portfolio, lim: RiskLimits, fixed_qty: float | None = None) -> RiskDecision:
    """fixed_qty: Nachprüfung einer bereits vorgeschlagenen Menge; sie darf die neu erlaubte Menge nicht überschreiten."""
    ch: list[Check] = []

    def add(code: str, label: str, ok: bool | None, detail: str) -> None:
        ch.append(Check(code, label, ok, detail))

    add("PRODUKT", "Voll bezahltes Kassaprodukt, long, ohne Hebel",
        p.product == "KASSA" and p.leverage == 1.0 and p.direction == "LONG",
        f"{p.product}, {p.direction}, Hebel {p.leverage:g}")

    names = {"tag": "Tagesverlust", "woche": "Wochenverlust", "monat": "Monatsverlust"}
    states = loss_state(pf, lim)
    for k, v in states.items():
        if v["loss_pct"] is None:
            add(f"LIMIT_{k.upper()}", f"{names[k]}-Limit", None, "Ausgangswert unbekannt – Verlust nicht berechenbar.")
        else:
            add(f"LIMIT_{k.upper()}", f"{names[k]}-Limit", not v["locked"],
                f"{_p(v['loss_pct'])} von {_p(v['limit_pct'])}" + (" – Sperre aktiv" if v["locked"] else ""))

    held = [x for x in pf.positions if x.key == p.key]
    add("KEIN_NACHKAUF", "Kein Nachkauf, keine Vergrößerung", not held,
        "Es besteht bereits eine Position oder Order in diesem Instrument." if held else "Keine bestehende Position.")

    z = size_position(p, pf, lim)
    if z is not None and fixed_qty is not None and z.qty > 0:
        add("MENGE", "Menge weiterhin zulässig", fixed_qty <= z.qty * 1.0000001, f"Vorgeschlagen {fixed_qty:g}, aktuell zulässig {z.qty:g}")
        if fixed_qty < z.qty:
            z = _resize(p, z, fixed_qty)
    if z is None:
        add("BERECHNUNG", "Risikoberechnung vollständig", None,
            "Wechselkurs fehlt." if p.fx is None else "Einstieg, Stop oder Ziel unplausibel.")
        return RiskDecision(False, None, ch)
    if z.qty <= 0:
        add("BERECHNUNG", "Handelbare Positionsgröße", False,
            f"Risikobudget {_e(pf.equity * lim.risk_per_trade_pct / 100)} reicht nach Kosten nicht für die kleinste Einheit (Grenze: {z.capped_by}).")
        return RiskDecision(False, z, ch)
    add("BERECHNUNG", "Risikoberechnung vollständig", True, f"Menge {z.qty:g}, Gegenwert {_e(z.notional)}")

    rp = z.planned_risk / pf.equity * 100
    add("RISIKO_TRADE", "Risiko pro Trade", rp <= lim.risk_per_trade_pct + 1e-9, f"{_e(z.planned_risk)} = {_p(rp, 3)} von {_p(lim.risk_per_trade_pct)}")
    open_risk = sum(x.risk for x in pf.positions)
    tot = (open_risk + z.planned_risk) / pf.equity * 100
    add("RISIKO_GESAMT", "Gesamtes offenes Risiko", tot <= lim.open_risk_pct + 1e-9, f"{_p(tot, 3)} von {_p(lim.open_risk_pct)}")

    # Alle Stops zusammen dürfen kein noch offenes Verlustlimit sprengen.
    room = min((v["limit_pct"] - v["loss_pct"] for v in states.values() if v["loss_pct"] is not None), default=None)
    add("RESTBUDGET", "Passt in verbleibendes Verlustbudget", None if room is None else tot <= room + 1e-9,
        "Nicht berechenbar." if room is None else f"Offenes Risiko {_p(tot, 3)}, verbleibend {_p(max(room, 0), 3)}")

    add("KAPITAL", "Vollständig aus vorhandenem Kapital bezahlt", z.notional <= pf.cash, f"{_e(z.notional)} von {_e(pf.cash)} verfügbar")
    cls = (sum(x.notional for x in pf.positions if x.asset_class == p.asset_class) + z.notional) / pf.equity * 100
    add("KONZENTRATION", "Konzentration je Anlageklasse", cls <= lim.max_class_pct, f"{_p(cls, 1)} von {_p(lim.max_class_pct, 1)}")
    fxp = (sum(x.notional for x in pf.positions if x.currency != "EUR") + (z.notional if p.currency != "EUR" else 0)) / pf.equity * 100
    add("WAEHRUNG", "Fremdwährungsanteil", fxp <= lim.max_fx_pct, f"{_p(fxp, 1)} von {_p(lim.max_fx_pct, 1)}")

    cluster, partners = z.planned_risk, []
    for x in pf.positions:
        r = correlation(p.returns, x.returns)
        if r is None or r >= lim.max_correlation:  # unbekannt wird wie voll korreliert behandelt
            cluster += x.risk
            partners.append(f"{x.key} ({'unbekannt' if r is None else f'{r:.2f}'.replace('.', ',')})")
    cp = cluster / pf.equity * 100
    add("KORRELATION", "Kein Klumpenrisiko durch Korrelation", cp <= lim.risk_per_trade_pct + 1e-9 or not partners,
        f"Gemeinsames Risiko {_p(cp, 3)} mit {', '.join(partners)}" if partners else "Keine hoch korrelierte Position offen.")

    add("SPREAD", "Spread", p.costs.spread_bps <= lim.max_spread_bps, f"{p.costs.spread_bps:g} von {lim.max_spread_bps:g} Basispunkten")
    adv = None if not p.turnover else z.qty * p.entry / p.turnover * 100
    add("LIQUIDITAET", "Ausreichende Liquidität", None if adv is None else adv <= lim.max_adv_pct + 1e-9,
        "Kein Handelsvolumen verfügbar." if adv is None else f"{_p(adv, 4)} des mittleren Tagesumsatzes")
    share = z.costs / z.planned_risk
    add("KOSTEN", "Kosten im Verhältnis zum Risiko", share <= lim.max_cost_share, f"{_e(z.costs)} = {_p(share * 100, 1)} des Risikos, erlaubt {_p(lim.max_cost_share * 100, 0)}")
    add("CRV", "Chance-Risiko-Verhältnis nach Kosten", z.reward_risk >= lim.min_reward_risk,
        f"{z.reward_risk:.2f} (mindestens {lim.min_reward_risk:.2f})".replace(".", ","))
    gp = None if z.gap_loss is None else z.gap_loss / pf.equity * 100
    add("KURSLUECKE", "Verlust im Kurslücken-Szenario", None if gp is None else gp <= lim.max_gap_loss_pct,
        "Zu wenig Historie." if gp is None else f"{_e(z.gap_loss)} = {_p(gp, 3)} – der Stop ist keine Verlustgarantie")
    return RiskDecision(not any(c.blocks for c in ch), z, ch)


def _resize(p: Proposal, z: Sizing, qty: float) -> Sizing:
    c = p.costs
    n_in, n_stop, n_tgt = qty * c.buy(p.entry) * p.fx, qty * c.sell_stop(p.stop) * p.fx, qty * c.sell(p.target) * p.fx
    risk = n_in - n_stop + c.fee(n_in) + c.fee(n_stop)
    reward = n_tgt - n_in - c.fee(n_in) - c.fee(n_tgt)
    gap = None
    if p.worst_gap is not None:
        px = c.sell_stop(p.stop * (1 - p.worst_gap)) * qty * p.fx
        gap = n_in - px + c.fee(n_in) + c.fee(px)
    return Sizing(qty, n_in, risk, risk - qty * (p.entry - p.stop) * p.fx, reward, reward / risk, gap, z.capped_by)
