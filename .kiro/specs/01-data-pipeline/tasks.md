# 구현 계획: 데이터 파이프라인 (스펙 01)

**목표:** 요구사항 1~9를 만족하는 `backfill`, `update`, `audit` 명령과 읽기 함수를 만든다.
**구조:** 순수 로직(`core/`)에서 시작해 저장소, 외부 호출, 명령 순서로 쌓는다. 설계는 `design.md`.
**원칙:** 모든 작업은 실패하는 테스트, 구현, 통과, 커밋 순서다. 커밋은 로컬에만 하고 push하지 않는다. 테스트는 키와 네트워크 없이 돈다. 새 의존성은 넣지 않는다.

각 작업의 공통 절차(작업마다 반복해서 쓰지 않는다):

1. 아래 "테스트" 목록의 테스트를 먼저 쓴다.
2. `uv run pytest <파일> -q`로 실패를 확인한다(모듈이 없어서 실패해도 된다).
3. 최소 구현으로 통과시킨다.
4. `uv run pytest -q` 전체가 통과하는지 확인한다.
5. `git add`, `git commit`. 메시지는 `feat(<모듈>): ...` 형식이다.

- [ ] **T1 설정과 `.env` 파서** (요구사항 1)
  - 생성: `src/soxl_dash/config.py`, `tests/test_config.py`
  - 테스트: 주석·빈 줄 무시 / 값 양끝 따옴표 한 쌍 제거, 짝이 안 맞으면 유지 / 값 중간의 `#` 유지 / `$VAR` 치환 안 함 / `=` 없는 줄 무시 / 환경 변수가 `.env`보다 우선 / 키 누락 시 변수 이름만 담은 `MissingCredentials` / 예외 메시지와 `repr`에 값이 없음 / `settings.toml` 없으면 `SettingsMissing`과 복사 안내 / `load_settings`가 `settings.example.toml`의 `[alpaca]`, `[audit]` 값을 읽음
  - 함께 고칠 것: `config/settings.example.toml`에 `[audit]` 추가

- [ ] **T2 세션과 거래일** (요구사항 5)
  - 생성: `src/soxl_dash/core/__init__.py`, `core/sessions.py`, `tests/conftest.py`(`reference` 가져오기), `tests/core/test_sessions.py`
  - 테스트: 일반일 전체가 참조 `session_labels`와 같음 / 조기 폐장일 13:00·17:00 경계가 `regular_close_min=780, after_end_min=1020`의 참조와 같음 / 캘린더에 없는 날짜는 `overnight` / 월요일 21:00과 화요일 02:00이 같은 화요일 / 금요일 21:00, 토요일, 일요일 21:00은 월요일 / 월요일 휴장이면 화요일 / 04:00~20:00 봉이 휴장일이면 이후 첫 거래일 / 서머타임 전환 주(2026-03-08 주, 2026-11-01 주)에 09:30 ET 봉이 `regular`이고 UTC가 13:30(서머타임)·14:30(표준시) / 캘린더 끝 이후는 `NaT`

- [ ] **T3 리샘플** (요구사항 7.3)
  - 생성: `core/resample.py`, `tests/core/test_resample.py`
  - 테스트: 일반일만 있는 자료에서 5·15·30·60분이 참조 `resample_bars`와 같음 / 정규장 60분봉이 09:30, 10:30, ... 15:30 / 세션 경계를 넘지 않음 / 조기 폐장일 포함 자료에서 일반일은 `regular_close_min=960`, 조기 폐장일은 `780`으로 호출한 참조와 같음 / 입력을 바꾸지 않음

- [ ] **T4 재시도와 속도 제한** (요구사항 2.5~2.7)
  - 생성: `data/__init__.py`, `data/retry.py`, `tests/data/test_retry.py`
  - 테스트: `estimate_requests`(0행→1, 9,999→1, 10,000→2) / `RateLimiter`가 가상 시계에서 분당 120을 넘지 않음 / `parse_reset_wait`(Unix 시각, 남은 초, 숫자 아님, 없음, 과거 시각, 상한 120초) / 429 대기 후 같은 호출 재시도 / 헤더 없는 429는 1, 2, 4, 8, 16초 백오프 / `transient` 5회 뒤 `RetryExhausted`(원인 연결) / `fatal`은 재시도 없이 즉시 전파

- [ ] **T5 저장소: 1분봉 쓰기** (요구사항 3)
  - 생성: `data/store.py`, `tests/data/test_store.py`
  - 테스트: 경로 `bars_1m/symbol=SOXL/year=2026/part.parquet`와 열 구성 / (symbol, ts) 중복에서 늦은 `fetched_at` 승리 / `feed="iex"`는 `ValueError`이고 파일이 생기지 않음 / 쓰기 중 예외(`os.replace` 직전 강제 실패)에서 기존 파일 보존 / 빈 분을 채우지 않음 / `WriteResult.new`, `changed` 집계 / UTC 연도 경계(12-31 ET 21:00 봉이 다음 해 파일) / `last_ts`

