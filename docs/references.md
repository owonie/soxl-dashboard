# 참고 문헌과 쓰임

논문마다 요지 한두 줄과 이 프로젝트에서 쓰는 곳을 적는다. 수치는 기획서의 문헌 조사 탭에서 원문과 대조한 것이고, 링크도 그 탭의 Sources에 있다. 학술지 이름과 권호는 인용하기 전에 원문에서 다시 확인한다.

## 1. 화면과 직접 연결되는 연구

| 연구 | 요지 | 쓰는 곳 |
|---|---|---|
| Gao, Han, Li, Zhou (2018), Market Intraday Momentum | SPY 1993~2013. 첫 30분 수익률이 마지막 30분 수익률을 예측. R² 1.6%, 타이밍 전략 연 6.67%(비용 후 4.46%) | 마감 30분 패널의 r_first 표, S2 |
| Baltussen, Da, Lammers, Martens (2021), Hedging Demand and Market Intraday Momentum | 선물 60여 종 1974~2020. 마지막 30분 모멘텀이 감마 헤지와 레버리지 ETF 재조정에서 나오고 1~3일 안에 되돌려짐 | 마감 30분 패널, 유형 B의 "다음 날 반등" 가설 |
| Barbon, Beckmeyer, Buraschi, Moerke (2022) | 레버리지 ETF 재조정 효과가 시간이 갈수록 줄었고 다음 날 시가에 되돌려짐 | 마감 30분 패널을 기간별로 나눠 보는 이유 |
| Cheng & Madhavan (2009) | 재조정 규모 L(L−1)r × 순자산 | 재조정 수요 추정 (`letf_rebalance_fraction`) |
| Ivanov & Lenkey (2018), Shum 외 (2016) | 레버리지 ETF 재조정이 마감 변동성을 키우는 정도에 대한 엇갈린 추정 | 재조정 수요를 "크기의 감"으로만 표시하는 이유 |
| Pandey & Joshi (2023), arXiv 2306.12434 | 국가 ETF 16개 2009~2019. IBS < 0.2인 날 다음 날 상승 비율 54~61%. 수수료 미반영 사전 공개 논문 | 유형 B 패널, S3 |
| Lou, Polk, Skouras (2019), A Tug of War | 오버나이트와 장중 수익률은 성격이 다르고 서로 반대로 움직이는 경향 | 유형 B에서 다음 날 시가까지와 종가까지를 따로 보여 주는 이유 |
| Zarattini & Aziz (2023), Can Day Trading Really Be Profitable? | QQQ·TQQQ 개장 범위 돌파 2016~2023, 1,795거래. 슬리피지 0, 수수료 주당 0.0005달러 가정 | S1의 규칙 |
| Krueger의 재현(MQL5), QuantInsti의 비판 | 같은 규칙을 NQ에 적용하면 비용 후 거래당 +0.002R, 무작위 대비 우위 약 0.1R. 0.13R을 가려내려면 약 1,100거래 필요 | S1의 기대 수준, 무작위 기준선이 필요한 이유 |
| Li, Sakkas, Urquhart (2022), Intraday Time Series Momentum | 선진국 16개 시장에서 장중 모멘텀 확인 | S2 |
| Zarattini, Aziz, Barbon (2024), Beat the Market | SPY 2007~2024 장중 모멘텀, 연 19.6%, 샤프 1.33. 표본 내 결과 | 탐색 단계의 후보 |

## 2. 기대 수준을 정하는 연구

| 연구 | 요지 | 쓰는 곳 |
|---|---|---|
| Marshall, Cahan, Cahan (2008) | SPDR 5분봉 2002~2003, 규칙 7,846개. 데이터 스누핑을 보정하면 유의한 규칙 없음 | 지표 성적표의 기본 가정: 대부분 기각될 것 |
| Schulmeister (2009) | 기술적 모형 2,580개. 30분봉에서 1983~2007 비용 전 연 7.2%, 수익성이 일봉에서 분봉으로 옮겨 감 | 봉 주기별 비교(탐색) |
| Bajgrowicz & Scaillet (2012) | DJIA 1897~2011. 오발견율을 통제하고 비용을 넣으면 수익성이 사라짐 | 기준 1(다중 검정 보정), 기준 4(비용) |
| Rink (2023) | 지수 41개, 규칙 6,406개. 표본 내에서는 다수 유의, 비용 20bp에서 급감, 표본 외 지속성 없음 | 자료 분할, 봉인 구간 |
| Barber, Lee, Liu, Odean (2014) | 대만 1992~2006. 꾸준히 이익을 낸 데이트레이더는 1% 미만 | 판정 기준의 엄격함 |
| Chague, De-Losso, Giovannetti (2020) | 브라질. 300일 이상 지속한 데이트레이더의 97%가 손실 | 같음 |
| SEBI (2024) | 인도 개인 장중 거래자의 70% 이상이 손실, 거래가 많을수록 손실 비율 상승 | 같음 |
| Lo & MacKinlay (1988), Lo (2004), Fama (1970) | 단기 수익률은 완전한 무작위가 아니지만 예측 가능성은 작고 시기에 따라 변함 | 기간별·국면별로 나눠 보는 이유 |
| Cont, Kukanov, Stoikov (2014) | 주문 흐름 불균형과 가격 변화는 같은 시점에서 선형 관계 | 호가 데이터가 없으므로 이 프로젝트 범위 밖 |
| Kahneman & Klein (2009) | 직관이 믿을 만하려면 규칙성 있는 환경과 빠른 피드백이 필요 | 대시보드가 추천 대신 빈도를 보여 주는 이유 |
| Harvey 외 (2017), Man vs. Machine | 재량형과 시스템형 헤지펀드의 위험 조정 성과는 비슷 | 같음 |

## 3. 검증 방법

| 연구 | 요지 | 쓰는 곳 |
|---|---|---|
| Bailey & López de Prado (2014), The Deflated Sharpe Ratio | 시도 횟수, 왜도, 첨도를 반영해 샤프를 보정 | `deflated_sharpe`, 기준 2 |
| Bailey, Borwein, López de Prado, Zhu (2017), The Probability of Backtest Overfitting | 조합 대칭 교차 검증(CSCV)으로 과최적화 확률 추정 | `pbo_cscv`, 기준 3 |
| Harvey, Liu, Zhu (2016) | 새 요인은 t값 3.0을 넘어야 한다는 제안 | 기준 1의 엄격한 유의수준 |
| Politis & Romano (1994), The Stationary Bootstrap | 자기상관이 있는 계열의 부트스트랩 | `bootstrap_mean_ci` |
| Wilson (1927) | 비율의 신뢰구간 | `wilson_interval`, 모든 패널의 승률 |

## 4. 지표의 원전

| 지표 | 원전 |
|---|---|
| RSI, ATR, ADX/DMI, Wilder 평활 | Wilder (1978), New Concepts in Technical Trading Systems |
| MACD | Appel (1979) |
| 볼린저 밴드 | Bollinger (1980년대, 2001년 저서) |

## 5. 한 줄 요약

기술적 지표가 비용을 빼고도 꾸준히 통했다는 증거는 약하고, 통했다는 논문은 대개 비용이나 다중 검정 처리가 느슨하다. 비교적 근거가 있는 쪽은 마감 무렵의 흐름(헤지·재조정 수요)과 그 되돌림이다. 그래서 대시보드는 지표를 "신호"가 아니라 "차트 위의 참고선"으로 두고, 숫자로 답하는 패널은 마감 30분과 다음 날 반등에 집중한다.
