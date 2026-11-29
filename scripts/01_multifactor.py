"""실습1: Multi-Factor Portfolio 구성
  (1) 4개 팩터(MOM, LOWVOL, STR, LOWTURN) 단일팩터 롱숏
  (2) Portfolio Combination(Mix) vs Signal Combination(Integrate)
  (3) Factor Exposure Targeting + Size / Beta / Sector 노출 통제

출력: results/practice1/
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from mfactor import metrics, pipeline, plots  # noqa: E402
from mfactor import portfolio as pf  # noqa: E402
from mfactor.config import RESULTS_DIR, Params  # noqa: E402
from mfactor.factors import FACTORS  # noqa: E402

OUT = RESULTS_DIR / "practice1"
OUT.mkdir(parents=True, exist_ok=True)


def main():
    p = Params()
    panel, source = pipeline.monthly_panel(p)
    print(f"[data] {source} | {panel.index.get_level_values(0).nunique()}개월, 월평균 {panel.groupby(level=0).size().mean():.0f}종목")

    strategies = {f: pf.single_factor(f, p.n_quantile) for f in FACTORS}
    strategies.update({
        "A_PortfolioComb(Mix)": pf.portfolio_combination(p.n_quantile),
        "B_SignalComb(Integrate)": pf.signal_combination(p.n_quantile),
        "B2_Integrate+SectorNeutral": pf.signal_combination_sn(p.n_quantile),
        "C1_Target(factor only)": pf.targeted(size=False, beta=False, sector=False),
        "C2_Target+Size/Beta=0": pf.targeted(size=True, beta=True, sector=False),
        "C3_Target+Size/Beta/Sector=0": pf.targeted(size=True, beta=True, sector=True),
    })
    res = {k: pf.run(panel, s, p.cost_bps) for k, s in strategies.items()}
    # 구현: 최종 포트폴리오(C3)에 부분 리밸런싱으로 회전율 통제
    FINAL = f"C3_Target+Size/Beta/Sector=0 (tau={p.tau})"
    res[FINAL] = pf.run(panel, strategies["C3_Target+Size/Beta/Sector=0"], p.cost_bps, tau=p.tau)
    mix_raw = pf.run(panel, pf.portfolio_combination_raw(p.n_quantile), p.cost_bps)

    # ── 1. 성과 ────────────────────────────────────────────────────────────
    gross = metrics.table({k: v["ret"] for k, v in res.items()}, {k: v["turnover"] for k, v in res.items()})
    net = metrics.table({k: v["net"] for k, v in res.items()}, {k: v["turnover"] for k, v in res.items()})
    gross.to_csv(OUT / "performance_gross.csv")
    net.to_csv(OUT / "performance_net.csv")

    # ── 2. 사전 노출 ───────────────────────────────────────────────────────
    expo_cols = FACTORS + ["COMPOSITE", "SIZE", "BETA", "SECTOR_ABS", "N_HOLD", "GROSS"]
    expo = pd.DataFrame({k: v["exposures"][expo_cols].mean() for k, v in res.items()}).T
    expo.loc["A_Mix(before re-gross)"] = mix_raw["exposures"][expo_cols].mean()
    expo.to_csv(OUT / "exante_exposures.csv")
    # 노출 효율: gross 1단위당 composite 노출
    expo["COMPOSITE_per_gross"] = expo["COMPOSITE"] / expo["GROSS"]

    # ── 3. 사후 노출 (회귀) ────────────────────────────────────────────────
    bm = pipeline.market_and_smb(panel)
    ex_post = {}
    for k, v in res.items():
        reg = metrics.ols(v["ret"], bm)
        ex_post[k] = {"alpha(ann)": reg.loc["alpha", "coef"] * 12, "alpha_t": reg.loc["alpha", "t"],
                      "beta_MKT": reg.loc["MKT", "coef"], "t_MKT": reg.loc["MKT", "t"],
                      "beta_SMB": reg.loc["SMB", "coef"], "t_SMB": reg.loc["SMB", "t"]}
    ex_post = pd.DataFrame(ex_post).T
    ex_post.to_csv(OUT / "expost_exposures.csv")

    # ── 3b. tau 민감도 (전 기간, 참고용) ───────────────────────────────────
    sens = {}
    for tau in [1.0, 0.75, 0.5, 0.33, 0.25]:
        r = pf.run(panel, strategies["C3_Target+Size/Beta/Sector=0"], p.cost_bps, tau=tau)
        g_, n_ = metrics.perf(r["ret"], r["turnover"]), metrics.perf(r["net"])
        sens[tau] = {"Sharpe_gross": g_["Sharpe"], "Sharpe_net": n_["Sharpe"], "AnnRet_net": n_["AnnRet"],
                     "Turnover(mo)": g_["Turnover(mo)"]}
    sens = pd.DataFrame(sens).T
    sens.index.name = "tau"
    sens.to_csv(OUT / "tau_sensitivity.csv")

    # ── 4. 상관 ────────────────────────────────────────────────────────────
    fac_ret = pd.DataFrame({f: res[f]["ret"] for f in FACTORS})
    ret_corr = fac_ret.corr()
    sig_corr = panel.groupby(level="date")[FACTORS].corr().groupby(level=1).mean().loc[FACTORS, FACTORS]
    ret_corr.to_csv(OUT / "factor_return_corr.csv")
    sig_corr.to_csv(OUT / "factor_signal_corr.csv")

    # ── 그림 ───────────────────────────────────────────────────────────────
    plots.cumulative({f: res[f]["net"] for f in FACTORS}, OUT / "fig1_single_factors.png",
                     "Single-factor long-short (net of costs)")
    comb = ["A_PortfolioComb(Mix)", "B_SignalComb(Integrate)", "B2_Integrate+SectorNeutral",
            "C3_Target+Size/Beta/Sector=0", FINAL]
    plots.cumulative({k: res[k]["net"] for k in comb}, OUT / "fig2_combination_net.png",
                     "Multi-factor: Mix vs Integrate vs Exposure-targeted (net)", vol_scale=0.10)
    plots.exposure_bars(expo.drop(index=FACTORS)[["MOM", "LOWVOL", "STR", "LOWTURN", "SIZE", "BETA",
                                                    "SECTOR_ABS"]],
                        OUT / "fig3_exante_exposures.png", "Average ex-ante exposures (gross = 200%)")
    plots.heatmap(ret_corr, OUT / "fig4_factor_return_corr.png", "Factor LS return correlation")

    # 노출 시계열: Integrate vs Targeted
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 3, figsize=(13, 3.6))
    for ax, c in zip(axes, ["SIZE", "BETA", "SECTOR_ABS"]):
        for k, col in [("B_SignalComb(Integrate)", plots.PALETTE[1]), ("C3_Target+Size/Beta/Sector=0", plots.PALETTE[0])]:
            ax.plot(res[k]["exposures"][c], label=k, color=col, lw=1.3)
        ax.axhline(0, color="black", lw=0.6)
        ax.set_title(f"ex-ante {c}")
        plots._style(ax)
    axes[0].legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "fig5_unwanted_exposure_ts.png", dpi=130)
    plt.close(fig)

    # ── 요약 출력 (README 용 markdown) ───────────────────────────────────────
    md = [f"데이터 소스: **{source}**  ",
          f"기간: {panel.index.get_level_values(0)[0]:%Y-%m} ~ {panel.index.get_level_values(0)[-1]:%Y-%m} 리밸런싱 "
          f"({len(res['MOM']['ret'])}개월), 유니버스: KOSPI 시총 상위 {p.universe_size} 보통주, 거래비용 {p.cost_bps:.0f}bp/회전\n",
          "### 성과 (Gross)", metrics.fmt_table(gross).to_markdown(),
          "\n### 성과 (Net of costs)", metrics.fmt_table(net).to_markdown(),
          "\n### 평균 사전 노출 (gross 200% 기준)", expo.round(3).to_markdown(),
          "\n### 사후 노출: r_p = α + β_MKT·MKT + β_SMB·SMB", ex_post.round(3).to_markdown(),
          "\n### C3 부분 리밸런싱(tau) 민감도", sens.round(3).to_markdown(),
          "\n### 팩터 수익률 상관", ret_corr.round(2).to_markdown(),
          "\n### 팩터 시그널 평균 횡단면 상관", sig_corr.round(2).to_markdown()]
    (OUT / "summary.md").write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
