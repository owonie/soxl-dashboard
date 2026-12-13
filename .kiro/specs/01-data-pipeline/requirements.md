# Requirements Document

## Introduction

SOXL·SOXS의 과거 분봉을 Alpaca에서 받아 Mac의 로컬 저장소에 쌓고, 매일 이어 받고, 믿을 수 있는지 검사하는 데이터 파이프라인이다. 이후 모든 화면과 통계가 이 저장소만 읽는다. 이 스펙이 끝나면 `docs/GUIDE.md`의 관문 1(데이터 감사)을 통과해야 한다.

참조 문서: `docs/data-api.md`, `docs/architecture.md` 3~4절, `reference/algorithms_reference.py`의 `session_labels`, `resample_bars`.

## Glossary

- **Data_Pipeline**: `src/soxl_dash/data/`와 `cli.py`의 데이터 명령 전체
- **Store**: Parquet 파일로 된 로컬 저장소와 그 읽기·쓰기 함수
- **SIP**: 미국 전체 거래소 통합 시세. **IEX**: 한 거래소의 시세
- **원시 가격**: 분할·배당을 반영하지 않은 가격. **조정 가격**: 반영한 가격
- **거래일**: 캘린더가 장이 열린다고 한 날짜(ET)
- **세션**: pre(04:00~09:30 ET), regular(09:30~폐장), after(폐장~20:00), overnight(그 밖)

## Requirements

### Requirement 1: 설정과 키

**User Story:** 사용자로서, 키와 설정을 한곳에만 두고 싶다. 그래야 키가 새지 않고 숫자를 바꾸기 쉽다.

#### Acceptance Criteria

1. WHEN 프로그램이 시작되면, THE Data_Pipeline SHALL `.env`에서 `APCA_API_KEY_ID`와 `APCA_API_SECRET_KEY`를 읽고 `config/settings.toml`에서 나머지 설정을 읽는다.
2. IF 네트워크가 필요한 명령(`backfill`, `update`)을 실행하는데 키가 없거나 비어 있으면, THEN THE Data_Pipeline SHALL 어떤 변수가 없는지 한 줄로 알리고 0이 아닌 종료 코드로 끝낸다.
3. THE Data_Pipeline SHALL 키 값을 로그, 예외 메시지, 표준 출력, 파일 어디에도 쓰지 않는다.
4. IF `config/settings.toml`이 없으면, THEN THE Data_Pipeline SHALL `config/settings.example.toml`을 복사하라고 안내하고 끝낸다.
5. THE Data_Pipeline SHALL 저장된 자료만 읽는 명령(`audit`, `build-stats`)과 모든 테스트를 키 없이 실행할 수 있게 한다.

### Requirement 2: 최초 백필

**User Story:** 사용자로서, 명령 한 번으로 2016년부터의 1분봉을 모두 받고 싶다. 그래야 과거 통계를 낼 수 있다.

#### Acceptance Criteria

1. WHEN 사용자가 `backfill --start 2016-01-01`을 실행하면, THE Data_Pipeline SHALL SOXL과 SOXS의 1분봉을 `feed=sip`, `adjustment=raw`로 시작일부터 현재 16분 전까지 받는다.
2. THE Data_Pipeline SHALL 요청을 종목·월 단위로 나누고, 끝난 단위를 `data/_state/backfill.json`에 기록한다.
3. WHEN 중단된 백필을 다시 실행하면, THE Data_Pipeline SHALL 끝난 단위를 건너뛰고 나머지만 받는다.
4. THE Data_Pipeline SHALL 응답에 `next_page_token`이 없을 때까지 이어 받는다.
5. THE Data_Pipeline SHALL 분당 요청 수를 설정값(기본 120) 이하로 유지한다.
6. IF SDK의 자체 재시도 뒤에도 429이면, THEN THE Data_Pipeline SHALL 응답 헤더의 재설정 시각까지 기다린 뒤 그 단위를 다시 받는다.
7. IF 응답이 5xx이거나 연결이 끊기면, THEN THE Data_Pipeline SHALL 지수 백오프로 최대 5회 다시 시도하고, 그래도 실패하면 어느 단위에서 멈췄는지 알리고 끝낸다.
8. WHILE 백필이 진행되는 동안, THE Data_Pipeline SHALL 단위마다 종목, 기간, 받은 행 수, 마지막 봉 시각을 출력한다.
9. THE Data_Pipeline SHALL 그 달이 완전히 지났고(현재 시각이 그 달의 끝에서 16분 넘게 지남) 마지막 요청의 `end`가 그 달의 끝 이후였을 때만 그 단위를 끝난 것으로 기록한다. 진행 중인 달은 끝난 것으로 기록하지 않으며, 그 뒤의 구간은 `update`가 마지막 저장 시각부터 이어 받는다.

