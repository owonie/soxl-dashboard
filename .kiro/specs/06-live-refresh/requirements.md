# Requirements Document

## Introduction

장중에 화면이 스스로 갱신되게 한다. 무료 플랜에서는 전체 시장 시세(SIP)가 15분 늦게 오고 최근 15분은 IEX 한 거래소의 시세만 받을 수 있다. 그래서 "15분 이전은 확정, 최근 15분은 잠정"으로 나눠 그리고, 지금 보고 있는 숫자가 얼마나 최신인지 항상 보여 준다. 유료 플랜으로 바꾸면 설정만 고쳐서 전 구간이 실시간이 되게 한다.

전제: 스펙 02 완료. 스펙 03~05와는 독립이라 차트 화면 다음에 바로 해도 된다.

참조 문서: `docs/data-api.md` 5~6절, 9절, `.kiro/steering/ui-layer.md`.

## Glossary

- **Live_Feed**: 최근 구간의 봉을 가져와 저장소의 봉과 합치는 모듈
- **확정 봉**: SIP에서 받은 봉. **잠정 봉**: IEX에서 받은 최근 15분의 봉
- **신선도**: 화면에 그려진 마지막 봉의 시각과 현재 시각의 차이
- **거래 시간**: 캘린더 기준 04:00~20:00 ET

## Requirements

### Requirement 1: 자동 갱신

**User Story:** 사용자로서, 장중에 새로 고침을 누르지 않아도 차트와 오늘의 상황이 갱신되기를 바란다.

#### Acceptance Criteria

1. WHILE 거래 시간인 동안, THE 화면 SHALL 차트와 오늘의 상황을 설정한 주기(기본 10초)로 갱신한다.
2. WHILE 거래 시간이 아닌 동안, THE 화면 SHALL 자동 갱신을 멈추고 "장 마감" 또는 "휴장"과 다음 프리마켓 시작 시각(KST)을 표시한다.
3. THE 화면 SHALL 갱신이 필요한 부분만 `st.fragment(run_every=…)`로 다시 그리고 페이지 전체를 다시 실행하지 않는다.
4. THE 화면 SHALL 자동 갱신을 켜고 끄는 스위치와 주기 선택(5, 10, 30, 60초)을 제공한다.
5. THE 화면 SHALL 갱신 1회를 1초 안에 끝낸다.

### Requirement 2: 확정과 잠정의 합성

**User Story:** 사용자로서, 무료 플랜에서도 지금 가격에 가까운 차트를 보고 싶다.

#### Acceptance Criteria

1. WHEN 갱신이 실행되면, THE Live_Feed SHALL 저장소의 마지막 봉 이후부터 현재 16분 전까지를 `feed=sip`로 받아 저장소에 더한다.
2. WHEN 갱신이 실행되면, THE Live_Feed SHALL 현재 16분 전부터 현재까지를 `feed=iex`로 받아 메모리에만 둔다.
3. THE Live_Feed SHALL 확정 봉과 잠정 봉을 시각 순으로 이어 한 계열로 돌려주고, 봉마다 `provisional` 표시를 붙인다.
4. WHEN 잠정 봉과 같은 시각의 확정 봉이 들어오면, THE Live_Feed SHALL 잠정 봉을 버린다.
5. THE Live_Feed SHALL 잠정 봉을 Parquet 저장소에 쓰지 않는다.
6. THE Live_Feed SHALL 한 번의 갱신에서 Alpaca를 최대 2회 부른다.

### Requirement 3: 신선도 표시

**User Story:** 사용자로서, 지금 보는 숫자가 몇 분 전 것인지 항상 알고 싶다. 새벽 프리·애프터에는 IEX 체결이 드물 수 있다.

#### Acceptance Criteria

1. THE 화면 SHALL 상단에 확정 구간의 마지막 시각, 잠정 구간의 마지막 시각, 현재 시각(KST, ET)을 표시한다.
2. IF 잠정 봉이 최근 5분 동안 없으면, THEN THE 화면 SHALL "최근 N분 IEX 체결 없음, 확정 시세는 15분 지연"이라고 표시한다.
3. IF 마지막 갱신이 실패했으면, THEN THE 화면 SHALL 실패 시각과 사유를 표시하고 이전 데이터를 그대로 보여 준다.
4. THE 화면 SHALL 차트에서 잠정 봉을 확정 봉과 다른 투명도로 그린다.
5. THE 화면 SHALL 오늘의 상황에서 잠정 봉으로 계산한 값에 "잠정"이라고 표시한다.

### Requirement 4: 잠정 봉과 지표

**User Story:** 사용자로서, 한 거래소의 작은 거래량 때문에 지표가 튀지 않기를 바란다.

