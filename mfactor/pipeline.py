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
