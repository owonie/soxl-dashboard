---
inclusion: always
---
# 구조

```
src/soxl_dash/
├── config.py        설정과 환경 변수
├── cli.py           backfill, update, audit, build-stats
├── data/            받기, 저장, 캘린더, 조정 계수, 감사, 탐색용 읽기(봉인 보호), 시도 기록
├── core/            세션, 리샘플, 지표, 비용, 브래킷, 국면, 통계 도구
├── panels/          오늘의 상황, 유형 A, 유형 B, 마감 30분
├── strategies/      성적표 규칙. 규칙 하나에 파일 하나
├── validation/      무작위 기준선, DSR, PBO, 검출력, 판정
└── ui/              Streamlit 화면
tests/               src와 같은 폴더 구조
reference/           참조 구현 (읽기 전용)
config/              settings.toml, preregistration.toml
data/                Parquet, 통계 캐시, 시도 기록 (커밋 제외)
docs/                지침서
```

## 의존 방향

`data → core → panels, strategies → validation → ui` 한 방향으로만 가져온다.

- `core/`, `panels/`, `strategies/`, `validation/`은 streamlit, alpaca, 네트워크, 파일 경로를 가져오지 않는다. 입력은 DataFrame과 설정 객체다
- 파일을 읽고 쓰는 일은 `data/`만 한다. 시도 기록(`data/registry.py`)과 봉인 구간을 지키는 탐색용 읽기(`data/research.py`)도 여기 있다. `cli.py`와 `ui/`가 `data/`에서 읽어 계산 함수에 넘긴다
- alpaca를 가져오는 파일은 `data/alpaca_client.py` 하나다
- 차트 컴포넌트를 가져오는 파일은 `ui/chart.py` 하나다
- `ui/`는 계산하지 않는다. `panels/`나 통계 캐시가 준 표를 그리기만 한다
- 전략 파일은 신호(목표 포지션)만 만든다. 체결과 비용은 공통 엔진이 한다

## 이름

- 봉 DataFrame의 열: `open, high, low, close, volume, vwap, trade_count, trading_date, session`
- 세션 값: `pre, regular, after, overnight`
- 종목은 대문자 문자열 `"SOXL"`, `"SOXS"`
- 수익률 열은 `ret_`, 비용을 뺀 값은 `net_`, 비율은 0~1 실수로 두고 화면에서만 %로 바꾼다
- 테스트 파일은 `tests/<폴더>/test_<모듈>.py`

## 파일을 새로 만들 때

기존 모듈에 넣을 수 있으면 넣는다. 한 파일이 400줄을 넘으면 나눈다. 스크립트성 코드는 `cli.py`의 하위 명령으로 만든다.
