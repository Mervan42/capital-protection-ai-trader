"""MetaTrader 5 über das offizielle Python-Paket (nur Windows, nur lesend).

Orders sind absichtlich nicht umgesetzt: Über MT5 angebotene Produkte sind bei den meisten Brokern CFDs, und die sind
in dieser Plattform verboten.
"""

import sys

from app.brokers.base import Account, Broker, BrokerError, Holding, Info, OpenOrder


class Mt5Broker(Broker):
    name = "mt5"

    def __init__(self) -> None:
        self._m = None
        self._error = None

    def connect(self) -> None:
        if sys.platform != "win32":
            self._error = "Das MetaTrader5-Paket gibt es nur für Windows."
            raise BrokerError(self._error)
        try:
            import MetaTrader5 as mt5
        except ImportError as e:
            self._error = "Paket MetaTrader5 ist nicht installiert."
            raise BrokerError(self._error) from e
        if not mt5.initialize():
            self._error = f"MT5-Terminal nicht erreichbar: {mt5.last_error()}"
            raise BrokerError(self._error)
        self._m, self._error = mt5, None

    def disconnect(self) -> None:
        if self._m:
            self._m.shutdown()
            self._m = None

    def connected(self) -> bool:
        t = self._m.terminal_info() if self._m else None
        return bool(t and t.connected)

    def info(self) -> Info:
        ok = self.connected()
        a = self.account() if ok else None
        return Info(self.name, True, ok, "Verbunden (nur lesend)" if ok else self._error or "Nicht verbunden.",
                    "…" + a.id[-3:] if a else None, a.is_paper if a else None, False)

    def account(self) -> Account:
        a = self._m.account_info() if self._m else None
        if a is None:
            raise BrokerError("Kontodaten nicht verfügbar.")
        return Account(str(a.login), a.trade_mode == self._m.ACCOUNT_TRADE_MODE_DEMO, a.equity, a.margin_free, a.currency)

    def holdings(self) -> list[Holding]:
        return [Holding(p.symbol, p.volume if p.type == 0 else -p.volume, p.price_open) for p in (self._m.positions_get() or [])]

    def open_orders(self) -> list[OpenOrder]:
        return [OpenOrder(str(o.ticket), o.symbol, "?", str(o.type), o.volume_current, 0, str(o.state), False)
                for o in (self._m.orders_get() or [])]
