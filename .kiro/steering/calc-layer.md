---
inclusion: fileMatch
fileMatchPattern: ["src/soxl_dash/core/**", "src/soxl_dash/panels/**", "src/soxl_dash/strategies/**", "tests/core/**", "tests/panels/**", "tests/strategies/**"]
---
# 계산 계층

`core/`, `panels/`, `strategies/`를 만질 때 적용한다. 정의는 첫 파일, 동작 기준은 둘째 파일이다.

#[[file:docs/algorithms.md]]

#[[file:reference/algorithms_reference.py]]

## 작업 순서

1. `docs/algorithms.md`에서 정의를 찾는다. 정의가 없으면 만들지 말고 질문한다
2. 참조 구현에 같은 함수가 있으면 그 입력과 기대값으로 테스트를 먼저 쓴다
3. 구현한다. 참조와 소수점 9자리까지 같아야 한다
4. 미래 참조 테스트를 붙인다
5. 속도가 필요하면 그다음에 고치고, 고친 뒤에도 참조 대조 테스트가 통과해야 한다

## 금지

- streamlit, alpaca, 파일 경로, 네트워크를 가져오지 않는다
- 설정 숫자를 코드에 쓰지 않는다. 함수 인자나 설정 객체로 받는다
- 전략 파일에서 체결 가격이나 비용을 계산하지 않는다
