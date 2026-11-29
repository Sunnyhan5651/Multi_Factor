# Multi_Factor — JKP 기반 KOSPI Multi-Factor Portfolio & Factor Allocation

**벤치마크 논문**: Jensen, Kelly & Pedersen (2023), *Is There a Replication Crisis in Finance?*, Journal of Finance
**원칙**: 아이디어(테마 구조, 특성 정의, 포트폴리오 구성 규칙)는 논문에서 가져오고, **파라미터는 우리 데이터의 In-Sample에서 직접 추정**한 뒤 **Out-of-Sample로만 평가**합니다.

| 실습 | 내용 |
|---|---|
| **실습1** | JKP 테마 5개로 Multi-Factor Portfolio 구성 → **Portfolio Combination vs Signal Combination** 비교 → **Factor Exposure Targeting** + **Size / Beta / Sector** 노출 통제 |
| **실습2** | 실습1 포트폴리오를 테마별로 분해해 **Static vs Factor Momentum vs Factor Momentum + Factor Risk** 배분 → **Out-of-Sample** 비교 |

> **⚠️ 데이터 소스**: 가격 데이터는 **KRX Open API**를 기본으로 쓰도록 작성했습니다. 하지만 현재 KRX 인증키가 `401 Unauthorized Key`로 거절되어, 아래 결과는 **fallback 소스(FDR 종목리스트 + 네이버 수정주가)** 로 계산했습니다. 재무 데이터는 **DART Open API**를 정상적으로 사용했습니다.
> KRX 키를 재발급한 뒤 `python scripts/00_fetch_data.py --source krx` 를 실행하고 01~03 스크립트를 다시 돌리면 KRX 원자료 기준으로 바뀝니다. (각 `results/*/summary.md` 첫 줄에 사용한 소스가 기록됩니다.)

---

## 1. 왜 JKP인가

JKP는 문헌에 나온 153개 팩터를 93개국에서 재현하고, 비슷한 팩터들을 **13개 테마**로 묶었습니다. 결론은 "대부분의 팩터는 재현되며, 팩터는 개별이 아니라 **테마 단위로** 보는 것이 맞다"입니다. 이 프로젝트가 논문에서 가져온 것은 다음 세 가지입니다.

1. **팩터 선택**: JKP 테마와 특성 정의
2. **팩터 구성**: **3분위 · capped value-weight 롱숏** 규칙
3. **결합 구조**: 특성 → 테마 → 멀티팩터

반대로 **테마 가중치, 모멘텀 lookback, 위험 추정 창, 변동성 목표는 논문값을 쓰지 않고 IS에서 추정**합니다.

## 2. 팩터 (JKP 테마 5개, 특성 12개)

| 테마 | 특성 (+ 높을수록 매수 / − 낮을수록 매수) | 한 줄 직관 |
|---|---|---|
| **VALUE** | `be_me`(+) 장부가/시총, `ni_me`(+) 이익/시총, `sale_me`(+) 매출/시총 | 싼 주식 |
| **PROFIT** | `ope_be`(+) 영업이익/자본, `ni_be`(+) ROE, `op_at`(+) 영업이익/자산 | 돈 잘 버는 기업 |
| **INVEST** | `at_gr1`(−) 총자산 증가율, `be_gr1`(−) 자본 증가율 | 보수적으로 투자하는 기업 |
| **MOMENTUM** | `ret_12_1`(+) 12-1개월 수익률, `ret_6_1`(+) 6-1개월 수익률 | 오르던 주식 |
| **LOWRISK** | `ivol_capm_252d`(−) CAPM 잔차 변동성, `rvol_21d`(−) 1개월 변동성 | 덜 흔들리는 주식 |

- **테마 점수**: 각 특성을 유니버스 안에서 z-score로 만든 뒤, 테마 안의 특성 z를 평균합니다.
- **통제변수**: SIZE(log 시총), BETA(252일 시장 베타), SECTOR(11개 대분류). 수익 팩터가 아니라 **제거할 노출**입니다.
- **재무 데이터 시점**: FY t 사업보고서는 **t+1년 4월 말 리밸런싱부터** 씁니다(법정 제출기한 90일 이후). 그래서 look-ahead가 없습니다.

## 3. 데이터와 IS / OOS 설계

