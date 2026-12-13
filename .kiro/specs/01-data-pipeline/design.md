# 설계: 데이터 파이프라인 (스펙 01)

요구사항(`requirements.md`)은 바꾸지 않는다. 이 문서는 요구사항을 어떻게 만족시킬지와 요구사항 사이의 해석을 정한다. 근거 문서는 `docs/data-api.md` 4·9·10·11절, `docs/architecture.md` 1~4절, `docs/validation.md` 3·6절, `reference/algorithms_reference.py`다.

## 1. 요구사항 해석 (충돌 해소)

| # | 내용 | 결정 | 근거 |
|---|---|---|---|
| A | 용어집은 `after`를 "폐장~20:00"으로 쓰지만, 조기 폐장일의 애프터마켓은 17:00에 끝난다 | 조기 폐장일은 13:00~17:00이 `after`, 17:00~20:00은 `overnight`. 용어집은 일반일 기준으로 읽는다 | `data-api.md` 9절, `session_labels(after_end_min=...)` |
| B | 7.1의 `load_bars(symbol, start, end, sessions, adjusted)`에는 저장소 위치와 N분봉 인자가 없다 | `Store(data_dir)` 클래스의 메서드로 두고 `minutes: int = 1` 인자를 추가한다. 기본값에서는 요구사항의 시그니처와 같다 | 7.3 |
| C | 6.2의 "다시 받아 덮어쓴다"는 서버에서 사라진 봉의 삭제를 말하지 않는다 | (symbol, ts) 키로 덮어쓰기만 한다. 삭제하지 않는다 | 3.2 |
| D | 1.5는 `build-stats`를 말하지만 그 명령은 스펙 04에서 만든다 | 스펙 01의 `cli.py`는 `backfill`, `update`, `audit`만 만든다 | 사용자 결정 3, 4 |

스펙 01에서 만들지 않는 것: `data/research.py`, `data/registry.py`, 통계 캐시(모두 스펙 04).

## 2. 모듈과 의존

```
cli.py ──► data/backfill.py, update.py, audit.py ──► data/store.py ──► core/sessions.py, core/resample.py
              │                                         │
              └──► data/alpaca_client.py (alpaca 가져오는 유일한 파일)
              └──► data/retry.py (재시도·속도 제한, 순수 함수)
config.py: Settings(설정), Credentials(키)
```

- `core/`는 파일과 네트워크를 모른다. 입력은 DataFrame과 캘린더 DataFrame이다.
- `data/`가 파일을 읽어 `core/`에 넘기고, `data/`는 `core/`를 가져와도 된다.
- `reference/`는 `src/`에서 가져오지 않는다. 테스트만 가져와 대조한다.

## 3. 모듈별 설계

### 3.1 `config.py`

- `load_settings(path="config/settings.toml") -> Settings`. 파일이 없으면 `SettingsMissing` 예외를 던지고, `cli`가 `settings.example.toml` 복사 안내를 출력한다(1.4). `tomllib` 사용.
- `load_credentials(env_path=".env") -> Credentials`. `.env`를 직접 파싱한다(`KEY=VALUE` 줄, `#` 주석). python-dotenv를 쓰지 않는다. 두 키 중 빠진 변수 이름을 담은 `MissingCredentials`를 던진다. 예외 메시지와 `repr`에 값을 넣지 않는다(1.3). `Credentials.__repr__`은 `Credentials(***)`다.
- 키 검사는 `backfill`, `update`가 시작할 때만 한다(1.2, 1.5). `audit`와 테스트는 `load_credentials`를 부르지 않는다.

### 3.2 `data/retry.py` (alpaca를 가져오지 않는다)

| 함수 | 역할 |
|---|---|
| `RateLimiter(per_minute, clock, sleep)` | 슬라이딩 윈도우로 분당 호출 수 제한(2.5). `clock`, `sleep`을 주입해 테스트에서 가상 시간을 쓴다 |
| `call_with_retry(fn, max_retries, sleep, classify)` | `classify(exc)`가 `("rate_limit", wait_seconds)`, `("transient", None)`, `("fatal", None)`을 돌려준다. rate_limit은 `wait_seconds`만큼 기다려 같은 요청을 재시도(2.6), transient는 1, 2, 4, 8, 16초 백오프로 최대 5회(2.7), 그래도 실패하면 `RetryExhausted` |
| `fetch_all_pages(fetch_page)` | `fetch_page(token) -> (rows, next_token)`을 `next_token`이 없을 때까지 반복(2.4). 행이 `limit`보다 적게 와도 끝으로 보지 않는다 |

