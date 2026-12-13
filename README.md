# SOXL·SOXS 대시보드

SOXL·SOXS의 분봉 차트와 지표를 보여 주는 로컬 대시보드다. 매일 장에 들어가기 전과 장중에 연다. Mac에서 돌리고, 주문은 증권사 앱에서 직접 낸다.

> 화면에 나오는 숫자는 과거 빈도와 현재 상태이고 투자 권유가 아니다. 주문을 보내거나 계좌에 연결하는 기능은 없다.

## 지금 되는 것

- 데이터 파이프라인: Alpaca에서 SOXL·SOXS 1분봉과 일봉을 받아 Parquet로 저장(`backfill`, `update`), 저장된 자료 검사(`audit`)
- 차트 화면: 분봉 캔들, 이동평균, VWAP, 볼린저, 거래량, RSI, MACD, 세션 음영(프리·애프터), 전일 종가와 당일 고저선
- 진입가를 넣으면 익절·손절선, 살 수 있는 주식 수, 왕복 비용, 손익분기 승률
- 시각을 지정해 OHLCV와 지표 값을 표로 조회

아직 없는 것: 오늘의 상황, 과거 통계 패널, 지표 성적표, 장중 자동 갱신(`.kiro/specs/03~06`).

## 합성 자료 데모 (키 필요 없음)

실제 시세가 아닌 합성 자료로 화면을 둘러본다.

```
uv sync
SOXL_DASH_DEMO=1 uv run streamlit run streamlit_app.py
```

## 실제 자료로 쓰기

1. Python 3.13과 [uv](https://docs.astral.sh/uv/)를 준비한다
2. Alpaca 계정을 만들고 키를 발급한다. `.env.example`을 `.env`로 복사해 키를 넣는다. 키를 다른 곳에 붙여 넣지 않는다
3. `config/settings.example.toml`을 `config/settings.toml`로 복사한다
4. 분봉은 1년치면 충분하다
   ```
   uv run python -m soxl_dash.cli backfill --start 2025-12-01
   uv run python -m soxl_dash.cli audit
   uv run streamlit run streamlit_app.py
   ```
5. 매일: `uv run python -m soxl_dash.cli update`

시세는 Alpaca 무료 플랜(최근 15분은 IEX 잠정, 그 전은 SIP)을 기준으로 한다. **시세 데이터를 공개 서버에 올리거나 재배포하지 않는다.** 공개 데모는 합성 자료만 쓴다.

## 개발

```
uv run pytest -q          # 테스트(네트워크와 키가 필요 없다)
uv run pytest reference -q
```

- 구조와 원칙: `docs/GUIDE.md`, `docs/architecture.md`
- 계산 코드(`core/`, `panels/`)는 Streamlit과 네트워크, 파일을 모른다. 파일은 `data/`만 다룬다
- `reference/`는 검증된 참조 구현이다. 수정하지 않는다

## 라이선스

MIT. `LICENSE` 참조.
