"""실습2: 테마 배분 IS/OOS 비교 — Static vs Factor Momentum vs Factor Momentum + Factor Risk

  - 배분 대상: 순수 테마 포트폴리오 5개 (실습1 C2 를 테마별로 분해한 것)
  - 출발점: 실습1 에서 IS 추정한 테마 가중치 (변동성 역수)
  - IS 2017-04 ~ 2021-12 : 모멘텀 lookback L, 위험 추정 창 window 를 그리드에서 IS Sharpe 로 선택,
                           변동성 목표 = Static 의 IS 변동성
                           (2016-04 ~ 2017-03 은 모멘텀 계산에 필요한 12개월 준비 기간)
  - OOS 2022-01 ~ 2026-10 : IS 에서 정한 값으로 평가만

출력: results/practice2/
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from mfactor import allocation as al  # noqa: E402
from mfactor import metrics, pipeline, plots  # noqa: E402
from mfactor.config import RESULTS_DIR, Params  # noqa: E402
from mfactor.factors import FACTORS  # noqa: E402

OUT = RESULTS_DIR / "practice2"
OUT.mkdir(parents=True, exist_ok=True)
ALLOC_START = "2017-04-01"
L_GRID = [1, 3, 6, 12]
WINDOW_GRID = [12, 24, 36]


def main():
    p = Params()
    panel, source = pipeline.monthly_panel(p)
    R, sleeve_w = pipeline.pure_themes(panel, p)
    fwd = {d: panel.loc[d, "FWD_RET"] for d in R.index}
    R.to_csv(OUT / "pure_theme_returns.csv")
    IS = lambda x: pipeline.in_sample(x, p, start=ALLOC_START)  # noqa: E731
    OOS = lambda x: pipeline.out_of_sample(x, p)  # noqa: E731

    # ── IS 추정 ────────────────────────────────────────────────────────────
    static_w = pipeline.estimate_theme_weights(R, p, "inv_vol")       # 실습1 과 동일
    vol_target = round(float(IS(R @ static_w).std() * np.sqrt(12)), 3)

    def bt(model, **kw):
        return al.backtest_allocation(R, sleeve_w, fwd, model, p.cost_bps, start=ALLOC_START,
                                      static_w=static_w, vol_target=vol_target, **kw)

    grid = []
    for L in L_GRID:
        grid.append({"model": "FactorMomentum", "L": L, "window": None,
                     "IS Sharpe(net)": metrics.perf(IS(bt(al.factor_momentum, L=L)["net"]))["Sharpe"]})
        for wdw in WINDOW_GRID:
            grid.append({"model": "FM+FactorRisk", "L": L, "window": wdw,
                         "IS Sharpe(net)": metrics.perf(IS(bt(al.fm_risk, L=L, window=wdw)["net"]))["Sharpe"]})
    grid = pd.DataFrame(grid)
    best = {m: g.loc[g["IS Sharpe(net)"].idxmax()] for m, g in grid.groupby("model")}
    L_fm = int(best["FactorMomentum"]["L"])
    L_fr, w_fr = int(best["FM+FactorRisk"]["L"]), int(best["FM+FactorRisk"]["window"])
    print(f"[IS 선택] FM: L={L_fm} | FM+Risk: L={L_fr}, window={w_fr} | vol target={vol_target:.1%}")

    # ── 최종 모델 ──────────────────────────────────────────────────────────
    models = {"Static": bt(al.static),
              f"FactorMomentum(L={L_fm})": bt(al.factor_momentum, L=L_fm),
              f"FM+FactorRisk(L={L_fr},w={w_fr})": bt(al.fm_risk, L=L_fr, window=w_fr)}
    pd.DataFrame({k: v["net"] for k, v in models.items()}).to_csv(OUT / "allocation_returns_net.csv")
    tbl = {}
    for lab, sel in [("IS", IS), ("OOS", OOS)]:
        tbl[lab] = metrics.table({k: sel(v["net"]) for k, v in models.items()},
                                 {k: v["turnover"] for k, v in models.items()})
        tbl[lab].to_csv(OUT / f"performance_{lab}_net.csv")

    # OOS 에서 그리드 전체 (사후 참고용 — 선택에는 사용하지 않음)
    grid["OOS Sharpe(net) 참고"] = [
        metrics.perf(OOS(bt(al.factor_momentum if r.model == "FactorMomentum" else al.fm_risk,
                            L=int(r.L), **({} if r.window is None or pd.isna(r.window) else {"window": int(r.window)}))["net"]))["Sharpe"]
        for r in grid.itertuples()]
    grid.to_csv(OUT / "is_parameter_grid.csv", index=False)

    base = OOS(models["Static"]["net"])
    diff = {}
    for k, v in models.items():
        if k == "Static":
            continue
        d = OOS(v["net"]) - base
        diff[k] = {"초과수익(연)": d.mean() * 12, "t": d.mean() / d.std() * np.sqrt(len(d))}
    diff = pd.DataFrame(diff).T
    diff.to_csv(OUT / "oos_diff_vs_static.csv")

    avg_w = pd.DataFrame({k: OOS(v["omega"]).mean() for k, v in models.items()}).T
    avg_w["레버리지"] = avg_w[FACTORS].sum(axis=1)
    avg_w.to_csv(OUT / "oos_avg_allocation.csv")
    sleeve_tbl = pd.DataFrame({"IS Sharpe": IS(R).apply(lambda r: metrics.perf(r)["Sharpe"]),
                               "OOS Sharpe": OOS(R).apply(lambda r: metrics.perf(r)["Sharpe"])}).T

    plots.cumulative({t: R[t][R.index >= ALLOC_START] for t in FACTORS}, OUT / "fig1_pure_themes.png",
                     "Pure theme portfolios (gross)", shade=p.oos_start)
    plots.cumulative({k: v["net"] for k, v in models.items()}, OUT / "fig2_allocation_net.png",
                     "Theme allocation (net of costs)", shade=p.oos_start)
    plots.cumulative({k: OOS(v["net"]) for k, v in models.items()}, OUT / "fig3_allocation_oos_net.png",
                     f"Out-of-sample {p.oos_start[:7]} ~ (net of costs)")
    names = list(models)
    plots.stacked_weights(models[names[1]]["omega"], OUT / "fig4_weights_FM.png", f"{names[1]}: weights")
    plots.stacked_weights(models[names[2]]["omega"], OUT / "fig5_weights_FM_Risk.png",
                          f"{names[2]}: weights (sum = leverage)")

    md = [f"데이터: **{source}** + DART 주요계정  ",
          f"IS {ALLOC_START[:7]} ~ {p.is_end[:7]} / OOS {p.oos_start[:7]} ~ {R.index[-1]:%Y-%m} | 거래비용 {p.cost_bps:.0f}bp\n",
          f"IS 추정: Static 가중치(변동성 역수) {static_w.round(3).to_dict()}, 변동성 목표 {vol_target:.1%}, "
          f"FM L={L_fm}, FM+Risk L={L_fr} / window={w_fr}\n",
          "### 순수 테마 Sharpe (gross)", sleeve_tbl.round(2).to_markdown(),
          "\n### IS 파라미터 그리드 (선택은 IS 로만)", grid.round(3).to_markdown(index=False),
          "\n### In-Sample (net)", metrics.fmt_table(tbl["IS"]).to_markdown(),
          "\n### Out-of-Sample (net)", metrics.fmt_table(tbl["OOS"]).to_markdown(),
          "\n### OOS: Static 대비", diff.round(3).to_markdown(),
          "\n### OOS 평균 배분", avg_w.round(3).to_markdown()]
    (OUT / "summary.md").write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
