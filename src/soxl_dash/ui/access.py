"""공개 서버에서 실제 자료를 보여 주기 전의 접근 확인. 비밀번호가 설정되지 않으면 아무도 통과하지 못한다."""
from __future__ import annotations

import hmac


def check_password(entered: str | None, expected: str | None) -> bool:
    if not expected or entered is None:
        return False
    return hmac.compare_digest(entered.encode("utf-8"), expected.encode("utf-8"))
