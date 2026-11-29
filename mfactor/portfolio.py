"""포트폴리오 구성 (JKP 규칙 기반, 모두 달러중립 롱숏 · gross 200%).

  JKP 팩터 구성 규칙: 특성 기준 3분위 → 상위 1/3 롱, 하위 1/3 숏,
                      각 레그는 capped value-weight (시총 가중, 단 유니버스 시총 80% 분위수에서 상한)

  A. Portfolio Combination : JKP 방식 그대로 — 특성 팩터 → 테마 팩터(평균) → 5개 테마 동일비중 합
  B. Signal Combination    : 테마 점수 평균(composite) 하나로 capped-VW 3분위 롱숏
  C1. Exposure Targeting    : 5개 테마 노출을 모두 같은 값으로 맞추는 최소 크기 포트폴리오
  C2. C1 + Size/Beta/Sector 노출 0
"""
from __future__ import annotations

from typing import Callable, Dict, Sequence

import numpy as np
import pandas as pd

from .factors import FACTORS, THEMES


def normalize_gross(w: pd.Series, gross: float = 2.0) -> pd.Series:
    s = w.abs().sum()
    return w * (gross / s) if s > 0 else w


def capped_vw_ls(score: pd.Series, cap: pd.Series, nq: int = 3, cap_pct: float = 0.8) -> pd.Series:
    """JKP: 상위 1/nq 롱, 하위 1/nq 숏, capped value-weight. 결측 점수는 제외."""
    s = score.dropna()
    r = s.rank(pct=True)
    vw = cap.reindex(s.index).clip(upper=cap.quantile(cap_pct))
    long, short = vw[r > 1 - 1 / nq], vw[r <= 1 / nq]
    w = pd.Series(0.0, index=score.index)
    w[long.index] = long / long.sum()
    w[short.index] = -short / short.sum()
    return w


def theme_weights(g: pd.DataFrame, theme: str, nq: int = 3, cap_pct: float = 0.8) -> pd.Series:
    """JKP 테마 팩터 = 테마 내 특성 팩터들의 동일비중 평균."""
    ws = [capped_vw_ls(g[c], g["CAP"], nq, cap_pct) for c, _ in THEMES[theme] if g[c].notna().sum() > 30]
    return sum(ws) / len(ws)


def composite(g: pd.DataFrame) -> pd.Series:
    c = g[FACTORS].mean(axis=1)
    return (c - c.mean()) / c.std()


def target_exposure(g: pd.DataFrame, targets: Dict[str, float], neutral: bool = True,
                    gross: float = 2.0) -> pd.Series:
    """Factor Exposure Targeting — 노출 조건을 정확히 만족하는 '가장 작은' 비중.

        min Σ w_i²   s.t.  Σ w_i · theme_i = 목표(테마별),  Σ w_i = 0 (달러중립)
                           [neutral] Σ w_i · size_i = 0, Σ w_i · beta_i = 0, 섹터별 Σ w_i = 0
        해: w = Xᵀ (X Xᵀ)⁻¹ b   (회귀의 정규방정식과 같은 형태)
    """
    cols = {f: g[f] for f in FACTORS}
    if neutral:
        cols.update({"SIZE": g["SIZE"], "BETA": g["BETA"]})
    X = pd.DataFrame(cols)
    if neutral:
        X = X.join(pd.get_dummies(g["SECTOR"], prefix="SEC").astype(float))  # 섹터 합 = 0 ⇒ 달러중립
    else:
        X["ONE"] = 1.0
    b = np.array([targets.get(c, 0.0) for c in X.columns])
    A = X.values.T
    lam = np.linalg.lstsq(A @ A.T, b, rcond=None)[0]
    return normalize_gross(pd.Series(A.T @ lam, index=g.index), gross)


# ── 전략: 단면 g → 비중 ─────────────────────────────────────────────────

def theme_factor(theme: str, nq=3, cap_pct=0.8) -> Callable:
    return lambda g: theme_weights(g, theme, nq, cap_pct)


def portfolio_combination(nq=3, cap_pct=0.8, regross=True) -> Callable:
    def fn(g):
        w = sum(theme_weights(g, t, nq, cap_pct) for t in FACTORS) / len(FACTORS)
        return normalize_gross(w) if regross else w
    return fn


def signal_combination(nq=3, cap_pct=0.8) -> Callable:
    return lambda g: capped_vw_ls(composite(g), g["CAP"], nq, cap_pct)


def targeted(neutral: bool) -> Callable:
    return lambda g: target_exposure(g, {f: 1.0 for f in FACTORS}, neutral)


def pure_theme(theme: str) -> Callable:
    """순수 테마 포트폴리오: 해당 테마 노출 1, 다른 테마·Size·Beta·Sector 노출 0 (실습2 배분 대상)."""
    return lambda g: target_exposure(g, {theme: 1.0}, True)


# ── 백테스트 ─────────────────────────────────────────────────────────────

def run(panel: pd.DataFrame, strat: Callable, cost_bps: float = 30.0) -> dict:
    """월별 리밸런싱. 반환: ret(gross), net, turnover(Σ|Δw|), weights, exposures."""
    rets, tos, W, expo = {}, {}, {}, {}
    prev = pd.Series(dtype=float)
    for d, g in panel.groupby(level="date"):
        g = g.droplevel("date")
        w = strat(g).fillna(0.0)
        W[d] = w
        rets[d] = float((w * g["FWD_RET"]).sum())
        idx = w.index.union(prev.index)
        tos[d] = float((w.reindex(idx, fill_value=0) - prev.reindex(idx, fill_value=0)).abs().sum())
        prev = w
        expo[d] = exposures(w, g)
    r, to = pd.Series(rets), pd.Series(tos)
    return {"ret": r, "net": r - to * cost_bps / 1e4, "turnover": to, "weights": W,
            "exposures": pd.DataFrame(expo).T}


def exposures(w: pd.Series, g: pd.DataFrame) -> pd.Series:
    """사전 노출: 테마 점수, SIZE(z), BETA, Σ|섹터 순비중|, 보유 종목 수, gross."""
    w = w.reindex(g.index).fillna(0.0)
    e = {f: float(w @ g[f]) for f in FACTORS}
    e["COMPOSITE"] = float(w @ composite(g))
    e["SIZE"] = float(w @ g["SIZE"])
    e["BETA"] = float(w @ g["BETA"])
    e["SECTOR_ABS"] = float(w.groupby(g["SECTOR"]).sum().abs().sum())
    e["GROSS"] = float(w.abs().sum())
    e["N_HOLD"] = int((w.abs() > 1e-6).sum())
    return pd.Series(e)
