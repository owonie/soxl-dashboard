# Requirements Document

## Introduction

SOXL·SOXS의 분봉 차트 화면이다. 증권사 앱의 차트처럼 캔들, 이동평균, VWAP, 거래량, 보조 지표를 보여 주고, 진입가를 넣으면 익절·손절 가격선을 그려 준다. 이 화면이 끝나면 대시보드를 매일 쓰기 시작할 수 있다. 이 스펙이 끝나면 관문 2(증권사 차트와 대조)를 통과해야 한다.

전제: 스펙 01 완료, 관문 1 통과.

참조 문서: `docs/algorithms.md` 1~2절, `.kiro/steering/ui-layer.md`, `reference/algorithms_reference.py`의 지표 함수.

## Glossary

- **Chart_Screen**: 차트 화면(`ui/pages/`의 차트 페이지와 `ui/chart.py`)
- **Indicators**: `core/indicators.py`
- **오버레이**: 가격 패널 위에 겹쳐 그리는 선(이동평균, VWAP, 볼린저 밴드)
- **하단 패널**: 가격 아래의 별도 패널(거래량, RSI, MACD)
- **브래킷 선**: 진입가 기준 익절·손절 가격의 수평선

## Requirements

### Requirement 1: 차트 컴포넌트 검증

**User Story:** 개발자로서, 차트 컴포넌트가 필요한 기능을 지원하는지 화면을 만들기 전에 확인하고 싶다. 커뮤니티 패키지라서 위험이 있다.

#### Acceptance Criteria

1. THE Chart_Screen SHALL 본 구현 전에 `streamlit-lightweight-charts-v5`로 시험 화면을 만들어 다음 다섯 가지를 확인한다: 캔들과 선의 겹쳐 그리기, 패널 3개 이상, 수평 가격선, 배경 음영 또는 그에 준하는 세션 구분, Streamlit이 다시 실행된 뒤에도 확대·이동 상태 유지.
2. THE Chart_Screen SHALL 확인 결과를 `docs/gates/chart-spike.md`에 적는다.
3. IF 다섯 가지 중 하나라도 안 되면, THEN THE 개발자 SHALL 구현을 멈추고 대안(Plotly와 `uirevision`, 직접 만든 컴포넌트)을 사용자에게 제시한다.
4. THE Chart_Screen SHALL 차트 컴포넌트를 `ui/chart.py`에서만 가져오고, 다른 파일에는 `render(bars, overlays, panes, lines, markers, options)` 형태의 함수만 내보낸다.

### Requirement 2: 캔들 차트

**User Story:** 사용자로서, 종목과 봉 주기와 기간을 골라 캔들 차트를 보고 싶다.

#### Acceptance Criteria

1. THE Chart_Screen SHALL 종목(SOXL, SOXS), 봉 주기(1, 5, 15, 30, 60분, 일), 기간(오늘, 최근 5거래일, 최근 20거래일, 날짜 선택), 세션 범위(정규장만, 프리·애프터 포함)를 고르는 입력을 제공한다.
2. WHEN 입력이 바뀌면, THE Chart_Screen SHALL 2초 안에 차트를 다시 그린다.
3. THE Chart_Screen SHALL 체결이 없던 구간과 휴장 구간을 빈칸 없이 붙여 그린다.
4. THE Chart_Screen SHALL 기본 색을 상승 빨강, 하락 파랑으로 하고 설정에서 바꿀 수 있게 한다.
5. WHEN "두 종목 나란히"를 켜면, THE Chart_Screen SHALL SOXL과 SOXS를 같은 시간축의 두 차트로 보여 준다.
6. THE Chart_Screen SHALL 마지막으로 고른 입력을 같은 세션 안에서 기억하고, 처음 값은 `config/settings.toml`에서 읽는다.

### Requirement 3: 시간축과 세션

**User Story:** 한국에서 미국 장을 보는 사용자로서, 시간이 한국 시각으로 보이고 프리·정규·애프터가 구분되기를 바란다.

#### Acceptance Criteria

1. THE Chart_Screen SHALL 시간축을 KST로 표시한다.
2. WHEN 봉 위에 커서를 올리면, THE Chart_Screen SHALL 시가·고가·저가·종가·거래량과 함께 KST 시각과 ET 시각을 보여 준다.
3. THE Chart_Screen SHALL 프리마켓, 정규장, 애프터마켓을 배경 음영으로 구분한다.
4. THE Chart_Screen SHALL 세션 경계를 캘린더로 판정하고 서머타임과 조기 폐장일에도 맞게 그린다.
5. THE Chart_Screen SHALL 기본으로 overnight 세션의 봉을 그리지 않는다.

