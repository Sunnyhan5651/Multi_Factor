"""JKP (Jensen, Kelly & Pedersen 2023) 테마 기반 팩터.

JKP 는 153개 특성을 13개 테마로 묶는다. 여기서는 국내 데이터(KRX 가격 + DART 주요계정)로
만들 수 있는 대표 테마 5개 × 특성 2~3개를 사용한다. 특성 이름은 JKP 표기를 따른다.

  테마        특성 (부호: + 높을수록 매수 / − 낮을수록 매수)
  VALUE       be_me(+)  ni_me(+)  sale_me(+)          장부가/시총, 이익/시총, 매출/시총
  PROFIT      ope_be(+) ni_be(+)  op_at(+)            영업이익/자본, ROE, 영업이익/자산
  INVEST      at_gr1(−) be_gr1(−)                     총자산 증가율, 자본 증가율 (보수적 투자)
  MOMENTUM    ret_12_1(+) ret_6_1(+)                  12-1, 6-1 개월 수익률
  LOWRISK     ivol_capm_252d(−) rvol_21d(−)           CAPM 잔차 변동성, 최근 1개월 변동성

통제변수: SIZE(log 시총), BETA(252일 시장베타), SECTOR(11개 대분류)
재무 데이터 사용 시점: FY t 사업보고서 → t+1년 4월 말 리밸런싱부터 (법정 제출기한 90일 + 여유)
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import Params

THEMES = {
    "VALUE": [("be_me", 1), ("ni_me", 1), ("sale_me", 1)],
    "PROFIT": [("ope_be", 1), ("ni_be", 1), ("op_at", 1)],
    "INVEST": [("at_gr1", -1), ("be_gr1", -1)],
    "MOMENTUM": [("ret_12_1", 1), ("ret_6_1", 1)],
    "LOWRISK": [("ivol_capm_252d", -1), ("rvol_21d", -1)],
}
FACTORS = list(THEMES)                                   # 테마 = 실습에서의 '팩터'
CHARS = [c for v in THEMES.values() for c, _ in v]


def market_return(ret: pd.DataFrame, cap: pd.DataFrame) -> pd.Series:
    """전일 시가총액 가중 시장수익률."""
    w = cap.shift(1).where(ret.notna())
    return (w * ret).sum(axis=1) / w.sum(axis=1)


def _beta_ivol(r: np.ndarray, m: np.ndarray, min_obs: int):
    """결측 허용 컬럼별 시장모형 OLS → (beta, 잔차분산)."""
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
        resid = np.maximum(var_r - beta ** 2 * var_m, 0.0)
    beta[n < min_obs], resid[n < min_obs] = np.nan, np.nan
    return beta, resid


def price_chars(panels: dict, dates: pd.DatetimeIndex) -> pd.DataFrame:
    """가격 기반 특성 (long format: index=(date, ticker))."""
    ret, cap = panels["ret"], panels["mktcap"]
    lr = np.log1p(ret.clip(lower=-0.99)).fillna(0.0)
    nobs = ret.notna().astype(float)
    cum = lr.cumsum()

    def window_ret(a, b):   # t-a ~ t-b 영업일 누적수익률
        r = (cum.shift(b) - cum.shift(a))
        return r.where(nobs.rolling(a - b).sum().shift(b) >= 0.75 * (a - b))

    r12_1, r6_1 = window_ret(252, 21), window_ret(126, 21)
    rvol = ret.rolling(21, min_periods=15).std() * np.sqrt(252)
    mkt = market_return(ret, cap).values
    R = ret.values
    rows = []
    for d, i in zip(dates, ret.index.get_indexer(dates)):
        beta, rv = _beta_ivol(R[i - 251:i + 1], mkt[i - 251:i + 1], 150)
        rows.append(pd.DataFrame({
            "date": d, "ret_12_1": r12_1.iloc[i].values, "ret_6_1": r6_1.iloc[i].values,
            "ivol_capm_252d": np.sqrt(rv * 252), "rvol_21d": rvol.iloc[i].values,
            "BETA": 0.67 * beta + 0.33, "CAP": cap.iloc[i].values}, index=ret.columns))
    out = pd.concat(rows)
    out.index.name = "ticker"
    return out.reset_index().set_index(["date", "ticker"])


def acct_chars(fund: pd.DataFrame, dates: pd.DatetimeIndex, cap: pd.DataFrame) -> pd.DataFrame:
    """재무 기반 특성. 리밸런싱일 d 에는 FY = (d.year−1 if d.month ≥ 4 else d.year−2) 사용."""
    f = fund.set_index(["fy", "ticker"])
    rows = []
    for d in dates:
        fy = d.year - 1 if d.month >= 4 else d.year - 2
        if fy not in f.index.get_level_values(0):
            continue
        x = f.loc[fy]
        me = cap.loc[d].reindex(x.index)
        be = x["BE"].where(x["BE"] > 0)
        rows.append(pd.DataFrame({
            "date": d,
            "be_me": be / me, "ni_me": x["NI"] / me, "sale_me": x["SALE"] / me,
            "ope_be": x["OP"] / be, "ni_be": x["NI"] / be, "op_at": x["OP"] / x["AT"],
            "at_gr1": x["AT"] / x["AT_prev"] - 1,
            "be_gr1": be / x["BE_prev"].where(x["BE_prev"] > 0) - 1,
        }, index=x.index))
    out = pd.concat(rows).replace([np.inf, -np.inf], np.nan)
    out.index.name = "ticker"
    return out.reset_index().set_index(["date", "ticker"])


def _wz(x: pd.Series, q: float) -> pd.Series:
    x = x.clip(x.quantile(q), x.quantile(1 - q))
    return (x - x.mean()) / x.std()


def build_panel(pc: pd.DataFrame, ac: pd.DataFrame, mask: pd.DataFrame, sectors: pd.Series,
                fwd: pd.DataFrame, p: Params) -> pd.DataFrame:
    """유니버스 내 특성 z-score(부호 정렬) → 테마 점수 = 특성 z 평균 → 재표준화.

    재무 특성이 없는 종목(예: 금융업 매출액)은 있는 특성만 평균, 테마 전체가 없으면 0(중립).
    반환 컬럼: 특성 z, 테마 점수(VALUE...LOWRISK), SIZE(z), BETA, CAP, SECTOR, FWD_RET
    """
    allc = pc.join(ac, how="left")
    out = []
    for d, g in allc.groupby(level="date"):
        if d not in fwd.index:
            continue
        g = g.droplevel("date")
        inu = mask.loc[d]
        g = g.loc[g.index.intersection(inu[inu].index)]
        g = g.dropna(subset=["ret_12_1", "ret_6_1", "ivol_capm_252d", "rvol_21d", "BETA", "CAP"])
        z = pd.DataFrame(index=g.index)
        for theme, items in THEMES.items():
            for c, sign in items:
                z[c] = sign * _wz(g[c], p.winsor) if g[c].notna().sum() > 30 else np.nan
            t = z[[c for c, _ in items]].mean(axis=1).fillna(0.0)
            z[theme] = (t - t.mean()) / t.std()
        z["SIZE"] = _wz(np.log(g["CAP"]), p.winsor)
        z["BETA"] = g["BETA"].clip(g["BETA"].quantile(p.winsor), g["BETA"].quantile(1 - p.winsor))
        z["CAP"] = g["CAP"]
        z["SECTOR"] = sectors.reindex(z.index).fillna("OTHER").values
        z["FWD_RET"] = fwd.loc[d].reindex(z.index).fillna(0.0)
        z["date"] = d
        out.append(z)
    df = pd.concat(out)
    df.index.name = "ticker"
    return df.reset_index().set_index(["date", "ticker"]).sort_index()
