# Requirements Document

## Introduction

과거 통계 패널 세 개다. 유형 A 패널은 "이 시각에 사서 익절·손절을 걸고 당일에 정리했다면", 유형 B 패널은 "저가 근처에서 마감한 날 사서 다음 날을 기다렸다면", 마감 30분 패널은 "15:30까지의 방향이 마지막 30분에 이어졌는가"의 과거 빈도를 보여 준다. 세 패널이 쓰는 브래킷 시뮬레이터, 비용 모델, 무작위 기준선도 이 스펙에서 만든다. 끝나면 관문 4(무작위 매매 손실이 비용과 같다)를 통과해야 한다.

전제: 스펙 03 완료, 관문 3 통과(`config/preregistration.toml` 커밋됨).

참조 문서: `docs/algorithms.md` 4~6절, 8절, `docs/validation.md` 4절, `reference/algorithms_reference.py`의 `simulate_bracket`, `net_return`, `conditional_table`, `wilson_interval`, `random_benchmark`, `letf_rebalance_fraction`.

## Glossary

- **Simulator**: `core/bracket.py`와 `core/costs.py`
- **Panel_A**, **Panel_B**, **Panel_Last30**: 세 패널의 계산 모듈(`panels/`)과 화면
- **Stats_Cache**: `build-stats` 명령이 만드는 `data/stats/`의 결과 파일
- **기본 규칙**: 사전 등록 파일에 적힌 규칙
- **탐색 모드**: 기본 규칙의 값을 바꿔 보는 기능
- **설계 구간**: 2016-01~2021-12. **봉인 구간**: 2026-01~2026-12

## Requirements

### Requirement 1: 브래킷 시뮬레이터

**User Story:** 개발자로서, 익절·손절 중 어느 쪽이 먼저 닿았는지를 한 가지 규칙으로 판정하고 싶다. 모든 패널과 성적표가 이 함수를 쓴다.

#### Acceptance Criteria

1. THE Simulator SHALL 진입 봉의 시가에 매수하고 기한 봉까지 `docs/algorithms.md` 4절의 순서 규칙으로 청산을 판정한다.
2. THE Simulator SHALL `reference`의 `simulate_bracket`과 같은 입력에서 같은 결과(결과 종류, 청산 봉, 청산 가격, 수익률)를 낸다.
3. IF 한 봉에서 익절가와 손절가에 모두 닿으면, THEN THE Simulator SHALL 손절로 판정한다.
4. THE Simulator SHALL 손절 체결 방식으로 손절가(`level`)와 다음 봉 시가(`next_open`)를 모두 지원한다.
5. THE Simulator SHALL 여러 진입을 한 번에 처리하는 빠른 경로를 제공하고, 그 결과가 한 건씩 처리한 결과와 같음을 테스트로 확인한다.
6. THE Simulator SHALL 가장 유리했던 지점과 가장 불리했던 지점의 수익률, 청산까지 걸린 분을 함께 돌려준다.

### Requirement 2: 비용

**User Story:** 사용자로서, 모든 수익률이 내가 실제로 내는 비용을 뺀 값이기를 바란다.

#### Acceptance Criteria

1. THE Simulator SHALL 순수익률을 `reference`의 `net_return`과 같은 방식으로 계산하고, 가격은 그 시점의 원시 가격을 쓴다.
2. THE Simulator SHALL 비용 파라미터를 사전 등록 파일의 비용 모델에서 읽는다.
3. THE Simulator SHALL 주식 수를 주문 금액(달러) ÷ 진입 시 원시 가격의 내림으로 정한다.
4. WHERE 진입이나 청산이 프리마켓 또는 애프터마켓이면, THE Simulator SHALL 스프레드에 세션 배수(기본 3)를 곱한다.
5. THE Simulator SHALL 비용 시나리오(기본, 수수료 0.25%, 수수료 0, 비용 2배)를 이름으로 고를 수 있게 한다.
6. THE 테스트 SHALL SOXL 30.56달러 21주의 왕복 비용이 23.5bp(±0.1), SOXS 54.81달러 12주가 22.0bp(±0.1)임을 확인한다.

### Requirement 3: 유형 A 패널

**User Story:** 사용자로서, 지금 시각에 사서 당일에 정리하면 과거에는 어떻게 끝났는지 보고 싶다.

#### Acceptance Criteria

