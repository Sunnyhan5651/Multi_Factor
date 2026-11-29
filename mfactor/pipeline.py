"""공통 파이프라인: 가격 패널 + DART 재무 → 월말 팩터 패널 (캐시)."""
from __future__ import annotations

import pandas as pd

from . import dart, data, factors
from .config import DATA_DIR, Params
from .sectors import load_sectors


def monthly_panel(p: Params, refresh: bool = False):
    """(date, ticker) × [특성 z, 테마 점수, SIZE, BETA, CAP, SECTOR, FWD_RET], 데이터 소스명."""
    P = data.load_panels()
    path = DATA_DIR / "panel_monthly.parquet"
    deps = [data.PANEL_DIR / "ret.parquet", DATA_DIR / "dart_annual.parquet"]
    if path.exists() and not refresh and all(path.stat().st_mtime > d.stat().st_mtime for d in deps):
        return pd.read_parquet(path), P["source"]
    dates = data.month_ends(P["ret"].index, p.bt_start, p.bt_end)
    fwd = data.forward_returns(P["ret"], dates)
    mask = data.universe(P, dates, p)
    pc = factors.price_chars(P, dates)
    ac = factors.acct_chars(dart.load_fundamentals(), dates, P["mktcap"])
    panel = factors.build_panel(pc, ac, mask, load_sectors(), fwd, p)
    panel.to_parquet(path)
    return panel, P["source"]


def market_and_smb(panel: pd.DataFrame) -> pd.DataFrame:
    """사후 노출 회귀용: MKT = 유니버스 시총가중, SMB = 시총 하위 30% − 상위 30% (동일가중)."""
    rows = {}
    for d, g in panel.groupby(level="date"):
        g = g.droplevel("date")
        w = g["CAP"] / g["CAP"].sum()
        q = g["CAP"].rank(pct=True)
        rows[d] = {"MKT": float((w * g["FWD_RET"]).sum()),
                   "SMB": float(g.loc[q <= 0.3, "FWD_RET"].mean() - g.loc[q >= 0.7, "FWD_RET"].mean())}
    return pd.DataFrame(rows).T


def pure_themes(panel: pd.DataFrame, p: Params):
    """순수 테마 포트폴리오(테마 노출 1, 나머지 테마·Size·Beta·Sector 0)의 월수익률과 종목비중."""
    from . import portfolio as pf
    runs = {t: pf.run(panel, pf.pure_theme(t), p.cost_bps) for t in factors.FACTORS}
    R = pd.DataFrame({t: runs[t]["ret"] for t in factors.FACTORS})
    W = {d: pd.DataFrame({t: runs[t]["weights"][d] for t in factors.FACTORS}).fillna(0.0) for d in R.index}
    return R, W


def in_sample(x, p: Params, start=None):
    x = x[x.index <= p.is_end]
    return x if start is None else x[x.index >= start]


def out_of_sample(x, p: Params):
    return x[x.index >= p.oos_start]


def estimate_theme_weights(R: pd.DataFrame, p: Params, method: str = "inv_vol") -> pd.Series:
    """IS 수익률만으로 테마 가중치 추정.

    inv_vol : 변동성 역수 (채택) — 변동성은 평균수익률보다 훨씬 정확히 추정되므로 짧은 IS 에서도 안정적.
              순수 테마끼리 상관이 ~0 이라 각 테마의 위험 기여를 거의 같게 만든다.
    sharpe  : IS Sharpe 비례 (음수는 0) — 비교용. 평균수익률 추정오차를 그대로 비중에 반영.
    equal   : 동일가중 — 비교용 (추정 없음).
    """
    x = in_sample(R, p)
    if method == "inv_vol":
        w = 1 / x.std()
    elif method == "sharpe":
        w = (x.mean() / x.std()).clip(lower=0)
    else:
        w = pd.Series(1.0, index=R.columns)
    return w / w.sum()