| 항목 | 내용 |
|---|---|
| 가격 | KRX Open API `sto/stk_bydd_trd` (기본) / fallback: 네이버 수정주가. 상장폐지 종목 포함 |
| 재무 | DART **다중회사 주요계정 API**(`fnlttMultiAcnt`): 호출 1회에 100개 회사. 사업보고서 FY2015~2025, **총 110회 호출, 약 1분**. 연결재무제표 우선 |
| 섹터 | 네이버 업종 / KRX 업종 → 11개 대분류 |
| 유니버스 | 매월 말 KOSPI 보통주 **시가총액 상위 500** (종가 ≥ 1,000원, 252일 중 200일 이상 거래) |
| 거래비용 | 거래금액 1단위당 30bp (대차비용 미포함) |

**표본은 2016-04부터입니다.** DART 재무 API가 FY2015부터만 데이터를 주기 때문입니다(FY2013·2014 요청 시 "데이터 없음"을 확인했습니다).

| 구간 | 기간 (리밸런싱 기준) | 개월 | 포함된 국면 | 용도 |
|---|---|---:|---|---|
| **In-Sample** | 2016-04 ~ 2021-12 | 69 | 2018 하락장, 2020 코로나 급락·반등, 2021 랠리 | 파라미터 추정 |
| **Out-of-Sample** | 2022-01 ~ 2026-10 | 58 | 2022 하락장, 2024 밸류업, 2025~26 랠리 | 평가만 |

**분할 기준**
- 약 55 : 45로 나눠 IS에서 추정할 만큼, OOS에서 평가할 만큼의 기간을 각각 확보했습니다(양쪽 모두 4.5년 이상).
- 연도 경계에서 나눴고, 양쪽 모두 상승·하락 국면을 포함합니다.
- **추정 가능한 것만 추정합니다.** 69개월이면 Sharpe 추정의 표준오차가 약 0.42라 평균수익률은 거의 추정할 수 없습니다. 반면 변동성은 훨씬 정확합니다. 그래서 실습1의 테마 가중치는 **평균이 아니라 변동성으로** 추정합니다.

## 4. 실습1 — Multi-Factor Portfolio

모든 포트폴리오는 **달러중립 롱숏(롱 100% / 숏 100%)** 입니다.

| 포트폴리오 | 구성 방법 |
|---|---|
| 테마 팩터 | **JKP 방식**: 특성마다 상위 1/3 롱, 하위 1/3 숏(capped value-weight) → 테마 안에서 평균 |
| **A. Portfolio Combination** | 5개 테마 팩터 포트폴리오를 테마 가중치대로 합침 (JKP 기본 방식) |
| **B. Signal Combination** | 테마 점수를 테마 가중치로 먼저 합친 composite 하나로 3분위 롱숏 |
| **C1. Exposure Targeting** | 테마 노출을 **테마 가중치 비율대로** 정확히 맞춘 포트폴리오 |
| **C2. C1 + 노출 통제** | C1에 **Size = 0, Beta = 0, 섹터별 순비중 = 0** 조건을 추가 |

C의 비중은 "노출 조건을 정확히 만족하는 가장 작은 포트폴리오"입니다(회귀의 정규방정식과 같은 형태).

$$\min_w \sum_i w_i^2 \;\; \text{s.t.}\;\; \sum_i w_i\,\text{theme}_{i,k} = t_k\ (\forall k),\;\; \sum_i w_i\,\text{size}_i = \sum_i w_i\,\beta_i = 0,\;\; \sum_{i\in s} w_i = 0\ (\forall s)
\quad\Rightarrow\quad w = X^\top (XX^\top)^{-1} b$$

### IS 추정: 테마 가중치 $t_k$

IS 기간 순수 테마 포트폴리오(자기 테마 노출 1, 나머지 0)의 **변동성 역수**를 씁니다. 순수 테마끼리 상관이 거의 0이라, 이렇게 하면 각 테마가 위험을 비슷하게 나눠 갖습니다.

| | VALUE | PROFIT | INVEST | MOMENTUM | LOWRISK |
|---|---:|---:|---:|---:|---:|
| IS 변동성 (연) | 6.5% | 8.5% | 8.8% | 10.7% | 13.5% |
| IS Sharpe | -0.41 | 0.03 | 0.03 | -0.12 | 0.83 |
| **채택: 변동성 역수** | **0.28** | **0.21** | **0.21** | **0.17** | **0.13** |
| 비교: 동일가중 | 0.20 | 0.20 | 0.20 | 0.20 | 0.20 |
| 비교: IS Sharpe 비례 | 0.00 | 0.03 | 0.03 | 0.00 | 0.94 |

