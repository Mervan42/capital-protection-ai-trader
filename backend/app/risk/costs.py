"""Ein Kosten- und Ausführungsmodell für Backtest, Paper und Risikoberechnung – überall dieselben Annahmen."""

from dataclasses import dataclass


@dataclass(frozen=True)
class CostModel:
    spread_bps: float
    fee_bps: float
    fee_min: float  # je Order, in EUR
    slippage_bps: float = 5.0
    stop_slippage_bps: float = 15.0

    def scaled(self, k: float) -> "CostModel":
        return CostModel(self.spread_bps * k, self.fee_bps * k, self.fee_min * k, self.slippage_bps * k, self.stop_slippage_bps * k)

    def buy(self, p: float) -> float:
        return p * (1 + (self.spread_bps / 2 + self.slippage_bps) / 1e4)

    def sell(self, p: float) -> float:
        return p * (1 - (self.spread_bps / 2 + self.slippage_bps) / 1e4)

    def sell_stop(self, p: float) -> float:
        return p * (1 - (self.spread_bps / 2 + self.stop_slippage_bps) / 1e4)

    def fee(self, notional_eur: float) -> float:
        return max(self.fee_min, notional_eur * self.fee_bps / 1e4)

    @classmethod
    def of(cls, inst) -> "CostModel":
        return cls(inst.spread_bps, inst.fee_bps, inst.fee_min)
