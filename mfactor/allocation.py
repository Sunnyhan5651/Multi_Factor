"""실습2: 테마 배분 — Static / Factor Momentum / Factor Momentum + Factor Risk.

배분 대상: 순수 테마 포트폴리오 5개 (해당 테마 노출 1, 나머지 테마·Size·Beta·Sector 0).
세 모델 모두 실습1 최종 포트폴리오의 테마 가중치(static_w, IS 추정)에서 출발한다.

  Static           : static_w 고정
  Factor Momentum  : 과거 L개월 수익률 > 0 인 테마만 static_w 비율로 보유 (하나도 없으면 현금)
  FM + Factor Risk : FM 이 켠 테마를 최근 window개월 변동성 역수로 가중 (매월 재추정)
                     + 포트폴리오 변동성을 vol_target 에 맞추도록 레버리지 조정 (상한 2배)

IS 에서 정하는 파라미터: L, window, vol_target (static_w 는 실습1 에서 IS 추정)
배분에는 매 시점 이전에 실현된 수익률만 사용한다.
"""
from __future__ import annotations

from typing import Dict, Optional

import numpy as np
import pandas as pd

MAX_LEV = 2.0
MIN_OBS = 12


def _past(R: pd.DataFrame, t: int, n: int) -> pd.DataFrame:
    """t 번째 리밸런싱 시점에 알 수 있는 직전 n개월 수익률 (R.iloc[i] = i 시점 포지션의 다음달 수익률)."""
    return R.iloc[max(0, t - n):t]


def static(R, t, static_w, **_):
    return static_w.reindex(R.columns).fillna(0.0)


def factor_momentum(R, t, static_w, L=12, **_):
    base = static(R, t, static_w)
    past = _past(R, t, L)
    if len(past) < L:
        return base
    on = ((1 + past).prod() - 1 > 0).astype(float)
    w = base * on
    return w / w.sum() if w.sum() > 0 else w


def fm_risk(R, t, static_w, L=12, window=36, vol_target=0.05, **_):
    on = factor_momentum(R, t, static_w, L) > 0
    hist = _past(R, t, window)
    if on.sum() == 0 or len(hist) < MIN_OBS:
        return factor_momentum(R, t, static_w, L)
    w = pd.Series(0.0, index=R.columns)
    w[on] = 1 / hist.loc[:, on].std()
    w /= w.sum()
    port_vol = np.sqrt(w @ hist.cov() @ w * 12)
    return w * min(MAX_LEV, vol_target / port_vol)


MODELS = {"Static": static, "FactorMomentum": factor_momentum, "FM+FactorRisk": fm_risk}


def backtest_allocation(R: pd.DataFrame, sleeve_w: Dict[pd.Timestamp, pd.DataFrame],
                        fwd: Dict[pd.Timestamp, pd.Series], model, cost_bps: float = 30.0,
                        start: Optional[str] = None, **kw) -> dict:
    """종목 단위 비중 = Σ_f ω_f · w_f 로 합산해 실제 회전율·거래비용을 계산."""
    omega, rets, tos = {}, {}, {}
    prev = pd.Series(dtype=float)
    for t, d in enumerate(R.index):
        if start is not None and d < pd.Timestamp(start):
            continue
        om = model(R, t, **kw).reindex(R.columns).fillna(0.0)
        w = sleeve_w[d].reindex(columns=R.columns).fillna(0.0) @ om
        omega[d] = om
        rets[d] = float((w * fwd[d].reindex(w.index).fillna(0.0)).sum())
        idx = w.index.union(prev.index)
        tos[d] = float((w.reindex(idx, fill_value=0) - prev.reindex(idx, fill_value=0)).abs().sum())
        prev = w
    r, to = pd.Series(rets), pd.Series(tos)
    return {"ret": r, "net": r - to * cost_bps / 1e4, "turnover": to, "omega": pd.DataFrame(omega).T}