### 3.3 `data/alpaca_client.py`

`MarketDataSource` 프로토콜(`fetch_bars`, `fetch_daily`, `fetch_calendar`, `fetch_corporate_actions`)을 정의하고, `AlpacaSource`가 구현한다. 반환은 항상 우리 스키마의 DataFrame이다(`ts` UTC, `open ... vwap`, `feed`, `fetched_at`). 나머지 코드는 프로토콜만 안다. 테스트는 `FakeSource`를 쓴다(9.1, 9.3).

- 일봉의 `date`는 알파카 `t`를 ET로 바꾼 날짜다.
- `fetch_bars`는 `feed=sip`, `adjustment=raw`, `limit=10000`, `sort=asc`로 고정하고 `end`가 현재 16분 전보다 늦으면 잘라 낸다.
- `?` alpaca-py가 페이지를 알아서 이어 받는지, 429 응답 헤더를 예외로 노출하는지는 확인하지 못했다. 첫 작업(Task 1)에서 설치한 SDK의 소스를 읽고 정한다. 페이지 이어 받기를 우리가 직접 하려면 `fetch_all_pages` 뒤에 SDK의 낮은 수준 호출을 두거나 httpx를 쓴다. 후자는 새 의존성이라 확인을 받는다.

### 3.4 `core/sessions.py`

```python
def assign_trading_date(index_et: pd.DatetimeIndex, trading_dates: pd.DatetimeIndex) -> pd.Series
def assign_sessions(index_et: pd.DatetimeIndex, calendar: pd.DataFrame) -> np.ndarray
```

**거래일.** 봉의 ET 날짜 d와 분(minute of day) m에 대해 `trading_dates`(정렬된 거래일)에서 다음을 구한다.

- m ≥ 20:00이면 d보다 뒤의 첫 거래일 (`searchsorted(d, side="right")`)
- 그 밖에는 d를 포함해 이후 첫 거래일 (`side="left"`)

04:00 이전과 04:00~20:00이 같은 규칙이라 분기는 하나다. 월요일 21:00과 화요일 02:00은 모두 화요일, 금요일 21:00과 주말은 월요일이 된다(5.3). 캘린더 끝을 넘으면 `NaT`다.

**세션.** 캘린더에서 날짜별 `(close_min, after_end_min)`을 만든다. 일반일은 (960, 1200), 조기 폐장일은 (780, 1020). 일반일 그룹과 조기 폐장일 그룹을 각각 `session_labels`와 같은 식으로 라벨링하고, 캘린더에 없는 날짜의 봉은 모두 `overnight`로 덮어쓴다(5.5). 04:00~20:00 밖의 봉은 어느 경우에도 `overnight`다. 조기 폐장일의 17:00~20:00도 `overnight`다(해석 A). 세션 판정은 봉의 ET 날짜로 하고 `trading_date`로 하지 않는다. 월요일 21:00 봉의 거래일은 화요일이지만 세션은 `overnight`이므로 어긋나지 않는다.

### 3.5 `core/resample.py`

`resample_bars(bars, minutes, early_close_dates)`: 일반일 그룹과 조기 폐장일 그룹을 나눠 각각 참조 구현과 같은 식(세션 시작을 기준점으로 삼고 세션 경계를 넘지 않는다, vwap은 `sum(vwap×volume)/sum(volume)`)으로 묶고 합쳐 정렬한다. 참조 구현의 `resample_bars`는 폐장 시각 하나만 받기 때문에 조기 폐장일을 섞어 호출할 수 없다. 이 차이를 테스트(일반일만 있는 자료에서 참조와 완전히 같음, 조기 폐장일은 `regular_close_min=780`으로 호출한 참조와 같음)로 고정한다.

### 3.6 `data/store.py`

`Store(data_dir: Path)`

| 메서드 | 내용 |
|---|---|
| `write_bars(symbol, df) -> WriteResult(new, changed)` | `feed != "sip"`이면 `ValueError`(3.3). 연도(UTC `ts` 기준)별로 나눠 기존 파일과 합치고 (symbol, ts)에서 `fetched_at`이 늦은 행을 남긴다(3.2). 임시 파일에 쓴 뒤 `os.replace`로 바꾼다(3.4). `changed`는 키가 같고 OHLCV 중 하나가 다른 행 수 |
| `last_ts(symbol)` | 마지막 저장 시각. 없으면 `None` |
| `load_bars(symbol, start, end, sessions, adjusted, minutes=1)` | 3.7절 |
| `write_daily(symbol, raw_df, adj_df) -> DailyResult(changed_hash: bool)` | `adj_factor = adj_close / close` 계산, 종목별 `adj_factor_hash`를 파일 메타데이터에 저장, 이전 해시와 비교(4.2, 4.5) |
| `load_daily(symbol, start, end, adjusted)` | `adjusted=True`면 시가·고가·저가·종가 × `adj_factor`, 거래량 ÷ `adj_factor` |
| `write_calendar`, `load_calendar` | `data/calendar.parquet`: `date, open_utc, close_utc, is_early_close` |
| `write_corporate_actions`, `load_corporate_actions` | `data/corporate_actions.parquet` |

