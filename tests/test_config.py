from pathlib import Path

import pytest

from soxl_dash import config
from soxl_dash.config import (
    Credentials,
    MissingCredentials,
    SettingsMissing,
    load_credentials,
    load_settings,
    parse_env,
)

ROOT = Path(__file__).resolve().parents[1]
SECRET = "s3cr3t-VALUE-xyz"


# ---- parse_env -------------------------------------------------------------

def test_comments_and_blank_lines_ignored():
    text = "# comment\n\nA=1\n   # indented comment\nB=2\n"
    assert parse_env(text) == {"A": "1", "B": "2"}


def test_surrounding_quotes_removed_once():
    assert parse_env('A="x y"\nB=\'z\'\n') == {"A": "x y", "B": "z"}
    assert parse_env('A=""x""\n') == {"A": '"x"'}  # 바깥 한 쌍만


def test_mismatched_quotes_kept():
    assert parse_env('A="x\nB=y"\nC="x\'\n') == {"A": '"x', "B": 'y"', "C": "\"x'"}


def test_hash_inside_value_kept():
    assert parse_env("A=abc#def\n") == {"A": "abc#def"}


def test_no_variable_substitution():
    assert parse_env("A=1\nB=$A\nC=${A}\n") == {"A": "1", "B": "$A", "C": "${A}"}


def test_lines_without_equals_ignored():
    assert parse_env("junk\nA=1\n") == {"A": "1"}


def test_whitespace_around_key_and_value_stripped():
    assert parse_env("  A =  1  \n") == {"A": "1"}


def test_value_may_contain_equals():
    assert parse_env("A=b=c\n") == {"A": "b=c"}


def test_empty_value():
    assert parse_env("A=\n") == {"A": ""}


def test_crlf_lines():
    assert parse_env("A=1\r\nB=2\r\n") == {"A": "1", "B": "2"}


# ---- load_credentials ------------------------------------------------------

def _write_env(tmp_path, body):
    p = tmp_path / ".env"
    p.write_text(body)
    return p


def test_credentials_from_env_file(tmp_path):
    p = _write_env(tmp_path, f"APCA_API_KEY_ID=kid\nAPCA_API_SECRET_KEY={SECRET}\n")
    cred = load_credentials(p, environ={})
    assert cred.key_id == "kid"
    assert cred.secret_key == SECRET


def test_environment_wins_over_env_file(tmp_path):
    p = _write_env(tmp_path, "APCA_API_KEY_ID=fromfile\nAPCA_API_SECRET_KEY=fromfile\n")
    cred = load_credentials(
        p, environ={"APCA_API_KEY_ID": "fromenv", "APCA_API_SECRET_KEY": "envsecret"}
    )
    assert cred.key_id == "fromenv"
    assert cred.secret_key == "envsecret"


def test_empty_environment_value_filled_from_file(tmp_path):
    p = _write_env(tmp_path, "APCA_API_KEY_ID=fromfile\nAPCA_API_SECRET_KEY=fromfile\n")
    cred = load_credentials(p, environ={"APCA_API_KEY_ID": ""})
    assert cred.key_id == "fromfile"


def test_missing_file_uses_environment_only(tmp_path):
    cred = load_credentials(
        tmp_path / "nope.env",
        environ={"APCA_API_KEY_ID": "a", "APCA_API_SECRET_KEY": "b"},
    )
    assert (cred.key_id, cred.secret_key) == ("a", "b")


def test_missing_names_only_variable_names(tmp_path):
    p = _write_env(tmp_path, f"APCA_API_KEY_ID=kid\nAPCA_API_SECRET_KEY=\n")
    with pytest.raises(MissingCredentials) as ei:
        load_credentials(p, environ={})
    msg = str(ei.value)
    assert "APCA_API_SECRET_KEY" in msg
    assert "APCA_API_KEY_ID" not in msg
    assert "kid" not in msg


def test_both_missing_listed(tmp_path):
    with pytest.raises(MissingCredentials) as ei:
        load_credentials(tmp_path / "none", environ={})
    assert "APCA_API_KEY_ID" in str(ei.value) and "APCA_API_SECRET_KEY" in str(ei.value)


def test_repr_and_str_never_contain_values():
    cred = Credentials(key_id="kid-123", secret_key=SECRET)
    for text in (repr(cred), str(cred), f"{cred}", f"{cred!r}"):
        assert SECRET not in text and "kid-123" not in text


def test_load_credentials_does_not_leak_into_exception_on_partial(tmp_path):
    p = _write_env(tmp_path, f"APCA_API_KEY_ID={SECRET}\n")
    with pytest.raises(MissingCredentials) as ei:
        load_credentials(p, environ={})
    assert SECRET not in str(ei.value) and SECRET not in repr(ei.value)


# ---- load_settings ---------------------------------------------------------

def test_settings_missing_points_to_example(tmp_path):
    with pytest.raises(SettingsMissing) as ei:
        load_settings(tmp_path / "settings.toml")
    assert "settings.example.toml" in str(ei.value)


def test_example_settings_load():
    s = load_settings(ROOT / "config" / "settings.example.toml")
    assert s.symbols == ("SOXL", "SOXS")
    assert s.history_start == "2016-01-01"
    assert s.alpaca.requests_per_minute == 120
    assert s.alpaca.sip_delay_minutes == 16
    assert s.alpaca.refetch_days == 3
    assert s.alpaca.max_retries == 5
    assert s.audit.split_factor_tol == 0.005
    assert s.audit.split_return_sum_tol == 0.02
    assert s.audit.split_tol == 0.35
    assert s.audit.max_abs_adj_return == 0.40
    assert [(e.symbol, e.date, e.ratio) for e in s.audit.expected_reverse_splits] == [
        ("SOXS", "2026-03-05", 20.0),
        ("SOXS", "2026-07-15", 10.0),
    ]


def test_example_settings_chart_and_order_sections():
    s = load_settings(ROOT / "config" / "settings.example.toml")
    c = s.chart
    assert c.sma == (5, 20, 60, 120) and c.default_timeframe == "5Min" and c.include_extended is True
    assert (c.rsi_n, c.macd_fast, c.macd_slow, c.macd_signal) == (14, 12, 26, 9)
    assert (c.bollinger_n, c.bollinger_k, c.bollinger_on) == (20, 2.0, False)
    assert c.vwap_on and c.vwap_anchor == "regular" and c.warmup_multiple == 5
    assert s.order.amount_krw == 1_000_000 and s.order.usd_krw == 1500 and s.order.stop_loss == 0.034
    assert s.order.take_profits == (0.06, 0.10, 0.15)


def test_env_path_none_uses_environment_only(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("APCA_API_KEY_ID=fromfile\nAPCA_API_SECRET_KEY=fromfile\n")
    with pytest.raises(MissingCredentials):
        load_credentials(None, environ={})
    cred = load_credentials(None, environ={"APCA_API_KEY_ID": "a", "APCA_API_SECRET_KEY": "b"})
    assert cred.key_id == "a"
