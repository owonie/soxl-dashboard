# 데이터와 API

규격은 2026-12-13에 Alpaca 문서에서 확인한 내용이다. 문서에서 확인하지 못한 부분은 "확인 필요"로 표시했다. 구현할 때 실제 응답으로 한 번 더 확인한다.

## 1. 계정과 플랜

계정 생성과 키 발급은 사용자가 직접 한다. 페이퍼 계정의 키로 시세 API를 쓸 수 있다.

| | Basic (무료) | Algo Trader Plus (월 99달러) |
|---|---|---|
| 과거 데이터 | 2016년부터, 전체 시장(SIP). 단 최근 15분 제외 | 최근 15분 포함 |
| 실시간 | IEX 한 거래소 | 미국 전체 거래소 |
| 웹소켓 | 30종목, 15분 지연 SIP 스트림 사용 가능 | 무제한 |
| 호출 한도 | 분당 200회 | 더 높음 |

이 프로젝트는 Basic으로 시작한다. 2종목만 쓰므로 한도는 문제가 되지 않는다.

## 2. 인증

모든 REST 요청에 헤더 두 개를 붙인다.

```
APCA-API-KEY-ID: <키 ID>
APCA-API-SECRET-KEY: <시크릿>
```

키는 `.env`에서만 읽는다. 로그, 예외 메시지, 화면에 키 값을 내보내지 않는다.

## 3. 과거 봉

```
GET https://data.alpaca.markets/v2/stocks/bars
```

| 파라미터 | 값 | 이 프로젝트에서 |
|---|---|---|
| `symbols` | 쉼표로 구분 | `SOXL,SOXS` |
| `timeframe` | `[1-59]Min`, `[1-23]Hour`, `1Day`, `1Week`, `[1,2,3,4,6,12]Month` | `1Min`과 `1Day`만 받고 나머지는 직접 묶는다 |
| `start`, `end` | RFC-3339 또는 YYYY-MM-DD, 양 끝 포함 | UTC로 명시한다 |
| `limit` | 1~10000, 기본 1000 | 10000. 종목별이 아니라 전체 합계에 적용된다 |
| `adjustment` | `raw`(기본), `split`, `dividend`, `spin-off`, `all` | 분봉은 `raw`, 일봉은 `raw`와 `all` 두 번 |
| `feed` | `sip`(기본), `iex`, `boats`, `otc` | 저장용은 `sip`, 최근 15분은 `iex` |
| `sort` | `asc`(기본), `desc` | `asc` |
| `page_token` | 앞 응답의 `next_page_token` | 없어질 때까지 반복 |
| `asof` | 종목 코드 변경 추적용 | 쓰지 않는다 |

응답의 봉 필드는 `t`(시작 시각, UTC), `o`, `h`, `l`, `c`, `v`, `n`(체결 건수), `vw`(거래량 가중 평균가)다.

페이지 처리에서 주의할 점

- 결과는 종목 순서 다음에 시각 순서로 온다. 첫 페이지가 SOXL만으로 찰 수 있다
- 더 남아 있어도 `limit`보다 적게 올 수 있다. 반드시 `next_page_token`이 없는지로 끝을 판단한다
- alpaca-py 0.45.0은 `get_stock_bars` 안에서 `next_page_token`이 없어질 때까지 스스로 이어 받는다. `limit`을 지정하지 않으면 페이지 크기 10,000을 자동으로 쓴다. `StockBarsRequest`에는 `page_token` 필드가 없어서 공개 API로는 페이지 단위로 호출할 수 없다. 설치한 소스(`common/rest.py`의 `_get_marketdata`)에서 확인했다
- 429와 504는 SDK가 3초 간격으로 3번 다시 보낸 뒤(요청은 모두 4번) `APIError`를 던진다. `e.status_code`와 `e.response.headers`(`X-RateLimit-*`)를 읽을 수 있다. 그 밖의 5xx는 다시 보내지 않고 바로 `APIError`다. `e.code`와 `e.message`는 응답 본문을 JSON으로 읽다가 실패할 수 있으므로 쓰지 않는다
- `requests`의 연결 오류와 시간 초과는 `APIError`로 감싸지지 않고 그대로 올라온다. 일시 오류로 따로 분류해야 한다
- 클라이언트 생성자에는 재시도 설정 인자가 없다(`RESTClient` 부모에만 있고 `StockHistoricalDataClient`는 노출하지 않는다). 비공개 속성은 건드리지 않는다
- 다시 받을 때는 종목·월 한 단위를 SDK 호출 한 번으로 받고, 실패하면 그 단위를 처음부터 다시 받는다
- 429 뒤의 대기 시간은 `X-RateLimit-Reset` 헤더로 정한다. 헤더가 없거나 해석할 수 없으면 지수 백오프다. `?` 헤더 값의 형식(Unix 시각인지 남은 초인지)은 문서로 확인하지 못했으므로 두 가지를 모두 해석하고, 실제 429를 받으면 기록한다

