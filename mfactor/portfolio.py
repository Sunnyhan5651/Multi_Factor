"""포트폴리오 구성: 단일팩터 / Portfolio Combination / Signal Combination / Exposure Targeting.

모든 포트폴리오는 달러중립 롱숏(롱 +100%, 숏 -100%, gross 200%)으로 정규화한다.
"""
from __future__ import annotations

from typing import Callable, Dict, Optional, Sequence

import numpy as np
import pandas as pd

from .factors import FACTORS, sector_neutral_z


# ── 기본 빌딩블록 ───────────────────────────────────────────────────────────

def normalize_gross(w: pd.Series, gross: float = 2.0) -> pd.Series:
    s = w.abs().sum()
    return w * (gross / s) if s > 0 else w


def quantile_ls(score: pd.Series, nq: int = 5, by: Optional[pd.Series] = None) -> pd.Series:
    """상위 분위 롱 / 하위 분위 숏, 동일가중. by(섹터)가 주어지면 그룹 내에서 분위를 나눈다."""
    if by is None:
        r = score.rank(pct=True)
    else:
        r = score.groupby(by).rank(pct=True)
    long, short = r > 1 - 1 / nq, r <= 1 / nq
    w = pd.Series(0.0, index=score.index)
    w[long] = 1.0 / long.sum()
    w[short] = -1.0 / short.sum()
    return w


def composite(g: pd.DataFrame, factors: Sequence[str] = FACTORS,
              weights: Optional[Sequence[float]] = None) -> pd.Series:
    wts = np.ones(len(factors)) / len(factors) if weights is None else np.asarray(weights)
    c = (g[list(factors)] * wts).sum(axis=1)
    return (c - c.mean()) / c.std()


def exposure_matrix(g: pd.DataFrame, factors: Sequence[str] = FACTORS,
                    size=True, beta=True, sector=True) -> pd.DataFrame:
    cols = {f: g[f] for f in factors}
    if size:
        cols["SIZE"] = g["SIZE"]
    if beta:
        cols["BETA"] = g["BETA"]
    X = pd.DataFrame(cols)
    if sector:
        X = X.join(pd.get_dummies(g["SECTOR"], prefix="SEC").astype(float))
    else:
        X["ONE"] = 1.0  # 달러중립 제약 (섹터 더미 합 = 1 이므로 sector=True 일 때는 내포)
    return X


def target_exposure(g: pd.DataFrame, targets: Dict[str, float], factors: Sequence[str] = FACTORS,
                    size=True, beta=True, sector=True, shrink: float = 0.5,
                    gross: float = 2.0) -> pd.Series:
    """Factor Exposure Targeting (등식제약 최소분산).

        min_w  w' D w    s.t.  X_f' w = t_f (목표 팩터 노출),
                               X_size' w = 0, X_beta' w = 0, X_sector_k' w = 0 (∀k)  ⇒ Σw = 0
        D = diag(고유분산), 등가중 쪽으로 shrink 하여 소수 종목 집중을 완화.
        해: w = D⁻¹ A' (A D⁻¹ A')⁻¹ b   → 이후 gross 200% 로 스케일 (노출 비율 유지)
    """
    X = exposure_matrix(g, factors, size, beta, sector)
    b = np.zeros(X.shape[1])
    for i, c in enumerate(X.columns):
        b[i] = targets.get(c, 0.0)
    iv = g["IVAR"].values
    d = (1 - shrink) * iv + shrink * np.median(iv)
    A = X.values.T                      # k × N
    Ad = A / d                          # A D⁻¹
    lam = np.linalg.lstsq(Ad @ A.T, b, rcond=None)[0]
    w = pd.Series((Ad.T @ lam), index=g.index)
    return normalize_gross(w, gross)


# ── 전략 정의: date 단면 g → weight Series ─────────────────────────────────

def single_factor(f: str, nq: int = 5) -> Callable:
    return lambda g: quantile_ls(g[f], nq)


def portfolio_combination(nq: int = 5, factors=FACTORS) -> Callable:
    """Portfolio Combination (Mix): 단일팩터 분위 롱숏 포트폴리오들의 동일비중 합."""
    def fn(g):
        w = sum(quantile_ls(g[f], nq) for f in factors) / len(factors)
        return normalize_gross(w)  # 롱/숏 상쇄로 줄어든 gross 를 200% 로 재조정
    return fn


