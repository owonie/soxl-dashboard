---
inclusion: always
---
# 기술

## 스택

| 영역 | 선택 |
|---|---|
| 언어 | Python 3.12 이상, 타입 힌트 필수 |
| 패키지 | uv, `pyproject.toml`, 잠금 파일 커밋 |
| 시세 | Alpaca Market Data (무료 Basic), 공식 SDK alpaca-py |
| 저장 | Parquet (pyarrow), 조회는 DuckDB 또는 pandas |
| 계산 | pandas, numpy. 정규분포 함수는 표준 라이브러리 `statistics.NormalDist` |
| UI | Streamlit (1.43.2 이상), 부분 갱신은 `st.fragment(run_every=…)` |
| 차트 | TradingView Lightweight Charts v5, `streamlit-lightweight-charts-v5` 컴포넌트 |
| 테스트 | pytest |

새 의존성을 넣기 전에 이유를 설명하고 확인을 받는다. 버전은 설치 시점의 최신 안정판으로 잡아 잠근다.

## 명령

```
uv sync
uv run python -m soxl_dash.cli backfill --start 2016-01-01
uv run python -m soxl_dash.cli update
uv run python -m soxl_dash.cli audit
uv run python -m soxl_dash.cli build-stats
uv run streamlit run src/soxl_dash/ui/app.py
uv run pytest -q
uv run pytest reference -q
```

## 비밀 값

- Alpaca 키는 `.env`의 `APCA_API_KEY_ID`, `APCA_API_SECRET_KEY`에서만 읽는다
- 키 값을 코드, 테스트, 로그, 예외 메시지, 화면, 문서, 스티어링, 스펙에 쓰지 않는다
- `.env`와 `data/`는 커밋하지 않는다
- 테스트는 네트워크를 쓰지 않는다. Alpaca 응답은 고정 자료로 대신한다

## 설정

숫자(지표 기간, 익절·손절 폭, 비용, 임계값, 갱신 주기)는 `config/settings.toml`에 두고 코드에 직접 쓰지 않는다. 사전 등록한 규칙은 `config/preregistration.toml`에 있고, 한 번 커밋한 버전은 고치지 않고 새 버전을 추가한다.

## 코드 규칙

- 시각은 항상 tz-aware. 저장은 UTC, 세션 판정은 `America/New_York`, 표시는 `Asia/Seoul`
- 함수는 DataFrame을 받아 DataFrame이나 Series를 돌려주고 입력을 바꾸지 않는다
- 난수는 `numpy.random.default_rng(seed)`만 쓴다. 전역 난수 상태를 쓰지 않는다
- 계산 함수마다 테스트를 먼저 쓴다. `reference/algorithms_reference.py`에 같은 함수가 있으면 그 결과와 대조한다
- `reference/` 폴더는 수정하지 않는다

## 근거 문서

- 전체 그림과 관문: `docs/GUIDE.md`
- 구조와 저장 스키마: `docs/architecture.md`
- API 규격: `docs/data-api.md`
- 공식과 정의: `docs/algorithms.md`
- 판정 기준: `docs/validation.md`
