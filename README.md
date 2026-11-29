# Multi_Factor — KOSPI Multi-Factor Portfolio & Factor Allocation

KOSPI 보통주를 대상으로 한 두 가지 실습 코드와 결과입니다.

| 실습 | 내용 |
|---|---|
| **실습1** | 4개 팩터로 Multi-Factor Portfolio 구성 (Fama-French 복제 아님) → **Signal Combination vs Portfolio Combination** 비교 → **Factor Exposure Targeting** 및 불필요한 **Size / Sector / Beta** 노출 통제 |
| **실습2** | 실습1의 포트폴리오를 기반으로 **Static Allocation vs Factor Momentum vs Factor Momentum + Factor Risk** 구성 및 **Out-of-Sample** 비교 |

> ### ⚠️ 데이터 소스 상태 (먼저 읽어 주세요)
> 코드는 **KRX Open API**(`openapi.krx.co.kr`, 유가증권 일별매매정보 `sto/stk_bydd_trd`)를 기본 데이터 소스로 사용하도록 작성되어 있습니다.
> 그런데 현재 보유한 인증키로 호출하면 모든 엔드포인트에서 **`401 Unauthorized Key`** 가 반환됩니다. 키 유효기간(1년)이 만료됐거나 서비스 이용신청이 승인되지 않은 것으로 보입니다.
> 그래서 **아래에 실린 결과는 fallback 소스(FDR 종목리스트 + 네이버 수정주가)로 계산한 것**입니다. 두 소스는 같은 패널 형식으로 저장되므로 분석 코드는 똑같습니다.
> 키를 재발급하거나 승인을 받은 뒤 `python scripts/00_fetch_data.py --source krx` 로 다시 수집하고 1·2번 스크립트를 실행하면 KRX 원자료 기준 결과로 바뀝니다. (각 `results/*/summary.md` 첫 줄에 사용한 데이터 소스가 기록됩니다.)

---

## 1. 실행 방법

```bash
pip install -r requirements.txt
cp config.example.json config.json         # KRX_API_KEY 입력 (또는 환경변수 KRX_API_KEY)

python scripts/00_fetch_data.py            # auto: KRX 키 확인 → 실패 시 fallback
python scripts/01_multifactor.py           # 실습1 → results/practice1/
python scripts/02_factor_allocation.py     # 실습2 → results/practice2/
```

- `config.json`, `data/`(원자료 캐시)는 `.gitignore` 대상이라 저장소에 올라가지 않습니다.
- KRX API는 하루 1회 호출로 KOSPI 전 종목 단면을 받아옵니다(약 3,400영업일). 일자별 원자료가 `data/krx_raw/`에 캐시되므로 중간에 끊겨도 이어서 받을 수 있습니다.

```
mfactor/
  config.py        파라미터, API 키 로딩
  krx_api.py       KRX Open API 수집기 (기본 소스)
  fallback.py      FDR 종목리스트 + 네이버 수정주가 (KRX 키 실패 시)
  sectors.py       섹터 분류 (네이버 업종 79개 / KRX 업종 → 11개 대분류)
  data.py          소스 선택, 수익률 정제, 월말 유니버스, 다음달 수익률
  factors.py       팩터·통제변수 계산, winsorize/z-score
  portfolio.py     분위 롱숏, Mix/Integrate, Exposure Targeting 최적화, 백테스트 엔진
  allocation.py    Static / Factor Momentum / FM + Factor Risk 배분
  metrics.py, plots.py, pipeline.py
scripts/           00 데이터 수집, 01 실습1, 02 실습2
results/           그림(png), 표(csv), summary.md
```

## 2. 데이터와 유니버스