### Requirement 3: 저장

**User Story:** 사용자로서, 받은 봉이 중복이나 손실 없이 한 형식으로 저장되기를 바란다. 그래야 어느 화면이든 같은 숫자를 본다.

#### Acceptance Criteria

1. THE Store SHALL 1분봉을 `data/bars_1m/symbol=<종목>/year=<연도>/` 아래 Parquet로 저장하고, 열은 `ts`(UTC), `open`, `high`, `low`, `close`, `volume`, `trade_count`, `vwap`, `feed`, `fetched_at`으로 한다.
2. THE Store SHALL (symbol, ts)를 기본 키로 삼고, 같은 키가 다시 들어오면 `fetched_at`이 늦은 행만 남긴다.
3. THE Store SHALL `feed`가 `sip`인 봉만 영구 저장한다.
4. THE Store SHALL 쓰기를 임시 파일에 한 뒤 이름을 바꾸는 방식으로 해서, 쓰는 도중 중단되어도 기존 파일이 깨지지 않게 한다.
5. THE Store SHALL 체결이 없던 분의 봉을 만들어 넣지 않는다.

### Requirement 4: 일봉과 조정 계수

**User Story:** 사용자로서, 역분할이 있어도 날짜를 넘는 수익률이 끊기지 않기를 바란다. SOXS는 2026년에 역분할을 두 번 했다.

#### Acceptance Criteria

1. WHEN `backfill`이나 `update`가 실행되면, THE Data_Pipeline SHALL 두 종목의 일봉을 `adjustment=raw`와 `adjustment=all`로 전체 기간 받아 저장한다.
2. THE Data_Pipeline SHALL 거래일마다 `adj_factor = adj_close / close`를 계산해 저장한다.
3. WHEN 조정 가격을 요청받으면, THE Store SHALL 원시 가격에 그 봉이 속한 거래일의 `adj_factor`를 곱하고 거래량은 나눈다.
4. THE Data_Pipeline SHALL 기업 행위(`reverse_split`, `forward_split`, `cash_dividend`)를 받아 `data/corporate_actions.parquet`에 저장한다.
5. WHEN 일봉을 갱신하면, THE Data_Pipeline SHALL 종목별 `adj_factor` 전체의 해시를 계산해 `data/daily/`의 메타데이터에 저장하고, 이전 해시와 다르면 그 사실을 출력한다.

### Requirement 5: 캘린더와 세션

**User Story:** 사용자로서, 봉마다 어느 거래일의 어느 세션인지 붙어 있기를 바란다. 조기 폐장일과 서머타임에도 맞아야 한다.

#### Acceptance Criteria

1. THE Data_Pipeline SHALL 2016-01-01부터 다음 해 말까지의 거래일과 개장·폐장 시각을 받아 `data/calendar.parquet`에 저장한다.
2. WHEN 봉을 읽으면, THE Store SHALL 봉 시작 시각(ET)과 그 거래일의 폐장 시각으로 `session`을 붙이고, 결과가 `reference`의 `session_labels`와 같아야 한다.
3. THE Store SHALL `trading_date`를 봉 시작 시각(ET)에 따라 붙인다: 04:00 이전의 봉은 그 날짜를 포함해 이후 첫 거래일, 04:00~20:00의 봉은 그 날짜(그 날짜가 거래일이 아니면 이후 첫 거래일), 20:00 이후의 봉은 그 날짜보다 뒤의 첫 거래일. 월요일 20:00부터 화요일 04:00까지의 봉은 모두 화요일이고, 금요일 20:00 이후와 주말의 봉은 다음 주 첫 거래일이다.
4. WHERE 조기 폐장일이면, THE Store SHALL 캘린더의 폐장 시각 이후 봉을 `regular`로 분류하지 않는다.
5. THE Store SHALL 캘린더에 없는 날짜의 봉을 `overnight`로 분류한다.

### Requirement 6: 증분 갱신

**User Story:** 사용자로서, 매일 명령 한 번으로 어제까지의 봉을 채우고 싶다.

#### Acceptance Criteria