오류 코드: 400 파라미터 오류, 401 인증 실패, 403 구독 범위 밖, 429 호출 한도, 500 서버 오류.

무료 플랜에서 `feed=sip`로 최근 15분을 요청하면 403과 함께 "subscription does not permit querying recent SIP data"가 온다. `end`를 현재보다 16분 이전으로 잡는다.

### alpaca-py 사용 예

```python
import os
from datetime import datetime, timezone

from alpaca.data.enums import Adjustment, DataFeed
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame

client = StockHistoricalDataClient(
    api_key=os.environ["APCA_API_KEY_ID"],
    secret_key=os.environ["APCA_API_SECRET_KEY"],
)
req = StockBarsRequest(
    symbol_or_symbols=["SOXL", "SOXS"],
    timeframe=TimeFrame.Minute,
    start=datetime(2026, 12, 1, tzinfo=timezone.utc),
    end=datetime(2026, 12, 11, tzinfo=timezone.utc),
    adjustment=Adjustment.RAW,
    feed=DataFeed.SIP,
)
df = client.get_stock_bars(req).df   # 인덱스 (symbol, timestamp[UTC]), 열 open high low close volume trade_count vwap
```

이 코드는 `data/alpaca_client.py` 안에만 둔다. 다른 모듈은 alpaca를 직접 가져오지 않는다.

## 4. 백필 계획

- 기간: 2016-01-01부터 어제까지. 종목·월 단위로 나눠 요청하고, 끝난 단위를 `data/_state/backfill.json`에 기록해 중단 후 이어 받는다
- 완전히 지난 달만 끝난 것으로 적는다. 요청의 `end`가 현재 16분 전에 걸린 진행 중인 달은 적지 않는다. 적어 버리면 월말까지의 빈 구간이 다시 채워지지 않는다. 진행 중인 달의 나머지는 증분 갱신이 잇는다
- 규모: 하루 최대 960개(04:00~20:00), 2종목, 약 2,750거래일. 실제로는 체결 없는 분이 빠지므로 400만~600만 행, 요청 수 수백 회
- 속도: 분당 200회 한도 안에서 여유를 두고 분당 120회 이하로 보낸다
- 일봉: `1Day`를 `raw`와 `all`로 각각 받아 `adj_factor = adj_close / close`를 만든다. 약 2,750행이라 매번 전체를 다시 받아도 된다

## 5. 증분 갱신

1. 저장소에서 종목별 마지막 `ts`를 읽는다
2. 그 시각 이후부터 현재 16분 전까지를 `feed=sip`로 받는다
3. (symbol, ts)로 합치고 중복은 새로 받은 쪽을 남긴다
4. 최근 3거래일은 다시 받아 덮어쓴다. 체결 정정으로 봉이 바뀔 수 있다
5. 일봉과 기업 행위 표를 새로 받는다. 새 분할이 있으면 조정 계수가 전부 바뀐다

## 6. 실시간 (6단계)

