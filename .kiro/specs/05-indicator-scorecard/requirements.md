# Requirements Document

## Introduction

교과서에 나오는 지표 규칙 10개(T1~T7, S1~S3)가 SOXL·SOXS에서 비용을 빼고도 무작위 진입보다 나았는지 판정하는 성적표다. 목적은 좋은 전략을 찾는 것이 아니라, 차트 위의 지표를 어느 정도 믿어도 되는지 알아보는 것이다. 대부분 기각될 것으로 예상하고 만든다. 끝나면 관문 5(판정 기록)를 통과해야 한다.

전제: 스펙 04 완료, 관문 4 통과. 전략 10개의 규칙과 판정 임계값이 `config/preregistration.toml`에 확정되어 있다.

참조 문서: `docs/algorithms.md` 7~8절, `docs/validation.md` 전체, `reference/algorithms_reference.py`의 `random_benchmark`, `sharpe`, `deflated_sharpe`, `pbo_cscv`, `bootstrap_mean_ci`, `min_detectable_sharpe`.

## Glossary

- **Engine**: 목표 포지션 계열을 거래 목록으로 바꾸는 공통 체결 엔진
- **Strategy**: `strategies/`의 규칙 하나. 목표 포지션(+1 SOXL, −1 SOXS, 0 없음)만 만든다
- **Scorecard**: 성적표 계산 모듈과 화면
- **Registry**: 시도 기록 `data/registry/trials.jsonl`
- **B3**: 조건을 맞춘 무작위 진입 기준선
- **봉인 구간**: 2026-01~2026-12

## Requirements

### Requirement 1: 체결 엔진

**User Story:** 개발자로서, 모든 전략이 같은 체결·비용 규칙으로 평가되기를 바란다. 그래야 전략 사이의 차이가 규칙의 차이뿐이다.

#### Acceptance Criteria

1. THE Engine SHALL 5분봉마다의 목표 포지션 계열을 받아, 봉 i의 목표를 봉 i+1의 시가에 체결한다.
2. THE Engine SHALL 목표가 +1이면 SOXL을, −1이면 SOXS를 고정 주문 금액만큼 사고, 목표가 바뀌면 보유 종목을 판 뒤 새 종목을 산다.
3. THE Engine SHALL 사전 등록 파일의 진입 허용 시간 밖에서 나온 새 진입을 무시하고, 청산 시각에 보유분을 모두 판다.
4. THE Engine SHALL 체결 가격에 각 종목의 원시 가격을 쓰고 비용을 스펙 04의 비용 모델로 계산한다.
5. THE Engine SHALL 손절과 목표가 있는 규칙에 스펙 04의 브래킷 시뮬레이터를 쓴다.
6. THE Engine SHALL 거래 목록(종목, 진입·청산 시각과 가격, 주식 수, 총수익률, 순수익률, 청산 사유)과 일별 순수익률 계열을 돌려준다.
7. THE Engine SHALL 체결 지연을 봉 수로 받는 인자를 제공한다(기본 1, 스트레스 2).
8. THE 테스트 SHALL 목표 포지션 계열을 한 봉 미래로 옮기면 결과가 달라지고, 봉 i 이후의 가격을 바꿔도 봉 i까지의 거래가 바뀌지 않음을 확인한다.

### Requirement 2: 전략 10개

**User Story:** 사용자로서, 차트에 올려 두는 지표들의 교과서 규칙이 실제로 통했는지 알고 싶다.

#### Acceptance Criteria

1. THE Strategy SHALL `target_position(bars_5m) -> Series` 형태의 함수 하나로 구현되고, 체결 가격과 비용을 직접 다루지 않는다.
2. THE 시스템 SHALL T1(MACD 교차), T2(MACD 히스토그램 수렴), T3(RSI), T4(EMA 교차), T5(볼린저 밴드), T6(VWAP 돌파), T7(ADX/DMI), S1(개장 범위 돌파), S2(장중 모멘텀), S3(평균 회귀 오버나이트)를 사전 등록 파일의 규칙과 파라미터대로 구현한다.
3. THE Strategy SHALL 지표를 스펙 02의 `core/indicators.py`로 계산한다.
4. THE Strategy SHALL 파라미터를 사전 등록 파일에서 읽고 코드에 숫자를 쓰지 않는다.
5. THE 테스트 SHALL 전략마다 손으로 만든 작은 가격 계열에서 기대한 봉에 신호가 나오는지, 미래 참조 검사를 통과하는지 확인한다.
6. IF 사전 등록 파일에 없는 전략이나 파라미터로 실행하면, THEN THE 시스템 SHALL 그 실행을 탐색(계층 2)으로 분류한다.

