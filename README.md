# Multi_Factor — JKP 기반 KOSPI Multi-Factor Portfolio & Factor Allocation

**벤치마크 논문**: Jensen, Kelly & Pedersen (2023), *Is There a Replication Crisis in Finance?*, Journal of Finance

| 실습 | 내용 |
|---|---|
| **실습1** | JKP 테마 5개로 Multi-Factor Portfolio 구성 → **Portfolio Combination vs Signal Combination** 비교 → **Factor Exposure Targeting** + **Size / Beta / Sector** 노출 통제 |
| **실습2** | 실습1 포트폴리오를 테마별로 분해해 **Static vs Factor Momentum vs Factor Momentum + Factor Risk** 배분 → **Out-of-Sample** 비교 |

> **⚠️ 데이터 소스**: 가격 데이터는 **KRX Open API**를 기본으로 쓰도록 작성했습니다. 하지만 현재 KRX 인증키가 `401 Unauthorized Key`로 거절되어, 아래 결과는 **fallback 소스(FDR 종목리스트 + 네이버 수정주가)** 로 계산했습니다. 재무 데이터는 **DART Open API**를 정상적으로 사용했습니다.
> KRX 키를 재발급한 뒤 `python scripts/00_fetch_data.py --source krx` 를 실행하고 01·02 스크립트를 다시 돌리면 KRX 원자료 기준으로 바뀝니다. (각 `results/*/summary.md` 첫 줄에 사용한 소스가 기록됩니다.)

---

## 1. 왜 JKP인가

JKP는 문헌에 나온 153개 팩터를 93개국에서 재현하고, 비슷한 팩터들을 **13개 테마**로 묶었습니다. 결론은 "대부분의 팩터는 재현되며, 팩터는 개별이 아니라 **테마 단위로** 보는 것이 맞다"입니다. 이 프로젝트는 그 틀을 그대로 가져옵니다.

1. **팩터 선택**: 임의로 고르지 않고 JKP 테마와 특성 정의를 따릅니다.
2. **팩터 구성**: JKP 규칙인 **3분위 · capped value-weight 롱숏**을 씁니다.
3. **테마 단위 결합**: 특성 → 테마 → 멀티팩터 순서로 결합합니다.

## 2. 팩터 (JKP 테마 5개, 특성 12개)

KRX 가격 데이터와 DART 주요계정으로 만들 수 있는 대표 테마 5개를 골랐습니다. 특성 이름은 JKP 표기입니다.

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

## 3. 데이터

| 항목 | 내용 |
|---|---|
| 가격 | KRX Open API `sto/stk_bydd_trd` (기본) / fallback: 네이버 수정주가. 상장폐지 종목 포함 |
| 재무 | DART **다중회사 주요계정 API**(`fnlttMultiAcnt`): 호출 1회에 100개 회사. 사업보고서 FY2015~2025, **총 110회 호출, 약 1분**. 연결재무제표 우선 |
| 섹터 | 네이버 업종 / KRX 업종 → 11개 대분류 |
| 유니버스 | 매월 말 KOSPI 보통주 **시가총액 상위 500** (종가 ≥ 1,000원, 252일 중 200일 이상 거래) |
| 기간 | **2016-04 ~ 2026-10 월별 리밸런싱 (127개월)**. FY2015 재무가 쓰이는 시점부터 |
| 거래비용 | 거래금액 1단위당 30bp (대차비용 미포함) |

## 4. 실습1 — Multi-Factor Portfolio

모든 포트폴리오는 **달러중립 롱숏(롱 100% / 숏 100%)** 입니다.

| 포트폴리오 | 구성 방법 |
|---|---|
| 테마 팩터 | **JKP 방식**: 특성마다 상위 1/3 롱, 하위 1/3 숏(capped value-weight) → 테마 안에서 평균 |
| **A. Portfolio Combination** | 5개 테마 팩터 포트폴리오를 1/5씩 합침 (JKP 기본 방식) |
| **B. Signal Combination** | 5개 테마 점수를 먼저 평균한 composite 하나로 3분위 롱숏 |
| **C1. Exposure Targeting** | 5개 테마 노출이 **모두 같은 값**이 되도록 맞춘 포트폴리오 |
| **C2. C1 + 노출 통제** | C1에 **Size = 0, Beta = 0, 섹터별 순비중 = 0** 조건을 추가 |

C의 비중은 "노출 조건을 정확히 만족하는 가장 작은 포트폴리오"입니다(회귀의 정규방정식과 같은 형태).

$$\min_w \sum_i w_i^2 \;\; \text{s.t.}\;\; \sum_i w_i\,\text{theme}_{i,k} = 1\ (\forall k),\;\; \sum_i w_i\,\text{size}_i = \sum_i w_i\,\beta_i = 0,\;\; \sum_{i\in s} w_i = 0\ (\forall s)
\quad\Rightarrow\quad w = X^\top (XX^\top)^{-1} b$$