무료 플랜에서 쓸 수 있는 조합이다.

| 구간 | 출처 | 화면 표시 |
|---|---|---|
| 16분 이전 | REST `feed=sip` | 확정 |
| 최근 15분 | REST `feed=iex` | 잠정. IEX 체결만이라 거래량이 작고 가격이 조금 다를 수 있다 |

기본 구현은 REST 폴링이다. 10초마다 두 번 호출해도 분당 12회다. 잠정 봉은 저장하지 않고, 16분이 지나면 SIP 봉으로 바꾼다.

웹소켓은 선택 사항이다.

- 주소: `wss://stream.data.alpaca.markets/v2/iex`(실시간 IEX), `/v2/delayed_sip`(15분 지연 전체 시장), `/v2/sip`(유료), `/v2/test`(장 마감 후 시험용, 종목 `FAKEPACA`)
- 인증: 연결 후 10초 안에 `{"action":"auth","key":"…","secret":"…"}`, 또는 연결할 때 헤더로
- 구독: `{"action":"subscribe","bars":["SOXL","SOXS"]}`
- 분봉 메시지: `T:"b"`, `S`, `o`, `h`, `l`, `c`, `v`, `vw`, `n`, `t`. 매 분이 끝난 직후에 온다. 프리·애프터 체결도 포함된다. 늦게 도착한 체결이 있으면 30초 뒤 `updatedBars` 채널로 고친 봉이 온다
- 오류: 402 인증 실패, 404 인증 시간 초과, 405 종목 수 초과, 406 연결 수 초과, 409 구독 범위 밖
- 무료 플랜은 연결 1개다. 다른 프로그램이 같은 키로 붙어 있으면 406이 온다

확인 필요: IEX 거래소의 운영 시간은 SIP보다 짧다. 프리마켓 초반과 애프터마켓 후반에는 IEX 봉이 없을 수 있다. 그 구간에서는 "최근 N분 IEX 체결 없음"을 표시하고 15분 지연 SIP만 보여 준다. 새벽 프리·애프터 매매에 이 지연이 불편하면 유료 플랜을 검토한다.

## 7. 캘린더

```
GET https://paper-api.alpaca.markets/v2/calendar?start=2016-01-01&end=2027-12-31
```

1970~2029년의 거래일과 개장·폐장 시각을 준다. 조기 폐장이 반영되어 있다. 시세 API가 아니라 Trading API 주소다(alpaca-py에서는 `TradingClient.get_calendar`). alpaca-py 0.45.0의 `Calendar` 모델에서 `open`, `close`는 시간대 없는 `datetime`이고 값은 ET 현지 시각(`HH:MM`을 읽은 것)이다. UTC로 바꿀 때는 `America/New_York`으로 해석한다. `session_open`, `session_close`는 `HHMM` 문자열이다. 결과를 `data/calendar.parquet`에 저장하고 한 달에 한 번 새로 받는다.

## 8. 기업 행위

```
GET https://data.alpaca.markets/v1/corporate-actions?symbols=SOXL,SOXS&types=reverse_split,forward_split,cash_dividend&start=2016-01-01
```

유형 이름은 `reverse_split`, `forward_split`, `unit_split`, `cash_dividend`, `stock_dividend`, `spin_off`, `cash_merger` 등이다. Alpaca는 기업 행위가 올라오는 시점을 보장하지 않는다고 적어 두었다. 그래서 이 표는 감사와 표시용으로만 쓰고, 조정 계수는 일봉(`raw`와 `all`)에서 직접 만든다.

알려진 사건: SOXS 1대 20 역분할(2026-03-05부터 조정 가격으로 거래), SOXS 1대 10 역분할(2026-07-15). 관문 1에서 이 두 날을 반드시 검사한다.

## 9. 세션 시간표

세션 판정은 항상 ET로 한다. KST는 표시용이다.

