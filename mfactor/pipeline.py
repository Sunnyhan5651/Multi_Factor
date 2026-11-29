"""공통 파이프라인: 일별 패널 → 월말 팩터 패널 (캐시)."""
from __future__ import annotations

import pandas as pd

from . import data, factors
from .config import DATA_DIR, Params
from .sectors import load_sectors


def monthly_panel(p: Params, refresh: bool = False):
    """(date, ticker) × [팩터 z, SIZE, BETA, SECTOR, IVAR, FWD_RET], 데이터 소스명."""
    P = data.load_panels()
    path = DATA_DIR / "panel_monthly.parquet"
    if path.exists() and not refresh and path.stat().st_mtime > (data.PANEL_DIR / "ret.parquet").stat().st_mtime:
        return pd.read_parquet(path), P["source"]
    dates = data.month_ends(P["ret"].index, p.bt_start, p.bt_end)
    fwd = data.forward_returns(P["ret"], dates)
    mask = data.universe(P, dates, p)
    raw = factors.raw_signals(P, dates, p)
    panel = factors.standardize(raw, mask, load_sectors(), p, fwd)
    panel.to_parquet(path)
    return panel, P["source"]


def market_and_smb(panel: pd.DataFrame) -> pd.DataFrame:
    """사후 노출 회귀용 벤치마크 (유니버스 내):
    MKT = 시총가중 수익률, SMB = 시총 하위 30% − 상위 30% 동일가중 수익률."""
    rows = {}
    for d, g in panel.groupby(level="date"):
        g = g.droplevel("date")
        w = g["CAP"] / g["CAP"].sum()
        q = g["CAP"].rank(pct=True)
        rows[d] = {"MKT": float((w * g["FWD_RET"]).sum()),
                   "SMB": float(g.loc[q <= 0.3, "FWD_RET"].mean() - g.loc[q >= 0.7, "FWD_RET"].mean())}
    return pd.DataFrame(rows).T