1. THE Panel_A SHALL 종목별, 진입 시각 13개(09:35, 10:00, 10:30, …, 15:30 ET)별, 익절 폭(6%, 10%, 15%)별로 모든 거래일의 결과를 계산한다.
2. IF 진입 시각의 봉이 없으면, THEN THE Panel_A SHALL 5분 안의 다음 봉을 쓰고, 그것도 없으면 그 거래일을 뺀다.
3. THE Panel_A SHALL 칸마다 거래일 수, 익절·손절·시간청산의 비율과 Wilson 95% 구간, 평균 순수익률(%와 R), 손익분기 승률과의 차이, 익절과 손절까지 걸린 시간의 중앙값을 보여 준다.
4. THE Panel_A SHALL 손절 체결 방식 두 가지의 결과를 나란히 보여 준다.
5. THE Panel_A SHALL 현재 시각이 속한 진입 시각 행을 강조한다.
6. THE Panel_A SHALL 하루 범위가 익절 폭에 못 미쳐 익절이 불가능했던 거래일의 비율을 익절 폭별로 보여 준다.
7. THE Panel_A SHALL 원시 가격을 쓴다.

### Requirement 4: 유형 B 패널

**User Story:** 사용자로서, 저가 근처에서 마감하는 날 사서 지정가를 걸어 두면 과거에는 어떻게 됐는지 보고 싶다.

#### Acceptance Criteria

1. THE Panel_B SHALL 거래일마다 폐장 10분 전까지의 정규장 고가·저가와 직전 확정 봉의 종가로 장중 IBS를 계산한다.
2. THE Panel_B SHALL 거래일을 IBS 구간 5개(0~0.2, 0.2~0.4, 0.4~0.6, 0.6~0.8, 0.8~1.0)와 "모든 날"로 나눠 같은 계산을 한다.
3. THE Panel_B SHALL 폐장 10분 전 봉의 시가를 진입가로 삼고, 구간마다 다음 거래일 시가까지·종가까지·고가까지의 수익률(평균, 중앙값, 상승 비율과 Wilson 구간)을 보여 준다.
4. THE Panel_B SHALL 익절 지정가(+6%, +10%, +15%)가 1, 2, 3거래일 안에 체결된 비율을 보여 준다. 주문이 살아 있는 시간은 진입일 폐장~19:30 ET와 이후 거래일의 04:00~19:30 ET다.
5. WHERE 체결 판정 봉이 프리마켓 또는 애프터마켓이면, THE Panel_B SHALL 봉의 고가가 지정가보다 1틱 이상 높을 때만 체결로 본다.
6. THE Panel_B SHALL 익절 지정가보다 −3.4%에 먼저 닿은 비율과, 체결 또는 기한까지 가장 불리했던 지점의 중앙값과 하위 10%를 보여 준다.
7. THE Panel_B SHALL 평균 순수익률을 (가) 손절 없이 3번째 거래일 정규장 종가 청산, (나) 정규장에서만 −3.4% 손절, 두 가지로 보여 준다.
8. THE Panel_B SHALL 날짜를 넘는 수익률에 조정 가격을 쓰고 비용에는 원시 가격을 쓴다.
9. THE Panel_B SHALL 화면 상단에 지금의 장중 IBS와 그 값이 속한 구간을 표시한다.

### Requirement 5: 마감 30분 패널

**User Story:** 사용자로서, 15:30까지의 방향이 마지막 30분에 이어졌는지 과거 빈도를 보고 싶다.

#### Acceptance Criteria

1. THE Panel_Last30 SHALL 거래일마다 `r_pre`, `r_last`, `r_first`를 `docs/algorithms.md` 6절의 정의로 계산한다.
2. THE Panel_Last30 SHALL `r_pre`의 부호와 크기 구간별로 거래일 수, `r_last`의 평균과 중앙값, 부호가 같았던 비율과 Wilson 구간을 보여 준다.
3. THE Panel_Last30 SHALL `r_first`를 조건으로 한 같은 형식의 표를 보여 준다.
4. THE Panel_Last30 SHALL 결과를 연도별로도 보여 준다.
5. THE Panel_Last30 SHALL 오늘의 `r_pre`(15:30 전이면 현재까지의 값)와 그 값이 속한 행을 표시한다.
6. THE Panel_Last30 SHALL 재조정 수요 추정(지수 추정 등락 × 6, × 12)을 순자산 대비 %로 보여 주고 "가정"이라고 표시한다.
7. WHERE 조기 폐장일이면, THE Panel_Last30 SHALL 폐장 30분 전을 기준으로 계산한다.

### Requirement 6: 무작위 기준선

