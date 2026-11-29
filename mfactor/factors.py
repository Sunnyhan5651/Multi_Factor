"""팩터 시그널 및 통제변수(Size, Beta, Sector) 계산.

팩터 (모두 '높을수록 매수'가 되도록 부호 정렬, Fama-French 3/5 팩터와 다른 구성)
  MOM     : 12-1 모멘텀 — t-252 ~ t-21 누적 로그수익률
  LOWVOL  : 저(고유)변동성 — 최근 126일 시장모형 잔차 표준편차의 음수
  STR     : 단기 반전 — 최근 21일 누적 로그수익률의 음수
  LOWTURN : 저회전율(유동성 프리미엄) — 최근 63일 평균 (거래대금/시가총액) 로그값의 음수
통제변수
  SIZE    : log(시가총액)
  BETA    : 252일 시장 베타 (Vasicek 근사 수축: 0.67·β + 0.33)
  SECTOR  : 11개 대분류 (sectors.py)
보조
  IVAR    : 월간 고유분산 추정치 (최적화의 위험 가중치)
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import Params

FACTORS = ["MOM", "LOWVOL", "STR", "LOWTURN"]
CONTROLS = ["SIZE", "BETA"]


def market_return(ret: pd.DataFrame, cap: pd.DataFrame) -> pd.Series:
    """전일 시가총액 가중 시장수익률."""
    w = cap.shift(1).where(ret.notna())
    return (w * ret).sum(axis=1) / w.sum(axis=1)


def _beta_ivol(r: np.ndarray, m: np.ndarray, min_obs: int):
    """r: (T×N) 수익률 블록, m: (T,) 시장. 결측 허용 컬럼별 OLS."""
    valid = ~np.isnan(r)
    n = valid.sum(0).astype(float)
    mm = np.where(valid, m[:, None], 0.0)
    rr = np.where(valid, r, 0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        mr, mmn = rr.sum(0) / n, mm.sum(0) / n
        cov = (rr * mm).sum(0) / n - mr * mmn
        var_m = (mm ** 2).sum(0) / n - mmn ** 2
        var_r = (rr ** 2).sum(0) / n - mr ** 2
        beta = cov / var_m
        resid_var = np.maximum(var_r - beta ** 2 * var_m, 0.0)
    beta[n < min_obs] = np.nan
    resid_var[n < min_obs] = np.nan
    return beta, resid_var


def raw_signals(panels: dict, dates: pd.DatetimeIndex, p: Params) -> pd.DataFrame:
    """월말 시점별 원시 시그널 (long format: index=(date, ticker))."""
    ret, cap, val = panels["ret"], panels["mktcap"], panels["trdval"]
    lr = np.log1p(ret.clip(lower=-0.99))
    lr0 = lr.fillna(0.0)
    n_obs = lr.notna().astype(float)

    mom = lr0.rolling(p.mom_long - p.mom_skip).sum().shift(p.mom_skip)
    mom_n = n_obs.rolling(p.mom_long - p.mom_skip).sum().shift(p.mom_skip)
    mom = mom.where(mom_n >= 0.75 * (p.mom_long - p.mom_skip))
    strev = -lr0.rolling(p.str_window).sum().where(n_obs.rolling(p.str_window).sum() >= 15)
    turn = (val / cap).replace([np.inf, -np.inf], np.nan)
    lowturn = -np.log(turn.rolling(p.turn_window, min_periods=40).mean().replace(0, np.nan))

    mkt = market_return(ret, cap)
    R, M = ret.values, mkt.values
    pos = ret.index.get_indexer(dates)
    rows = []
    for d, i in zip(dates, pos):
        b, _ = _beta_ivol(R[i - p.beta_window + 1:i + 1], M[i - p.beta_window + 1:i + 1], 150)
        _, rv = _beta_ivol(R[i - p.ivol_window + 1:i + 1], M[i - p.ivol_window + 1:i + 1], 80)
        df = pd.DataFrame({
            "MOM": mom.iloc[i].values,
            "LOWVOL": -np.sqrt(rv * 252),
            "STR": strev.iloc[i].values,
            "LOWTURN": lowturn.iloc[i].values,
            "SIZE": np.log(cap.iloc[i].values.astype(float)),
            "BETA": 0.67 * b + 0.33,
            "IVAR": rv * 21,                       # 월간 고유분산
        }, index=ret.columns)
        df["date"] = d
        rows.append(df)
    out = pd.concat(rows)
    out.index.name = "ticker"
    return out.reset_index().set_index(["date", "ticker"]).sort_index()


def _winsor_z(x: pd.Series, q: float) -> pd.Series:
    lo, hi = x.quantile(q), x.quantile(1 - q)
    x = x.clip(lo, hi)
    return (x - x.mean()) / x.std()


def standardize(raw: pd.DataFrame, mask: pd.DataFrame, sectors: pd.Series, p: Params,
                fwd: pd.DataFrame) -> pd.DataFrame:
    """유니버스 내 winsorize + z-score. 결측 시그널 종목은 해당 월 제외.

    반환 컬럼: MOM, LOWVOL, STR, LOWTURN (z), SIZE (z), BETA (원값), IVAR, CAP(원 시총), SECTOR, FWD_RET
    """
    out = []
    for d, g in raw.groupby(level="date"):
        g = g.droplevel("date")
        inu = mask.loc[d]
        g = g.loc[g.index.intersection(inu[inu].index)]
        g = g.dropna(subset=FACTORS + CONTROLS + ["IVAR"])
        if d not in fwd.index or len(g) < 50:
            continue
        z = pd.DataFrame({f: _winsor_z(g[f], p.winsor) for f in FACTORS + ["SIZE"]})
        z["BETA"] = g["BETA"].clip(g["BETA"].quantile(p.winsor), g["BETA"].quantile(1 - p.winsor))
        iv = g["IVAR"]
        z["IVAR"] = iv.clip(iv.quantile(0.05), iv.quantile(0.99))
        z["CAP"] = np.exp(g["SIZE"])
        z["SECTOR"] = sectors.reindex(z.index).fillna("OTHER").values
        z["FWD_RET"] = fwd.loc[d].reindex(z.index).fillna(0.0)
        z["date"] = d
        out.append(z)
    df = pd.concat(out)
    df.index.name = "ticker"
    return df.reset_index().set_index(["date", "ticker"]).sort_index()


def sector_neutral_z(x: pd.Series, sector: pd.Series) -> pd.Series:
    """섹터 내 demean 후 재표준화."""
    y = x - x.groupby(sector).transform("mean")
    return y / y.std()
