from app.brokers.base import Broker
from app.core.config import get_settings


class _Manager:
    """Stellvertreter: `broker` ist immer importierbar, auch ohne konfigurierten Broker."""

    def __init__(self) -> None:
        self._b: Broker | None = None

    def current(self) -> Broker:
        if self._b is None:
            c = get_settings()
            if c.ibkr_enabled:
                from app.brokers.ibkr import IbkrBroker

                self._b = IbkrBroker()
            elif c.mt5_enabled:
                from app.brokers.mt5 import Mt5Broker

                self._b = Mt5Broker()
            else:
                self._b = Broker()
        return self._b

    def use(self, b: Broker | None) -> None:
        self._b = b

    def __getattr__(self, name: str):
        return getattr(self.current(), name)


broker = _Manager()