#### Acceptance Criteria

1. THE 화면 SHALL 가격 지표(이동평균, 볼린저 밴드, RSI, MACD)를 확정 봉과 잠정 봉을 이은 계열에서 계산한다.
2. THE 화면 SHALL 거래량, VWAP, 거래대금 배수를 확정 봉만으로 계산하고 "15분 지연"이라고 표시한다.
3. THE 통계 패널과 성적표 SHALL 잠정 봉을 쓰지 않는다.

### Requirement 5: 화면 상태 유지

**User Story:** 사용자로서, 갱신될 때마다 차트의 확대나 위치가 초기화되지 않기를 바란다.

#### Acceptance Criteria

1. WHEN 자동 갱신이 일어나면, THE 화면 SHALL 차트의 확대·이동 상태, 켜 둔 지표, 입력한 진입가를 유지한다.
2. WHILE 사용자가 차트의 과거 구간을 보고 있는 동안, THE 화면 SHALL 새 봉이 와도 시야를 최신 봉으로 옮기지 않는다.
3. IF 차트 컴포넌트가 갱신 때 상태를 유지하지 못하면, THEN THE 개발자 SHALL `docs/gates/chart-spike.md`의 대안으로 `ui/chart.py`를 바꾼다.

### Requirement 6: 시작할 때의 갱신

**User Story:** 사용자로서, 대시보드를 열면 어제까지의 데이터가 채워져 있기를 바란다.

#### Acceptance Criteria

1. WHEN 앱이 시작되면, THE 시스템 SHALL 저장소의 마지막 봉 시각을 확인하고, 비어 있는 구간이 있으면 스펙 01의 증분 갱신을 실행한다.
2. WHILE 증분 갱신이 진행되는 동안, THE 화면 SHALL 진행 상태를 보여 주고 이미 있는 데이터로 차트를 먼저 그린다.
3. WHEN 새 거래일의 일봉이 들어오면, THE 시스템 SHALL 조정 계수와 국면 라벨을 다시 계산하고, 통계 캐시에 "다시 계산 필요"를 표시한다.

### Requirement 7: 오류와 한도

**User Story:** 사용자로서, 네트워크가 잠깐 끊겨도 화면이 죽지 않기를 바란다.

#### Acceptance Criteria

1. IF Alpaca 호출이 실패하면, THEN THE Live_Feed SHALL 예외를 화면으로 올리지 않고 실패를 기록한 뒤 다음 주기에 다시 시도한다.
2. IF 응답이 429이면, THEN THE Live_Feed SHALL 갱신 주기를 두 배로 늘리고 성공하면 원래대로 돌린다.
3. IF 응답이 403(구독 범위 밖)이면, THEN THE Live_Feed SHALL 확정 구간의 끝을 1분 더 앞으로 당겨 다시 요청한다.
4. THE Live_Feed SHALL 분당 호출 수가 설정값(기본 60)을 넘지 않게 한다.

### Requirement 8: 유료 시세로 전환

**User Story:** 사용자로서, 나중에 실시간 전체 시장 시세를 쓰기로 하면 코드를 고치지 않고 바꾸고 싶다.

#### Acceptance Criteria

1. WHERE `.env`의 `ALPACA_LIVE_FEED`가 `sip`이면, THE Live_Feed SHALL 전 구간을 `feed=sip`로 받고 잠정 구간을 만들지 않는다.
2. WHERE `ALPACA_LIVE_FEED`가 `sip`이면, THE 화면 SHALL "15분 지연"과 "잠정" 표시를 하지 않는다.
3. IF `ALPACA_LIVE_FEED`가 `sip`인데 403이 오면, THEN THE Live_Feed SHALL 구독을 확인하라고 알리고 `iex` 방식으로 동작한다.

### Requirement 9: 웹소켓 (선택)

**User Story:** 사용자로서, 폴링으로 부족하면 스트림으로 바꾸고 싶다.

#### Acceptance Criteria

1. WHERE 설정에서 스트림을 켰으면, THE Live_Feed SHALL `wss://stream.data.alpaca.markets/v2/<feed>`에 연결해 `bars`와 `updatedBars` 채널을 SOXL, SOXS로 구독한다.
2. THE Live_Feed SHALL 연결을 프로세스당 하나만 만들고 화면 세션들이 공유하게 한다.
3. IF 연결이 끊기면, THEN THE Live_Feed SHALL 지수 백오프로 다시 연결하고, 끊긴 동안의 봉을 REST로 메운다.
4. IF 오류 406(연결 수 초과)이 오면, THEN THE Live_Feed SHALL 스트림을 끄고 폴링으로 돌아가며 그 사실을 화면에 알린다.