| 세션 | ET | KST (미국 표준시) | KST (미국 서머타임) |
|---|---|---|---|
| 프리마켓 | 04:00~09:30 | 18:00~23:30 | 17:00~22:30 |
| 정규장 | 09:30~16:00 | 23:30~06:00 | 22:30~05:00 |
| 애프터마켓 | 16:00~20:00 | 06:00~10:00 | 05:00~09:00 |
| 오버나이트 | 20:00~04:00 | 10:00~18:00 | 09:00~17:00 |

- 카카오페이증권의 애프터마켓 주문은 KST 09:30(서머타임 08:30)까지다. ET로는 19:30이다. 유형 B의 "지정가가 살아 있는 시간"은 04:00~19:30 ET로 계산한다
- 조기 폐장일은 정규장이 13:00 ET에 끝나고 애프터마켓은 17:00 ET에 끝난다. 시각은 캘린더에서 읽는다
- 2026-12-06부터 미국 거래소의 야간 거래가 시작되어 SIP 데이터가 21:00~04:00 ET까지 늘어났다. 이 구간의 봉은 `overnight`로 분류하고 기본으로는 화면과 통계에서 뺀다
- 봉의 `t`는 봉이 시작한 시각이다. 09:30 봉은 09:30:00~09:30:59의 체결이다
- 체결이 없던 분은 봉이 없다. 빈 분을 채우지 않는다

거래일 규칙 (봉 시작 시각, ET)

| 봉의 시각 | 거래일 |
|---|---|
| 00:00~04:00 | 그 날짜를 포함해 이후 첫 거래일 |
| 04:00~20:00 | 그 날짜. 거래일이 아니면 이후 첫 거래일 |
| 20:00~24:00 | 그 날짜보다 뒤의 첫 거래일 |

월요일 21:00과 화요일 02:00의 봉은 모두 화요일이다. 금요일 21:00, 토요일, 일요일 21:00의 봉은 월요일이고, 월요일이 휴장이면 화요일이다. 세션 라벨과 거래일은 따로 정한다. 조기 폐장일의 17:00~20:00처럼 세션이 overnight여도 거래일은 위 표를 따른다.

## 10. 조정 가격

원시 분봉만 저장하고, 조정은 읽을 때 일별 계수 하나를 곱해서 만든다.

```
adj_factor[d] = adj_close[d] / close[d]        # 일봉, adjustment=all 과 raw
조정 가격[t]  = 원시 가격[t] × adj_factor[거래일(t)]
조정 거래량[t] = 원시 거래량[t] ÷ adj_factor[거래일(t)]
```

분할과 배당락은 날짜 경계에서 일어나므로 하루 안에서는 계수가 같다. 새 분할이나 배당이 생기면 과거 계수가 모두 바뀌므로 일봉을 받을 때마다 계수를 다시 만든다. 그때마다 종목별 `adj_factor` 전체의 해시를 `data/daily/`의 메타데이터에 저장한다. 통계 캐시는 이 해시가 같을 때만 다시 쓴다.

날짜를 넘어 거래량을 비교할 때는 주식 수 대신 거래대금(`volume × vwap`, 원시)을 쓴다. 역분할의 영향을 받지 않는다.

확인 필요: Alpaca 일봉의 시가·종가가 개장·마감 경매 가격인지, 거래량에 프리·애프터가 들어가는지. 관문 1에서 1분봉 합계와 비교해 기록한다. 그 결과에 따라 "공식 종가"를 일봉 `c`로 할지 15:59 봉 종가로 할지 정한다. 기본은 일봉 `c`다.

## 11. 데이터 감사 (관문 1)

`audit` 명령이 아래를 표로 출력한다. 통과 여부는 "판정" 항목만으로 정하고, "정보" 항목은 값만 보고한다. 통과 기준은 `GUIDE.md` 5절.

