"""진입가에서 익절·손절 가격, 살 수 있는 주식 수, 비용, 손익분기 승률을 계산한다. 주문을 보내지 않는다."""
from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from soxl_dash.core.costs import CostModel, breakeven_win_rate, net_return


def _cents(x: float) -> float:
    return float(Decimal(repr(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class TakeProfitRow:
    pct: float
    price: float
    gross: float
    cost_usd: float
    cost_bp: float
    breakeven_win_rate: float


@dataclass(frozen=True)
class BracketPlan:
    entry: float
    stop: float
    stop_price: float
    shares: int
    budget_usd: float
    amount_usd: float
    leftover_usd: float
    take_profits: tuple[TakeProfitRow, ...]


def plan_bracket(
    entry: float,
    order_krw: float,
    usd_krw: float,
    stop: float = 0.034,
    take_profits: tuple[float, ...] = (0.06, 0.10, 0.15),
    cost: CostModel = CostModel(),
) -> BracketPlan:
    if entry <= 0 or usd_krw <= 0 or order_krw < 0:
        raise ValueError("진입가와 환율은 0보다 커야 하고 주문 금액은 음수일 수 없습니다")
    budget = order_krw / usd_krw
    shares = int(budget // entry)
    rows = []
    for pct in take_profits:
        price = _cents(entry * (1 + pct))
        gross = price / entry - 1
        if shares > 0:
            c = gross - net_return(entry, price, shares, cost)
            rows.append(TakeProfitRow(pct, price, gross, c * shares * entry, c * 1e4,
                                      breakeven_win_rate(gross, stop, c)))
        else:
            nan = math.nan
            rows.append(TakeProfitRow(pct, price, gross, nan, nan, nan))
    amount = shares * entry
    return BracketPlan(entry, stop, _cents(entry * (1 - stop)), shares, budget, amount, budget - amount, tuple(rows))
