from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from soxl_dash.config import Credentials, load_settings
from soxl_dash.data.store import Store
from soxl_dash.ui import access, hosted
from soxl_dash.ui.demo_data import build_demo_store
from tests.data.fakes import FakeSource

ROOT = Path(__file__).resolve().parents[2]
APP = str(ROOT / "src/soxl_dash/ui/app.py")
NOW = pd.Timestamp("2026-12-12 12:00", tz="UTC")


def fake_source(tmp_path) -> FakeSource:
    """합성 저장소의 내용을 그대로 돌려주는 가짜 Alpaca."""
    demo = build_demo_store(tmp_path / "server", days=30)
    bars = {s: demo.load_all_bars_raw(s) for s in ("SOXL", "SOXS")}

    def daily(symbol, adjustment):
        d = demo.load_daily(symbol, "1900-01-01", "2200-01-01").reset_index()
        raw = d[["date", "open", "high", "low", "close", "volume"]]
        adj = raw.copy()
        adj["close"] = d["adj_close"]
        return raw if adjustment == "raw" else adj

    return FakeSource(bars=bars, daily=daily, calendar=demo.load_calendar(), corporate=demo.load_corporate_actions())


# ---- access ------------------------------------------------------------------

def test_check_password_constant_time_and_exact():
    assert access.check_password("pw-123", "pw-123") is True
    for bad in ("", "pw-124", "PW-123", "pw-123 ", None):
        assert access.check_password(bad, "pw-123") is False
    assert access.check_password("anything", "") is False  # 비밀번호가 설정되지 않았으면 누구도 통과하지 못한다


# ---- hosted store ---------------------------------------------------------------

def test_build_hosted_store_backfills_one_year_into_a_temp_dir(tmp_path):
    src = fake_source(tmp_path)
    settings = load_settings(ROOT / "config" / "settings.example.toml")
    path = hosted.build_hosted_store(settings, Credentials("k", "s"), source=src, now=NOW)
    store = Store(path)
    assert store.last_ts("SOXL") is not None and not store.load_calendar().empty
    first_start = min(c[1] for c in src.bar_calls)
    assert first_start == pd.Timestamp("2025-12-12", tz="UTC") or first_start.year == 2025  # 약 1년 전부터


def test_refresh_store_adds_nothing_when_server_has_nothing_new(tmp_path):
    src = fake_source(tmp_path)
    settings = load_settings(ROOT / "config" / "settings.example.toml")
    path = hosted.build_hosted_store(settings, Credentials("k", "s"), source=src, now=NOW)
    before = Store(path).last_ts("SOXL")
    hosted.refresh_store(path, settings, source=src, now=NOW)
    assert Store(path).last_ts("SOXL") == before


# ---- 앱 ----------------------------------------------------------------------------

@pytest.fixture()
def hosted_env(monkeypatch, tmp_path):
    src = fake_source(tmp_path)
    monkeypatch.setenv("SOXL_DASH_HOSTED", "1")
    monkeypatch.delenv("SOXL_DASH_DEMO", raising=False)
    monkeypatch.setenv("APCA_API_KEY_ID", "kid-test")
    monkeypatch.setenv("APCA_API_SECRET_KEY", "secret-test")
    monkeypatch.setattr(hosted, "make_source", lambda credentials, settings: src)
    hosted.build_hosted_store.__globals__["_BUILT"] = None
    return monkeypatch


def test_hosted_without_password_setting_refuses_to_show_data(hosted_env):
    hosted_env.delenv("APP_PASSWORD", raising=False)
    at = AppTest.from_file(APP, default_timeout=90).run()
    assert not at.exception
    assert any("APP_PASSWORD" in e.value for e in at.error)
    assert not list(at.caption) and not at.dataframe


def test_hosted_requires_password_before_any_data(hosted_env):
    hosted_env.setenv("APP_PASSWORD", "open-sesame")
    at = AppTest.from_file(APP, default_timeout=90).run()
    assert not at.exception
    assert at.text_input[0].label == "비밀번호"
    assert not [c for c in at.caption if "마지막 봉" in c.value]
    at.text_input[0].set_value("wrong").run()
    assert any("맞지 않습니다" in e.value for e in at.error)
    assert not [c for c in at.caption if "마지막 봉" in c.value]


def test_hosted_correct_password_shows_real_data_screen_without_demo_banner(hosted_env):
    hosted_env.setenv("APP_PASSWORD", "open-sesame")
    at = AppTest.from_file(APP, default_timeout=120).run()
    at.text_input[0].set_value("open-sesame").run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("마지막 봉" in c.value for c in at.caption)
    assert not any("합성 자료" in w.value for w in at.warning)


def test_hosted_missing_keys_shows_message_without_leaking(hosted_env):
    hosted_env.setenv("APP_PASSWORD", "open-sesame")
    hosted_env.delenv("APCA_API_KEY_ID")
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.text_input[0].set_value("open-sesame").run()
    assert not at.exception
    text = " ".join(e.value for e in at.error)
    assert "APCA_API_KEY_ID" in text and "secret-test" not in text
