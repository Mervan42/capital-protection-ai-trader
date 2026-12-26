"""Ausführungsregeln, die Backtest und Paper-Trading gemeinsam benutzen."""

from dataclasses import dataclass

from app.risk.costs import CostModel


@dataclass(frozen=True)
class Exit:
    price: float
    reason: str


def entry_rejection(open_: float, stop: float, max_entry: float) -> str | None:
    if open_ > max_entry:
        return "Eröffnung über dem zulässigen Höchstkurs"
    if open_ <= stop:
        return "Eröffnung bereits am oder unter dem Stop"
    return None


def exit_on_bar(o: float, h: float, lo: float, c: float, stop: float, target: float, held: int, max_bars: int,
                costs: CostModel) -> Exit | None:
    """held: Kerzen inklusive der aktuellen. Treffen Stop und Ziel dieselbe Kerze, zählt der Stop (ungünstigster Fall)."""
    if o <= stop:
        return Exit(costs.sell_stop(o), "Stop (Kurslücke)")
    if lo <= stop:
        return Exit(costs.sell_stop(stop), "Stop")
    if h >= target:
        return Exit(costs.sell(max(o, target)), "Ziel")
    if held >= max_bars:
        return Exit(costs.sell(c), "Zeitablauf")
    return None
