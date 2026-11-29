"""성과 지표."""
from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd


def mdd(r: pd.Series) -> float:
    w = (1 + r).cumprod()
    return float((w / w.cummax() - 1).min())


def perf(r: pd.Series, turnover: Optional[pd.Series] = None) -> pd.Series:
    r = r.dropna()
    n = len(r)
    mu, sd = r.mean() * 12, r.std() * np.sqrt(12)
    out = {
        "AnnRet": mu,
        "AnnVol": sd,
        "Sharpe": mu / sd if sd > 0 else np.nan,
        "t-stat": r.mean() / r.std() * np.sqrt(n) if r.std() > 0 else np.nan,
        "MDD": mdd(r),
        "HitRate": (r > 0).mean(),
        "Months": n,
    }
    if turnover is not None:
        out["Turnover(mo)"] = turnover.reindex(r.index).iloc[1:].mean()
    return pd.Series(out)


def table(d: dict, turnovers: Optional[dict] = None) -> pd.DataFrame:
    return pd.DataFrame({k: perf(v, None if turnovers is None else turnovers.get(k)) for k, v in d.items()}).T


def ols(y: pd.Series, X: pd.DataFrame) -> pd.DataFrame:
    """간단 OLS (상수 포함): 계수, t-stat."""
    df = pd.concat([y.rename("y"), X], axis=1).dropna()
    Y = df["y"].values
    Xm = np.column_stack([np.ones(len(df)), df[X.columns].values])
    beta, *_ = np.linalg.lstsq(Xm, Y, rcond=None)
    resid = Y - Xm @ beta
    s2 = resid @ resid / (len(Y) - Xm.shape[1])
    se = np.sqrt(np.diag(s2 * np.linalg.inv(Xm.T @ Xm)))
    names = ["alpha"] + list(X.columns)
    return pd.DataFrame({"coef": beta, "t": beta / se}, index=names)


def fmt_table(df: pd.DataFrame) -> pd.DataFrame:
    """README 용 포맷."""
    out = df.copy()
    for c in out.columns:
        if c in ("AnnRet", "AnnVol", "MDD", "HitRate"):
            out[c] = out[c].map(lambda x: f"{x:.1%}")
        elif c in ("Sharpe", "t-stat", "Turnover(mo)"):
            out[c] = out[c].map(lambda x: f"{x:.2f}")
        elif c == "Months":
            out[c] = out[c].astype(int)
    return out