| 항목 | 설정 |
|---|---|
| 기간 | 일별 2013-01 ~ 2026-11, 월말 리밸런싱 **2014-02 ~ 2026-10 (153개월)** |
| 유니버스 | 매월 말 KOSPI **보통주 시가총액 상위 500**, 종가 ≥ 1,000원, 당일 거래 있음, 최근 252일 중 유효 수익률 200일 이상 |
| 수익률 | 수정주가 기준 일별 수익률(배당 미포함). KRX 소스는 `FLUC_RT`(기준가 대비 등락률) 사용. 가격제한폭(±15%/±30%)을 넘는 값은 오류로 보고 결측 처리 |
| 생존편향 | KRX 일별 단면에는 상장폐지 종목이 자연히 포함됨. fallback 소스는 2013년 이후 KOSPI 상장폐지 보통주를 별도로 추가 |
| 섹터 | 현재 상장 종목은 네이버 업종 79개, 상장폐지 종목은 KRX 업종을 11개 대분류로 매핑 (IT_HW, COMM_SW, HEALTH, FIN, ENERGY_CHEM, MATERIALS, INDUSTRIALS, AUTO, CONS_DISC, STAPLES, UTIL) |
| 거래비용 | 거래금액(Σ\|Δw\|) 1단위당 **30bp** (수수료 + 슬리피지 + 매도 거래세 평균 근사, 대차비용 미포함) |

---

## 3. 실습1 — Multi-Factor Portfolio

### 3.1 팩터 정의

KRX 일별매매정보는 가격·거래·시가총액만 제공하고 재무 데이터는 없습니다. 그래서 **가격·거래 기반 팩터 4개**를 사전에 정했습니다. Fama-French의 SMB·HML·RMW·CMA는 쓰지 않았고, **Size는 수익 팩터가 아니라 통제 대상**으로만 사용합니다.

| 팩터 | 정의 (높을수록 매수) | 경제적 논리 |
|---|---|---|
| **MOM** | 12-1 모멘텀: t-252 ~ t-21 누적 로그수익률 | 정보에 대한 과소반응 |
| **LOWVOL** | −(126일 시장모형 잔차 변동성) | 레버리지 제약, 복권형 주식 선호 (저위험 이상현상) |
| **STR** | −(최근 21일 누적 수익률) | 단기 유동성 공급 프리미엄, 과잉반응 되돌림 |
| **LOWTURN** | −log(63일 평균 거래대금/시가총액) | 유동성 프리미엄, 개인 과열 거래 종목의 저성과 |

통제변수: **SIZE** = log 시가총액, **BETA** = 252일 시장 베타(0.67β + 0.33 수축), **SECTOR** = 11개 대분류 더미.
전처리: 매월 유니버스 안에서 1%/99% winsorize 후 z-score.

### 3.2 포트폴리오 구성

모든 포트폴리오는 **달러중립 롱숏(롱 100% / 숏 100%, gross 200%)** 으로 맞춰 노출을 같은 기준에서 비교합니다.

| 이름 | 방법 |
|---|---|
| 단일팩터 | 상위 20% 롱 / 하위 20% 숏, 동일가중 |
| **A. Portfolio Combination (Mix)** | 4개 단일팩터 롱숏 포트폴리오 비중을 1/4씩 합산한 뒤 gross 200%로 재조정 |
| **B. Signal Combination (Integrate)** | z-score 평균(composite)으로 분위 롱숏 |
| B2. Integrate + 섹터중립 | 섹터 안에서 z-score를 만들고 섹터 안에서 분위 선택 (단순한 통제) |
| **C. Factor Exposure Targeting** | 아래 최적화. C1 → C2 → C3 순서로 제약을 추가 |

**Exposure Targeting 최적화** (닫힌 해):

$$
\min_w \; w^\top D\, w \quad \text{s.t.}\quad
X_f^\top w = t_f\ (f\in\{\text{MOM, LOWVOL, STR, LOWTURN}\}),\;
X_{size}^\top w = 0,\; X_{beta}^\top w = 0,\; X_{sec,k}^\top w = 0\ \forall k
$$

