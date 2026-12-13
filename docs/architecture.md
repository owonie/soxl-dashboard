# 구조

## 1. 한눈에

```
Alpaca REST ──► data/ (받기·저장·감사) ──► data/*.parquet
                                              │
                         core/ (세션·리샘플·지표·비용·브래킷) ◄─┘
                                              │
              panels/ (오늘의 상황·유형 A·유형 B·마감 30분)   strategies/ (규칙 10개)
                                              │                      │
                                   validation/ (무작위 기준선·DSR·PBO·시도 기록)
                                              │
                                   ui/ (Streamlit 화면, 차트)
```

의존 방향은 위에서 아래로만 흐른다. `core/`, `panels/`, `strategies/`, `validation/`은 Streamlit과 네트워크를 가져오지 않고 파일도 다루지 않는다. 파일을 읽고 쓰는 일은 `data/`만 하고, `cli.py`와 `ui/`가 `data/`에서 읽은 자료를 계산 함수에 넘긴다. `ui/`는 계산을 하지 않고 계산 결과(DataFrame)를 그리기만 한다.

## 2. 폴더

```
soxl-dashboard/
├── pyproject.toml
├── .env                      # 키. 커밋하지 않는다
├── config/
│   ├── settings.toml         # 지표 기간, 비용, 임계값, 화면 기본값
│   └── preregistration.toml  # 사전 등록한 규칙 (관문 3)
├── src/soxl_dash/
│   ├── config.py             # 설정과 환경 변수 읽기
│   ├── cli.py                # backfill, update, audit, build-stats
│   ├── data/
│   │   ├── alpaca_client.py  # alpaca-py를 감싸는 유일한 파일
│   │   ├── backfill.py       # 기간을 나눠 받기, 이어 받기
│   │   ├── update.py         # 마지막 저장 시각 이후만 받기
│   │   ├── store.py          # Parquet 쓰기·읽기, 중복 제거
│   │   ├── calendar.py       # 거래일, 개장·폐장 시각
│   │   ├── corporate_actions.py
│   │   ├── adjust.py         # 일별 조정 계수
│   │   ├── audit.py          # 관문 1 검사
│   │   ├── research.py       # 탐색 계산용 읽기. 봉인 구간 보호
│   │   └── registry.py       # 시도 기록 (추가만)
│   ├── core/
│   │   ├── sessions.py       # 세션 라벨, 거래일
│   │   ├── resample.py
│   │   ├── indicators.py
│   │   ├── costs.py
│   │   ├── bracket.py
│   │   ├── regimes.py
│   │   └── stats.py          # Wilson 구간, 조건부 표, 부트스트랩
│   ├── panels/
│   │   ├── today.py
│   │   ├── type_a.py
│   │   ├── type_b.py
│   │   └── last30.py
│   ├── strategies/           # 규칙 하나에 파일 하나, 공통 인터페이스
│   ├── validation/
│   │   ├── random_benchmark.py
│   │   ├── dsr.py
│   │   ├── pbo.py
│   │   ├── power.py
│   │   └── verdict.py        # 판정
│   └── ui/
│       ├── app.py
│       ├── chart.py          # 차트 컴포넌트를 부르는 유일한 파일
│       └── pages/
├── tests/                    # src 구조를 그대로 따른다
├── reference/                # 참조 구현. 수정하지 않는다
├── data/                     # 커밋하지 않는다
└── docs/
```

## 3. 저장 스키마

모든 시각은 UTC로 저장한다. ET와 KST는 읽을 때 만든다.

### `data/bars_1m/symbol=SOXL/year=2026/part.parquet`

| 열 | 형식 | 설명 |
|---|---|---|
| ts | timestamp(UTC) | 봉 시작 시각 |
| open, high, low, close | float64 | 원시(비조정) 가격 |
| volume | float64 | 주식 수 |
| trade_count | int64 | 체결 건수 |
| vwap | float64 | 봉 안의 거래량 가중 평균가 |
| feed | string | `sip` 또는 `iex` |
| fetched_at | timestamp(UTC) | 받은 시각 |

기본 키는 (symbol, ts)다. 같은 키가 다시 들어오면 `fetched_at`이 늦은 쪽을 남긴다. 저장소에는 `feed = sip`만 영구 저장하고, IEX 봉은 6단계에서 메모리에만 둔다.

### `data/daily/symbol=SOXL/part.parquet`

| 열 | 설명 |
|---|---|
| date | 거래일 |
| open, high, low, close, volume | 원시 일봉 |
| adj_close | `adjustment=all`로 받은 종가 |
| adj_factor | `adj_close / close` |

파일 메타데이터에 종목별 `adj_factor` 전체의 해시(`adj_factor_hash`)를 넣는다. 배당이나 분할이 새로 생기면 과거 계수가 모두 바뀌고 이 해시도 바뀐다.

### `data/calendar.parquet`

date, open_utc, close_utc, is_early_close.

