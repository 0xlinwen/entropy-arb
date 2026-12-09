"""Rolling (pyramiding) state machine: adds, re-average, close rules, locks.

Run:  python3 -m pytest tests/  (or  python3 tests/test_rolling.py)
"""
import math
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from entropy_arb.rolling import (  # noqa: E402
    CLOSE_EQUITY_TARGET,
    CLOSE_ROLL_LIMIT,
    LONG,
    SHORT,
    RollingPosition,
)


def long_pos(**over):
    kw = dict(side=LONG, entry_price=100.0, qty=1.0, initial_capital=1000.0,
              add_profit_pct=0.02, add_fraction=0.5, max_rolls=10)
    kw.update(over)
    return RollingPosition(**kw)


def short_pos(**over):
    kw = dict(side=SHORT, entry_price=100.0, qty=1.0, initial_capital=1000.0,
              add_profit_pct=0.02, add_fraction=0.5, max_rolls=10)
    kw.update(over)
    return RollingPosition(**kw)


def approx(a, b, tol=1e-9):
    assert abs(a - b) <= tol, f"{a} != {b}"


# ---------------------------------------------------------------- long adds

def test_long_adds_on_profit_and_reweights_average():
    pos = long_pos()
    assert pos.update_price(101.0) is None       # +1% < 2%: no add
    assert pos.roll_count == 0
    approx(pos.qty, 1.0)

    assert pos.update_price(102.0) is None       # +2%: add 50% at 102
    assert pos.roll_count == 1
    approx(pos.qty, 1.5)
    approx(pos.avg_price, (100.0 * 1.0 + 102.0 * 0.5) / 1.5)
    assert pos.closed is False


def test_long_keeps_adding_while_profit_clears_threshold():
    pos = long_pos()
    for _ in range(3):
        pos.update_price(pos.avg_price * 1.02)
    assert pos.roll_count == 3
    approx(pos.qty, 1.0 * 1.5 ** 3)


def test_long_loss_does_not_add():
    pos = long_pos()
    pos.update_price(95.0)
    assert pos.roll_count == 0
    approx(pos.qty, 1.0)
    approx(pos.avg_price, 100.0)


def test_long_equity_close_at_3x():
    pos = long_pos(qty=100.0, initial_capital=1000.0, add_profit_pct=10.0)
    assert pos.update_price(119.0) is None       # equity 2900 < 3000
    assert pos.closed is False
    reason = pos.update_price(120.0)             # equity 3000 >= 3x
    assert reason == CLOSE_EQUITY_TARGET
    assert pos.closed and pos.close_reason == CLOSE_EQUITY_TARGET
    assert pos.close_price == 120.0
    approx(pos.qty, 0.0)
    approx(pos.equity, 3000.0)


# --------------------------------------------------------------- short adds

def test_short_adds_on_profit_and_reweights_average():
    pos = short_pos()
    assert pos.update_price(99.0) is None        # +1% < 2%
    assert pos.roll_count == 0

    assert pos.update_price(98.0) is None        # +2%: add 50% at 98
    assert pos.roll_count == 1
    approx(pos.qty, 1.5)
    approx(pos.avg_price, (100.0 * 1.0 + 98.0 * 0.5) / 1.5)
    assert pos.closed is False


def test_short_loss_does_not_add():
    pos = short_pos()
    pos.update_price(103.0)
    assert pos.roll_count == 0
    approx(pos.qty, 1.0)
    approx(pos.avg_price, 100.0)


def test_short_equity_close_at_3x():
    pos = short_pos(qty=100.0, initial_capital=1000.0, add_profit_pct=10.0)
    assert pos.update_price(81.0) is None        # pnl 1900 -> equity 2900
    reason = pos.update_price(80.0)              # pnl 2000 -> 3x
    assert reason == CLOSE_EQUITY_TARGET
    assert pos.closed and pos.close_reason == CLOSE_EQUITY_TARGET
    approx(pos.qty, 0.0)
    approx(pos.equity, 3000.0)


# -------------------------------------------------------------- close rules

def test_close_after_more_than_10_rolls():
    pos = long_pos(add_profit_pct=0.01, add_fraction=0.01)
    for i in range(10):
        assert pos.update_price(pos.avg_price * 1.01) is None
        assert pos.roll_count == i + 1
        assert pos.closed is False                # 10 is not > 10
    reason = pos.update_price(pos.avg_price * 1.01)
    assert reason == CLOSE_ROLL_LIMIT
    assert pos.roll_count == 11
    assert pos.closed and pos.close_reason == CLOSE_ROLL_LIMIT


def test_no_add_after_close():
    pos = long_pos(qty=100.0, initial_capital=1000.0, add_profit_pct=10.0)
    pos.update_price(120.0)
    assert pos.closed
    qty, rolls, reason = pos.qty, pos.roll_count, pos.close_reason
    assert pos.update_price(200.0) is None
    assert pos.qty == qty and pos.roll_count == rolls
    assert pos.close_reason == reason
    approx(pos.equity, 3000.0)                    # locked at the close mark


# ------------------------------------------------------------- input checks

@pytest.mark.parametrize("side", ["flat", "", None])
def test_invalid_side_rejected(side):
    with pytest.raises(ValueError):
        RollingPosition(side=side, entry_price=100.0, qty=1.0)


@pytest.mark.parametrize("field,value", [
    ("entry_price", 0.0),
    ("entry_price", -1.0),
    ("entry_price", math.nan),
    ("qty", 0.0),
    ("qty", -2.0),
    ("initial_capital", -100.0),
    ("add_profit_pct", 0.0),
    ("add_fraction", 0.0),
    ("max_rolls", -1),
    ("max_rolls", 1.5),
    ("target_multiple", 1.0),
])
def test_invalid_parameters_rejected(field, value):
    kw = dict(side=LONG, entry_price=100.0, qty=1.0)
    kw[field] = value
    with pytest.raises(ValueError):
        RollingPosition(**kw)


@pytest.mark.parametrize("price", [0.0, -5.0, math.nan, math.inf])
def test_invalid_mark_rejected(price):
    pos = long_pos()
    with pytest.raises(ValueError):
        pos.update_price(price)
    assert pos.roll_count == 0 and not pos.closed


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"{name:48s} OK")