### 결과

| 포트폴리오 | IS Sharpe (net) | **OOS Sharpe (net)** | OOS Sharpe (gross) | OOS 수익률 (net) | OOS Vol | OOS MDD | 월 회전율 |
|---|---:|---:|---:|---:|---:|---:|---:|
| VALUE | 0.24 | 0.15 | 0.22 | 2.4% | 15.8% | -16.7% | 0.30 |
| PROFIT | -0.04 | 0.60 | 0.69 | 5.9% | 9.7% | -9.0% | 0.25 |
| INVEST | -0.15 | -0.47 | -0.37 | -5.1% | 10.8% | -40.0% | 0.31 |
| MOMENTUM | -0.33 | 0.32 | 0.50 | 6.3% | 19.7% | -24.2% | 0.97 |
| LOWRISK | -0.15 | -0.33 | -0.21 | -9.0% | 27.1% | -61.7% | 0.95 |
| A. Portfolio Combination | 0.05 | 0.18 | 0.30 | 3.6% | 20.3% | -23.2% | 0.69 |
| B. Signal Combination | -0.01 | 0.15 | 0.34 | 2.2% | 14.5% | -19.2% | 0.74 |
| C1. Exposure Targeting | -0.15 | 0.86 | 1.06 | 10.8% | 12.6% | -11.8% | 0.72 |
| **C2. + Size/Beta/Sector 통제** | -0.13 | **1.13** | **1.43** | 11.7% | 10.3% | **-8.0%** | 0.88 |

**가중치 추정 방법 비교** (C2, net Sharpe)

| | IS | OOS |
|---|---:|---:|
| 동일가중 (추정 없음) | 0.03 | 1.04 |
| **IS 변동성 역수 (채택)** | -0.13 | **1.13** |
| IS Sharpe 비례 | **0.43** | 0.39 |

**사전 노출** (전 기간 평균, gross 200% 기준) / **사후 노출** (전 기간 회귀 $r = \alpha + \beta_{MKT}MKT + \beta_{SMB}SMB$)

| | VALUE | PROFIT | INVEST | MOM | LOWRISK | SIZE | BETA | Σ\|섹터\| | β_MKT (t) | β_SMB (t) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A. Portfolio Comb | 1.27 | 0.84 | 0.80 | 0.36 | 1.13 | 0.02 | -0.19 | 0.71 | **-0.32** (-5.5) | -0.01 (-0.0) |
| B. Signal Comb | 1.25 | 0.87 | 0.62 | 0.66 | 0.93 | 0.10 | -0.16 | 0.67 | -0.20 (-4.3) | -0.15 (-1.4) |
| C1. Targeting | 1.78 | 1.37 | 1.33 | 1.09 | 0.86 | -0.09 | -0.14 | 0.65 | -0.14 (-3.2) | -0.25 (-2.5) |
| C2. + 통제 | 1.62 | 1.25 | 1.21 | 0.99 | 0.78 | **0** | **0** | **0** | **-0.06** (-1.5) | -0.25 (-2.8) |

![](results/practice1/fig2_combination_net.png)
![](results/practice1/fig3_exante_exposures.png)

