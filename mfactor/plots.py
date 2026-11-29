"""그림 (영문 라벨: 한글 폰트 의존성 제거)."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

PALETTE = ["#2a6f97", "#e07a5f", "#3d405b", "#81b29a", "#f2cc8f", "#9c6644", "#6d597a", "#b56576"]


def _style(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", alpha=0.25)


def cumulative(series: Dict[str, pd.Series], path: Path, title: str, vol_scale: Optional[float] = None,
               shade: Optional[str] = None):
    """누적수익(로그 스케일). vol_scale 지정 시 전 기간 실현변동성을 해당 값으로 맞춰 비교."""
    fig, ax = plt.subplots(figsize=(10, 5))
    for i, (k, r) in enumerate(series.items()):
        r = r.dropna()
        if vol_scale:
            r = r * vol_scale / (r.std() * np.sqrt(12))
        ax.plot((1 + r).cumprod(), label=k, color=PALETTE[i % len(PALETTE)], lw=1.6)
    ax.set_yscale("log")
    from matplotlib.ticker import FuncFormatter, NullFormatter
    ax.yaxis.set_major_formatter(FuncFormatter(lambda y, _: f"{y:.2f}"))
    ax.yaxis.set_minor_formatter(NullFormatter())
    if shade:
        ax.axvline(pd.Timestamp(shade), color="grey", ls="--", lw=1)
        ax.text(pd.Timestamp(shade), ax.get_ylim()[1], "  OOS →", va="top", color="grey")
    ax.set_title(title + (f" (scaled to {vol_scale:.0%} vol)" if vol_scale else ""))
    ax.legend(frameon=False, fontsize=9)
    _style(ax)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def exposure_bars(expo: pd.DataFrame, path: Path, title: str):
    """전략(행) × 노출(열) 평균 사전 노출."""
    cols = list(expo.columns)
    fig, axes = plt.subplots(1, len(cols), figsize=(2.3 * len(cols), 4.2), sharey=True)
    for ax, c in zip(np.atleast_1d(axes), cols):
        v = expo[c]
        ax.barh(range(len(v)), v.values, color=[PALETTE[0] if x >= 0 else PALETTE[1] for x in v.values])
        ax.set_yticks(range(len(v)))
        ax.set_yticklabels(v.index, fontsize=8)
        ax.axvline(0, color="black", lw=0.6)
        ax.set_title(c, fontsize=9)
        ax.tick_params(axis="x", labelsize=7)
        ax.invert_yaxis() if ax is np.atleast_1d(axes)[0] else None
    fig.suptitle(title)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def stacked_weights(omega: pd.DataFrame, path: Path, title: str):
    fig, ax = plt.subplots(figsize=(10, 3.8))
    ax.stackplot(omega.index, omega.T.values, labels=omega.columns, colors=PALETTE[:omega.shape[1]],
                 alpha=0.85)
    ax.set_title(title)
    ax.legend(loc="upper left", ncol=omega.shape[1], frameon=False, fontsize=8)
    ax.set_ylabel("sleeve weight (sum = leverage)")
    _style(ax)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def heatmap(df: pd.DataFrame, path: Path, title: str):
    fig, ax = plt.subplots(figsize=(4.8, 4))
    im = ax.imshow(df.values, cmap="RdBu_r", vmin=-1, vmax=1)
    ax.set_xticks(range(df.shape[1]))
    ax.set_xticklabels(df.columns, rotation=45, ha="right", fontsize=8)
    ax.set_yticks(range(df.shape[0]))
    ax.set_yticklabels(df.index, fontsize=8)
    for i in range(df.shape[0]):
        for j in range(df.shape[1]):
            ax.text(j, i, f"{df.values[i, j]:.2f}", ha="center", va="center", fontsize=8)
    fig.colorbar(im, ax=ax, fraction=0.046)
    ax.set_title(title, fontsize=10)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)
