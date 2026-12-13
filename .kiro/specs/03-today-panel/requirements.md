# Requirements Document

## Introduction

장에 들어가기 전에 보는 "오늘의 상황" 화면이다. 오늘이 평소와 무엇이 다른지를 과거와 비교한 숫자로 보여 준다. 예측하지 않고 현재 상태만 서술한다. 이 스펙의 끝에는 관문 3(규칙을 먼저 기록)이 있다. 유형 A·B와 성적표의 규칙을 숫자를 보기 전에 파일로 고정한다.

전제: 스펙 02 완료, 관문 2 통과.

참조 문서: `docs/algorithms.md` 3절, 9절, `docs/validation.md` 2~3절, `reference/algorithms_reference.py`의 `regime_labels`, `ibs`, `atr`.

## Glossary

- **Today_Panel**: 오늘의 상황 화면과 `panels/today.py`
- **같은 시각**: 개장 후 경과 분이 같은 시점
- **기준일**: 장중이면 오늘, 장이 닫혀 있으면 가장 최근 거래일
- **사전 등록 파일**: `config/preregistration.toml`
- **1R**: 손절 폭 3.4%

## Requirements

### Requirement 1: 상황 요약

**User Story:** 사용자로서, 화면 하나에서 두 종목의 오늘 상태를 보고 싶다.

#### Acceptance Criteria

1. THE Today_Panel SHALL SOXL과 SOXS 각각에 대해 `docs/algorithms.md` 3절의 값(전일 종가, 등락률, 갭, 프리마켓 범위, 당일 범위, 범위 분위, 장중 IBS, VWAP 거리, 거래대금 배수, 일봉 ATR, 지수 추정 등락)을 보여 준다.
2. THE Today_Panel SHALL 값마다 계산에 쓴 마지막 봉 시각을 알 수 있게 화면 상단에 기준 시각(KST, ET)을 표시한다.
3. WHILE 장이 닫혀 있는 동안, THE Today_Panel SHALL 가장 최근 거래일의 마감 기준 값을 보여 주고 "마감 기준"이라고 표시한다.
4. WHILE 프리마켓인 동안, THE Today_Panel SHALL 정규장 값(갭, 당일 범위, 장중 IBS, VWAP 거리, 거래대금 배수)을 비워 두고 프리마켓 등락률과 범위를 보여 준다.
5. THE Today_Panel SHALL 계산을 `panels/today.py`에서 하고 화면 코드에서는 하지 않는다.

### Requirement 2: 과거와 비교

**User Story:** 사용자로서, 오늘의 범위와 거래대금이 평소 대비 어느 정도인지 알고 싶다.

#### Acceptance Criteria

1. THE Today_Panel SHALL 범위 분위를 최근 60거래일의 같은 시각까지 범위와 비교해 계산하고, 오늘은 비교 집합에 넣지 않는다.
2. THE Today_Panel SHALL 거래대금 배수를 최근 20거래일의 같은 시각 누적 거래대금 중앙값 대비로 계산한다.
3. THE Today_Panel SHALL 거래대금을 원시 `volume × vwap`으로 계산한다.
4. THE Today_Panel SHALL 비교에 쓴 거래일 수를 값 옆에 표시한다.
5. IF 비교할 거래일이 설정한 수의 절반보다 적으면, THEN THE Today_Panel SHALL 그 값을 "표본 부족"으로 표시한다.

### Requirement 3: 국면

**User Story:** 사용자로서, 오늘이 추세와 변동성으로 보아 어떤 장인지 알고 싶다.

#### Acceptance Criteria

1. THE Today_Panel SHALL 종목별로 추세(up, down)와 변동성(low, mid, high) 라벨을 보여 주고, 결과가 `reference`의 `regime_labels`와 같아야 한다.
2. THE Today_Panel SHALL 국면을 전일까지의 조정 일봉만으로 계산한다.
3. THE Today_Panel SHALL 라벨 옆에 근거 값(전일 종가와 20일 평균의 차이, 20일 실현변동성과 그 분위)을 표시한다.
4. THE Today_Panel SHALL 과거 모든 거래일의 국면 라벨을 `data/stats/regimes.parquet`에 저장해 이후 패널이 쓰게 한다.

### Requirement 4: 가격표

**User Story:** 사용자로서, 지금 가격에서 손절가와 익절가가 얼마인지 바로 보고 싶다.

#### Acceptance Criteria

1. THE Today_Panel SHALL 종목별로 현재가 기준 −3.4%, +6%, +10%, +15%의 가격을 센트 단위로 보여 준다.
2. THE Today_Panel SHALL 주문 금액과 환율로 계산한 주식 수와, 손절 한 번의 손실액(원, 달러)을 보여 준다.
3. THE Today_Panel SHALL 손절 폭 3.4%가 일봉 ATR의 몇 배인지, 오늘 범위가 ATR의 몇 배인지 보여 준다.

### Requirement 5: 미래를 보지 않는다

**User Story:** 사용자로서, 이 화면의 숫자가 그 시각에 실제로 알 수 있던 정보만으로 만들어졌기를 바란다.

#### Acceptance Criteria

1. THE Today_Panel SHALL 임의의 과거 시각 t를 받아 그 시각 기준의 값을 계산하는 함수 `snapshot(symbol, t)`를 제공한다.
2. THE 테스트 SHALL t 이후의 봉을 모두 지운 자료로 계산한 `snapshot`과 전체 자료로 계산한 `snapshot`이 같음을 여러 시각에서 확인한다.
3. THE 테스트 SHALL 당일 종가를 바꿔도 당일의 국면 라벨이 바뀌지 않음을 확인한다.

### Requirement 6: 사전 등록

**User Story:** 사용자로서, 통계를 보기 전에 규칙을 파일로 고정하고 싶다. 숫자를 본 뒤에 규칙을 고치면 그 숫자는 증거가 아니게 된다. 이것이 관문 3이다.

#### Acceptance Criteria

1. THE 시스템 SHALL `config/preregistration.toml`의 형식을 정의한다: 버전, 작성일, 유형 A 규칙, 유형 B 규칙, 마감 30분 규칙, 성적표 전략 10개의 규칙과 파라미터, 비용 모델, 판정 임계값, 자료 분할.
2. THE 시스템 SHALL `config/preregistration.example.toml`의 기본안으로 초안을 만들고, 사용자가 확인하기 전에는 확정하지 않는다.
3. THE 시스템 SHALL 규칙 묶음마다 내용의 해시를 계산하는 함수를 제공한다.
4. WHEN 통계나 백테스트가 실행되면, THE 시스템 SHALL 사용한 규칙의 버전과 해시를 결과와 함께 저장한다.
5. IF 커밋된 버전의 내용이 바뀌었으면(해시 불일치), THEN THE 시스템 SHALL 경고하고 새 버전으로 추가하라고 안내한다.
6. THE Today_Panel SHALL 화면 아래에 현재 적용 중인 규칙 버전과 작성일을 표시한다.

### Requirement 7: 표현

**User Story:** 사용자로서, 화면이 판단을 대신하지 않고 사실만 보여 주기를 바란다.

#### Acceptance Criteria

1. THE Today_Panel SHALL 값을 서술형으로만 표시하고 방향을 권하는 문구나 색을 쓰지 않는다. 색은 등락의 부호에만 쓴다.
2. THE Today_Panel SHALL 가정에 기대는 값(지수 추정 등락, 환율)에 "가정"이라고 표시한다.
3. THE Today_Panel SHALL 1초 안에 표시된다.