### 해석
1. **IS와 OOS의 국면 차이가 큽니다.** IS(2016~2021)에는 대부분 포트폴리오의 Sharpe가 0 근처였고, OOS(2022~)에는 대부분 플러스였습니다. 그래서 "IS에서 성과 좋았던 것"을 고르는 방식은 위험합니다.
2. **A → B: 신호를 먼저 합치면 상쇄가 줄어듭니다.** A는 테마별 포트폴리오를 합칠 때 롱과 숏이 서로 상쇄돼 실제 gross가 200%에서 **83%** 로 줄어듭니다(재조정 전). 다만 두 방식의 Sharpe 차이는 이 표본에서 뚜렷하지 않습니다.
3. **B → C1: 노출을 의도대로 맞추면 성과가 크게 오릅니다.** A·B에서는 테마 노출이 의도한 비율과 다르게 들어갑니다(예: A의 MOMENTUM 0.36). C1은 IS에서 정한 비율대로 정확히 담고, OOS net Sharpe가 0.15에서 **0.86**으로 오릅니다.
4. **C1 → C2: 원치 않는 노출을 없애면 더 좋아집니다.** LOWRISK·VALUE 때문에 생긴 음(−)의 시장 베타(A −0.32)를 포함해 Size·Beta·섹터 노출을 0으로 맞추자 OOS net Sharpe **1.13**, MDD **−8%** 로 가장 안정적이었습니다.
5. **평균은 추정하지 말고 위험만 추정합니다.** IS Sharpe 비례 가중치는 IS에서 가장 좋아 보였지만(0.43) LOWRISK에 94%를 몰아 OOS에서 가장 나빴습니다(0.39). 변동성 역수는 OOS에서 동일가중보다 약간 나았습니다(1.13 vs 1.04).
6. **한계: 특성 중립 ≠ 수익률 중립.** C2는 사전 SIZE 노출이 0이지만 사후 β_SMB가 −0.25로 남습니다.

---

## 5. 실습2 — 테마 배분 (Static vs Factor Momentum vs FM + Factor Risk)

**배분 대상**: 실습1 C2를 테마별로 분해한 **순수 테마 포트폴리오 5개**입니다. 각 포트폴리오는 자기 테마 노출 1, 다른 테마·Size·Beta·Sector 노출 0입니다. 세 모델 모두 **실습1에서 IS 추정한 테마 가중치**에서 출발합니다.

| 모델 | 규칙 | IS에서 추정한 파라미터 |
|---|---|---|
| **Static** | 실습1 테마 가중치(변동성 역수) 고정 | 테마 가중치 |
| **Factor Momentum** | 과거 L개월 수익률이 플러스인 테마만 Static 비율대로 보유, 모두 마이너스면 현금 | lookback L ∈ {1, 3, 6, 12} |
| **FM + Factor Risk** | FM이 고른 테마를 최근 window개월 **변동성 역수**로 가중(매월 재추정) + 전체 변동성을 목표치에 맞추도록 레버리지 조정(상한 2배) | L, window ∈ {12, 24, 36}, 변동성 목표 |

- **IS 2017-04 ~ 2021-12 (57개월)**: 표본 첫 12개월(2016-04 ~ 2017-03)은 모멘텀 계산에 필요한 준비 기간입니다. 파라미터는 그리드에서 **IS net Sharpe**로 고릅니다. 변동성 목표는 Static의 IS 변동성(4.1%)입니다.
- **OOS 2022-01 ~ 2026-10 (58개월)**: IS에서 정한 값으로 평가만 합니다.
- 회전율과 거래비용은 종목 단위로 계산합니다.

### 결과

IS 선택 결과: **FM L = 3**, **FM + Risk L = 3, window = 24**, 변동성 목표 4.1%

| Net of costs | IS Sharpe | **OOS Sharpe** | OOS 수익률 | OOS Vol | OOS MDD | OOS 월 회전율 |
|---|---:|---:|---:|---:|---:|---:|
| **Static** | -0.30 | **1.14** | 5.4% | 4.8% | **-3.7%** | 0.35 |
| Factor Momentum (L=3) | -0.07 | -0.23 | -1.5% | 6.4% | -13.3% | 0.96 |
| FM + Factor Risk (L=3, w=24) | -0.15 | -0.23 | -1.1% | 4.7% | -8.6% | 0.68 |

OOS에서 Static 대비 연 초과수익: Factor Momentum **−6.9%p (t = −3.4)**, FM + Factor Risk **−6.5%p (t = −4.1)**. **Static이 유의하게 우수합니다.**

**IS 그리드** (선택은 IS로만, OOS 열은 사후 참고용)

| L | FM IS | FM OOS | FM+Risk IS (w=24) | FM+Risk OOS (w=24) |
|---:|---:|---:|---:|---:|
| 1 | -0.85 | 0.13 | -0.85 | 0.09 |
| **3** | **-0.07** | **-0.23** | **-0.15** | **-0.23** |
| 6 | -0.76 | 0.51 | -0.78 | 0.35 |
| 12 | -0.30 | 0.61 | -0.41 | 0.61 |

