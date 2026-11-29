"""실습2: 테마 배분 OOS 비교 — Static vs Factor Momentum vs Factor Momentum + Factor Risk

  - 배분 대상: 실습1 C2 를 테마별로 분해한 '순수 테마 포트폴리오' 5개
  - 파라미터는 문헌값으로 사전 고정 (lookback 12개월, 위험 추정 36개월) → 튜닝 없음
  - In-Sample 2017-04 ~ 2020-12 : 변동성 목표(= Static 의 IS 변동성)만 정함
  - Out-of-Sample 2021-01 ~ 2026-10 : 성과 비교

출력: results/practice2/
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from mfactor import allocation as al  # noqa: E402
from mfactor import metrics, pipeline, plots  # noqa: E402
from mfactor import portfolio as pf  # noqa: E402
from mfactor.config import RESULTS_DIR, Params  # noqa: E402
from mfactor.factors import FACTORS  # noqa: E402

OUT = RESULTS_DIR / "practice2"
OUT.mkdir(parents=True, exist_ok=True)
ALLOC_START, IS_END, OOS_START = "2017-04-01", "2020-12-31", "2021-01-01"   # 12개월 모멘텀 확보 후 시작


def split(r):
    return r[(r.index >= ALLOC_START) & (r.index <= IS_END)], r[r.index >= OOS_START]


def main():
    p = Params()
    panel, source = pipeline.monthly_panel(p)

    sleeves = {t: pf.run(panel, pf.pure_theme(t), p.cost_bps) for t in FACTORS}
    R = pd.DataFrame({t: sleeves[t]["ret"] for t in FACTORS})
    sleeve_w = {d: pd.DataFrame({t: sleeves[t]["weights"][d] for t in FACTORS}).fillna(0.0) for d in R.index}
    fwd = {d: panel.loc[d, "FWD_RET"] for d in R.index}
    R.to_csv(OUT / "pure_theme_returns.csv")

    is_R = R[(R.index >= ALLOC_START) & (R.index <= IS_END)]
    vol_target = round(float(is_R.mean(axis=1).std() * np.sqrt(12)), 3)
    print(f"[IS] 변동성 목표 = {vol_target:.1%}")

    models = {k: al.backtest_allocation(R, sleeve_w, fwd, m, p.cost_bps, start=ALLOC_START, vol_target=vol_target)
              for k, m in al.MODELS.items()}
    tbl = {}
    for label, sel in [("IS", lambda r: split(r)[0]), ("OOS", lambda r: split(r)[1])]:
        tbl[label] = metrics.table({k: sel(v["net"]) for k, v in models.items()},
                                   {k: v["turnover"] for k, v in models.items()})
        tbl[label].to_csv(OUT / f"performance_{label}_net.csv")

    base = split(models["Static"]["net"])[1]
    diff = pd.DataFrame({k: {"초과수익(연)": (split(v["net"])[1] - base).mean() * 12,
                             "t": (split(v["net"])[1] - base).mean() / (split(v["net"])[1] - base).std()
                             * np.sqrt(len(base))}
                         for k, v in models.items() if k != "Static"}).T
    diff.to_csv(OUT / "oos_diff_vs_static.csv")

    avg_w = pd.DataFrame({k: v["omega"].mean() for k, v in models.items()}).T
    avg_w["레버리지"] = avg_w[FACTORS].sum(axis=1)
    avg_w.to_csv(OUT / "avg_allocation.csv")

    sleeve_tbl = pd.DataFrame({lab: {t: metrics.perf(sel(R[t]))["Sharpe"] for t in FACTORS}
                               for lab, sel in [("IS Sharpe", lambda r: split(r)[0]),
                                                ("OOS Sharpe", lambda r: split(r)[1])]})

    plots.cumulative({t: R[t][R.index >= ALLOC_START] for t in FACTORS}, OUT / "fig1_pure_themes.png",
                     "Pure theme portfolios (gross)", shade=OOS_START)
    plots.cumulative({k: v["net"] for k, v in models.items()}, OUT / "fig2_allocation_net.png",
                     "Theme allocation (net of costs)", shade=OOS_START)
    plots.cumulative({k: split(v["net"])[1] for k, v in models.items()}, OUT / "fig3_allocation_oos_net.png",
                     "Out-of-sample 2021-01 ~ (net of costs)")
    plots.stacked_weights(models["FactorMomentum"]["omega"], OUT / "fig4_weights_FM.png", "Factor Momentum: weights")
    plots.stacked_weights(models["FM+FactorRisk"]["omega"], OUT / "fig5_weights_FM_Risk.png",
                          "FM + Factor Risk: weights (sum = leverage)")

    md = [f"데이터: **{source}** + DART 주요계정  ",
          f"배분 {ALLOC_START[:7]} ~ {R.index[-1]:%Y-%m} | IS ~{IS_END[:7]} / OOS {OOS_START[:7]}~ | "
          f"변동성 목표 {vol_target:.1%} | 거래비용 {p.cost_bps:.0f}bp\n",
          "### 순수 테마 포트폴리오 Sharpe (gross)", sleeve_tbl.round(2).to_markdown(),
          "\n### 순수 테마 수익률 상관", R[R.index >= ALLOC_START].corr().round(2).to_markdown(),
          "\n### In-Sample (net)", metrics.fmt_table(tbl["IS"]).to_markdown(),
          "\n### Out-of-Sample (net)", metrics.fmt_table(tbl["OOS"]).to_markdown(),
          "\n### OOS: Static 대비", diff.round(3).to_markdown(),
          "\n### 평균 배분", avg_w.round(3).to_markdown()]
    (OUT / "summary.md").write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
