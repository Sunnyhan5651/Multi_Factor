"""Fallback 데이터 소스 (KRX Open API 키가 만료/미승인일 때만 사용).

  - 종목 리스트 : FinanceDataReader — 현재 KOSPI 상장 보통주 + 기간 중 KOSPI 상장폐지 보통주(생존편향 완화)
  - 일별 시세   : 네이버 차트 API (siseJson, 수정주가, 기간 지정 가능)

KRX Open API 와 동일한 패널 스키마(ret, close, mktcap, trdval, names)를 반환한다.
한계 (KRX API 대비)
  - 시가총액 = 수정종가 × 현재(또는 상장폐지 시점) 상장주식수 → 유상증자/자사주소각 등 미반영 근사치
  - 거래대금 = 종가 × 거래량 근사, 수익률 = 수정종가 변화율 (배당 미포함, KRX FLUC_RT 와 동일 기준)
  - 과거 KOSDAQ→KOSPI 이전상장 종목은 이전상장 전 기간도 포함됨
"""
from __future__ import annotations

import ast
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd
import requests

from .config import DATA_DIR

NAVER_CHART = "https://api.finance.naver.com/siseJson.naver"


def _listing(start: str) -> pd.DataFrame:
    import FinanceDataReader as fdr
    cur = fdr.StockListing("KOSPI")[["Code", "Name", "Stocks"]]
    cur.columns = ["code", "name", "shares"]
    dl = fdr.StockListing("KRX-DELISTING")
    dl["DelistingDate"] = pd.to_datetime(dl["DelistingDate"])
    dl = dl[(dl["Market"] == "KOSPI") & (dl["SecuGroup"] == "주권") & (dl["DelistingDate"] >= start)]
    dl = dl[["Symbol", "Name", "ListingShares"]]
    dl.columns = ["code", "name", "shares"]
    out = pd.concat([cur, dl[~dl["code"].isin(cur["code"])]], ignore_index=True)
    out = out[out["code"].str.fullmatch(r"\d{5}0")]  # 보통주
    return out.drop_duplicates("code").reset_index(drop=True)


def _naver_daily(code: str, start: str, end: str) -> pd.DataFrame:
    params = {"symbol": code, "requestType": 1, "timeframe": "day",
              "startTime": pd.Timestamp(start).strftime("%Y%m%d"),
              "endTime": pd.Timestamp(end).strftime("%Y%m%d")}
    r = requests.get(NAVER_CHART, params=params, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    r.raise_for_status()
    rows = ast.literal_eval(r.text.strip())
    if len(rows) <= 1:
        return pd.DataFrame()
    df = pd.DataFrame(rows[1:], columns=["date", "open", "high", "low", "close", "volume", "foreign"])
    df["date"] = pd.to_datetime(df["date"].astype(str).str.strip())
    return df.set_index("date")[["close", "volume"]].astype(float)


def _one(code: str, start: str, end: str):
    for i in range(3):
        try:
            return code, _naver_daily(code, start, end)
        except Exception:
            time.sleep(1 + i)
    return code, None


def load_fallback(start: str, end: str, workers: int = 8) -> dict:
    cache = DATA_DIR / "naver_raw"
    cache.mkdir(parents=True, exist_ok=True)
    lst = _listing(start)
    todo = [c for c in lst["code"] if not (cache / f"{c}.parquet").exists()]
    print(f"[fallback] 종목 {len(lst)}개 중 {len(todo)}개 수집")
    with ThreadPoolExecutor(workers) as ex:
        futs = [ex.submit(_one, c, start, end) for c in todo]
        for i, f in enumerate(as_completed(futs), 1):
            code, d = f.result()
            if d is not None:
                d.to_parquet(cache / f"{code}.parquet")
            if i % 100 == 0:
                print(f"  {i}/{len(todo)}", flush=True)

    close, vol = {}, {}
    for c in lst["code"]:
        p = cache / f"{c}.parquet"
        if p.exists():
            d = pd.read_parquet(p)
            if len(d):
                close[c], vol[c] = d["close"], d["volume"]
    close = pd.DataFrame(close).sort_index()
    vol = pd.DataFrame(vol).reindex(close.index)
    cal = close.index[close.notna().sum(axis=1) >= 100]  # 거래일 달력
    close, vol = close.loc[cal], vol.loc[cal]
    close = close.where(close > 0)
    ret = close.pct_change(fill_method=None)
    shares = lst.set_index("code")["shares"].astype(float).reindex(close.columns)
    names = lst.set_index("code")[["name"]]
    return {"ret": ret, "close": close, "mktcap": close * shares, "trdval": close * vol,
            "names": names}
