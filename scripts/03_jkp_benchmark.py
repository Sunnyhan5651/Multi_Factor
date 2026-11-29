"""JKP 벤치마크 검증: 우리 팩터 vs JKP 공개 한국 팩터 수익률 (jkpfactors.com)

  - JKP 데이터: 한국(KOSPI+KOSDAQ 전체), capped value-weight, 월별, 수익률은 direction 반영 완료
  - 비교 구간: 2016-05 ~ 2024-12 (우리 표본과 JKP 공개 데이터가 겹치는 기간)

  ① 특성 수준: 같은 이름의 특성 팩터끼리 상관 · Sharpe
  ② 테마 수준: 우리 5개 테마 vs JKP 테마
  ③ JKP 13개 테마의 장기(1995-01~2016-04) vs 최근(2016-05~2024-12) Sharpe → 성과 부진이 '시장 국면' 탓인지 확인

출력: results/benchmark/
"""
import io
import sys
import urllib.parse
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import requests  # noqa: E402

from mfactor import pipeline, plots  # noqa: E402
from mfactor import portfolio as pf  # noqa: E402
from mfactor.config import DATA_DIR, RESULTS_DIR, Params  # noqa: E402
from mfactor.factors import FACTORS, THEMES  # noqa: E402

OUT = RESULTS_DIR / "benchmark"
OUT.mkdir(parents=True, exist_ok=True)
JKP_URL = "https://jkpfactors.s3.amazonaws.com/public/{}.zip"
LONG_RUN = ("1995-01-01", "2016-04-30")

THEME_MAP = {"VALUE": "value", "PROFIT": "profitability", "INVEST": "investment",
             "MOMENTUM": "momentum", "LOWRISK": "low_risk"}
CHAR_MAP = {"be_gr1": "be_gr1a"}   # JKP 이름이 다른 특성 (자본 증가율)


def load_jkp(kind: str) -> pd.DataFrame:
    """kind = 'all_themes' | 'all_factors' → (date × name) 월수익률."""
    path = DATA_DIR / "jkp" / f"kor_{kind}.parquet"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        name = urllib.parse.quote(f"[kor]_[{kind}]_[monthly]_[vw_cap]")
        z = zipfile.ZipFile(io.BytesIO(requests.get(JKP_URL.format(name), timeout=120).content))
        df = pd.read_csv(z.open(z.namelist()[0]), parse_dates=["date"])
        df.pivot(index="date", columns="name", values="ret").to_parquet(path)
    return pd.read_parquet(path)


def sharpe(r: pd.Series) -> float:
    r = r.dropna()
    return float(r.mean() / r.std() * np.sqrt(12))


def to_month_end(r: pd.Series) -> pd.Series:
    """우리 수익률은 리밸런싱일 d 에 기록(다음달 수익률) → JKP 처럼 수익률이 실현된 월말로 이동."""
    r = r.copy()
    r.index = (r.index.to_period("M") + 1).to_timestamp(how="end").normalize()
    return r


