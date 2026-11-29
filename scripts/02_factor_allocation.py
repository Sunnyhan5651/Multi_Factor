"""실습2: 실습1 Multi-Factor 포트폴리오 기반 팩터 배분 OOS 비교
    Static Allocation  vs  Factor Momentum  vs  Factor Momentum + Factor Risk

  - 배분 대상: 실습1 Exposure Targeting 으로 만든 순수 팩터 슬리브 4개
               (각 팩터 노출 1 / 나머지 팩터·Size·Beta·Sector 노출 0)
  - In-Sample (2016-01 ~ 2020-12): 모멘텀 lookback L 선택, 변동성 목표 설정
  - Out-of-Sample (2021-01 ~ 2026-10): IS 에서 고정한 파라미터로만 평가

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

ALLOC_START = "2016-01-01"   # 공분산 추정에 최소 24개월 필요 (슬리브 수익률 2014-02~)
IS_END = "2020-12-31"
OOS_START = "2021-01-01"
L_GRID = [1, 3, 6, 12]
COV_KW = dict(window=60, halflife=24, shrink=0.3, min_obs=24)   # 사전 고정 (튜닝 안 함)


def split(r: pd.Series):
    return r[(r.index >= ALLOC_START) & (r.index <= IS_END)], r[r.index >= OOS_START]


def main():
    p = Params()
    panel, source = pipeline.monthly_panel(p)

    # ── 1. 순수 팩터 슬리브 ────────────────────────────────────────────────
    sleeves = {f: pf.run(panel, pf.pure_factor(f), p.cost_bps) for f in FACTORS}
    R = pd.DataFrame({f: sleeves[f]["ret"] for f in FACTORS})
    dates = R.index
    sleeve_w = {d: pd.DataFrame({f: sleeves[f]["weights"][d] for f in FACTORS}).fillna(0.0) for d in dates}
    fwd = {d: panel.loc[d, "FWD_RET"] for d in dates}
    R.to_csv(OUT / "pure_sleeve_returns.csv")

    sleeve_tbl = metrics.table({f: R[f] for f in FACTORS})
    sleeve_corr = R.corr()

    # ── 2. IS 에서 파라미터 결정 ───────────────────────────────────────────
    is_mask = (dates >= ALLOC_START) & (dates <= IS_END)
    vol_target = float(R.loc[is_mask].mean(axis=1).std() * np.sqrt(12))   # Static EW 의 IS 실현변동성
    vol_target = round(vol_target, 3)

    def bt(model, **kw):
        return al.backtest_allocation(R, sleeve_w, fwd, model, p.cost_bps, start=ALLOC_START, tau=p.tau, **kw)

    grid = []
    for L in L_GRID:
        for name, model in [("FactorMomentum", al.factor_momentum), ("FM+FactorRisk", al.fm_risk)]:
            res = bt(model, L=L, vol_target=vol_target, cov_kw=COV_KW)
            is_r, oos_r = split(res["net"])
            grid.append({"model": name, "L": L, "IS_Sharpe_net": metrics.perf(is_r)["Sharpe"],
                         "OOS_Sharpe_net(참고)": metrics.perf(oos_r)["Sharpe"]})
    grid = pd.DataFrame(grid)
    grid.to_csv(OUT / "is_parameter_grid.csv", index=False)
    best_L = {m: int(g.loc[g["IS_Sharpe_net"].idxmax(), "L"]) for m, g in grid.groupby("model")}
    print(f"[IS 선택] lookback L = {best_L}, vol target = {vol_target:.1%}")

    # ── 3. 최종 모델 (IS 고정 파라미터) ─────────────────────────────────────
    models = {
        "Static_EW": bt(al.static_ew),
        f"FactorMomentum(L={best_L['FactorMomentum']})": bt(al.factor_momentum, L=best_L["FactorMomentum"]),
        f"FM+FactorRisk(L={best_L['FM+FactorRisk']})": bt(al.fm_risk, L=best_L["FM+FactorRisk"],
                                                          vol_target=vol_target, cov_kw=COV_KW),
        "Static+FactorRisk(ablation)": bt(al.static_risk, vol_target=vol_target, cov_kw=COV_KW),
    }
    names = list(models)
    tbls = {}
    for label, sel in [("IS", lambda r: split(r)[0]), ("OOS", lambda r: split(r)[1]), ("Full", lambda r: r)]:
        tbls[label] = metrics.table({k: sel(v["net"]) for k, v in models.items()},
                                    {k: v["turnover"] for k, v in models.items()})
        tbls[label].to_csv(OUT / f"performance_{label}_net.csv")
    gross_oos = metrics.table({k: split(v["ret"])[1] for k, v in models.items()})
    gross_oos.to_csv(OUT / "performance_OOS_gross.csv")

    # OOS 차이 검정: (모델 − Static) 월수익률 차이의 t-stat
    base = split(models["Static_EW"]["net"])[1]
    diff = {}
    for k in names[1:]:
        d = split(models[k]["net"])[1] - base
        diff[k] = {"mean_diff(ann)": d.mean() * 12, "t": d.mean() / d.std() * np.sqrt(len(d)),
                   "TE(ann)": d.std() * np.sqrt(12)}
    diff = pd.DataFrame(diff).T
    diff.to_csv(OUT / "oos_diff_vs_static.csv")

    # 평균 배분 / 레버리지
    avg_w = pd.DataFrame({k: v["omega"].mean() for k, v in models.items()}).T
    avg_w["Leverage"] = avg_w[FACTORS].sum(axis=1)
    avg_w["Cash_months(%)"] = [float((v["omega"].sum(axis=1) == 0).mean()) for v in models.values()]
    avg_w.to_csv(OUT / "avg_allocation.csv")

    # ── 그림 ───────────────────────────────────────────────────────────────
    plots.cumulative({f: R[f][R.index >= ALLOC_START] for f in FACTORS}, OUT / "fig1_pure_sleeves.png",
                     "Pure factor sleeves (gross, full rebalance)", shade=OOS_START)
    plots.cumulative({k: v["net"] for k, v in models.items()}, OUT / "fig2_allocation_full_net.png",
                     "Factor allocation (net of costs)", shade=OOS_START)
    plots.cumulative({k: split(v["net"])[1] for k, v in models.items()}, OUT / "fig3_allocation_oos_net.png",
                     "Out-of-sample 2021-01 ~ (net of costs)")
    for i, k in enumerate(names[1:3]):
        plots.stacked_weights(models[k]["omega"], OUT / f"fig{4 + i}_weights_{k.split('(')[0].replace('+', '_')}.png",
                              f"{k}: sleeve weights")
    plots.heatmap(sleeve_corr, OUT / "fig6_pure_sleeve_corr.png", "Pure sleeve return correlation")

    # ── 요약 ───────────────────────────────────────────────────────────────
    md = [f"데이터 소스: **{source}**  ",
          f"배분 기간: {ALLOC_START[:7]} ~ {dates[-1]:%Y-%m} | IS ~{IS_END[:7]} / OOS {OOS_START[:7]}~ | "
          f"거래비용 {p.cost_bps:.0f}bp, 부분 리밸런싱 tau={p.tau}\n",
          f"IS 선택 결과: lookback L = {best_L}, 변동성 목표 = {vol_target:.1%} (Static EW 의 IS 실현변동성)\n",
          "### 순수 팩터 슬리브 (gross, 2014-02~)", metrics.fmt_table(sleeve_tbl).to_markdown(),
          "\n### 순수 슬리브 수익률 상관", sleeve_corr.round(2).to_markdown(),
          "\n### IS 파라미터 그리드 (선택은 IS Sharpe 로만)", grid.round(3).to_markdown(index=False),
          "\n### In-Sample 성과 (net)", metrics.fmt_table(tbls["IS"]).to_markdown(),
          "\n### Out-of-Sample 성과 (net)", metrics.fmt_table(tbls["OOS"]).to_markdown(),
          "\n### Out-of-Sample 성과 (gross)", metrics.fmt_table(gross_oos).to_markdown(),
          "\n### OOS: Static 대비 초과성과 (net)", diff.round(3).to_markdown(),
          "\n### 평균 슬리브 배분", avg_w.round(3).to_markdown()]
    (OUT / "summary.md").write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
