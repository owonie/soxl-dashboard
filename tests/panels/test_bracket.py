import math

import pytest

from soxl_dash.core.costs import CostModel, net_return
from soxl_dash.panels.bracket import plan_bracket


def test_prices_rounded_to_cents_half_up():
    p = plan_bracket(entry=30.565, order_krw=1_000_000, usd_krw=1500)
    assert [x.price for x in p.take_profits] == [32.40, 33.62, 35.15]  # 30.565*1.06=32.3989 -> 32.40
    assert p.stop_price == 29.53  # 30.565*0.966 = 29.52579 -> 29.53


def test_half_cent_rounds_up_not_to_even():
    p = plan_bracket(entry=50.0, order_krw=1_000_000, usd_krw=1500, stop=0.0, take_profits=(0.0001,))
    assert p.take_profits[0].price == 50.01  # 50.005 -> 50.01 (반올림), 파이썬 round 는 50.0 을 준다


def test_shares_floor_and_dollar_amount():
    p = plan_bracket(entry=30.56, order_krw=1_000_000, usd_krw=1500)
    assert p.shares == 21 and p.amount_usd == pytest.approx(21 * 30.56)
    assert p.budget_usd == pytest.approx(1_000_000 / 1500)
    assert p.leftover_usd == pytest.approx(p.budget_usd - p.amount_usd)


def test_cost_matches_net_return_at_each_take_profit():
    p = plan_bracket(entry=30.56, order_krw=1_000_000, usd_krw=1500)
    for tp in p.take_profits:
        gross = tp.price / 30.56 - 1
        cost = gross - net_return(30.56, tp.price, 21, CostModel())
        assert tp.cost_bp == pytest.approx(cost * 1e4)
        assert tp.cost_usd == pytest.approx(cost * 21 * 30.56)
        assert tp.breakeven_win_rate == pytest.approx((0.034 + cost) / (gross + 0.034))


def test_breakeven_matches_documented_table_roughly():
    p = plan_bracket(entry=30.56, order_krw=1_000_000, usd_krw=1500)
    rates = [round(t.breakeven_win_rate * 100, 1) for t in p.take_profits]
    assert rates == pytest.approx([38.7, 27.1, 19.8], abs=0.6)


def test_zero_shares_when_price_exceeds_budget():
    p = plan_bracket(entry=900.0, order_krw=1_000_000, usd_krw=1500)
    assert p.shares == 0
    assert all(math.isnan(t.cost_bp) for t in p.take_profits)


def test_invalid_inputs_rejected():
    for kw in (dict(entry=0.0), dict(entry=-1.0), dict(entry=10.0, usd_krw=0), dict(entry=10.0, order_krw=-5)):
        with pytest.raises(ValueError):
            plan_bracket(**{"order_krw": 1_000_000, "usd_krw": 1500, **kw})