`adj_factor_hash`는 날짜순 `adj_factor`를 소수 10자리로 반올림해 `sha256`으로 만든 16진 문자열이다. 저장 위치는 `data/daily/symbol=<종목>/part.parquet`의 스키마 메타데이터다.

연도 파티션은 UTC 연도다. 12월 31일 ET 20:00 이후의 봉은 다음 해 파일에 들어가지만 읽을 때 기간으로 거르므로 영향이 없다.

### 3.7 읽기 경로 (`load_bars`)

1. 요청 기간을 UTC로 바꾸고 `ts` 기준으로 파티션을 읽는다(앞뒤 하루 여유를 두고 읽은 뒤 거른다).
2. `ts`를 `America/New_York`으로 바꿔 인덱스로 삼는다.
3. `assign_trading_date`, `assign_sessions`로 `trading_date`, `session`을 붙인다.
4. `adjusted=True`면 `trading_date`의 `adj_factor`를 가격에 곱하고 거래량을 나눈다(4.3). `adj_factor`가 없는 거래일(일봉이 아직 없는 최근 날짜)은 직전 값을 쓰지 않고 `NaN`으로 두고 경고를 한 번 출력한다.
5. `sessions`에 든 세션만 남기고, `minutes > 1`이면 `resample_bars`를 적용한다.
6. 봉인 구간 제한은 없다(7.5).

### 3.8 `data/backfill.py`, `data/update.py`

**백필.**

1. 월 단위 목록을 만든다. 각 단위의 `start`는 그 달 1일 00:00 UTC(첫 달은 `--start`), `end`는 다음 달 1일 00:00 UTC에서 1초를 뺀 시각이다. 알파카의 `end`가 양 끝 포함이라서다.
2. `data/_state/backfill.json`(`{"version": 1, "done": {"SOXL": ["2016-01", ...]}}`)의 완료 단위는 건너뛴다(2.3).
3. 요청 `end`를 `min(end, now − 16분)`으로 자른다. 자르지 않은 `end`로 받았을 때만, 그리고 `now`가 그 달의 끝에서 16분 넘게 지났을 때만 완료로 기록한다(2.9). 상태 파일은 임시 파일을 거쳐 교체한다.
4. 단위마다 `종목 기간 행수 마지막봉시각`을 한 줄 출력한다(2.8). `RetryExhausted`가 나면 멈춘 종목·월을 출력하고 종료 코드 1로 끝낸다(2.7).
5. 끝에서 일봉(raw, all), 캘린더, 기업 행위도 받아 저장한다(4.1, 4.4, 5.1). 캘린더 범위는 `history_start`부터 다음 해 12월 31일이다.

**증분 갱신.**

1. 종목별 `last_ts`가 없으면 "backfill을 먼저 실행하라"고 알리고 종료한다.
2. `now − last_ts > 30일`이면 `last_ts`가 속한 달부터 백필과 같은 월 단위 방식으로 받는다(6.4). 완료 기록 규칙도 같다.
3. 아니면 `start = min(last_ts, 최근 3거래일 첫날 전날 20:00 ET)`, `end = now − 16분`으로 한 번에 받는다(6.1, 6.2). 최근 3거래일은 캘린더에서 읽는다.
4. 종목별로 새 행 수, 바뀐 행 수, 마지막 봉 시각을 출력한다(6.3). `adj_factor` 해시가 바뀌면 그 사실을 출력한다(4.5).
5. 하루치 갱신은 분봉 요청 종목당 1회, 일봉 4회, 캘린더·기업 행위 각 1회이고, 10초 안에 끝나는지는 실제 실행에서 시간을 재서 보고한다(6.5). 테스트로 보장하지 않는다.

### 3.9 `data/audit.py`