$$
w^* = D^{-1}A^\top (A D^{-1} A^\top)^{-1} b
$$

- $D$ = 고유분산을 대각에 둔 행렬. 등가중 쪽으로 50% shrink 해서 소수 종목 집중을 막습니다.
- 섹터 더미 제약은 달러중립(Σw = 0)을 함께 보장합니다.
- 목표 노출은 4개 팩터 모두 같게 둡니다($t_f$ 동일). 이후 gross 200%로 스케일하므로 노출 비율은 유지됩니다.
- C1 = 팩터 목표만 (달러중립), C2 = C1 + Size·Beta 0, **C3 = C2 + Sector 0 (최종 Multi-Factor 포트폴리오)**

**구현(회전율 통제)**: STR 때문에 회전율이 월 170% 수준이어서, C3에 **부분 리밸런싱**(매월 목표 비중 쪽으로 τ = 0.5만큼만 이동)을 적용한 버전도 함께 보고합니다. τ는 최적화하지 않은 관례적 값이며, 아래 민감도 표는 전 기간 기준이라 참고용입니다.

### 3.3 결과 (2014-02 ~ 2026-10, 153개월)

**성과** (gross / net, 연율)

| 전략 | Sharpe (gross) | Sharpe (net) | AnnRet (net) | AnnVol | MDD (net) | 월 회전율 |
|---|---:|---:|---:|---:|---:|---:|
| MOM | 0.35 | 0.16 | 2.9% | 18.5% | -54.7% | 1.00 |
| LOWVOL | 0.10 | -0.00 | -0.1% | 20.4% | -47.1% | 0.59 |
| STR | -0.02 | -0.76 | -11.3% | 14.9% | -80.0% | 3.08 |
| LOWTURN | 0.11 | 0.00 | 0.0% | 19.6% | -52.7% | 0.58 |
| A. Mix | 0.33 | -0.16 | -2.2% | 13.4% | -49.5% | 1.83 |
| B. Integrate | 0.28 | -0.13 | -2.1% | 16.0% | -53.0% | 1.83 |
| B2. Integrate + 섹터중립 | 0.47 | -0.06 | -0.8% | 13.1% | -38.9% | 1.90 |
| C1. Target (팩터만) | 0.41 | -0.16 | -1.8% | 11.1% | -46.2% | 1.75 |
| C2. + Size/Beta = 0 | 0.80 | 0.12 | 1.1% | 9.0% | -37.3% | 1.68 |
| **C3. + Sector = 0** | **0.95** | 0.17 | 1.3% | 7.7% | -30.0% | 1.68 |
| **C3 (τ = 0.5)** | 0.95 | **0.54** | 3.6% | 6.7% | -20.2% | 0.77 |

**평균 사전(ex-ante) 노출** (gross 200% 기준, 팩터·SIZE는 z 단위, BETA는 포트폴리오 베타, SECTOR_ABS = Σ\|섹터 순비중\|)

| 전략 | MOM | LOWVOL | STR | LOWTURN | Composite / gross | SIZE | BETA | SECTOR_ABS | 보유 종목 수 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A. Mix | 0.48 | 1.43 | 1.22 | 1.60 | 1.14 | 0.11 | -0.24 | 0.64 | 344 |
| A. Mix (재조정 전, gross 1.24) | 0.30 | 0.89 | 0.77 | 0.99 | 1.14 | 0.07 | -0.15 | 0.40 | 344 |
| B. Integrate | 0.57 | 1.71 | 1.35 | 1.97 | **1.35** | 0.15 | **-0.28** | 0.75 | 200 |
| C3. Target | 0.94 | 0.94 | 0.94 | 0.94 | 0.91 | **0.00** | **0.00** | **0.00** | 500 |

**사후(ex-post) 노출**: $r_p = \alpha + \beta_{MKT}\,MKT + \beta_{SMB}\,SMB$ (유니버스 시총가중 시장, 하위 30% − 상위 30%)