### 결과 (2016-04 ~ 2026-10)

| 포트폴리오 | Sharpe (gross) | **Sharpe (net)** | AnnRet (net) | Vol | MDD (net) | 월 회전율 |
|---|---:|---:|---:|---:|---:|---:|
| VALUE | 0.27 | 0.19 | 2.6% | 13.6% | -23.5% | 0.28 |
| PROFIT | 0.37 | 0.27 | 2.5% | 9.2% | -16.7% | 0.24 |
| INVEST | -0.20 | -0.32 | -3.0% | 9.3% | -44.4% | 0.29 |
| MOMENTUM | 0.31 | 0.07 | 1.1% | 15.2% | -30.8% | 0.98 |
| LOWRISK | -0.08 | -0.25 | -5.3% | 21.0% | -72.1% | 0.99 |
| A. Portfolio Combination | 0.23 | 0.06 | 1.0% | 17.8% | -39.0% | 0.87 |
| B. Signal Combination | 0.35 | 0.12 | 1.6% | 13.7% | -32.2% | 0.87 |
| C1. Exposure Targeting | 0.57 | 0.32 | 4.3% | 13.5% | -36.5% | 0.93 |
| **C2. + Size/Beta/Sector 통제** | **0.83** | **0.47** | 5.3% | 11.2% | -31.3% | 1.11 |

**사전 노출** (평균, gross 200% 기준)

| | VALUE | PROFIT | INVEST | MOM | LOWRISK | Composite/gross | SIZE | BETA | Σ\|섹터\| |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A. Portfolio Comb | 1.09 | 0.80 | 0.81 | 0.49 | 1.26 | 0.94 | 0.11 | -0.22 | 0.74 |
| B. Signal Comb | 1.09 | 0.84 | 0.64 | 0.77 | 1.07 | 0.94 | 0.19 | -0.19 | 0.68 |
| C1. Targeting | 1.26 | 1.26 | 1.26 | 1.26 | 1.26 | **1.34** | 0.09 | -0.19 | 0.64 |
| C2. + 통제 | 1.13 | 1.13 | 1.13 | 1.13 | 1.13 | 1.20 | **0** | **0** | **0** |

**사후 노출**: $r = \alpha + \beta_{MKT}\,MKT + \beta_{SMB}\,SMB$

| | α (연) | t(α) | β_MKT | t | β_SMB | t |
|---|---:|---:|---:|---:|---:|---:|
| A. Portfolio Comb | 8.1% | 1.72 | **-0.37** | -6.2 | -0.08 | -0.6 |
| B. Signal Comb | 6.6% | 1.71 | -0.25 | -5.1 | -0.23 | -2.1 |
| C1. Targeting | 8.4% | 2.19 | -0.24 | -4.9 | -0.47 | -4.3 |
| C2. + 통제 | 8.7% | **2.62** | **-0.09** | -2.0 | -0.35 | -3.7 |

![](results/practice1/fig2_combination_net.png)
![](results/practice1/fig3_exante_exposures.png)

### 해석
1. **A → B: 신호를 먼저 합치면 상쇄가 줄어듭니다.** A는 테마별 포트폴리오를 합칠 때 롱과 숏이 서로 상쇄돼, 실제 gross가 200%에서 **81%** 로 줄어듭니다(재조정 전). B는 이 상쇄가 없고 위험도 더 낮아 Sharpe가 0.23 → 0.35로 오릅니다.
2. **B → C1: 노출을 의도대로 맞추면 효율이 오릅니다.** A·B에서는 MOMENTUM·INVEST 노출이 VALUE·LOWRISK보다 작게 들어갑니다. C1은 5개 테마를 똑같이 담고, gross 1단위당 composite 노출이 0.94 → **1.34**로 커집니다.
3. **C1 → C2: 원치 않는 노출을 없애면 성과가 가장 좋아집니다.** LOWRISK·VALUE 때문에 생긴 **음(−)의 시장 베타**가 상승장에서 손실 요인이었습니다. 이를 포함해 Size·Beta·섹터 노출을 0으로 맞추자 Sharpe가 0.57 → **0.83**(net 0.47), α의 t값이 2.6으로 올랐습니다.
4. **한계: 특성 중립 ≠ 수익률 중립.** C2는 사전 SIZE 노출이 0이지만 사후 β_SMB가 −0.35로 남습니다. 시총이 같아도 저위험·가치주는 소형주 수익률과 덜 같이 움직이기 때문입니다.
5. **테마 수익률 상관**: 3분위 테마 팩터끼리는 VALUE–LOWRISK 상관이 **0.81**이지만, 순수 테마 포트폴리오(실습2)에서는 거의 0입니다. Exposure Targeting이 겹치는 노출을 분리한 결과입니다.

