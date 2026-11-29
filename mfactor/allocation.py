"""실습2: 팩터 배분 (Static / Factor Momentum / Factor Momentum + Factor Risk).

배분 대상: 실습1의 순수 팩터 포트폴리오(pure factor sleeves)
  — 각 슬리브는 해당 팩터 노출 1, 다른 팩터·Size·Beta·Sector 노출 0, gross 200%.
  Static EW 배분은 실습1의 Exposure-Targeted Multi-Factor 포트폴리오와 같은 구조다.

모든 배분 가중치는 t 시점까지 실현된 슬리브 수익률만 사용한다 (look-ahead 없음).
"""
from __future__ import annotations

from typing import Dict, Optional

import numpy as np
import pandas as pd


# ── 시그널 / 위험모형 ────────────────────────────────────────────────────

def trailing_return(R: pd.DataFrame, t_pos: int, L: int) -> pd.Series:
    """t_pos 까지(포함) 실현된 L개월 누적 수익률. R.iloc[i] 는 i번째 리밸런싱 후 1개월 수익률이므로
    t 시점에 알 수 있는 것은 R.iloc[:t_pos] (t 이전 리밸런싱들의 실현수익률)이다."""
    block = R.iloc[max(0, t_pos - L):t_pos]
    return (1 + block).prod() - 1


def factor_cov(R: pd.DataFrame, t_pos: int, window: int = 60, halflife: int = 24,
               shrink: float = 0.3, min_obs: int = 24) -> Optional[pd.DataFrame]:
    """EWMA 공분산 + 대각행렬 쪽 shrinkage (상관계수 shrink)."""
    block = R.iloc[max(0, t_pos - window):t_pos]
    if len(block) < min_obs:
        return None
    w = 0.5 ** (np.arange(len(block))[::-1] / halflife)
    w = w / w.sum()
    X = block.values - (w[:, None] * block.values).sum(0)
    S = (X * w[:, None]).T @ X
    sd = np.sqrt(np.diag(S))
    C = S / np.outer(sd, sd)
    C = (1 - shrink) * C + shrink * np.eye(len(sd))
    return pd.DataFrame(C * np.outer(sd, sd), index=R.columns, columns=R.columns)


def risk_budget(cov: np.ndarray, b: np.ndarray, iters: int = 500) -> np.ndarray:
    """Risk budgeting (Spinu 2013 형태의 고정점 반복): w_i (Σw)_i / w'Σw = b_i."""
    b = b / b.sum()
    w = b / np.sqrt(np.diag(cov))
    w = w / w.sum()
    for _ in range(iters):
        mrc = cov @ w
        w_new = np.sqrt(b * (w @ mrc) / np.maximum(mrc, 1e-12) * w)  # 곱셈형 갱신
        w_new = w_new / w_new.sum()
        if np.max(np.abs(w_new - w)) < 1e-10:
            break
        w = w_new
    return w


# ── 배분 모델 ────────────────────────────────────────────────────────────

def static_ew(R: pd.DataFrame, t_pos: int, **_) -> pd.Series:
    return pd.Series(1 / R.shape[1], index=R.columns)


def factor_momentum(R: pd.DataFrame, t_pos: int, L: int = 12, **_) -> pd.Series:
    """Time-series Factor Momentum (Gupta & Kelly 2019, long-only 변형).

    과거 L개월 수익률 > 0 인 팩터만 동일비중 보유, 하나도 없으면 현금(0).
    """
    tr = trailing_return(R, t_pos, L)
    on = (tr > 0).astype(float)
    if t_pos < L:          # 시그널 lookback 이전에는 정적 배분
        return static_ew(R, t_pos)
    return on / on.sum() if on.sum() > 0 else on * 0.0


def fm_risk(R: pd.DataFrame, t_pos: int, L: int = 12, vol_target: float = 0.10,
            max_lev: float = 2.0, cov_kw: Optional[dict] = None, **_) -> pd.Series:
    """Factor Momentum + Factor Risk.

    1) 모멘텀 ON 팩터 집합에 대해 팩터 공분산 기반 risk parity(ERC) 비중
       — 상관 높은 팩터(LOWVOL·LOWTURN)를 중복 계상하지 않고 위험을 균등 배분
    2) 사전 포트폴리오 변동성을 vol_target 으로 맞추는 레버리지 (상한 max_lev)
    """
    base = factor_momentum(R, t_pos, L)
    cov = factor_cov(R, t_pos, **(cov_kw or {}))
    if cov is None or base.sum() == 0:
        return base * 0.0 if cov is None else base
    on = base.index[base > 0]
    w = pd.Series(0.0, index=R.columns)
    w[on] = risk_budget(cov.loc[on, on].values, np.ones(len(on)))
    vol = np.sqrt(w.values @ cov.values @ w.values * 12)
    lev = min(max_lev, vol_target / vol) if vol > 0 else 0.0
    return w * lev


def static_risk(R: pd.DataFrame, t_pos: int, vol_target: float = 0.10, max_lev: float = 2.0,
                cov_kw: Optional[dict] = None, **_) -> pd.Series:
    """(Ablation) Static + Factor Risk: 모멘텀 없이 전체 팩터 ERC + 변동성 타겟."""
    cov = factor_cov(R, t_pos, **(cov_kw or {}))
    if cov is None:
        return static_ew(R, t_pos) * 0.0
    w = pd.Series(risk_budget(cov.values, np.ones(R.shape[1])), index=R.columns)
    vol = np.sqrt(w.values @ cov.values @ w.values * 12)
    return w * min(max_lev, vol_target / vol)


MODELS = {"Static_EW": static_ew, "FactorMomentum": factor_momentum,
          "FM+FactorRisk": fm_risk, "Static+FactorRisk(ablation)": static_risk}


# ── 백테스트 ─────────────────────────────────────────────────────────────

def backtest_allocation(R: pd.DataFrame, sleeve_w: Dict[pd.Timestamp, pd.DataFrame],
                        fwd: Dict[pd.Timestamp, pd.Series], model, cost_bps: float = 30.0,
                        start: Optional[str] = None, tau: float = 1.0, **kw) -> dict:
    """R: (date × factor) 슬리브 월수익률 (date = 리밸런싱일, 값 = 다음 1개월 수익률)
    sleeve_w[d]: (ticker × factor) 슬리브 종목비중, fwd[d]: 종목 다음달 수익률.

    종목 단위 순비중 = Σ_f ω_f · w_f 로 합산해 실제 회전율/거래비용을 계산한다.
    tau < 1 이면 종목 단위 목표비중 쪽으로 tau 만큼만 이동 (실습1 과 동일한 회전율 통제).
    """
    from .portfolio import partial_rebalance
    dates = R.index
    omega, rets, tos = {}, {}, {}
    prev = pd.Series(dtype=float)
    for i, d in enumerate(dates):
        if start is not None and d < pd.Timestamp(start):
            continue
        om = model(R, i, **kw).reindex(R.columns).fillna(0.0)
        omega[d] = om
        w = partial_rebalance(sleeve_w[d].reindex(columns=R.columns).fillna(0.0) @ om, prev, tau)
        rets[d] = float((w * fwd[d].reindex(w.index).fillna(0.0)).sum())
        idx = w.index.union(prev.index)
        tos[d] = float((w.reindex(idx, fill_value=0) - prev.reindex(idx, fill_value=0)).abs().sum())
        prev = w
    r, to = pd.Series(rets), pd.Series(tos)
    return {"ret": r, "net": r - to * cost_bps / 1e4, "turnover": to, "omega": pd.DataFrame(omega).T}