**User Story:** 사용자로서, 아무 때나 사고팔았을 때의 결과를 알고 싶다. 그것이 모든 비교의 바닥이고, 시뮬레이터가 맞는지의 검사다. 이것이 관문 4다.

#### Acceptance Criteria

1. THE 시스템 SHALL 정규장의 무작위 시각에 무작위 종목을 사서 무작위 시간(5~240분) 뒤에 파는 거래를 씨앗을 고정해 10,000건 만든다.
2. THE 시스템 SHALL 그 거래들의 평균 총수익률과 표준오차, 평균 순수익률, 두 값의 차이를 계산한다.
3. WHEN 사용자가 `audit --gate4`를 실행하면, THE 시스템 SHALL 평균 총수익률이 0에서 표준오차 2배 이내인지, 총수익률과 순수익률의 차이가 비용 모델이 주는 평균 비용과 1bp 이내로 같은지 판정해 `docs/gates/gate4-<날짜>.md`에 적는다. 종목별 평균 총수익률과 표준오차도 함께 적는다.
4. THE 시스템 SHALL `reference`의 `random_benchmark`와 같은 결과를 내는 조건 일치 무작위 기준선 함수를 `validation/random_benchmark.py`에 둔다.
5. THE Panel_A SHALL 무작위 기준선과 같은 시뮬레이터를 쓴다.

### Requirement 7: 통계 캐시

**User Story:** 사용자로서, 화면이 바로 뜨기를 바란다.

#### Acceptance Criteria

1. WHEN 사용자가 `build-stats`를 실행하면, THE 시스템 SHALL 세 패널의 기본 규칙 통계를 계산해 `data/stats/`에 저장한다.
2. THE Stats_Cache SHALL 파일마다 규칙 해시, 데이터의 마지막 거래일, 조정 계수의 해시, 계산 시각, 코드 버전을 메타데이터로 넣는다.
3. WHEN 화면이 열리면, THE 패널 SHALL 캐시를 읽고, 규칙 해시, 마지막 거래일, 조정 계수의 해시 중 하나라도 현재와 다르면 "다시 계산 필요"를 표시한다.
4. THE 시스템 SHALL 규칙 하나의 전체 기간 계산을 60초 안에 끝낸다.

### Requirement 8: 기간과 탐색

**User Story:** 사용자로서, 기본 규칙의 결과는 전체 기간으로 보되, 값을 바꿔 보는 일이 봉인 구간을 오염시키지 않기를 바란다.

#### Acceptance Criteria

1. THE 패널 SHALL 기본 규칙의 결과를 전체 기간으로 보여 주고, 설계·검증·봉인 구간별 결과를 따로 볼 수 있게 한다.
2. WHERE 탐색 모드이면, THE 패널 SHALL 설계 구간의 자료만 쓰고 화면에 "탐색 (설계 구간)"이라고 표시한다.
3. WHEN 탐색 모드에서 계산이 실행되면, THE 시스템 SHALL 시도 기록에 한 줄을 추가한다.
4. THE 패널 SHALL 탐색 모드에서 국면별, 갭 구간별, 진입 시점 등락률 구간별로 나눠 볼 수 있게 한다.
5. THE 시스템 SHALL 기본 규칙의 계산에는 저장소의 `load_bars`를 쓰고, 탐색 모드의 계산에는 `data/research.py`의 연구용 읽기 함수를 써서 `unseal=True` 없이는 봉인 구간이 섞이지 않게 한다.
6. THE 시스템 SHALL 시도 기록에 줄을 추가하는 함수(`data/registry.py`)와 연구용 읽기 함수(`data/research.py`)를 이 스펙에서 만든다. 집계와 조회는 스펙 05에서 더한다.
7. THE 패널 SHALL 기본 규칙의 전체 기간 결과에 "봉인 구간 포함"이라고 표시한다.

### Requirement 9: 표현

**User Story:** 사용자로서, 숫자를 과신하지 않도록 표본 크기와 불확실성이 항상 함께 보이기를 바란다.

#### Acceptance Criteria

1. THE 패널 SHALL 모든 비율과 평균 옆에 거래일 수와 기간을 표시한다.
2. IF 칸의 거래일 수가 30 미만이면, THEN THE 패널 SHALL "표본 부족"으로 표시하고 색을 쓰지 않는다.
3. THE 패널 SHALL "과거 n일 가운데 몇 %"로 서술하고 "확률", "예측", "신호", "추천"이라는 말을 쓰지 않는다.
4. THE 패널 SHALL 화면 아래에 적용한 규칙 버전, 비용 시나리오, 가정(프리·애프터 스프레드 배수)을 표시한다.