검사마다 `CheckResult(name, kind, passed, summary, detail)`를 돌려준다. `kind`는 `judge`(판정) 또는 `info`(정보)이고, `info`의 `passed`는 `None`이다. `audit.run(store, settings) -> AuditReport`는 순수하게 저장된 자료만 읽는다. `render_markdown`이 `docs/gates/gate1-<날짜>.md`를 쓰고(8.5), `cli audit`은 실패한 판정이 하나라도 있으면 종료 코드 1로 끝낸다(8.6).

**검사 기간.** 첫 저장일부터 마지막으로 완전히 끝난 거래일(폐장 + 16분이 지난 날)까지다. 진행 중인 거래일은 누락으로 세지 않는다. 보고서 머리에 기간과 "봉인 구간(2026-01~2026-12) 포함"을 적는다(8.9).

| 검사 | 구분 | 통과 기준 |
|---|---|---|
| 거래일 누락 | 판정 | 누락 0 (캘린더 거래일 중 `regular` 봉이 없는 날) |
| 중복 | 판정 | 저장 파일을 중복 제거 없이 읽어 (symbol, ts) 중복 0 |
| 가격 정합성 | 판정 | `low ≤ min(open, close)`, `max(open, close) ≤ high`, `volume ≥ 0`, 결측 없음, 위반 0 |
| 역분할 전후 | 판정 | 아래 설명 |
| 서머타임 주 | 판정 | 전환일이 든 주(월~금)의 거래일마다 09:30 ET 봉이 있다 |
| 조기 폐장 | 판정 | 조기 폐장일마다 13:00 ET 이후 `regular`로 분류된 봉이 0 |
| 일간 수익률 상관 | 판정 | 두 종목 조정 일간 수익률(날짜 교집합)의 상관 ≤ −0.98. 넘으면 실패, 기준은 바꾸지 않고 `|r_SOXL + r_SOXS|`가 큰 10일을 두 수익률과 조정 계수와 함께 나열(8.8) |
| vwap 범위 | 정보 | 저가와 고가 사이가 아닌 봉 수 |
| 정규장 결측률 | 정보 | 날짜별 (정규장 분 수 − 봉 수) ÷ 정규장 분 수, 연도별 분포. 정규장 분 수는 일반일 390, 조기 폐장일 210 |
| 분봉과 일봉 대조 | 정보 | 정규장 1분봉으로 만든 일별 고가·저가가 일봉과 같은 비율, 차이 분포, 거래량 합 ÷ 일봉 거래량 분포 |
| 분 단위 일관성 | 정보 | 두 종목 1분 수익률 부호가 반대인 비율 |
| 이상값 | 정보 | 1분 수익률 절대값 > 10%인 봉 목록 |

**역분할 판정 (문서에 없던 기준이라 제안값을 둔다).** 사건 날짜와 비율은 설정의 `[audit.reverse_splits]`(SOXS 2026-03-05 비율 20, 2026-07-15 비율 10)에서 읽고, 기업 행위 표와 일치하는지도 보고한다. 사건일 E에 대해 다음을 모두 만족하면 통과다.

- 원시 종가 비율 `close(E−1) / close(E)`가 비율 × (1 ± `split_tol`) 안에 있다. 기본 `split_tol = 0.35`. 3배 인버스 ETF의 하루 변동(±30% 안팎)을 허용하는 값이다
- E의 조정 수익률 `adj_close(E)/adj_close(E−1) − 1`의 절대값이 `max_abs_adj_return` 이하다. 기본 0.40
- 사건 전후 5거래일의 원시 종가, `adj_factor`, 조정 수익률을 표로 출력한다(8.3)

`?` 임계값 0.35와 0.40은 내가 정한 값이고 실제 SOXS 자료로 확인하지 않았다. 감사의 첫 실행에서 실제 값을 본 뒤 `config/settings.toml`에서 조정할 수 있다. 다만 기준을 바꾸면 이유를 관문 기록에 적는다.

수동 항목(5거래일 증권사 일봉 대조)은 자동으로 못 하므로 보고서 끝에 체크박스와 입력란으로 남긴다.

## 4. 설정 추가 (`config/settings.example.toml`)

```toml
[audit]
split_tol = 0.35
max_abs_adj_return = 0.40

[[audit.reverse_splits]]
symbol = "SOXS"
date = "2026-03-05"
ratio = 20

[[audit.reverse_splits]]
symbol = "SOXS"
date = "2026-07-15"
ratio = 10
```

## 5. 의존성 (확인 필요)

