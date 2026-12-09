"""Rolling position (pyramiding on unrealized profit) state machine.

A position is opened once with a side, entry price, size and the account's
initial capital. Every `update_price` mark either:

  * closes the whole position when equity reaches `target_multiple` times the
    initial capital (default 3x) or `roll_count` exceeds `max_rolls`
    (default 10), recording the reason; or
  * adds `add_fraction` of the current size when the mark is at least
    `add_profit_pct` in the money versus the weighted average entry, then
    re-averages the entry price and bumps the roll count.

Once closed the position is locked: later marks never add again.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

LONG = "long"
SHORT = "short"
SIDES = (LONG, SHORT)

CLOSE_ROLL_LIMIT = "roll_limit"
CLOSE_EQUITY_TARGET = "equity_target"


def _positive(name: str, value: float) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a positive number, got {value!r}")
    if not math.isfinite(v) or v <= 0:
        raise ValueError(f"{name} must be a positive number, got {value!r}")
    return v


@dataclass
class RollingPosition:
    side: str
    entry_price: float
    qty: float
    initial_capital: float = 0.0  # 0 -> qty * entry_price
    add_profit_pct: float = 0.02
    add_fraction: float = 0.5
    max_rolls: int = 10
    target_multiple: float = 3.0

    avg_price: float = field(init=False)
    mark_price: float = field(init=False)
    roll_count: int = field(init=False, default=0)
    closed: bool = field(init=False, default=False)
    close_reason: Optional[str] = field(init=False, default=None)
    close_price: Optional[float] = field(init=False, default=None)
    realized_pnl: float = field(init=False, default=0.0)

    def __post_init__(self) -> None:
        if self.side not in SIDES:
            raise ValueError(f"side must be one of {SIDES}, got {self.side!r}")
        self.entry_price = _positive("entry_price", self.entry_price)
        self.qty = _positive("qty", self.qty)
        self.add_profit_pct = _positive("add_profit_pct", self.add_profit_pct)
        self.add_fraction = _positive("add_fraction", self.add_fraction)
        if self.initial_capital == 0.0:
            self.initial_capital = self.qty * self.entry_price
        else:
            self.initial_capital = _positive("initial_capital",
                                             self.initial_capital)
        if not isinstance(self.max_rolls, int) or self.max_rolls < 0:
            raise ValueError(f"max_rolls must be a non-negative int, "
                             f"got {self.max_rolls!r}")
        if (not math.isfinite(float(self.target_multiple))
                or self.target_multiple <= 1.0):
            raise ValueError("target_multiple must be > 1.0, "
                             f"got {self.target_multiple!r}")
        self.avg_price = self.entry_price
        self.mark_price = self.entry_price

    # -------------------------------------------------------------- numbers

    @property
    def unrealized_pnl(self) -> float:
        if self.closed:
            return 0.0
        if self.side == LONG:
            return (self.mark_price - self.avg_price) * self.qty
        return (self.avg_price - self.mark_price) * self.qty

    @property
    def equity(self) -> float:
        return self.initial_capital + self.realized_pnl + self.unrealized_pnl

    @property
    def notional(self) -> float:
        return self.qty * self.mark_price

    @property
    def profit_pct(self) -> float:
        """Favorable move of the mark versus the weighted average entry."""
        if self.side == LONG:
            return self.mark_price / self.avg_price - 1.0
        return 1.0 - self.mark_price / self.avg_price

    # ------------------------------------------------------------ transitions

    def update_price(self, price: float) -> Optional[str]:
        """Mark the position; return the close reason if it closed, else None."""
        price = _positive("price", price)
        if self.closed:
            return None
        self.mark_price = price
        if self.equity >= self.initial_capital * self.target_multiple:
            return self._close(CLOSE_EQUITY_TARGET)
        if self._should_add():
            self._add(price)
            if self.roll_count > self.max_rolls:
                return self._close(CLOSE_ROLL_LIMIT)
        return None

    def _should_add(self) -> bool:
        return self.profit_pct >= self.add_profit_pct

    def _add(self, price: float) -> None:
        add_qty = self.qty * self.add_fraction
        new_qty = self.qty + add_qty
        self.avg_price = (self.avg_price * self.qty + price * add_qty) / new_qty
        self.qty = new_qty
        self.roll_count += 1

    def _close(self, reason: str) -> str:
        self.realized_pnl += self.unrealized_pnl
        self.close_reason = reason
        self.close_price = self.mark_price
        self.closed = True
        self.qty = 0.0
        return reason