### Requirement 3: 통계량

**User Story:** 사용자로서, 전략마다 같은 지표로 비교하고 싶다.

#### Acceptance Criteria

1. THE Scorecard SHALL 전략마다 `docs/validation.md` 5절의 통계량(순수익, 거래당 기대값(%와 R), 승률과 Wilson 구간, 손익비, 이익 계수, 연율 샤프, 소르티노, 최대 낙폭, 예상 손실, 평균의 부트스트랩 구간)을 계산한다.
2. THE Scorecard SHALL 통계량을 일별 순수익률 계열에서 계산하고 복리를 쓰지 않는다.
3. THE Scorecard SHALL 비용 전 값과 비용 후 값을 모두 계산하고 비용 후 값을 기본으로 보여 준다.
4. THE Scorecard SHALL 거래 수, 거래가 있던 날 수, 기간을 함께 보여 준다.
5. THE Scorecard SHALL 비교 기준으로 현금(B0)과 각 종목의 정규장 시가 매수·종가 매도(B1)를 같은 형식으로 보여 준다.

### Requirement 4: 무작위 대비

**User Story:** 사용자로서, 전략의 수익이 진입 시점을 고른 덕인지 그냥 그 시간대에 들어가서인지 구별하고 싶다.

#### Acceptance Criteria

1. THE Scorecard SHALL 전략의 거래마다 같은 종목, 같은 진입 시각, 같은 보유 시간, 같은 청산 규칙으로 모든 거래일에 진입했을 때의 순수익률 모음을 만든다.
2. THE Scorecard SHALL 그 모음에서 10,000번 뽑아 무작위 평균의 분포를 만들고, 전략의 백분위와 단측 p값을 계산한다. 씨앗은 고정한다.
3. WHERE 전략이 하루에 여러 번 거래하면, THE Scorecard SHALL 날짜 단위로 뽑아 일별 순수익률의 평균을 비교한다.
4. THE Scorecard SHALL 전략의 평균과 무작위 분포의 평균, 5%·95%·99.5% 지점을 함께 보여 준다.

### Requirement 5: DSR과 PBO

**User Story:** 사용자로서, 여러 개를 시험해서 우연히 좋아 보이는 것을 걸러 내고 싶다.

#### Acceptance Criteria

1. THE Scorecard SHALL DSR을 `reference`의 `deflated_sharpe`와 같은 방식으로 계산하고, 시도 횟수와 샤프의 분산을 Registry에서 읽는다.
2. THE Scorecard SHALL 전략 10개의 기본 설정과 각 파라미터를 0.8배·1.2배로 바꾼 이웃 설정의 일별 수익률 행렬로 PBO를 계산하고, 결과가 `reference`의 `pbo_cscv`와 같아야 한다.
3. THE Scorecard SHALL 자료 길이에서 검출 가능한 최소 연율 샤프를 함께 보여 준다.

### Requirement 6: 스트레스

**User Story:** 사용자로서, 가정을 조금 나쁘게 잡아도 결과가 유지되는지 보고 싶다.

#### Acceptance Criteria

1. THE Scorecard SHALL 전략마다 비용 2배, 체결 2봉 지연, 손절 다음 봉 체결에서의 평균 순수익률을 계산한다.
2. THE Scorecard SHALL 각 파라미터를 0.8배와 1.2배로 바꿨을 때 평균 순수익률의 부호가 유지되는지 계산한다.
3. THE Scorecard SHALL 1년 단위 구간별 순수익과 양수인 구간의 비율을 계산한다.
4. THE Scorecard SHALL 국면(추세 2 × 변동성 3)별 평균 순수익률과 거래일 수를 계산하고, 거래일 수가 30 미만인 칸은 "표본 부족"으로 표시한다.

### Requirement 7: 시도 기록