- [ ] **T6 저장소: 일봉, 조정 계수, 캘린더, 기업 행위** (요구사항 4, 5.1)
  - 수정: `data/store.py`. 생성: `tests/data/test_adjust.py`
  - 테스트: `adj_factor = adj_close/close` / 해시가 같은 입력에서 같고 계수가 하나라도 바뀌면 달라짐 / 파일 메타데이터에 `adj_factor_hash` 저장, 이전 해시와 다르면 `changed_hash=True` / `load_daily(adjusted=True)`가 가격×계수, 거래량÷계수 / 역분할일을 넘는 조정 수익률이 이어짐(합성 자료, 20:1) / 캘린더 왕복(`is_early_close` 보존) / 기업 행위 왕복

- [ ] **T7 저장소: `load_bars`** (요구사항 7)
  - 수정: `data/store.py`. 생성: `tests/data/test_store_read.py`
  - 테스트: 인덱스가 `America/New_York` tz-aware이고 열이 `open, high, low, close, volume, vwap, trade_count, trading_date, session` / `sessions` 필터 / `adjusted=True`가 `trading_date`의 계수를 곱함, 계수 없는 날짜는 `NaN`과 경고 / `minutes=5` / 봉인 구간(2026)을 읽어도 제한이 없음 / 5거래일 1분봉 읽기 시간 측정(보고용)

- [ ] **T8 Alpaca 클라이언트와 계약 테스트** (요구사항 2.4, 9.1)
  - 생성: `data/alpaca_client.py`, `tests/data/test_alpaca_client.py`
  - 테스트: `requests.Session.request`를 가짜로 바꿔 ① 두 페이지 이어 받기 ② 429가 계속되면 요청 4번 뒤 `APIError`, `status_code`와 `response.headers` 읽기 ③ 500은 요청 1번 뒤 `APIError` ④ `ConnectionError`는 감싸지지 않음 / `time.sleep`은 가짜로 바꿔 건너뜀 / `classify`(429, 504, 500, 401, 403, `ConnectionError`, `Timeout`) / 일봉 날짜가 ET / 캘린더가 ET로 해석되어 UTC로 바뀜 / 기업 행위 평탄화 / `end`가 현재 16분 전으로 잘림 / 요청 파라미터에 `feed=sip`, `adjustment=raw`, `limit` 없음

- [ ] **T9 백필** (요구사항 2)
  - 생성: `data/backfill.py`, `tests/data/test_backfill.py`, `tests/data/fakes.py`(`FakeSource`)
  - 테스트: 월 단위 목록과 `end = 다음 달 1일 − 1초` / 중단 후 이어 받기가 완료 단위를 건너뜀 / 진행 중인 달은 기록하지 않음 / 달이 지난 지 15분이면 기록하지 않고 16분 넘으면 기록 / 상태 파일이 임시 파일을 거쳐 교체됨 / `RetryExhausted` 때 멈춘 종목·월을 알림 / 단위마다 출력 한 줄 / 일봉·캘린더·기업 행위도 저장

- [ ] **T10 증분 갱신** (요구사항 6)
  - 생성: `data/update.py`, `tests/data/test_update.py`
  - 테스트: 마지막 저장 이후와 최근 3거래일을 다시 받아 덮어씀 / 서버에서 사라진 봉은 지우지 않음 / 30일 초과면 월 단위 방식 / `last_ts`가 없으면 안내 후 종료 / 새 행 수·바뀐 행 수·마지막 봉 시각 출력 / `adj_factor` 해시가 바뀌면 출력

- [ ] **T11 감사** (요구사항 8)
  - 생성: `data/audit.py`, `tests/data/test_audit.py`
  - 테스트: 7절 설계의 검사 12개를 각각 정상 자료(통과)와 망가뜨린 자료(실패)로 / 정보 항목은 실패를 만들지 않음 / 역분할 판정: 계수 비 20±0.5% 경계, 조정 수익률 합 2%p 경계, 기업 행위 표에 사건 없음, 기대 사건과 날짜가 다를 때 보고 / 상관 −0.98 경계와 미달 시 상위 10일 나열 / 보고서 마크다운에 기간과 "봉인 구간(2026-01~2026-12) 포함" / 판정 실패가 있으면 종료 코드 1

- [ ] **T12 명령줄** (요구사항 1.2, 1.4, 1.5, 8.5, 8.6)
  - 생성: `cli.py`, `tests/test_cli.py`
  - 테스트: `audit`이 키 없이 실행됨 / `backfill`, `update`는 키가 없으면 변수 이름만 출력하고 종료 코드 1 / `settings.toml` 없으면 안내 / `audit`이 `docs/gates/gate1-<날짜>.md`를 씀 / 출력과 파일에 키 값이 없음

- [ ] **T13 전체 확인**
  - 생성: `tests/test_imports.py`, 소켓을 막는 `conftest.py` 항목
  - 테스트: `alpaca`를 가져오는 `src` 파일이 `data/alpaca_client.py` 하나 / `src`에 `_get_marketdata`, `_session`, `_retry`, `httpx` 없음 / 모든 테스트가 소켓 없이 통과
  - 실행: `uv run pytest -q`와 `uv run pytest reference -q`, 소요 시간 기록(목표 1분 이내)
  - 보고: 요구사항별 충족 표, 실제 키가 있어야 확인되는 항목(첫 백필 시간, `update` 10초, 429 헤더 형식, 실제 응답 형식, 감사 결과), 알려진 한계

키를 받은 뒤의 순서(구현 범위 밖): `.env` 작성 → `backfill --start 2016-01-01` → `audit` → `docs/gates/`에 결과 기록 → 수동 대조 5거래일.