### Requirement 4: 지표

**User Story:** 사용자로서, 평소 보는 이동평균과 보조 지표를 차트에 올리고 싶다.

#### Acceptance Criteria

1. THE Indicators SHALL `sma`, `ema`, `rma`, `rsi`, `macd`, `bollinger`, `atr`, `dmi`, `session_vwap`, `ibs`를 제공하고, 같은 입력에서 `reference/algorithms_reference.py`의 같은 이름 함수와 소수점 9자리까지 같은 값을 낸다.
2. THE Chart_Screen SHALL 오버레이로 단순이동평균(기본 5, 20, 60, 120), VWAP, 볼린저 밴드(20, 2)를 켜고 끌 수 있게 한다.
3. THE Chart_Screen SHALL 하단 패널로 거래량, RSI(14), MACD(12, 26, 9)를 켜고 끌 수 있게 한다.
4. THE Chart_Screen SHALL 지표 기간을 `config/settings.toml`에서 읽는다.
5. THE Chart_Screen SHALL 지표를 화면에 보이는 구간보다 최소 5n봉 앞에서부터 계산한다.
6. THE Chart_Screen SHALL 이동평균과 RSI, MACD를 선택한 세션 범위의 봉을 날짜를 넘어 이어 붙인 계열에서 계산하고, VWAP은 거래일마다 새로 시작한다.
7. WHERE 세션 범위가 "프리·애프터 포함"이면, THE Chart_Screen SHALL VWAP의 기준점을 정규장 09:30과 프리마켓 04:00 중에서 고를 수 있게 한다.

### Requirement 5: 기준선

**User Story:** 사용자로서, 전일 종가와 당일 고가·저가가 선으로 보이기를 바란다.

#### Acceptance Criteria

1. THE Chart_Screen SHALL 전일 종가, 당일 정규장 고가와 저가, 프리마켓 고가와 저가를 수평선으로 그리고 각각 켜고 끌 수 있게 한다.
2. THE Chart_Screen SHALL 전일 종가를 오늘 가격 단위로 맞춘 값(`docs/algorithms.md` 3절)으로 그린다.
3. THE Chart_Screen SHALL 선마다 이름과 가격을 표시한다.

### Requirement 6: 브래킷 선

**User Story:** 사용자로서, 진입가를 넣으면 익절가와 손절가가 차트에 보이기를 바란다. 그래야 증권사 앱에 지정가를 넣을 때 바로 쓴다.

#### Acceptance Criteria

1. WHEN 사용자가 진입가를 입력하면, THE Chart_Screen SHALL 진입가, 손절가(기본 −3.4%), 익절가(기본 +6%, +10%, +15%)를 수평선으로 그린다.
2. THE Chart_Screen SHALL 각 선의 가격을 센트 단위로 반올림해 표시한다.
3. THE Chart_Screen SHALL 주문 금액(기본 100만원)과 환율(기본 1,500원, 화면에서 수정 가능)로 살 수 있는 주식 수(내림)와 달러 금액을 보여 준다.
4. THE Chart_Screen SHALL 그 주식 수 기준의 왕복 비용(달러, bp)과 손익분기 승률을 익절 폭별로 보여 준다.
5. WHEN "현재가로"를 누르면, THE Chart_Screen SHALL 진입가를 마지막 확정 봉의 종가로 채운다.
6. THE Chart_Screen SHALL 주문을 보내는 기능을 제공하지 않는다.

### Requirement 7: 값 조회

**User Story:** 사용자로서, 차트의 숫자를 증권사 앱과 대조하고 싶다. 이것이 관문 2다.

#### Acceptance Criteria

1. WHEN 사용자가 종목, 봉 주기, 시각을 지정하면, THE Chart_Screen SHALL 그 봉의 시가·고가·저가·종가·거래량과 켜져 있는 모든 지표의 값을 표로 보여 준다.
2. THE Chart_Screen SHALL 그 표를 관문 기록용 마크다운으로 복사할 수 있게 한다.
3. THE Chart_Screen SHALL 화면 상단에 데이터의 마지막 봉 시각(KST, ET)과 출처를 표시한다.

### Requirement 8: 표기

**User Story:** 사용자로서, 라이선스 표기가 지켜지기를 바란다.

#### Acceptance Criteria

1. THE Chart_Screen SHALL Lightweight Charts의 TradingView 표기를 끄지 않는다.
2. THE Chart_Screen SHALL 화면 문구를 한국어로 쓰고, "매수", "매도 신호", "추천"이라는 말을 쓰지 않는다.
