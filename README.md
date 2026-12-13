# SOXL·SOXS 대시보드

SOXL·SOXS의 분봉 차트와 과거 통계를 보여 주는 로컬 대시보드의 개발 지침 묶음이다. 아직 제품 코드는 없다. Kiro로 이 폴더를 열어 스펙 순서대로 만든다.

## 들어 있는 것

| 경로 | 내용 |
|---|---|
| `docs/GUIDE.md` | 지침서 본문. 여기부터 읽는다 |
| `docs/kiro-prompts.md` | Kiro에 붙여 넣을 프롬프트 모음 |
| `docs/` 나머지 | 구조, API 규격, 알고리즘 정의, 검증 기준, 참고 문헌 |
| `reference/` | 검증된 참조 구현과 테스트 37개. 수정하지 않는다 |
| `.kiro/steering/` | Kiro가 따르는 규칙 8개 (4개는 항상, 4개는 해당 폴더 작업 때만) |
| `.kiro/specs/` | 단계별 요구사항 6개 (EARS 형식) |
| `config/` | 설정 기본값, 사전 등록 초안 |

## 시작

1. Python 3.12 이상과 uv를 준비한다
2. Alpaca 계정을 직접 만들고 키를 발급한다. `.env.example`을 `.env`로 복사해 키를 넣는다. 키를 다른 곳에 붙여 넣지 않는다
3. `config/settings.example.toml`을 `config/settings.toml`로 복사한다
4. 참조 구현이 이 Mac에서도 통과하는지 확인한다

   ```
   uv run --with pytest --with pandas --with numpy pytest reference -q
   ```

5. Kiro로 이 폴더를 열고 `docs/GUIDE.md` 6절대로 스펙 01부터 진행한다

## 원칙

- 주문을 보내지 않는다. 자동매매가 아니다
- 숫자마다 표본 수를 함께 보여 준다
- 규칙은 숫자를 보기 전에 적어 둔다
- 단계 사이의 관문을 통과해야 다음으로 간다

이 묶음의 수치와 API 규격은 2026-12-13 기준이다. 쓰기 전에 원문을 확인한다. 화면에 나오는 통계는 과거 빈도이고 투자 권유가 아니다.
