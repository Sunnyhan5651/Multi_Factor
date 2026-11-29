데이터: **Fallback: FDR listing + Naver 수정주가 (KRX 키 인증 실패)** + DART 주요계정  
IS 2017-04 ~ 2021-12 / OOS 2022-01 ~ 2026-10 | 거래비용 30bp

IS 추정: Static 가중치(변동성 역수) {'VALUE': 0.277, 'PROFIT': 0.214, 'INVEST': 0.206, 'MOMENTUM': 0.169, 'LOWRISK': 0.134}, 변동성 목표 4.1%, FM L=3, FM+Risk L=3 / window=24

### 순수 테마 Sharpe (gross)
|            |   VALUE |   PROFIT |   INVEST |   MOMENTUM |   LOWRISK |
|:-----------|--------:|---------:|---------:|-----------:|----------:|
| IS Sharpe  |   -0.57 |     0.11 |    -0.23 |      -0    |      0.66 |
| OOS Sharpe |    0.76 |     0.24 |     0.44 |       0.92 |      0.78 |

### IS 파라미터 그리드 (선택은 IS 로만)
| model          |   L |   window |   IS Sharpe(net) |   OOS Sharpe(net) 참고 |
|:---------------|----:|---------:|-----------------:|---------------------:|
| FactorMomentum |   1 |      nan |           -0.849 |                0.131 |
| FM+FactorRisk  |   1 |       12 |           -0.913 |                0.137 |
| FM+FactorRisk  |   1 |       24 |           -0.851 |                0.093 |
| FM+FactorRisk  |   1 |       36 |           -0.867 |                0.209 |
| FactorMomentum |   3 |      nan |           -0.073 |               -0.235 |
| FM+FactorRisk  |   3 |       12 |           -0.261 |               -0.36  |
| FM+FactorRisk  |   3 |       24 |           -0.154 |               -0.229 |
| FM+FactorRisk  |   3 |       36 |           -0.18  |               -0.159 |
| FactorMomentum |   6 |      nan |           -0.757 |                0.512 |
| FM+FactorRisk  |   6 |       12 |           -0.873 |                0.391 |
| FM+FactorRisk  |   6 |       24 |           -0.78  |                0.345 |
| FM+FactorRisk  |   6 |       36 |           -0.767 |                0.404 |
| FactorMomentum |  12 |      nan |           -0.295 |                0.607 |
| FM+FactorRisk  |  12 |       12 |           -0.378 |                0.634 |
| FM+FactorRisk  |  12 |       24 |           -0.41  |                0.614 |
| FM+FactorRisk  |  12 |       36 |           -0.396 |                0.656 |

### In-Sample (net)
|                         | AnnRet   | AnnVol   |   Sharpe |   t-stat | MDD    | HitRate   |   Months |   Turnover(mo) |
|:------------------------|:---------|:---------|---------:|---------:|:-------|:----------|---------:|---------------:|
| Static                  | -1.2%    | 4.1%     |    -0.3  |    -0.66 | -13.0% | 54.4%     |       57 |           0.32 |
| FactorMomentum(L=3)     | -0.4%    | 6.1%     |    -0.07 |    -0.16 | -12.4% | 47.4%     |       57 |           1.09 |
| FM+FactorRisk(L=3,w=24) | -0.6%    | 4.2%     |    -0.15 |    -0.34 | -8.8%  | 45.6%     |       57 |           0.69 |

### Out-of-Sample (net)
|                         | AnnRet   | AnnVol   |   Sharpe |   t-stat | MDD    | HitRate   |   Months |   Turnover(mo) |
|:------------------------|:---------|:---------|---------:|---------:|:-------|:----------|---------:|---------------:|
| Static                  | 5.4%     | 4.8%     |     1.14 |     2.5  | -3.7%  | 58.6%     |       58 |           0.35 |
| FactorMomentum(L=3)     | -1.5%    | 6.4%     |    -0.23 |    -0.52 | -13.3% | 48.3%     |       58 |           0.96 |
| FM+FactorRisk(L=3,w=24) | -1.1%    | 4.7%     |    -0.23 |    -0.5  | -8.6%  | 50.0%     |       58 |           0.68 |

### OOS: Static 대비
|                         |   초과수익(연) |      t |
|:------------------------|----------:|-------:|
| FactorMomentum(L=3)     |    -0.069 | -3.422 |
| FM+FactorRisk(L=3,w=24) |    -0.065 | -4.084 |

### OOS 평균 배분
|                         |   VALUE |   PROFIT |   INVEST |   MOMENTUM |   LOWRISK |   레버리지 |
|:------------------------|--------:|---------:|---------:|-----------:|----------:|-------:|
| Static                  |   0.277 |    0.214 |    0.206 |      0.169 |     0.134 |  1     |
| FactorMomentum(L=3)     |   0.254 |    0.183 |    0.237 |      0.194 |     0.133 |  1     |
| FM+FactorRisk(L=3,w=24) |   0.177 |    0.137 |    0.168 |      0.138 |     0.119 |  0.738 |