| 전략 | α (연율) | t(α) | β_MKT | t | β_SMB | t |
|---|---:|---:|---:|---:|---:|---:|
| B. Integrate | 7.7% | 1.97 | **-0.36** | -6.9 | -0.23 | -2.1 |
| C1. Target (팩터만) | 6.6% | 2.32 | -0.21 | -5.6 | -0.38 | -4.8 |
| C3. Target | 7.7% | **3.70** | **-0.03** | -1.1 | -0.22 | -3.7 |

| C3 τ 민감도 (참고) | τ=1 | 0.75 | **0.5** | 0.33 | 0.25 |
|---|---:|---:|---:|---:|---:|
| Sharpe (net) | 0.17 | 0.40 | 0.54 | 0.57 | 0.57 |
| 월 회전율 | 1.68 | 1.18 | 0.77 | 0.52 | 0.41 |

![](results/practice1/fig2_combination_net.png)
![](results/practice1/fig3_exante_exposures.png)
![](results/practice1/fig5_unwanted_exposure_ts.png)

### 3.4 해석

1. **Signal Combination이 Portfolio Combination보다 같은 gross에서 팩터 노출이 더 큽니다.** Composite 노출이 gross 1단위당 1.35 vs 1.14입니다. Mix에서는 한 팩터 슬리브의 롱과 다른 슬리브의 숏이 서로 상쇄돼 gross의 38%가 사라집니다(200% → 124%). 한 팩터에는 좋고 다른 팩터에는 나쁜 종목을 들고 있게 되는 것입니다. (Fitzgibbons et al. 2017, Bender & Wang 2016과 같은 결과)
2. **그런데 Integrate의 Sharpe가 Mix보다 높지는 않습니다(0.28 vs 0.33).** Integrate가 LOWVOL·LOWTURN을 더 강하게 담으면서 **원하지 않은 음(−)의 시장 베타**(사전 −0.28, 사후 −0.36)도 함께 커졌기 때문입니다. 2014~2026년 KOSPI 상승장에서는 이 베타가 큰 손실 요인이었습니다. 시그널 결합의 장점은 통제 없이는 제대로 나타나지 않습니다.
3. **노출 통제의 효과가 단계별로 분명합니다.** Sharpe(gross)는 C1 0.41 → C2(Size·Beta 0) 0.80 → C3(+Sector 0) 0.95로 오르고, α의 t값도 2.3 → 3.1 → 3.7로 커집니다. 팩터 노출 자체는 거의 그대로(각 약 0.95)이고 **보상받지 못하는 위험(베타, 섹터 쏠림)만 제거**해 변동성이 11.1% → 7.7%로 줄었습니다.
4. **특성 중립 ≠ 공분산 중립.** C3는 사전 SIZE 노출이 정확히 0인데도 사후 β_SMB가 −0.22(t = −3.7)로 남습니다. 저변동성·저회전 종목은 같은 시총이어도 소형주 수익률과 덜 같이 움직이기 때문입니다. 완전히 없애려면 특성 대신 **SMB 베타 같은 공분산 기반 노출**을 추가로 제약해야 합니다.
5. **거래비용이 결정적입니다.** STR(월 회전율 3.1)이 비용 차감 후 성과를 무너뜨립니다. 부분 리밸런싱(τ = 0.5)으로 회전율을 절반 이하로 줄이면 C3 net Sharpe가 0.17 → 0.54로 오릅니다. 다만 빠르게 사라지는 STR 노출은 0.94 → 0.45로 크게 줄어듭니다.

---

## 4. 실습2 — Factor Allocation (Static vs Factor Momentum vs FM + Factor Risk)

### 4.1 설계

