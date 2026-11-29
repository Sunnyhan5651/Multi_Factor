"""실습1: JKP 테마 기반 Multi-Factor Portfolio (IS 추정 → OOS 평가)
  (1) 5개 JKP 테마 팩터 (VALUE, PROFIT, INVEST, MOMENTUM, LOWRISK)
  (2) Portfolio Combination(A) vs Signal Combination(B)
  (3) Factor Exposure Targeting(C1) + Size/Beta/Sector 노출 통제(C2)
  - 테마 가중치는 IS(2016-04~2021-12)에서 순수 테마 포트폴리오의 변동성으로 추정, OOS(2022-01~)는 평가만

출력: results/practice1/
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from mfactor import metrics, pipeline, plots  # noqa: E402
from mfactor import portfolio as pf  # noqa: E402
from mfactor.config import RESULTS_DIR, Params  # noqa: E402
from mfactor.factors import FACTORS  # noqa: E402

OUT = RESULTS_DIR / "practice1"
OUT.mkdir(parents=True, exist_ok=True)
COMBOS = ["A_PortfolioComb", "B_SignalComb", "C1_Target", "C2_Target+Neutral"]


def split_table(res: dict, p: Params) -> pd.DataFrame:
    rows = {}
    for k, v in res.items():
        is_g, oos_g = pipeline.in_sample(v["ret"], p), pipeline.out_of_sample(v["ret"], p)
        is_n, oos_n = pipeline.in_sample(v["net"], p), pipeline.out_of_sample(v["net"], p)
        po = metrics.perf(oos_n, v["turnover"])
        rows[k] = {"IS Sharpe(gross)": metrics.perf(is_g)["Sharpe"], "OOS Sharpe(gross)": metrics.perf(oos_g)["Sharpe"],
                   "IS Sharpe(net)": metrics.perf(is_n)["Sharpe"], "OOS Sharpe(net)": po["Sharpe"],
                   "OOS AnnRet(net)": po["AnnRet"], "OOS Vol": po["AnnVol"], "OOS MDD": po["MDD"],
                   "Turnover(mo)": po["Turnover(mo)"]}
    return pd.DataFrame(rows).T


def main():
    p = Params()
    panel, source = pipeline.monthly_panel(p)
    months = panel.index.get_level_values(0).unique()
    n_is, n_oos = (months <= p.is_end).sum(), (months >= p.oos_start).sum()
    print(f"[data] {source} | IS {n_is}개월 / OOS {n_oos}개월")

    # ── 1. IS 에서 테마 가중치 추정 ─────────────────────────────────────────
    R, _ = pipeline.pure_themes(panel, p)
    W = pd.DataFrame({m: pipeline.estimate_theme_weights(R, p, m) for m in ["equal", "inv_vol", "sharpe"]}).T
    W.index = ["동일가중", "IS 변동성 역수 (채택)", "IS Sharpe 비례 (비교)"]
    w_hat = W.loc["IS 변동성 역수 (채택)"]
    is_stats = pd.DataFrame({"IS 변동성(연)": pipeline.in_sample(R, p).std() * 12 ** 0.5,
                             "IS Sharpe": pipeline.in_sample(R, p).apply(lambda r: metrics.perf(r)["Sharpe"])}).T
    W.to_csv(OUT / "is_theme_weights.csv")

    # ── 2. 전략 ────────────────────────────────────────────────────────────
    strategies = {t: pf.theme_factor(t, p.n_quantile, p.cap_pct) for t in FACTORS}
    strategies.update({
        "A_PortfolioComb": pf.portfolio_combination(p.n_quantile, p.cap_pct, weights=w_hat),
        "B_SignalComb": pf.signal_combination(p.n_quantile, p.cap_pct, weights=w_hat),
        "C1_Target": pf.targeted(neutral=False, weights=w_hat),
        "C2_Target+Neutral": pf.targeted(neutral=True, weights=w_hat),
    })
    res = {k: pf.run(panel, s, p.cost_bps) for k, s in strategies.items()}
    perf = split_table(res, p)
    pd.DataFrame({k: v["net"] for k, v in res.items()}).to_csv(OUT / "returns_net.csv")
    perf.to_csv(OUT / "performance_is_oos.csv")

    # 가중치 추정 방법 비교 (C2 기준)
    est = {}
    for name in W.index:
        r = pf.run(panel, pf.targeted(neutral=True, weights=W.loc[name]), p.cost_bps)
        est[name] = r
    est_tbl = split_table(est, p)[["IS Sharpe(net)", "OOS Sharpe(net)", "OOS AnnRet(net)", "OOS Vol"]]
    est_tbl.to_csv(OUT / "weight_estimation_comparison.csv")

    # ── 3. 노출 (사전: 전 기간 평균 / 사후: OOS 회귀) ────────────────────────
    mix_raw = pf.run(panel, pf.portfolio_combination(p.n_quantile, p.cap_pct, regross=False, weights=w_hat))
    cols = FACTORS + ["SIZE", "BETA", "SECTOR_ABS", "N_HOLD", "GROSS"]
    expo = pd.DataFrame({k: res[k]["exposures"][cols].mean() for k in COMBOS}).T
    expo.loc["A (re-gross 전)"] = mix_raw["exposures"][cols].mean()
    expo.to_csv(OUT / "exante_exposures.csv")

    bm = pipeline.market_and_smb(panel)
    ex_post = {}
    for k in COMBOS:
        reg = metrics.ols(res[k]["ret"], bm)
        ex_post[k] = {"alpha(ann)": reg.loc["alpha", "coef"] * 12, "t(alpha)": reg.loc["alpha", "t"],
                      "beta_MKT": reg.loc["MKT", "coef"], "t(MKT)": reg.loc["MKT", "t"],
                      "beta_SMB": reg.loc["SMB", "coef"], "t(SMB)": reg.loc["SMB", "t"]}
    ex_post = pd.DataFrame(ex_post).T
    ex_post.to_csv(OUT / "expost_exposures.csv")

    corr = pd.DataFrame({t: res[t]["ret"] for t in FACTORS}).corr()
    corr.to_csv(OUT / "theme_return_corr.csv")

    # ── 그림 ───────────────────────────────────────────────────────────────
    plots.cumulative({t: res[t]["net"] for t in FACTORS}, OUT / "fig1_theme_factors.png",
                     "JKP theme factors: capped-VW tercile long-short (net)", shade=p.oos_start)
    plots.cumulative({k: res[k]["net"] for k in COMBOS}, OUT / "fig2_combination_net.png",
                     "Multi-factor: Mix vs Integrate vs Exposure targeting (net)", vol_scale=0.10,
                     shade=p.oos_start)
    plots.exposure_bars(expo.loc[COMBOS, FACTORS + ["SIZE", "BETA", "SECTOR_ABS"]],
                        OUT / "fig3_exante_exposures.png", "Average ex-ante exposures (gross = 200%)")
    plots.heatmap(corr, OUT / "fig4_theme_return_corr.png", "Theme factor return correlation")
    fig, axes = plt.subplots(1, 3, figsize=(13, 3.6))
    for ax, c in zip(axes, ["SIZE", "BETA", "SECTOR_ABS"]):
        for k, col in [("B_SignalComb", plots.PALETTE[1]), ("C2_Target+Neutral", plots.PALETTE[0])]:
            ax.plot(res[k]["exposures"][c], label=k, color=col, lw=1.3)
        ax.axhline(0, color="black", lw=0.6)
        ax.set_title(f"ex-ante {c}")
        plots._style(ax)
    axes[0].legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "fig5_unwanted_exposure_ts.png", dpi=130)
    plt.close(fig)

    md = [f"데이터: **{source}** + DART 주요계정  ",
          f"IS {months[0]:%Y-%m} ~ {p.is_end[:7]} ({n_is}개월) / OOS {p.oos_start[:7]} ~ {months[-1]:%Y-%m} ({n_oos}개월), "
          f"KOSPI 시총 상위 {p.universe_size}, 거래비용 {p.cost_bps:.0f}bp\n",
          "### IS 추정: 순수 테마 포트폴리오 통계", is_stats.round(3).to_markdown(),
          "\n### IS 추정 테마 가중치", W.round(3).to_markdown(),
          "\n### 성과 (IS / OOS)", perf.round(3).to_markdown(),
          "\n### 가중치 추정 방법 비교 (C2, net)", est_tbl.round(3).to_markdown(),
          "\n### 평균 사전 노출 (gross 200%)", expo.round(3).to_markdown(),
          "\n### 사후 노출 (전 기간): r = α + β_MKT·MKT + β_SMB·SMB", ex_post.round(3).to_markdown(),
          "\n### 테마 팩터 수익률 상관", corr.round(2).to_markdown()]
    (OUT / "summary.md").write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