### `data/corporate_actions.parquet`

symbol, type, ex_date, old_rate, new_rate, 받은 원문(JSON 문자열).

### `data/stats/<패널>/<규칙 해시>.parquet`

패널 통계의 계산 결과. 규칙(설정)의 해시, 데이터의 마지막 거래일, 조정 계수의 해시를 파일 메타데이터에 넣는다. 셋 중 하나가 바뀌면 다시 계산한다.

### `data/_state/backfill.json`

백필에서 끝난 종목·월의 목록. 완전히 지난 달만 적는다. 진행 중인 달은 적지 않는다.

### `data/registry/trials.jsonl`

한 줄에 시도 하나. 추가만 하고 고치지 않는다. 필드는 `validation.md` 6절.

## 4. 읽기 경로

`store.load_bars(symbol, start, end, sessions, adjusted)` 하나로 통일한다.

1. Parquet에서 기간을 읽는다
2. `ts`를 `America/New_York`으로 바꿔 인덱스로 삼는다
3. 캘린더로 `trading_date`와 `session`(pre, regular, after, overnight)을 붙인다
4. `adjusted=True`면 가격 열에 그날의 `adj_factor`를 곱하고 거래량은 나눈다
5. 요청한 세션만 남긴다

`load_bars`와 `load_daily`에는 봉인 구간 제한이 없다. 차트, 오늘의 상황, 감사, 사전 등록한 기본 규칙의 계산이 전체 기간을 읽는다. 탐색 계산(사전 등록 파일에 없는 규칙이나 파라미터)은 `data/research.py`의 `load_research_bars(..., unseal=False)`로만 읽는다. 이 함수는 `unseal=True`가 없으면 설계·검증 구간만 돌려주고, `unseal=True` 호출을 시도 기록에 남긴다.

원시 가격과 조정 가격을 쓰는 곳은 고정이다.

| 용도 | 가격 |
|---|---|
| 차트 (당일, 최근 며칠) | 원시. 역분할일을 넘는 구간을 그릴 때만 조정 |
| 하루 안의 수익률 (유형 A, 마감 30분) | 원시 |
| 날짜를 넘는 수익률 (유형 B, 일봉 지표, 국면) | 조정 |
| 비용 계산 (스프레드, 주식 수) | 반드시 원시 |

## 5. 설정

`config/settings.toml`이 유일한 설정 파일이고, 코드에 숫자를 직접 쓰지 않는다. `.env`에는 키와 환경 선택만 둔다.

```
APCA_API_KEY_ID=
APCA_API_SECRET_KEY=
ALPACA_PAPER=true
ALPACA_LIVE_FEED=iex
```

## 6. 성능 기준

| 작업 | 목표 |
|---|---|
| 최초 백필 (2종목, 11년, 1분봉) | 15분 이내 |
| 증분 갱신 | 10초 이내 |
| 차트 화면 첫 표시 (5거래일, 1분봉) | 2초 이내 |
| 패널 통계 재계산 (규칙 1개, 전체 기간) | 60초 이내, 결과는 Parquet에 저장해 재사용 |
| 장중 갱신 1회 | 1초 이내 |

화면에서 무거운 계산을 하지 않는다. 패널 통계는 `build-stats` 명령이 미리 만들어 두고, 화면은 읽기만 한다.

## 7. 오류 처리

| 상황 | 동작 |
|---|---|
| 키 없음 | 시작할 때 한 줄로 알리고 종료. 키 값은 어디에도 출력하지 않는다 |
| HTTP 429 | 응답의 `X-RateLimit-*` 헤더를 보고 기다렸다가 재시도 |
| HTTP 403 (구독 범위 밖) | 최근 15분 SIP를 요청한 경우다. `end`를 16분 전으로 당기거나 `feed=iex`로 다시 요청 |
| HTTP 5xx, 네트워크 오류 | 지수 백오프로 최대 5회 |
| 백필 중단 | 종목·월 단위로 끝난 곳을 기록해 두고 다음 실행에서 이어 받는다 |
| 화면에서 데이터가 오래됨 | 마지막 봉 시각과 경과 시간을 화면 상단에 표시 |

## 8. 테스트

| 종류 | 내용 |
|---|---|
| 참조 대조 | `core/`, `validation/`의 함수가 `reference/`와 같은 값을 낸다 |
| 미래 참조 | 자료를 t에서 자른 결과의 마지막 값이 전체 자료로 계산한 t 시점 값과 같다 |
| 손계산 | 지표와 브래킷은 손으로 계산한 작은 예제를 통과한다 |
| 계약 | Alpaca 응답을 녹화한 고정 자료로 받기·페이지 처리·중복 제거를 검사한다. 테스트는 네트워크를 쓰지 않는다 |
| 감사 | `audit` 명령이 관문 1의 항목을 표로 출력한다 |

`uv run pytest -q`가 1분 안에 끝나야 한다.
