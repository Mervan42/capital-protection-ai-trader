"""Broker-Schnittstelle.

Bewusst nicht vorhanden: Auszahlungen, Überweisungen, Margin, Short, Marktorders beim Einstieg.
"""

from dataclasses import dataclass, field
from datetime import datetime


class BrokerError(RuntimeError):
    """Sicher gescheitert: Es wurde nichts übermittelt."""


class BrokerUnclear(RuntimeError):
    """Übermittelt oder möglicherweise übermittelt, Status unbekannt. Niemals automatisch wiederholen."""


@dataclass
class Account:
    id: str
    is_paper: bool
    equity: float
    cash: float
    currency: str


@dataclass
class Quote:
    bid: float
    ask: float
    ts: datetime
    delayed: bool

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2

    @property
    def spread_bps(self) -> float:
        return (self.ask - self.bid) / self.mid * 1e4


@dataclass
class OpenOrder:
    ref: str
    symbol: str
    side: str
    kind: str
    qty: float
    filled: float
    status: str
    protective: bool


@dataclass
class Holding:
    symbol: str
    qty: float
    avg_cost: float


@dataclass
class Placed:
    refs: dict
    status: str
    filled: float = 0.0
    avg_price: float | None = None


@dataclass
class Info:
    name: str
    enabled: bool
    connected: bool
    detail: str
    account: str | None = None
    is_paper: bool | None = None
    can_trade: bool = False
    extra: dict = field(default_factory=dict)


class Broker:
    name = "kein"
    can_trade = False

    def info(self) -> Info:
        return Info(self.name, False, False, "Kein Broker konfiguriert.")

    def connected(self) -> bool:
        return False

    def connect(self) -> None:
        raise BrokerError("Kein Broker konfiguriert.")

    def disconnect(self) -> None:
        pass

    def account(self) -> Account:
        raise BrokerError("Kein Broker verbunden.")

    def holdings(self) -> list[Holding]:
        raise BrokerError("Kein Broker verbunden.")

    def open_orders(self) -> list[OpenOrder]:
        raise BrokerError("Kein Broker verbunden.")

    def quote(self, contract: dict) -> Quote:
        raise BrokerError("Kein Broker verbunden.")

    def history(self, symbol: str, tf: str, start: datetime) -> list:
        raise BrokerError("Kein Broker verbunden.")

    def preview(self, contract: dict, qty: float, limit: float) -> dict:
        raise BrokerError("Dieser Adapter ist nur lesend.")

    def place_bracket(self, contract: dict, qty: float, limit: float, target: float, stop: float, tag: str) -> Placed:
        raise BrokerError("Dieser Adapter ist nur lesend.")

    def order_state(self, refs: dict) -> dict:
        raise BrokerError("Dieser Adapter ist nur lesend.")

    def cancel(self, ref: str) -> None:
        raise BrokerError("Dieser Adapter ist nur lesend.")
