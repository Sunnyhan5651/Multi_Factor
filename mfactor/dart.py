"""DART 재무 데이터 고속 수집 (다중회사 주요계정 API).

  - API: opendart.fss.or.kr /api/fnlttMultiAcnt.json — 1회 호출로 최대 100개 회사의 주요계정
  - 사업보고서(연간, reprt_code=11011)만 사용 → KOSPI 약 900개 기업 × 11년 ≈ 110회 호출 (수 분)
  - 연결(CFS) 우선, 없으면 별도(OFS)
  - Point-in-time: 접수번호(rcept_no) 앞 8자리 = 실제 공시일 → 그 다음 월말 리밸런싱부터 사용
    (정정공시는 정정일 기준이 되어 보수적으로 늦게 반영됨 → look-ahead 없음)

사용 계정: 자산총계, 부채총계, 자본총계, 매출액, 영업이익, 당기순이익
"""
from __future__ import annotations

import io
import time
import xml.etree.ElementTree as ET
import zipfile

import pandas as pd
import requests

from .config import DATA_DIR, load_key

BASE = "https://opendart.fss.or.kr/api"
ACCOUNTS = {"자산총계": "AT", "부채총계": "LT", "자본총계": "BE", "매출액": "SALE",
            "영업이익": "OP", "당기순이익(손실)": "NI", "당기순이익": "NI"}


def corp_codes(key: str) -> pd.DataFrame:
    """DART 고유번호 ↔ 종목코드."""
    r = requests.get(f"{BASE}/corpCode.xml", params={"crtfc_key": key}, timeout=60)
    z = zipfile.ZipFile(io.BytesIO(r.content))
    root = ET.fromstring(z.read(z.namelist()[0]))
    rows = [(e.findtext("corp_code"), (e.findtext("stock_code") or "").strip()) for e in root.iter("list")]
    df = pd.DataFrame(rows, columns=["corp_code", "stock_code"])
    return df[df["stock_code"].str.fullmatch(r"\d{6}")].drop_duplicates("stock_code")


def _num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s.astype(str).str.replace(",", "").str.strip(), errors="coerce")


def fetch_annual(tickers, years, key: str = None) -> pd.DataFrame:
    """종목 리스트의 연간 주요계정 (long → wide). 반환: [ticker, fy, avail_date, AT, LT, BE, SALE, OP, NI, *_prev]"""
    key = key or load_key("DART_API_KEY")
    if not key:
        raise RuntimeError("DART_API_KEY 가 없습니다 (config.json 또는 환경변수).")
    cc = corp_codes(key)
    cc = cc[cc["stock_code"].isin(set(tickers))]
    codes = cc["corp_code"].tolist()
    print(f"[DART] 대상 {len(tickers)}종목 중 DART 고유번호 매칭 {len(codes)}개, {len(years)}개 연도")
    rows = []
    for y in years:
        for i in range(0, len(codes), 100):
            params = {"crtfc_key": key, "corp_code": ",".join(codes[i:i + 100]),
                      "bsns_year": str(y), "reprt_code": "11011"}
            for t in range(3):
                try:
                    j = requests.get(f"{BASE}/fnlttMultiAcnt.json", params=params, timeout=30).json()
                    break
                except Exception:
                    time.sleep(2 * (t + 1))
            else:
                raise RuntimeError(f"DART 호출 실패: {y}")
            if j.get("status") == "000":
                rows += j["list"]
            elif j.get("status") not in ("013",):  # 013 = 데이터 없음
                raise RuntimeError(f"DART 오류 {j.get('status')}: {j.get('message')}")
            time.sleep(0.2)
        print(f"  FY{y} 완료 (누적 {len(rows)}행)", flush=True)

    raw = pd.DataFrame(rows)
    raw = raw[raw["account_nm"].isin(ACCOUNTS)].copy()
    raw["item"] = raw["account_nm"].map(ACCOUNTS)
    raw["cur"], raw["prev"] = _num(raw["thstrm_amount"]), _num(raw["frmtrm_amount"])
    # 연결 우선: 회사·연도별로 CFS 가 있으면 CFS 만 사용
    has_cfs = raw.groupby(["stock_code", "bsns_year"])["fs_div"].transform(lambda s: (s == "CFS").any())
    raw = raw[(raw["fs_div"] == "CFS") | ~has_cfs]
    raw = raw.drop_duplicates(["stock_code", "bsns_year", "item"])
    cur = raw.pivot_table(index=["stock_code", "bsns_year"], columns="item", values="cur")
    prev = raw.pivot_table(index=["stock_code", "bsns_year"], columns="item", values="prev").add_suffix("_prev")
    rcept = raw.groupby(["stock_code", "bsns_year"])["rcept_no"].max()
    out = cur.join(prev).join(rcept).reset_index()
    out["avail_date"] = pd.to_datetime(out["rcept_no"].str[:8])
    out = out.rename(columns={"stock_code": "ticker", "bsns_year": "fy"}).drop(columns="rcept_no")
    out["fy"] = out["fy"].astype(int)
    return out


def load_fundamentals(tickers=None, years=range(2015, 2026), refresh: bool = False) -> pd.DataFrame:
    path = DATA_DIR / "dart_annual.parquet"
    if path.exists() and not refresh:
        return pd.read_parquet(path)
    df = fetch_annual(tickers, list(years))
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path)
    print(f"[DART] {len(df)}개 회사-연도 저장 → {path}")
    return df
