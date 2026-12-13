"""구조 규칙을 소스 문자열로 검사한다 (요구사항 9.1, structure.md)."""
import re
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "soxl_dash"
FILES = sorted(SRC.rglob("*.py"))


def imports_alpaca(text: str) -> bool:
    return re.search(r"^\s*(from|import)\s+alpaca(\.|\s|$)", text, re.M) is not None


def test_only_alpaca_client_imports_alpaca():
    offenders = [str(f.relative_to(SRC)) for f in FILES if imports_alpaca(f.read_text())]
    assert offenders == ["data/alpaca_client.py"]


@pytest.mark.parametrize("needle", ["_get_marketdata", "._session", "._retry", "httpx"])
def test_no_sdk_private_attributes_or_httpx(needle):
    hits = [str(f.relative_to(SRC)) for f in FILES if needle in f.read_text()]
    assert hits == []


@pytest.mark.parametrize("pkg", ["core"])
def test_core_does_not_touch_network_files_or_streamlit(pkg):
    banned = ("streamlit", "alpaca", "requests", "socket", "open(", "read_parquet", "to_parquet", "pathlib")
    for f in (SRC / pkg).rglob("*.py"):
        text = f.read_text()
        assert not [b for b in banned if b in text], f"{f.name} 은 네트워크나 파일을 다루지 않아야 합니다"


def test_no_python_dotenv():
    assert not [f for f in FILES if "dotenv" in f.read_text()]


def test_network_is_blocked_in_tests():
    import socket

    with socket.socket() as s:
        with pytest.raises(RuntimeError):
            s.connect(("127.0.0.1", 9))


def test_only_ui_chart_imports_the_chart_component():
    offenders = [str(f.relative_to(SRC)) for f in FILES if "lightweight_charts_v5" in f.read_text()]
    assert offenders == ["ui/chart.py"]


def test_only_ui_package_imports_streamlit():
    offenders = [str(f.relative_to(SRC)) for f in FILES if re.search(r"^\s*(from|import)\s+streamlit", f.read_text(), re.M)]
    assert all(o.startswith("ui/") for o in offenders)
