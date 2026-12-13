from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from soxl_dash.ui.demo_data import build_demo_store

APP = str(Path(__file__).resolve().parents[2] / "src/soxl_dash/ui/app.py")


@pytest.fixture(scope="module")
def demo_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("demo")
    build_demo_store(d, days=30)
    return d


def run(monkeypatch, demo_dir):
    monkeypatch.setenv("SOXL_DASH_DATA_DIR", str(demo_dir))
    return AppTest.from_file(APP, default_timeout=60).run()


def test_app_runs_with_demo_data(monkeypatch, demo_dir):
    at = run(monkeypatch, demo_dir)
    assert not at.exception, [e.value for e in at.exception]
    assert any("마지막 봉" in c.value for c in at.caption)
    assert not any("매수" in m.value for m in at.markdown)


def test_missing_data_shows_guidance_not_error(monkeypatch, tmp_path):
    monkeypatch.setenv("SOXL_DASH_DATA_DIR", str(tmp_path))
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    assert any("저장된 자료가 없습니다" in w.value for w in at.warning)


def test_changing_inputs_does_not_break(monkeypatch, demo_dir):
    at = run(monkeypatch, demo_dir)
    at.sidebar.selectbox[0].select("15분").run()
    assert not at.exception, [e.value for e in at.exception]
    at.sidebar.selectbox[0].select("일").run()
    assert not at.exception, [e.value for e in at.exception]
    at.sidebar.checkbox[0].check().run()  # 두 종목 나란히
    assert not at.exception, [e.value for e in at.exception]


def test_bracket_plan_appears_with_entry_price(monkeypatch, demo_dir):
    at = run(monkeypatch, demo_dir)
    at.number_input(key="entry").set_value(30.56).run()
    assert not at.exception, [e.value for e in at.exception]
    text = " ".join(m.value for m in at.markdown)
    assert "21주" in text and "환율은 가정" in text


def test_demo_mode_builds_synthetic_data_and_shows_banner(monkeypatch, tmp_path):
    monkeypatch.setenv("SOXL_DASH_DEMO", "1")
    monkeypatch.setenv("SOXL_DASH_DATA_DIR", str(tmp_path / "nothing_here"))  # 데모 모드는 이 값을 무시한다
    at = AppTest.from_file(APP, default_timeout=90).run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("합성 자료" in w.value and "실제 시세가 아닙니다" in w.value for w in at.warning)
    assert any("마지막 봉" in c.value for c in at.caption)


def test_real_data_has_no_synthetic_banner(monkeypatch, demo_dir):
    monkeypatch.delenv("SOXL_DASH_DEMO", raising=False)
    at = run(monkeypatch, demo_dir)
    assert not any("합성 자료" in w.value for w in at.warning)


def test_missing_data_offers_demo_button_that_switches_to_synthetic(monkeypatch, tmp_path):
    monkeypatch.delenv("SOXL_DASH_DEMO", raising=False)
    monkeypatch.setenv("SOXL_DASH_DATA_DIR", str(tmp_path))
    at = AppTest.from_file(APP, default_timeout=90).run()
    assert [b.label for b in at.button] == ["합성 자료로 둘러보기"]
    at.button[0].click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("실제 시세가 아닙니다" in w.value for w in at.warning)
    assert any("마지막 봉" in c.value for c in at.caption)