- **배분 대상**: 실습1의 Exposure Targeting으로 만든 **순수 팩터 슬리브 4개**입니다. 각 슬리브는 해당 팩터 노출 1, 다른 팩터·Size·Beta·Sector 노출 0, gross 200%입니다. 실습1 C3의 구성 요소를 팩터별로 분해한 것입니다.
- 종목 단위 비중 = Σ_f ω_f · w_f 로 합산해 **실제 회전율과 비용**을 계산합니다(τ = 0.5, 30bp).
- **Look-ahead 없음**: t 시점 배분에는 t 이전에 실현된 슬리브 수익률만 씁니다.

| 모델 | 배분 규칙 |
|---|---|
| **Static** | 1/4 동일비중 고정 |
| **Factor Momentum** | Time-series factor momentum (Gupta & Kelly 2019, long-only 변형): 과거 L개월 수익률 > 0인 팩터만 동일비중, 전부 음수면 현금 |
| **FM + Factor Risk** | 모멘텀 ON 팩터에 대해 **팩터 공분산 기반 Risk Parity(ERC)** + **사전 변동성 타겟팅**(레버리지 상한 2배). 공분산 = 60개월 EWMA(반감기 24) + 상관 30% shrink |
| Static + Factor Risk (ablation) | 모멘텀 없이 4개 팩터 ERC + 변동성 타겟. 모멘텀 효과와 위험모형 효과를 분리하기 위한 비교군 |

**IS / OOS 프로토콜**
- In-Sample **2016-01 ~ 2020-12** (60개월): 모멘텀 lookback **L ∈ {1, 3, 6, 12}** 를 IS net Sharpe로 선택합니다. 변동성 목표 = Static의 IS 실현변동성(3.7%)으로 두어 Static과 같은 위험 수준에서 비교합니다.
- Out-of-Sample **2021-01 ~ 2026-10** (70개월): IS에서 정한 파라미터로만 평가합니다.
- 공분산 하이퍼파라미터는 사전에 고정했고 튜닝하지 않았습니다.

### 4.2 결과

순수 슬리브 Sharpe (gross): 전 기간(2014-02~) MOM 0.69, LOWVOL 0.68, STR −0.12, LOWTURN 0.22 / IS(2016~2020) MOM −0.08, LOWVOL 0.30, STR −0.02, LOWTURN 0.34 / OOS(2021~) MOM 1.29, LOWVOL 1.38, STR −0.24, LOWTURN 0.01
분위 롱숏에서 **0.93이던 LOWVOL–LOWTURN 수익률 상관이 순수 슬리브에서는 −0.12**로 떨어집니다. Exposure Targeting이 겹치는 노출을 분리해 준 결과입니다.

IS에서 선택된 lookback: **FM L = 1, FM + Risk L = 1**

| Net of costs | IS Sharpe | **OOS Sharpe** | OOS AnnRet | OOS Vol | OOS MDD | OOS 월 회전율 |
|---|---:|---:|---:|---:|---:|---:|
| Static (EW) | -0.15 | **1.18** | 3.1% | 2.6% | -2.4% | 0.40 |
| Factor Momentum (L=1) | -0.46 | 0.82 | 3.9% | 4.8% | -5.4% | 0.72 |
| FM + Factor Risk (L=1) | -0.33 | 0.86 | 2.8% | 3.3% | -3.5% | 0.49 |
| Static + Factor Risk (ablation) | -0.07 | 1.12 | 3.5% | 3.1% | -2.6% | 0.42 |

OOS에서 Static 대비 월수익률 차이의 t값: FM +0.58, FM + Risk −0.25, Static + Risk +1.30. **모두 유의하지 않습니다.**

IS lookback 그리드 (선택은 IS로만 했고, OOS 열은 사후 참고용입니다)

| L | FM IS | FM OOS | FM+Risk IS | FM+Risk OOS |
|---:|---:|---:|---:|---:|
| 1 | **-0.46** | 0.82 | **-0.33** | 0.86 |
| 3 | -0.80 | 0.80 | -0.41 | 0.94 |
| 6 | -0.69 | 0.81 | -0.85 | 1.09 |
| 12 | -0.82 | 1.22 | -0.74 | 1.35 |