| 순수 테마 Sharpe (gross) | VALUE | PROFIT | INVEST | MOMENTUM | LOWRISK |
|---|---:|---:|---:|---:|---:|
| IS (2017-04 ~ 2021-12) | -0.57 | 0.11 | -0.23 | 0.00 | 0.66 |
| OOS (2022-01 ~ 2026-10) | 0.76 | 0.24 | 0.44 | 0.92 | 0.78 |

![](results/practice2/fig2_allocation_net.png)
![](results/practice2/fig5_weights_FM_Risk.png)

### 해석
1. **Static이 가장 좋았고, 차이가 통계적으로 유의합니다.** OOS에서는 다섯 테마가 모두 플러스였습니다. 순수 테마끼리 상관이 거의 0이라 꾸준히 모두 들고 가는 것만으로 분산효과가 컸습니다.
2. **IS 튜닝이 OOS에서 역효과를 냈습니다.** IS에서는 L = 3이 가장 덜 나빴지만, OOS에서는 L = 3이 가장 나빴습니다. 단기 lookback은 테마를 자주 껐다 켜서 회전율이 약 3배(0.35 → 0.96)로 늘었습니다. 12개월 lookback이었다면 OOS 0.61로 플러스였지만, 그래도 Static(1.14)보다 낮습니다.
3. **Factor Risk는 위험 관리에는 효과가 있었습니다.** FM 대비 변동성(6.4% → 4.7%)과 MDD(−13.3% → −8.6%)가 IS와 OOS 모두에서 줄었습니다. 다만 수익원(모멘텀 신호)이 약해 Sharpe는 개선되지 않았습니다.
4. **결론**: 이 데이터에서는 **"IS에서 위험만 추정해 정한 정적 멀티팩터를 꾸준히 보유"** 하는 것이 타이밍보다 낫습니다. 모멘텀 타이밍은 짧은 IS에서 파라미터를 고를 때 과최적화 위험이 큽니다.

---

## 6. JKP 벤치마크 검증 — 왜 성과가 기대보다 약한가

JKP가 공개한 **한국 팩터 수익률**(jkpfactors.com, KOSPI+KOSDAQ 전체, capped value-weight)과 우리 팩터를 겹치는 기간 **2016-05 ~ 2024-12 (104개월)** 동안 비교했습니다. Sharpe는 모두 비용 전입니다.

| 테마 | 우리–JKP 상관 | Sharpe 우리 | Sharpe JKP (같은 기간) | JKP 장기 Sharpe (1995~2016-04) |
|---|---:|---:|---:|---:|
| VALUE | **0.87** | 0.31 | 0.44 | 0.67 |
| PROFIT | 0.76 | 0.19 | 0.24 | 0.47 |
| INVEST | 0.57 | 0.07 | 0.08 | 0.10 |
| MOMENTUM | **0.89** | 0.23 | 0.11 | 0.09 |
| LOWRISK | **0.88** | 0.05 | 0.20 | 0.26 |

![](results/benchmark/fig1_theme_vs_jkp.png)

**JKP 한국 13개 테마: 장기 vs 최근**

| JKP 테마 | 장기 1995~2016 | 최근 2016~2024 | 사용 |
|---|---:|---:|:---:|
| value | 0.67 | 0.44 | ✔ |
| quality | 0.63 | **0.04** | |
| profitability | 0.47 | 0.24 | ✔ |
| short_term_reversal | 0.34 | 0.37 | |
| accruals | 0.29 | 0.08 | |
| low_risk | 0.26 | 0.20 | ✔ |
| profit_growth | 0.16 | -0.07 | |
| investment | 0.10 | 0.08 | ✔ |
| momentum | 0.09 | 0.11 | ✔ |
| seasonality | 0.07 | 0.25 | |
| debt_issuance | 0.03 | 0.21 | |
| low_leverage | -0.03 | -0.06 | |
| size | -0.05 | 0.19 | |

