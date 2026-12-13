import pytest

import algorithms_reference as ar
from soxl_dash.core.costs import CostModel, breakeven_win_rate, net_return


@pytest.mark.parametrize("entry, exit_, shares", [(30.56, 30.56, 21), (30.56, 32.39, 21), (2.0, 2.12, 333),
                                                  (54.81, 51.0, 12), (0.5, 0.52, 1000), (100.0, 100.0, 1)])
@pytest.mark.parametrize("model", [dict(), dict(commission_rate=0.0025), dict(commission_rate=0.0),
                                   dict(cost_multiplier=2.0), dict(slippage_rate=0.0005)])
def test_net_return_matches_reference(entry, exit_, shares, model):
    got = net_return(entry, exit_, shares, CostModel(**model))
    want = ar.net_return(entry, exit_, shares, ar.CostModel(**model))
    assert got == pytest.approx(want, abs=1e-12)


@pytest.mark.parametrize("tp, sl, cost", [(0.06, 0.034, 0.0), (0.10, 0.034, 0.00235), (0.15, 0.034, 0.00535)])
def test_breakeven_matches_reference(tp, sl, cost):
    assert breakeven_win_rate(tp, sl, cost) == ar.breakeven_win_rate(tp, sl, cost)


def test_round_trip_cost_of_667_dollar_order_is_about_23bp_for_soxl():
    shares = int(667 // 30.56)
    cost_bp = -net_return(30.56, 30.56, shares) * 1e4
    assert cost_bp == pytest.approx(23.5, abs=1.0)