![](results/practice2/fig2_allocation_full_net.png)
![](results/practice2/fig5_weights_FM_FactorRisk.png)

### 4.3 해석

1. **OOS 승자는 Static입니다.** OOS에서 MOM(Sharpe 1.29)과 LOWVOL(1.38)은 강했고 LOWTURN(0.01)은 0 근처, STR(−0.24)은 음수였습니다. 그런데 1개월 lookback 신호는 매달 팩터를 껐다 켜기를 반복해, 좋은 팩터를 놓치는 달이 생기고 회전율만 늘었습니다(0.40 → 0.72). 슬리브 간 상관이 낮은(대부분 |ρ| < 0.25) 상황에서는 분산효과를 포기하는 비용이 타이밍으로 얻는 이익보다 컸습니다.
2. **Factor Risk를 더하면 FM이 개선됩니다**(OOS 0.82 → 0.86, 변동성 4.8% → 3.3%, MDD −5.4% → −3.5%). 모멘텀 없이 위험모형만 쓴 ablation(1.12)이 Static과 비슷한 것을 보면, 개선의 원천은 모멘텀이 아니라 **공분산 기반 비중과 변동성 타겟팅**입니다.
3. **IS에서 고른 파라미터가 OOS에서 최적이 아닙니다.** IS(2016~2020)에서는 모든 lookback의 Sharpe가 음수였고 그중 가장 덜 나쁜 L = 1이 선택됐지만, OOS에서는 L = 12가 가장 좋았습니다. 팩터 4개짜리 time-series factor momentum은 신호가 불안정합니다. 모멘텀 효과가 나타나려면 문헌처럼 **많은 수의 팩터**를 쓰는 것이 바람직합니다(Ehsani & Linnainmaa 2022).
4. 따라서 이 데이터에서는 **"Static + 위험 기반 비중"이 가장 견고한 선택**이고, factor momentum은 OOS에서 Static을 유의하게 이기지 못했습니다.

---

## 5. 한계와 확장

- **데이터**: 위에 실린 결과는 fallback 소스 기준입니다. fallback에서 시가총액은 수정주가 × 현재 상장주식수로 근사하고, 섹터는 현재 분류를 과거에도 고정 적용합니다. KRX API 키로 다시 수집하면 시가총액·거래대금이 정확해집니다.
- **숏 제약**: 2023-11 ~ 2025-03 공매도 전면 금지 기간이 포함되고 대차비용도 반영하지 않았습니다. 실전에서는 long-only(벤치마크 대비 active) 구현이 필요합니다. `target_exposure`에 비음수 제약을 추가하면 됩니다.
- **팩터 확장**: KRX API에는 재무 데이터가 없습니다. DART 재무제표로 Value / Quality 팩터를 추가하면 팩터 다양성과 factor momentum의 검정력이 높아집니다.
- **공분산 중립화**: 사후 SMB 노출을 없애려면 SMB·시장 베타 등 공분산 기반 노출을 제약에 추가하는 것을 고려할 수 있습니다.
- 수익률에 배당은 포함되지 않습니다(가격 수익률). 롱숏 구조라 배당 효과는 상당 부분 상쇄되지만, 롱·숏 레그의 배당수익률 차이만큼 오차가 남습니다.

### 참고문헌
- Fitzgibbons, Friedman, Pomorski & Serban (2017), *Long-Only Style Investing: Don't Just Mix, Integrate*
- Bender & Wang (2016), *Can the Whole Be More Than the Sum of the Parts? Bottom-Up versus Top-Down Multifactor Portfolio Construction*
- Gupta & Kelly (2019), *Factor Momentum Everywhere*; Ehsani & Linnainmaa (2022), *Factor Momentum and the Momentum Factor*
- Gârleanu & Pedersen (2013), *Dynamic Trading with Predictable Returns and Transaction Costs*