---

## 5. 실습2 — 테마 배분 (Static vs Factor Momentum vs FM + Factor Risk)

**배분 대상**: 실습1 C2를 테마별로 분해한 **순수 테마 포트폴리오 5개**입니다. 각 포트폴리오는 자기 테마 노출 1, 다른 테마·Size·Beta·Sector 노출 0입니다.

| 모델 | 규칙 (한 줄) |
|---|---|
| **Static** | 5개 테마 1/5씩 고정 |
| **Factor Momentum** | 과거 12개월 수익률이 플러스인 테마만 동일비중, 모두 마이너스면 현금 (Gupta & Kelly 2019) |
| **FM + Factor Risk** | Factor Momentum이 고른 테마를 **변동성 역수**로 가중하고, 전체 변동성을 목표치에 맞추도록 레버리지 조정(상한 2배) |

- 파라미터는 **문헌값으로 고정**했습니다(lookback 12개월, 위험 추정 36개월). 과최적화 여지를 없애기 위해 튜닝하지 않았습니다.
- **In-Sample 2017-04 ~ 2020-12**: 변동성 목표(= Static의 IS 변동성 4.7%)만 정합니다. **Out-of-Sample 2021-01 ~ 2026-10**(70개월)에서 비교합니다.
- 배분에는 매 시점 이전에 실현된 수익률만 씁니다. 회전율과 거래비용은 종목 단위로 계산합니다.

### 결과

| Net of costs | IS Sharpe | **OOS Sharpe** | OOS AnnRet | OOS Vol | OOS MDD | OOS 회전율 |
|---|---:|---:|---:|---:|---:|---:|
| **Static** | -0.25 | **0.97** | 4.6% | 4.8% | -4.4% | 0.46 |
| Factor Momentum | -0.60 | 0.69 | 4.6% | 6.7% | -6.7% | 0.88 |
| FM + Factor Risk | -0.54 | 0.55 | 2.9% | 5.4% | -5.5% | 0.67 |

OOS에서 Static 대비 차이의 t값: Factor Momentum −0.02, FM + Factor Risk −1.55. **둘 다 유의하지 않습니다.**

| 순수 테마 Sharpe (gross) | VALUE | PROFIT | INVEST | MOMENTUM | LOWRISK |
|---|---:|---:|---:|---:|---:|
| IS (2017-04 ~ 2020-12) | -0.64 | 0.19 | -0.02 | 0.09 | 0.22 |
| OOS (2021-01 ~ 2026-10) | 0.65 | 0.17 | 0.18 | 0.73 | 1.06 |

![](results/practice2/fig2_allocation_net.png)

### 해석
1. **Static이 가장 좋았습니다.** 순수 테마 5개는 서로 상관이 거의 0이라 **동일비중만으로도 분산효과가 큽니다.** OOS에서는 다섯 테마가 모두 플러스였습니다.
2. **Factor Momentum은 테마를 껐다 켜면서 손해를 봤습니다.** 회전율이 2배(0.46 → 0.88)로 늘었고, 반등하는 테마를 늦게 다시 담았습니다. 예를 들어 VALUE는 IS에서 −0.64였지만 OOS에서 0.65로 돌아섰습니다. 2018년처럼 모든 테마가 마이너스인 구간에서는 현금을 들고 있었습니다(그래프의 평평한 구간).
3. **Factor Risk를 더해도 개선되지 않았습니다.** 변동성 역수 가중은 변동성이 가장 큰 LOWRISK(13%)·MOMENTUM(11%) 비중을 줄였는데(OOS 평균 비중 0.30 → 0.26, 0.20 → 0.18), 하필 OOS에서는 이 두 테마가 가장 좋았습니다. 평균 레버리지도 0.88로 1보다 낮아 수익이 더 줄었습니다.
4. **결론**: 이 데이터에서는 **"잘 통제된 멀티팩터를 동일비중으로 꾸준히 들고 가는 것"** 이 타이밍보다 낫습니다. JKP가 강조한 "팩터 프리미엄은 장기적으로 존재한다"는 결과와 같은 방향입니다.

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
- **기간**: 127개월로 짧아 대부분의 차이가 통계적으로 유의하지 않습니다.

### 참고문헌
- Jensen, Kelly & Pedersen (2023), *Is There a Replication Crisis in Finance?*, Journal of Finance
- Fitzgibbons, Friedman, Pomorski & Serban (2017), *Long-Only Style Investing: Don't Just Mix, Integrate*
- Gupta & Kelly (2019), *Factor Momentum Everywhere*; Ehsani & Linnainmaa (2022), *Factor Momentum and the Momentum Factor*