**User Story:** 사용자로서, 무엇을 몇 번 시험했는지 빠짐없이 남기고 싶다. 시도 횟수가 DSR의 입력이기 때문이다.

#### Acceptance Criteria

1. WHEN 백테스트가 실행되면, THE Registry SHALL `docs/validation.md` 6절의 필드로 한 줄을 추가한다.
2. THE Registry SHALL 기존 줄을 고치거나 지우는 함수를 제공하지 않는다.
3. THE Registry SHALL 계층(0, 1, 2, 3)별 시도 수와 전체 시도 수를 돌려주는 함수를 제공한다.
4. IF Registry 파일이 손상되어 읽을 수 없는 줄이 있으면, THEN THE Registry SHALL 그 줄 번호를 알리고 계산을 멈춘다.

### Requirement 8: 봉인 구간

**User Story:** 사용자로서, 마지막 확인용 자료가 조정에 쓰이지 않기를 바란다.

#### Acceptance Criteria

1. THE 시스템 SHALL 탐색(계층 2) 계산이 자료를 `data/research.py`의 연구용 읽기 함수로만 읽게 하고, 이 함수는 `unseal=True`를 명시한 호출에만 봉인 구간의 자료를 돌려준다. 저장소의 `load_bars`에는 제한을 두지 않는다.
2. WHEN 봉인 구간이 읽히면, THE Registry SHALL 누가(전략, 규칙 해시) 언제 읽었는지 기록한다.
3. THE 시스템 SHALL 사전 등록된 확증 전략(계층 1)의 판정에는 전체 기간을 쓰고, 탐색(계층 2)에는 설계 구간과 검증 구간만 쓴다.
4. IF 같은 전략 이름이 봉인 구간을 읽은 뒤 다른 규칙 해시로 다시 읽으려 하면, THEN THE 시스템 SHALL 경고하고 사용자의 확인을 받는다.
5. WHERE 탐색 후보가 사전 등록한 기본 규칙에서 파생한 것이면, THE Registry SHALL `parent_rule`에 그 규칙의 해시를 남기고, THE Scorecard SHALL 그 후보의 판정을 전진 검증 전까지 조건부 이하로 제한한다.

### Requirement 9: 판정과 화면

**User Story:** 사용자로서, 전략마다 결론을 한 줄로 보고 근거를 펼쳐 보고 싶다.

#### Acceptance Criteria

1. THE Scorecard SHALL 전략마다 `docs/validation.md` 2절의 기준 1~6을 판정하고, 통과(잠정)·조건부·기각·판정 불가 중 하나를 붙인다. 임계값은 사전 등록 파일에서 읽는다.
2. THE Scorecard SHALL 전략 10개를 한 표로 보여 준다: 판정, 거래 수, 평균 순수익률(R), 무작위 대비 백분위, DSR, 기준별 충족 여부.
3. WHEN 전략 행을 펼치면, THE Scorecard SHALL 비용 전후 누적 수익 곡선, 무작위 분포와 전략의 위치, 연도별·국면별 표, 스트레스 결과를 보여 준다.
4. THE Scorecard SHALL 표 위에 PBO, 전체 시도 수, 자료 기간, 규칙 버전을 표시한다.
5. THE Scorecard SHALL 통과(잠정)인 전략에 "전진 검증 전"이라고 표시한다.
6. WHEN 판정이 끝나면, THE 시스템 SHALL 결과를 `docs/gates/gate5-<날짜>.md`에 저장한다.
7. THE Scorecard SHALL 기각과 판정 불가를 숨기지 않는다.

### Requirement 10: 재현성

**User Story:** 사용자로서, 같은 데이터와 같은 규칙이면 언제 돌려도 같은 성적표가 나오기를 바란다.

#### Acceptance Criteria

1. THE 시스템 SHALL 모든 난수에 사전 등록 파일의 씨앗을 쓴다.
2. THE 시스템 SHALL 결과 파일에 규칙 해시, 데이터의 마지막 거래일, 코드 버전을 넣는다.
3. THE 테스트 SHALL 작은 고정 자료로 성적표를 두 번 계산해 결과가 같음을 확인한다.
4. THE 시스템 SHALL 전략 10개의 전체 계산을 10분 안에 끝낸다.
