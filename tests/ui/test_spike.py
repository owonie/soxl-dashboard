from pathlib import Path

from streamlit.testing.v1 import AppTest

from soxl_dash.ui.spike import synthetic_bars


def test_synthetic_bars_have_sessions_and_three_days():
    b = synthetic_bars()
    assert set(b["session"]) == {"pre", "regular", "after"} | ({"overnight"} & set(b["session"]))
    assert b["trading_date"].nunique() == 3
    assert len(synthetic_bars(12)) == len(b) + 12


def test_spike_script_runs_without_exception():
    at = AppTest.from_file(str(Path(__file__).resolve().parents[2] / "src/soxl_dash/ui/spike.py"), default_timeout=30).run()
    assert not at.exception
    at.button[0].click().run()
    assert not at.exception and at.session_state.extra == 12
