import pandas as pd

from soxl_dash.panels.freshness import freshness_lines

NOW = pd.Timestamp("2026-12-14 15:00", tz="UTC")  # 10:00 ET / 00:00 KST(+1)


def ts(s):
    return pd.Timestamp(s, tz="UTC")


def lines(**kw):
    base = dict(now=NOW, last_confirmed=ts("2026-12-14 14:44"), last_provisional=ts("2026-12-14 14:59"),
                trading=True, live_feed="iex", error=None, error_at=None, notice=None)
    base.update(kw)
    return freshness_lines(**base)


def test_shows_confirmed_provisional_and_now_in_kst_with_et():
    text = "\n".join(lines())
    assert "확정 구간 마지막 봉: 2026-12-14 23:44 KST (09:44 ET)" in text
    assert "잠정 구간 마지막 봉: 2026-12-14 23:59 KST (09:59 ET)" in text
    assert "현재 시각: 2026-12-15 00:00 KST (10:00 ET)" in text
    assert "15분 지연" in text and "IEX 잠정" in text


def test_no_iex_trades_for_five_minutes_message():
    text = "\n".join(lines(last_provisional=ts("2026-12-14 14:52")))
    assert "최근 8분 IEX 체결 없음, 확정 시세는 15분 지연" in text
    assert "IEX 체결 없음" not in "\n".join(lines(last_provisional=ts("2026-12-14 14:57")))


def test_no_provisional_at_all_during_trading_hours_counts_from_confirmed_end():
    text = "\n".join(lines(last_provisional=None))
    assert "IEX 체결 없음, 확정 시세는 15분 지연" in text


def test_outside_trading_hours_no_iex_warning():
    text = "\n".join(lines(trading=False, last_provisional=None))
    assert "IEX 체결 없음" not in text


def test_error_line_shows_time_and_reason_and_keeps_old_data_note():
    text = "\n".join(lines(error="ConnectionError", error_at=ts("2026-12-14 14:58")))
    assert "마지막 갱신 실패 2026-12-14 23:58 KST: ConnectionError" in text and "이전 데이터를 그대로 보여 줍니다" in text


def test_sip_feed_mode_drops_delay_and_provisional_wording():
    text = "\n".join(lines(live_feed="sip", last_provisional=None))
    assert "15분 지연" not in text and "잠정" not in text and "IEX" not in text


def test_notice_is_included():
    assert any("구독을 확인" in l for l in lines(notice="SIP 실시간 구독을 확인하세요(403)."))
