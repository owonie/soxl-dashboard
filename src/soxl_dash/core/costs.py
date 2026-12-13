"""비용. 원시(비조정) 가격으로 계산한다. 동작 기준은 reference/algorithms_reference.py."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CostModel:
    """편도 수수료, 스프레드, 매도 수수료. 기본값은 카카오페이증권 온라인 기준 가정."""
    commission_rate: float = 0.001
    min_commission: float = 0.01
    sec_fee_rate: float = 0.0000206
    tick: float = 0.01
    half_spread_ticks: float = 0.5
    slippage_rate: float = 0.0
    cost_multiplier: float = 1.0


def net_return(entry_raw: float, exit_raw: float, shares: int, cost: CostModel = CostModel()) -> float:
    """원시 가격으로 왕복 순수익률을 구한다. 분모는 매수 금액."""
    k = cost.cost_multiplier
    half = cost.half_spread_ticks * cost.tick * k
    buy_px = entry_raw * (1 + cost.slippage_rate * k) + half
    sell_px = exit_raw * (1 - cost.slippage_rate * k) - half
    buy_amt = shares * buy_px
    sell_amt = shares * sell_px
    buy_fee = max(cost.min_commission, cost.commission_rate * buy_amt) * k
    sell_fee = max(cost.min_commission, cost.commission_rate * sell_amt) * k + cost.sec_fee_rate * sell_amt * k
    return (sell_amt - sell_fee - buy_amt - buy_fee) / buy_amt


def breakeven_win_rate(tp: float, sl: float, cost: float) -> float:
    """익절 tp, 손절 sl, 왕복 비용 cost(모두 비율)일 때 손익분기 승률."""
    return (sl + cost) / (tp + sl)