def main():
    p = Params()
    panel, source = pipeline.monthly_panel(p)
    jt, jf = load_jkp("all_themes"), load_jkp("all_factors")

    # 우리 특성·테마 팩터 (JKP 와 같은 capped-VW 3분위)
    ours_c = {c: to_month_end(pf.run(panel, lambda g, c=c: pf.capped_vw_ls(g[c], g["CAP"], p.n_quantile, p.cap_pct),
                                     p.cost_bps)["ret"])
              for th in THEMES.values() for c, _ in th}
    ours_t = {t: to_month_end(pf.run(panel, pf.theme_factor(t, p.n_quantile, p.cap_pct), p.cost_bps)["ret"])
              for t in FACTORS}

    start, end = max(next(iter(ours_t.values())).index[0], jt.index[0]), jt.index[-1]
    win = lambda s: s[(s.index >= start) & (s.index <= end)]  # noqa: E731
    lr = lambda s: s[(s.index >= LONG_RUN[0]) & (s.index <= LONG_RUN[1])]  # noqa: E731
    print(f"[비교 구간] {start:%Y-%m} ~ {end:%Y-%m}")

    # ① 특성 수준
    rows = {}
    for theme, items in THEMES.items():
        for c, _ in items:
            j = CHAR_MAP.get(c, c)
            o, b = win(ours_c[c]), win(jf[j])
            rows[c] = {"테마": theme, "JKP 특성": j, "상관": o.corr(b.reindex(o.index)),
                       "Sharpe 우리": sharpe(o), "Sharpe JKP": sharpe(b), "JKP 장기 Sharpe": sharpe(lr(jf[j]))}
    char_tbl = pd.DataFrame(rows).T
    char_tbl.to_csv(OUT / "characteristic_comparison.csv")

    # ② 테마 수준
    rows = {}
    for t, j in THEME_MAP.items():
        o, b = win(ours_t[t]), win(jt[j])
        rows[t] = {"JKP 테마": j, "상관": o.corr(b.reindex(o.index)), "Sharpe 우리": sharpe(o),
                   "Sharpe JKP": sharpe(b), "JKP 장기 Sharpe": sharpe(lr(jt[j]))}
    theme_tbl = pd.DataFrame(rows).T
    theme_tbl.to_csv(OUT / "theme_comparison.csv")

    # ③ JKP 13개 테마: 장기 vs 최근
    regime = pd.DataFrame({
        f"장기 {LONG_RUN[0][:4]}~{LONG_RUN[1][:4]}": jt.apply(lambda s: sharpe(lr(s))),
        f"최근 {start:%Y-%m}~{end:%Y-%m}": jt.apply(lambda s: sharpe(win(s))),
    }).sort_values(f"장기 {LONG_RUN[0][:4]}~{LONG_RUN[1][:4]}", ascending=False)
    regime["사용 여부"] = ["✔" if n in THEME_MAP.values() else "" for n in regime.index]
    regime.to_csv(OUT / "jkp_theme_regime.csv")

    # 그림: 테마별 누적수익 비교
    fig, axes = plt.subplots(1, 5, figsize=(18, 3.6), sharey=False)
    for ax, (t, j) in zip(axes, THEME_MAP.items()):
        o, b = win(ours_t[t]), win(jt[j])
        ax.plot((1 + o).cumprod(), color=plots.PALETTE[0], lw=1.5, label="Ours (KOSPI top 500)")
        ax.plot((1 + b).cumprod(), color=plots.PALETTE[1], lw=1.5, label="JKP Korea")
        ax.axhline(1, color="black", lw=0.6)
        ax.set_title(f"{t}  (corr {theme_tbl.loc[t, '상관']:.2f})", fontsize=10)
        plots._style(ax)
    axes[0].legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "fig1_theme_vs_jkp.png", dpi=130)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(9, 4.2))
    x = np.arange(len(regime))
    ax.bar(x - 0.2, regime.iloc[:, 0], 0.4, label=regime.columns[0].replace("장기", "Long-run"), color=plots.PALETTE[0])
    ax.bar(x + 0.2, regime.iloc[:, 1], 0.4, label=regime.columns[1].replace("최근", "Recent"), color=plots.PALETTE[1])
    ax.set_xticks(x)
    ax.set_xticklabels(regime.index, rotation=40, ha="right", fontsize=8)
    ax.axhline(0, color="black", lw=0.6)
    ax.set_ylabel("Sharpe (gross)")
    ax.set_title("JKP Korea themes: long-run vs recent")
    ax.legend(frameon=False, fontsize=8)
    plots._style(ax)
    fig.tight_layout()
    fig.savefig(OUT / "fig2_jkp_regime.png", dpi=130)
    plt.close(fig)

    md = [f"데이터: 우리 = **{source}** + DART / JKP = jkpfactors.com 한국 capped-VW  ",
          f"비교 구간: {start:%Y-%m} ~ {end:%Y-%m} ({len(win(jt['value']))}개월), Sharpe 는 비용 전\n",
          "### 테마 수준", theme_tbl.round(2).to_markdown(),
          "\n### 특성 수준", char_tbl.round(2).to_markdown(),
          "\n### JKP 13개 테마: 장기 vs 최근", regime.round(2).to_markdown()]
    (OUT / "summary.md").write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
