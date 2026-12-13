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
- DSR의 시도 횟수 N은 시도 기록의 전체 줄 수에서 읽는다. 손으로 넣지 않는다
- PBO는 16블록 CSCV
- 봉인 구간을 읽는 함수는 `unseal=True`가 있어야 동작하고 호출할 때마다 기록한다
- 판정은 통과(잠정), 조건부, 기각, 판정 불가 네 가지다. 임계값은 `config/preregistration.toml`에서 읽는다
- `reference/algorithms_reference.py`의 `random_benchmark`, `deflated_sharpe`, `pbo_cscv`, `wilson_interval`, `bootstrap_mean_ci`와 결과가 같아야 한다