1. WHEN 사용자가 `update`를 실행하면, THE Data_Pipeline SHALL 종목별 마지막 저장 시각 이후부터 현재 16분 전까지의 1분봉을 받는다.
2. THE Data_Pipeline SHALL 최근 3거래일의 봉을 다시 받아 덮어쓴다.
3. WHEN 갱신이 끝나면, THE Data_Pipeline SHALL 종목별로 새로 들어온 행 수, 바뀐 행 수, 마지막 봉 시각을 출력한다.
4. IF 마지막 저장 시각이 30일보다 오래되었으면, THEN THE Data_Pipeline SHALL 백필과 같은 월 단위 방식으로 받는다.
5. THE Data_Pipeline SHALL 갱신을 10초 안에 끝낸다(하루치 기준).

### Requirement 7: 읽기

**User Story:** 개발자로서, 봉을 읽는 길이 하나이기를 바란다. 그래야 화면마다 다른 숫자가 나오지 않는다.

#### Acceptance Criteria

1. THE Store SHALL `load_bars(symbol, start, end, sessions, adjusted)`를 제공하고, 결과의 인덱스는 `America/New_York` tz-aware 봉 시작 시각, 열은 `open, high, low, close, volume, vwap, trade_count, trading_date, session`으로 한다.
2. THE Store SHALL `load_daily(symbol, start, end, adjusted)`를 제공한다.
3. WHEN N분봉을 요청받으면, THE Store SHALL 1분봉을 세션 경계를 넘지 않게 묶고, 결과가 `reference`의 `resample_bars`와 같아야 한다.
4. THE Store SHALL 5거래일의 1분봉을 0.5초 안에 읽는다.
5. THE Store SHALL `load_bars`와 `load_daily`에 봉인 구간 제한을 두지 않는다. 차트, 오늘의 상황, 감사가 최근 자료를 읽어야 하기 때문이다. 봉인 구간 보호는 탐색 계산이 쓰는 연구용 읽기 함수에 둔다(스펙 04·05, `docs/validation.md` 3절).

### Requirement 8: 데이터 감사

**User Story:** 사용자로서, 받은 데이터를 믿어도 되는지 한 번에 확인하고 싶다. 이것이 관문 1이다.

#### Acceptance Criteria

1. WHEN 사용자가 `audit`를 실행하면, THE Data_Pipeline SHALL `docs/data-api.md` 11절의 검사 항목을 모두 계산해 항목별 결과를 표로 출력하고, 판정 항목에는 통과 여부를, 정보 항목에는 "정보"를 표시한다.
2. THE Data_Pipeline SHALL 거래일 누락, 중복 키, 가격 정합성 위반이 하나라도 있으면 실패로 표시하고 해당 행을 나열한다.
3. THE Data_Pipeline SHALL SOXS의 2026-03-05와 2026-07-15 전후 5거래일에 대해 원시 종가, 조정 계수, 조정 수익률을 출력한다.
4. THE Data_Pipeline SHALL 정규장 1분봉에서 만든 일별 고가·저가·거래량을 일봉과 비교해 일치율과 차이의 분포를 출력한다.
5. THE Data_Pipeline SHALL 감사 결과를 `docs/gates/gate1-<날짜>.md`로 저장한다.
6. IF 실패한 판정 항목이 있으면, THEN THE Data_Pipeline SHALL 0이 아닌 종료 코드로 끝낸다.
7. THE Data_Pipeline SHALL 판정 항목(거래일 누락, 중복, 가격 정합성, 역분할 전후 조정, 서머타임 주의 첫 봉, 조기 폐장, 두 종목의 일간 수익률 상관)만으로 통과 여부를 정하고, 정보 항목(정규장 결측률, 이상값, 분봉과 일봉의 일치율, vwap 범위, 분 단위 부호 일치율)은 값만 보고한다.
8. IF 두 종목의 조정 일간 수익률 상관이 −0.98보다 크면, THEN THE Data_Pipeline SHALL 실패로 표시하고, 두 수익률의 합의 절대값이 큰 거래일 10개를 각 수익률, 조정 계수와 함께 나열한다.
9. THE Data_Pipeline SHALL 감사 보고서에 검사한 기간을 적고 "봉인 구간(2026-01~2026-12) 포함"이라고 적는다.

### Requirement 9: 테스트

**User Story:** 개발자로서, 네트워크 없이 파이프라인을 검사하고 싶다.

#### Acceptance Criteria

1. THE Data_Pipeline SHALL Alpaca를 부르는 코드를 `data/alpaca_client.py` 한 파일에 두고, 나머지는 그 파일의 함수를 통해서만 데이터를 받는다.
2. THE 테스트 SHALL 고정 자료로 페이지 이어 받기, 중복 제거, 덮어쓰기, 중단 후 이어 받기, 조기 폐장일 세션, 서머타임 전환 주, 역분할일 조정을 검사한다.
3. THE 테스트 SHALL 실제 API를 부르지 않는다.
