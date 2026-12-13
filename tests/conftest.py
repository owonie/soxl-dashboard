import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# reference/ 는 src/ 에서 가져오지 않는다. 테스트만 가져와 대조한다.
sys.path.insert(0, str(ROOT / "reference"))


import socket

import pytest


@pytest.fixture(autouse=True)
def _block_network(monkeypatch):
    """모든 테스트에서 소켓 연결을 막는다. 실제 API 를 부르면 즉시 실패한다 (요구사항 9.3)."""

    def refuse(self, *args, **kwargs):
        raise RuntimeError("테스트에서는 네트워크를 쓸 수 없습니다")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
