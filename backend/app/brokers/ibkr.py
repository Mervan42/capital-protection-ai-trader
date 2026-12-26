"""Interactive Brokers über die offizielle TWS-API (TWS oder IB Gateway) mit dem Paket ib_async.

Zugangsdaten werden nur im Gateway eingegeben und sind dieser Anwendung nie bekannt.
"""

import asyncio
import math
import threading
from collections.abc import Coroutine
from datetime import UTC, datetime
from typing import Any

from app.brokers.base import (
    Account,
    Broker,
    BrokerError,
    BrokerUnclear,
    Holding,
    Info,
    OpenOrder,
    Placed,
    Quote,
)
from app.core.config import get_settings

DURATION = {"5m": ("10 D", "5 mins"), "1h": ("60 D", "1 hour"), "1d": (None, "1 day")}
TAG = "CPT"


class IbkrBroker(Broker):
    name, can_trade = "ibkr", True

    def __init__(self, ib: Any = None) -> None:
        self._ib = ib
        self._error: str | None = None
        self._loop = asyncio.new_event_loop()
        threading.Thread(target=self._loop.run_forever, daemon=True, name="ibkr").start()

    def _run(self, coro: Coroutine, timeout: float = 20) -> Any:
        fut = asyncio.run_coroutine_threadsafe(coro, self._loop)
        try:
            return fut.result(timeout)
        except TimeoutError as e:
            fut.cancel()
            raise BrokerError("Zeitüberschreitung bei Interactive Brokers.") from e

    def _need(self) -> Any:
        if not self.connected():
            raise BrokerError("Interactive Brokers ist nicht verbunden.")
        return self._ib

    def connected(self) -> bool:
        return bool(self._ib and self._ib.isConnected())

    def connect(self) -> None:
        c = get_settings()
        if self._ib is None:
            try:
                from ib_async import IB
            except ImportError as e:
                raise BrokerError("Paket ib_async ist nicht installiert.") from e

            async def make():
                return IB()

            self._ib = self._run(make())
        if self.connected():
            return
        try:
            # readonly=True, solange der Server keinen Live-Modus zulässt: dann sind Orders schon auf API-Ebene unmöglich.
            self._run(self._ib.connectAsync(c.ibkr_host, c.ibkr_port, clientId=c.ibkr_client_id, timeout=15,
                                            readonly=not c.allow_live_mode, account=c.ibkr_account or ""), 25)
            self._error = None
        except (OSError, TimeoutError, BrokerError) as e:
            self._error = f"Verbindung zu {c.ibkr_host}:{c.ibkr_port} fehlgeschlagen ({type(e).__name__})"
            raise BrokerError(self._error) from e

    def disconnect(self) -> None:
        if self._ib:
            self._loop.call_soon_threadsafe(self._ib.disconnect)

    def _account_id(self) -> str:
        accs = self._need().managedAccounts()
        want = get_settings().ibkr_account
        if want:
            if want not in accs:
                raise BrokerError(f"Konto {want} ist nicht verfügbar.")
            return want
        if len(accs) != 1:
            raise BrokerError("Mehrere Konten gefunden – IBKR_ACCOUNT muss gesetzt sein.")
        return accs[0]

    def info(self) -> Info:
        if not self.connected():
            return Info(self.name, True, False, self._error or "Nicht verbunden.")
        try:
            a = self.account()
        except BrokerError as e:
            return Info(self.name, True, True, f"Kontozustand unklar: {e}")
        return Info(self.name, True, True, "Verbunden mit " + ("Paper-Konto" if a.is_paper else "ECHTGELD-Konto"),
                    a.id[:2] + "…" + a.id[-3:], a.is_paper, get_settings().allow_live_mode)

    def account(self) -> Account:
        aid = self._account_id()

        async def read():
            return {v.tag: v for v in self._ib.accountValues(aid) if v.currency not in ("", "BASE") or v.tag == "AccountType"}

        vals = self._run(read())
        try:
            nl, cash = vals["NetLiquidation"], vals["TotalCashValue"]
            eq, ca = float(nl.value), float(cash.value)
        except (KeyError, ValueError) as e:
            raise BrokerError("Kontowerte fehlen.") from e
        if not (math.isfinite(eq) and math.isfinite(ca)) or eq <= 0:
            raise BrokerError("Kontowerte unplausibel.")
        # Paper-Konten tragen bei IBKR den Präfix D (DU…/DF…).
        return Account(aid, aid.upper().startswith("D"), eq, ca, nl.currency)

    def holdings(self) -> list[Holding]:
        return [Holding(p.contract.symbol, p.position, p.avgCost) for p in self._need().positions(self._account_id())]

    def open_orders(self) -> list[OpenOrder]:
        ib = self._need()

        async def go():
            return await ib.reqAllOpenOrdersAsync()

        trades = self._run(go())
        return [OpenOrder(str(t.order.orderId), t.contract.symbol, t.order.action, t.order.orderType, t.order.totalQuantity,
                          t.orderStatus.filled, t.orderStatus.status, bool(t.order.parentId) or t.order.action == "SELL") for t in trades]

    async def _contract(self, d: dict) -> Any:
        from ib_async import Contract

        if d.get("secType") != "STK":
            raise BrokerError("Nur Aktien und ETFs sind zugelassen.")
        c = (await self._ib.qualifyContractsAsync(Contract(**d)))[0]
        if c is None or not c.conId:
            raise BrokerError(f"Instrument {d.get('symbol')} nicht eindeutig gefunden.")
        return c

    def quote(self, contract: dict) -> Quote:
        self._need()

        async def go():
            self._ib.reqMarketDataType(1)  # nur Echtzeit; verzögerte Kurse sind für Orders unzulässig
            return (await self._ib.reqTickersAsync(await self._contract(contract)))[0]

        t = self._run(go())
        if not all(isinstance(x, (int, float)) and math.isfinite(x) and x > 0 for x in (t.bid, t.ask)) or t.ask < t.bid:
            raise BrokerError("Kein gültiger Geld-/Briefkurs in Echtzeit (Markt geschlossen oder Marktdaten-Abo fehlt).")
        if t.time is None:
            raise BrokerError("Kurs ohne Zeitstempel.")
        return Quote(float(t.bid), float(t.ask), t.time.astimezone(UTC), getattr(t, "marketDataType", 1) != 1)

    def history(self, symbol: str, tf: str, start: datetime) -> list:
        from app.data.catalog import CATALOG

        spec = next((c["broker_contract"] for c in CATALOG if c["key"] == symbol and c.get("broker_contract")), None)
        if not spec:
            raise BrokerError(f"Kein Kontrakt für {symbol} hinterlegt.")
        self._need()
        dur, size = DURATION[tf]
        if dur is None:
            days = (datetime.now(UTC) - start).days + 2
            dur = f"{days} D" if days <= 365 else f"{math.ceil(days / 365)} Y"

        async def go():
            return await self._ib.reqHistoricalDataAsync(await self._contract(spec), "", dur, size, "ADJUSTED_LAST", True, formatDate=2)

        bars = self._run(go(), 90)
        return [(b.date, b.open, b.high, b.low, b.close, b.volume) for b in bars]

    def _bracket(self, contract: Any, qty: float, limit: float, target: float, stop: float, tag: str) -> Any:
        b = self._ib.bracketOrder("BUY", qty, limit, target, stop, tif="GTC", orderRef=tag, account=self._account_id())
        b.parent.tif = "DAY"  # nicht ausgeführter Einstieg verfällt am selben Tag
        return b

    async def _tick(self, contract: Any, px: float, up: bool) -> float:
        det = await self._ib.reqContractDetailsAsync(contract)
        tick = (det[0].minTick if det else 0.01) or 0.01
        n = px / tick
        return round((math.ceil(n - 1e-9) if up else math.floor(n + 1e-9)) * tick, 8)

    def preview(self, contract: dict, qty: float, limit: float) -> dict:
        self._need()

        async def go():
            from ib_async import LimitOrder

            c = await self._contract(contract)
            o = LimitOrder("BUY", qty, await self._tick(c, limit, False), tif="DAY", account=self._account_id())
            return await self._ib.whatIfOrderAsync(c, o)

        st = self._run(go())
        if getattr(st, "whatIfRefused", False):
            raise BrokerError(f"Broker lehnt die Order in der Vorprüfung ab: {getattr(st, 'whatIfErrorString', '')}")

        def num(v: Any) -> float | None:
            try:
                x = float(v)
            except (TypeError, ValueError):
                return None
            return x if math.isfinite(x) and abs(x) < 1e15 else None

        return {"commission": num(getattr(st, "maxCommission", None)) or num(getattr(st, "commission", None)),
                "commission_currency": getattr(st, "commissionCurrency", None), "warning": getattr(st, "warningText", "") or None}

    def place_bracket(self, contract: dict, qty: float, limit: float, target: float, stop: float, tag: str) -> Placed:
        if not get_settings().allow_live_mode:
            raise BrokerError("Orders sind serverseitig deaktiviert.")
        self._need()

        async def prepare():
            c = await self._contract(contract)
            # Einstieg abrunden, Stop aufrunden, Ziel abrunden: jede Rundung verkleinert Risiko oder Erwartung, nie umgekehrt.
            return c, self._bracket(c, qty, await self._tick(c, limit, False), await self._tick(c, target, False),
                                    await self._tick(c, stop, True), tag)

        c, b = self._run(prepare())
        for t in self._ib.trades():
            if t.order.orderRef == tag:
                raise BrokerError("Diese Order wurde bereits übermittelt.")

        async def send():
            # transmit ist nur bei der letzten Teilorder gesetzt: Einstieg, Ziel und Stop werden gemeinsam aktiv.
            trades = [self._ib.placeOrder(c, o) for o in b]
            for _ in range(20):
                await asyncio.sleep(0.5)
                if all(t.orderStatus.status in ("PreSubmitted", "Submitted", "Filled") for t in trades):
                    break
                if any(t.orderStatus.status in ("Inactive", "ApiCancelled", "Cancelled") for t in trades):
                    break
            return trades

        try:
            trades = self._run(send(), 30)
        except Exception as e:  # ab hier kann etwas beim Broker angekommen sein
            raise BrokerUnclear(f"Orderstatus unbekannt ({type(e).__name__}). Bitte in TWS prüfen.") from e
        refs = {k: str(t.order.orderId) for k, t in zip(("entry", "target", "stop"), trades, strict=True)} | {"tag": tag}
        st = [t.orderStatus.status for t in trades]
        if not all(x in ("PreSubmitted", "Submitted", "Filled") for x in st):
            raise BrokerUnclear(f"Bracket nicht vollständig bestätigt (Einstieg/Ziel/Stop: {', '.join(st)}). Bitte in TWS prüfen. Refs {refs}")
        return Placed(refs, st[0], trades[0].orderStatus.filled, trades[0].orderStatus.avgFillPrice or None)

    def order_state(self, refs: dict) -> dict:
        ib, out = self._need(), {}
        for t in ib.trades():
            for k in ("entry", "target", "stop"):
                if str(t.order.orderId) == refs.get(k) and t.order.orderRef == refs.get("tag"):
                    out[k] = {"status": t.orderStatus.status, "filled": t.orderStatus.filled, "avg_price": t.orderStatus.avgFillPrice or None,
                              "commission": sum(f.commissionReport.commission for f in t.fills if f.commissionReport),
                              "ts": t.fills[-1].time.astimezone(UTC).isoformat() if t.fills else None}
        return out

    def cancel(self, ref: str) -> None:
        for t in self._need().openTrades():
            if str(t.order.orderId) == ref:
                self._loop.call_soon_threadsafe(self._ib.cancelOrder, t.order)
                return
        raise BrokerError(f"Order {ref} ist nicht (mehr) offen.")