def portfolio_combination_raw(nq: int = 5, factors=FACTORS) -> Callable:
    """Mix (재조정 없음) — 상쇄(netting)로 실제 gross 가 얼마나 줄어드는지 보기 위함."""
    return lambda g: sum(quantile_ls(g[f], nq) for f in factors) / len(factors)


def signal_combination(nq: int = 5, factors=FACTORS) -> Callable:
    """Signal Combination (Integrate): z-score 평균 composite 로 분위 롱숏."""
    return lambda g: quantile_ls(composite(g, factors), nq)


def signal_combination_sn(nq: int = 5, factors=FACTORS) -> Callable:
    """Integrate + 단순 통제: 섹터중립 z-score composite, 섹터 내 분위 선택."""
    def fn(g):
        z = pd.DataFrame({f: sector_neutral_z(g[f], g["SECTOR"]) for f in factors})
        c = z.mean(axis=1)
        return quantile_ls(c, nq, by=g["SECTOR"])
    return fn


def targeted(size=True, beta=True, sector=True, factors=FACTORS, t: float = 1.0) -> Callable:
    """Exposure Targeting: 각 팩터 동일 노출 t, 통제변수 노출 0."""
    return lambda g: target_exposure(g, {f: t for f in factors}, factors, size, beta, sector)


def pure_factor(f: str, factors=FACTORS) -> Callable:
    """순수 팩터 포트폴리오: f 노출 1, 다른 팩터·Size·Beta·Sector 노출 0 (실습2 배분 대상)."""
    return lambda g: target_exposure(g, {f: 1.0}, factors, True, True, True)


# ── 백테스트 엔진 ─────────────────────────────────────────────────────────

def partial_rebalance(target: pd.Series, prev: pd.Series, tau: float) -> pd.Series:
    """목표 비중 쪽으로 tau 만큼만 이동 (Garleanu-Pedersen 식 'aim portfolio' 부분 매매).
    유니버스에서 빠진 종목(target 에 없음)은 전량 청산한다."""
    if tau >= 1.0 or prev.empty:
        return target
    prev = prev.reindex(target.index).fillna(0.0)
    return prev + tau * (target - prev)


def run(panel: pd.DataFrame, strat: Callable, cost_bps: float = 30.0, tau: float = 1.0) -> dict:
    """월별 리밸런싱 백테스트.

    tau < 1 이면 매월 목표 비중 쪽으로 tau 만큼만 이동 (회전율 통제).
    반환: ret(gross), net, turnover(Σ|Δw|), weights(dict), exposures(DataFrame)
    """
    rets, tos, W, expo = {}, {}, {}, {}
    prev = pd.Series(dtype=float)
    for d, g in panel.groupby(level="date"):
        g = g.droplevel("date")
        w = partial_rebalance(strat(g).fillna(0.0), prev, tau)
        W[d] = w
        rets[d] = float((w * g["FWD_RET"]).sum())
        allidx = w.index.union(prev.index)
        tos[d] = float((w.reindex(allidx, fill_value=0) - prev.reindex(allidx, fill_value=0)).abs().sum())
        prev = w
        expo[d] = exposures(w, g)
    r = pd.Series(rets)
    to = pd.Series(tos)
    to.iloc[0] = W[r.index[0]].abs().sum()  # 최초 진입
    net = r - to * cost_bps / 1e4
    return {"ret": r, "net": net, "turnover": to, "weights": W, "exposures": pd.DataFrame(expo).T}


def exposures(w: pd.Series, g: pd.DataFrame) -> pd.Series:
    """사전(ex-ante) 노출: 팩터 z, SIZE z, BETA, 섹터 순비중, 보유종목 수, gross."""
    w = w.reindex(g.index).fillna(0.0)
    e = {f: float(w @ g[f]) for f in FACTORS}
    e["COMPOSITE"] = float(w @ composite(g))
    e["SIZE"] = float(w @ g["SIZE"])
    e["BETA"] = float(w @ g["BETA"])
    sec = w.groupby(g["SECTOR"]).sum()
    e["SECTOR_ABS"] = float(sec.abs().sum())  # Σ_k |섹터 순비중|
    e["NET"] = float(w.sum())
    e["GROSS"] = float(w.abs().sum())
    e["N_HOLD"] = int((w.abs() > 1e-6).sum())
    return pd.Series(e)