| 검사 | 방법 | 구분 |
|---|---|---|
| 거래일 누락 | 캘린더의 거래일 − 정규장 봉이 있는 날짜 | 판정 |
| 중복 | (symbol, ts) 개수 | 판정 |
| 가격 정합성 | `low ≤ min(open, close)`, `max(open, close) ≤ high`, `volume ≥ 0` | 판정 |
| vwap 범위 | `vwap`이 저가와 고가 사이가 아닌 봉의 수. 봉의 가격과 `vwap`이 반영하는 체결 조건이 달라 벗어날 수 있다 | 정보 |
| 정규장 결측률 | 날짜별 (정규장 분 수 − 봉 수) ÷ 정규장 분 수. 연도별 분포 | 정보 |
| 분봉과 일봉 대조 | 정규장 1분봉의 최고·최저와 일봉 고가·저가의 차이, 거래량 합의 비율 | 정보 |
| 역분할 | 사건일 전후 원시 종가 비율과 조정 수익률 | 판정 |
| 시간대 | 서머타임 전환 주의 첫 정규장 봉 시각 | 판정 |
| 조기 폐장 | 해당일 13:00 ET 이후 정규장 봉 수 | 판정 |
| 두 종목 일관성 | SOXL과 SOXS의 조정 일간 수익률 상관(−0.98 이하) | 판정 |
| 분 단위 일관성 | 두 종목 1분 수익률의 부호가 반대였던 비율 | 정보 |
| 이상값 | 1분 수익률 절대값이 10%를 넘는 봉 목록 | 정보 |

상관이 기준에 못 미치면 기준을 고치기 전에 두 종목 수익률의 합이 0에서 가장 먼 거래일 10개를 본다. 날짜가 어긋났거나 역분할 조정이 빠진 경우가 대부분이다. 기준을 바꾸려면 원인을 관문 기록에 적은 뒤에 바꾼다.

감사는 가격의 정합성만 보고 성과를 계산하지 않으므로 전체 기간을 읽는다. 보고서에 검사 기간과 "봉인 구간 포함"을 적는다.

## 12. 알려진 함정

- 시각을 문자열로 다루지 않는다. 항상 tz-aware로 두고, 저장은 UTC, 판정은 ET
- 서머타임이 미국과 한국에서 다르다(한국은 없다). KST 고정 시각으로 세션을 나누지 않는다
- SOXS는 역분할 전 원시 가격이 몇 달러였다. 1센트 스프레드가 수십 bp가 된다. 비용은 그 시점의 원시 가격으로 계산한다
- 프리·애프터의 스프레드는 정규장보다 넓다. 분봉에는 호가가 없으므로 세션별 스프레드 배수를 설정값으로 둔다(기본: 정규장 1배, 프리·애프터 3배. 근거 없는 가정이므로 화면에 가정임을 표시)
- IEX 봉과 SIP 봉을 같은 계열로 섞어 지표를 계산하면 거래량 지표가 튄다. 잠정 구간은 가격 지표만 잇고 거래량은 따로 표시한다

## 출처

- Alpaca, Historical bars 참조: https://docs.alpaca.markets/us/reference/stockbars
- Alpaca, About Market Data API (플랜, 인증): https://docs.alpaca.markets/us/docs/about-market-data-api
- Alpaca, WebSocket Stream: https://docs.alpaca.markets/us/docs/streaming-market-data
- Alpaca, Real-time Stock Data: https://docs.alpaca.markets/us/docs/real-time-stock-pricing-data
- Alpaca, Market Data FAQ: https://docs.alpaca.markets/us/docs/market-data-faq
- Alpaca, Corporate actions 참조: https://docs.alpaca.markets/us/reference/corporateactions-1
- Alpaca, Calendar 참조: https://docs.alpaca.markets/us/reference/legacycalendar
- Alpaca, NMS Exchanges 23/5 Overnight FAQ: https://docs.alpaca.markets/us/docs/nms-exchanges-235-overnight-dec-6-2026-faq
- alpaca-py 문서: https://alpaca.markets/sdks/python/market_data.html
- 카카오페이증권 수수료·거래 시간, SOXS 역분할: 기획서의 Sources 참조