### 결론
1. **구현은 맞습니다.** 우리 팩터와 JKP 팩터의 상관이 테마 기준 0.57~0.89, 특성 기준 0.58~0.90입니다. 유니버스가 다른데도(우리: KOSPI 상위 500 / JKP: 한국 전체) JKP 방식을 제대로 재현했습니다.
2. **원인 ① 시장 국면: 최근 한국에서는 JKP 팩터 자체가 약했습니다.** 우리가 쓴 5개 테마의 JKP 평균 Sharpe는 장기 0.32에서 최근 0.21로 떨어졌습니다. 특히 quality(0.63 → 0.04), profitability(0.47 → 0.24), value(0.67 → 0.44)가 크게 약해졌습니다. 우리가 아니라 시장의 문제입니다.
3. **원인 ② 테마 선택: MOMENTUM·INVEST는 한국에서 원래 약합니다.** JKP 한국 장기 Sharpe가 각각 0.09, 0.10입니다. 미국 문헌의 대표 테마를 골랐지만, 한국에서는 장기적으로도 프리미엄이 작았습니다.
4. **원인 ③ 구현 차이(일부):** LOWRISK는 우리가 0.05, JKP가 0.20입니다. 1개월 변동성 특성(`rvol_21d`)이 우리 쪽에서 −0.10으로 약했습니다. 반대로 MOMENTUM은 우리가 더 좋습니다(0.23 vs 0.11). 차이의 원인으로는 유니버스 차이(KOSDAQ·소형주 제외)와 fallback 데이터의 시가총액 근사를 의심하고 있으며, 검증은 하지 않았습니다.

**개선 방향**: 테마를 다시 고른다면 최근 성과가 아니라 **표본 이전(1995~2016) JKP 한국 장기 Sharpe**를 기준으로 골라야 look-ahead가 없습니다. 그 기준으로는 value, quality, profitability, short-term reversal, accruals, low_risk가 상위 6개입니다.

---

## 7. 실행 방법

```bash
pip install -r requirements.txt
cp config.example.json config.json         # KRX_API_KEY, DART_API_KEY 입력 (또는 환경변수)

python scripts/00_fetch_data.py            # 가격(KRX→fallback) + 섹터 + DART 재무
python scripts/01_multifactor.py           # 실습1 → results/practice1/
python scripts/02_factor_allocation.py     # 실습2 → results/practice2/
python scripts/03_jkp_benchmark.py         # JKP 한국 팩터와 비교 → results/benchmark/
```

```
mfactor/
  config.py      파라미터, API 키 로딩 (config.json 은 git 제외)
  krx_api.py     KRX Open API 가격 수집 (기본)
  fallback.py    FDR 종목리스트 + 네이버 수정주가 (KRX 키 실패 시)
  dart.py        DART 다중회사 주요계정 고속 수집
  sectors.py     섹터 11개 대분류
  data.py        소스 선택, 수익률 정제, 유니버스, 다음달 수익률
  factors.py     JKP 테마·특성 정의, z-score, 테마 점수
  portfolio.py   JKP capped-VW 3분위, Portfolio/Signal Combination, Exposure Targeting
  allocation.py  Static / Factor Momentum / FM + Factor Risk
  metrics.py, plots.py, pipeline.py
```

## 8. 한계

- **데이터**: 결과는 가격 fallback 기준입니다. 시가총액은 수정주가 × 현재 주식수로 근사했고, 섹터는 현재 분류를 과거에도 적용했습니다.
- **JKP와의 차이**: JKP의 13개 테마 중 5개만 사용했고, DART 주요계정(자산·부채·자본·매출·영업이익·순이익)으로 특성을 근사했습니다. JKP의 베이지안 계층 모형(테마 내 shrinkage)은 발표 범위를 넘어 생략했습니다.
- **재무 데이터**: 정정공시가 있으면 정정 후 수치를 원래 시점에 쓰게 되는 약간의 look-ahead가 있을 수 있습니다.
- **공매도**: 2023-11 ~ 2025-03 공매도 금지 기간이 포함되고 대차비용을 반영하지 않았습니다. 실전에서는 long-only 구현이 필요합니다.
- **기간**: 표본 127개월(IS 69 / OOS 58)로 짧습니다. 실습1의 OOS 차이는 대부분 통계적으로 유의하지 않고, IS와 OOS의 국면 차이가 커서 IS 추정의 신뢰도에 한계가 있습니다.

### 참고문헌
- Jensen, Kelly & Pedersen (2023), *Is There a Replication Crisis in Finance?*, Journal of Finance
- Fitzgibbons, Friedman, Pomorski & Serban (2017), *Long-Only Style Investing: Don't Just Mix, Integrate*
- Gupta & Kelly (2019), *Factor Momentum Everywhere*; Ehsani & Linnainmaa (2022), *Factor Momentum and the Momentum Factor*
