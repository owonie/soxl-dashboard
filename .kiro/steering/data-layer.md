---
inclusion: fileMatch
fileMatchPattern: ["src/soxl_dash/data/**", "tests/data/**", "src/soxl_dash/cli.py"]
---
# 데이터 계층

`src/soxl_dash/data/`를 만질 때 적용한다. 규격 전문은 아래 파일이다.

#[[file:docs/data-api.md]]

## 요약

- 저장하는 것: SIP 1분봉(원시), 일봉(원시와 조정), 캘린더, 기업 행위. IEX 봉은 저장하지 않는다
- 무료 플랜은 최근 15분의 SIP를 못 받는다. `end`는 현재보다 16분 이전으로 잡는다
- `limit`은 10000, 끝은 `next_page_token`이 없는지로 판단한다
- 기본 키는 (symbol, ts). 다시 받은 봉이 이전 것을 덮어쓴다
- 증분 갱신 때 최근 3거래일은 다시 받는다
- 429는 헤더를 보고 기다린 뒤 재시도, 5xx와 네트워크 오류는 지수 백오프로 최대 5회
- 백필은 종목·월 단위로 끝난 곳을 기록해 이어 받을 수 있게 한다
- 조정 계수는 일봉에서 만든다: `adj_factor = adj_close / close`
- 세션과 거래일은 캘린더로 판정한다. 조기 폐장일에 주의한다
- 테스트는 녹화한 응답으로 한다. 실제 API를 부르는 테스트를 만들지 않는다
