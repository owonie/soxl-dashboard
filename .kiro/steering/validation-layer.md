---
inclusion: fileMatch
fileMatchPattern: ["src/soxl_dash/validation/**", "tests/validation/**"]
---
# 검증 계층

`validation/`을 만질 때 적용한다.

#[[file:docs/validation.md]]

## 요약

- 판정 통계량은 일별 순수익률의 평균이다
- 무작위 기준선은 거래마다 같은 종목·같은 진입 시각·같은 보유 시간·같은 청산 규칙의 기저 분포에서 뽑는다. 기본 10,000회, 씨앗 고정
- DSR의 시도 횟수 N은 시도 기록의 전체 줄 수다. 호출하는 쪽이 `data/registry.py`에서 읽어 넘기고, 손으로 넣지 않는다
- PBO는 16블록 CSCV
- 이 폴더의 함수는 파일을 읽지 않는다. 자료는 호출하는 쪽이 넘긴다. 탐색 계산에 넘기는 자료는 `data/research.py`로 읽은 것이어야 하고, 봉인 구간 보호는 그 함수가 한다
- 판정은 통과(잠정), 조건부, 기각, 판정 불가 네 가지다. 임계값은 `config/preregistration.toml`에서 읽는다
- `reference/algorithms_reference.py`의 `random_benchmark`, `deflated_sharpe`, `pbo_cscv`, `wilson_interval`, `bootstrap_mean_ci`와 결과가 같아야 한다
