"""실습1: JKP 테마 기반 Multi-Factor Portfolio
  (1) 5개 JKP 테마 팩터 (VALUE, PROFIT, INVEST, MOMENTUM, LOWRISK)
  (2) Portfolio Combination(A, JKP 방식) vs Signal Combination(B)
  (3) Factor Exposure Targeting(C1) + Size/Beta/Sector 노출 통제(C2)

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


def main():
    p = Params()
    panel, source = pipeline.monthly_panel(p)
    months = panel.index.get_level_values(0).unique()
    print(f"[data] {source} | {len(months)}개월")

    strategies = {t: pf.theme_factor(t, p.n_quantile, p.cap_pct) for t in FACTORS}
    strategies.update({
        "A_PortfolioComb": pf.portfolio_combination(p.n_quantile, p.cap_pct),
        "B_SignalComb": pf.signal_combination(p.n_quantile, p.cap_pct),
        "C1_Target": pf.targeted(neutral=False),
        "C2_Target+Neutral": pf.targeted(neutral=True),
    })
    res = {k: pf.run(panel, s, p.cost_bps) for k, s in strategies.items()}
    mix_raw = pf.run(panel, pf.portfolio_combination(p.n_quantile, p.cap_pct, regross=False), p.cost_bps)

    to = {k: v["turnover"] for k, v in res.items()}
    gross = metrics.table({k: v["ret"] for k, v in res.items()}, to)
    net = metrics.table({k: v["net"] for k, v in res.items()}, to)
    gross.to_csv(OUT / "performance_gross.csv")
    net.to_csv(OUT / "performance_net.csv")

    cols = FACTORS + ["COMPOSITE", "SIZE", "BETA", "SECTOR_ABS", "N_HOLD", "GROSS"]
    expo = pd.DataFrame({k: res[k]["exposures"][cols].mean() for k in COMBOS}).T
    expo.loc["A (re-gross 전)"] = mix_raw["exposures"][cols].mean()
    expo["COMPOSITE/GROSS"] = expo["COMPOSITE"] / expo["GROSS"]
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

    # 그림
    plots.cumulative({t: res[t]["net"] for t in FACTORS}, OUT / "fig1_theme_factors.png",
                     "JKP theme factors: capped-VW tercile long-short (net)")
    plots.cumulative({k: res[k]["net"] for k in COMBOS}, OUT / "fig2_combination_net.png",
                     "Multi-factor: Mix vs Integrate vs Exposure targeting (net)", vol_scale=0.10)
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
          f"기간: {months[0]:%Y-%m} ~ {months[-1]:%Y-%m} 리밸런싱 ({len(months)}개월), KOSPI 시총 상위 {p.universe_size}, "
          f"거래비용 {p.cost_bps:.0f}bp\n",
          "### 성과 (Gross)", metrics.fmt_table(gross).to_markdown(),
          "\n### 성과 (Net)", metrics.fmt_table(net).to_markdown(),
          "\n### 평균 사전 노출 (gross 200%)", expo.round(3).to_markdown(),
          "\n### 사후 노출: r = α + β_MKT·MKT + β_SMB·SMB", ex_post.round(3).to_markdown(),
          "\n### 테마 팩터 수익률 상관", corr.round(2).to_markdown()]
    (OUT / "summary.md").write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