`alpaca-py`, `pandas`, `numpy`, `pyarrow`, `pytest`. DuckDB는 스펙 01에서 쓰지 않는다(감사 집계는 pandas로 충분). python-dotenv와 httpx는 쓰지 않는다. 이 컴퓨터에는 `uv`가 없고 `python3`는 3.13.1이다. `uv` 설치가 필요하다.

## 6. 테스트 계획 (요구사항 → 테스트)

모든 테스트는 합성 자료와 `FakeSource`를 쓰고 네트워크와 키를 쓰지 않는다. 합성 응답의 형식은 알파카 문서 기준이며, 키를 받은 뒤 첫 실제 호출에서 대조한다.

| 요구사항 | 테스트 파일 | 확인할 것 |
|---|---|---|
| 1.1~1.5 | `tests/test_config.py` | 키 누락 시 변수 이름만 담은 예외, 예외·`repr`에 키 값 없음, settings 없음 안내, `audit` 경로가 키를 읽지 않음 |
| 2.4, 2.5, 2.6, 2.7 | `tests/data/test_retry.py` | 페이지 3개 이어 받기와 중간 페이지 적게 오는 경우, 분당 한도(가상 시계), 429 대기 후 같은 요청, 5xx 백오프 5회 후 `RetryExhausted` |
| 2.2, 2.3, 2.8, 2.9 | `tests/data/test_backfill.py` | 중단 후 이어 받기(완료 단위 건너뜀), 진행 중인 달은 기록하지 않음, 달이 지난 직후 15분 시점은 기록하지 않고 16분 넘으면 기록 |
| 3.1~3.5 | `tests/data/test_store.py` | 열과 경로, 중복 제거(늦은 `fetched_at` 승리), `feed=iex` 거부, 쓰기 도중 예외에서 기존 파일 보존, 빈 분을 채우지 않음, `new`/`changed` 집계 |
| 4.1~4.5 | `tests/data/test_adjust.py` | `adj_factor` 계산, 가격×계수와 거래량÷계수, 역분할일 전후 조정 수익률이 이어짐, 새 배당이 들어오면 해시가 바뀜 |
| 5.1~5.5 | `tests/core/test_sessions.py` | 참조 `session_labels`와 일반일 전체 일치, 조기 폐장일 13:00·17:00 경계, 서머타임 전환 주 09:30 ET, 거래일 규칙(월요일 21:00과 화요일 02:00이 같은 화요일, 금요일 21:00·토요일·일요일 21:00은 월요일, 월요일 휴장이면 화요일), 캘린더에 없는 날짜는 `overnight` |
| 6.1~6.4 | `tests/data/test_update.py` | 마지막 저장 이후와 최근 3거래일 덮어쓰기, 사라진 봉은 삭제하지 않음, 30일 초과 시 월 단위, 새 행·바뀐 행 출력 |
| 7.1~7.5 | `tests/data/test_store_read.py`, `tests/core/test_resample.py` | 인덱스·열 규약, 참조 `resample_bars`와 일치(일반일), 조기 폐장일 혼합, 5분·15분·30분·60분 세션 경계, 봉인 구간(2026)을 읽어도 제한이 없음 |
| 8.1~8.9 | `tests/data/test_audit.py` | 각 검사가 일부러 망가뜨린 자료에서 실패하고 정상 자료에서 통과, 정보 항목은 실패를 만들지 않음, 상관 기준 미달 시 상위 10일 나열, 보고서 파일과 종료 코드, "봉인 구간 포함" 문구 |
| 9.1 | `tests/test_imports.py` | `alpaca`를 가져오는 파일이 `data/alpaca_client.py` 하나뿐 (소스 파일 문자열 검사) |
| 9.3 | `conftest.py` | 소켓 연결을 막아 네트워크를 쓰는 테스트는 실패시킨다 |

성능(7.4의 5거래일 0.5초)은 합성 자료(1분봉 약 4,800행)로 시간을 재서 보고하고, 6.5와 2절의 백필 15분 목표는 실제 실행에서 재서 보고한다.

## 7. 열린 결정

기본안으로 진행하되 바꾸려면 알려 달라.

1. **페이지 이어 받기.** 기본안: SDK 소스를 읽은 뒤 SDK 호출을 `fetch_page`로 감싸고, 이어 받기 루프는 우리 쪽(`fetch_all_pages`)에 둔다. SDK가 낮은 수준 호출을 노출하지 않으면 그때 httpx 추가 여부를 묻는다.
2. **역분할 감사 임계값** 0.35, 0.40. 첫 실행에서 실측한 뒤 조정한다.
3. **의존성과 `uv` 설치.** 5절의 다섯 개와 `uv` 설치를 승인해 달라.
