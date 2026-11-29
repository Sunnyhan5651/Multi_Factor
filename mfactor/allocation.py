"""실습2: 팩터(테마) 배분 — 단순하고 직관적인 3가지 규칙.

배분 대상: 실습1의 순수 테마 포트폴리오 5개 (해당 테마 노출 1, 나머지 테마·Size·Beta·Sector 0).
파라미터는 모두 문헌값으로 사전 고정 (튜닝 없음). 배분에는 t 이전에 실현된 수익률만 사용.

  Static           : 5개 테마 1/5 동일비중
  Factor Momentum  : 과거 12개월 수익률 > 0 인 테마만 동일비중 (Gupta & Kelly 2019; Ehsani & Linnainmaa 2022)
                     하나도 없으면 현금
  FM + Factor Risk : 모멘텀 ON 테마를 '변동성 역수'로 가중 (위험 큰 팩터는 적게)
                     + 포트폴리오 전체 변동성을 목표치에 맞추도록 레버리지 조정 (상한 2배)
"""
from __future__ import annotations

from typing import Dict, Optional

import numpy as np
import pandas as pd

LOOKBACK = 12        # 팩터 모멘텀 lookback (개월)
RISK_WINDOW = 36     # 변동성·공분산 추정 창 (개월)
MIN_OBS = 12
MAX_LEV = 2.0


def _past(R: pd.DataFrame, t: int, n: int) -> pd.DataFrame:
    """t 번째 리밸런싱 시점에 알 수 있는 직전 n개월 수익률 (R.iloc[i] = i 시점 포지션의 다음달 수익률)."""
    return R.iloc[max(0, t - n):t]


def static_ew(R, t, **_):
    return pd.Series(1 / R.shape[1], index=R.columns)


def factor_momentum(R, t, **_):
    past = _past(R, t, LOOKBACK)
    if len(past) < LOOKBACK:
        return static_ew(R, t)
    on = ((1 + past).prod() - 1 > 0).astype(float)
    return on / on.sum() if on.sum() > 0 else on * 0.0


def fm_risk(R, t, vol_target: float = 0.10, **_):
    on = factor_momentum(R, t) > 0
    hist = _past(R, t, RISK_WINDOW)
    if on.sum() == 0 or len(hist) < MIN_OBS:
        return factor_momentum(R, t)
    w = pd.Series(0.0, index=R.columns)
    w[on] = 1 / hist.loc[:, on].std()
    w /= w.sum()
    port_vol = np.sqrt(w @ hist.cov() @ w * 12)
    return w * min(MAX_LEV, vol_target / port_vol)


MODELS = {"Static": static_ew, "FactorMomentum": factor_momentum, "FM+FactorRisk": fm_risk}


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
