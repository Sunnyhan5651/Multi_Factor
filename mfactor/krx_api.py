"""KRX Open API (openapi.krx.co.kr) 데이터 수집기 — 기본 데이터 소스.

사용 API (openapi.krx.co.kr 에서 각 서비스 '이용신청' 승인 필요)
  - 주식 > 유가증권 일별매매정보 : /sto/stk_bydd_trd   (basDd=YYYYMMDD, 1회 호출 = KOSPI 전종목 1일)

반환 필드(주요): BAS_DD, ISU_CD, ISU_NM, MKT_NM, SECT_TP_NM, TDD_CLSPRC, FLUC_RT,
                ACC_TRDVOL, ACC_TRDVAL, MKTCAP, LIST_SHRS

설계
  - 날짜당 1회 호출 → 일자별 원자료를 data/krx_raw/stk/YYYYMMDD.parquet 로 캐시 (중단 후 재실행 시 이어받기)
  - 휴장일은 빈 응답 → data/krx_raw/stk/_holidays.json 에 기록해 재호출 방지
  - 수익률은 FLUC_RT(기준가 대비 등락률)를 사용 → 액면분할/무상증자 등 기준가 조정이 반영된 수익률.
    (TDD_CLSPRC 는 비수정 종가이므로 수익률 계산에 쓰지 않는다)
  - 상장폐지 종목도 상장 기간 동안 일별 단면에 포함되므로 생존편향이 없다.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd
import requests

from .config import DATA_DIR, KRX_API_BASE


class KRXAuthError(RuntimeError):
    pass


NUM_COLS = ["TDD_CLSPRC", "FLUC_RT", "ACC_TRDVOL", "ACC_TRDVAL", "MKTCAP", "LIST_SHRS"]


def _get(endpoint: str, bas_dd: str, key: str, retries: int = 3) -> list:
    url = f"{KRX_API_BASE}/{endpoint}"
    for i in range(retries):
        try:
            r = requests.get(url, headers={"AUTH_KEY": key}, params={"basDd": bas_dd}, timeout=30)
        except requests.RequestException:
            time.sleep(1.5 * (i + 1))
            continue
        if r.status_code == 401:
            msg = r.json().get("respMsg", r.text) if r.text else "401"
            raise KRXAuthError(
                f"KRX API 인증 실패: {msg}\n"
                "  → openapi.krx.co.kr 로그인 → 마이페이지에서 인증키 유효기간(1년) 확인/재발급,\n"
                "    '유가증권 일별매매정보' 서비스 이용신청 승인 여부를 확인하세요."
            )
        if r.status_code == 200:
            return r.json().get("OutBlock_1", []) or []
        time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"KRX API 호출 실패: {endpoint} {bas_dd}")


def check_key(key: str) -> bool:
    """키가 유효한지 최근 영업일 1회 호출로 확인."""
    d = pd.Timestamp.today().normalize()
    for _ in range(7):
        d -= pd.offsets.BDay(1)
        try:
            if _get("sto/stk_bydd_trd", d.strftime("%Y%m%d"), key):
                return True
        except KRXAuthError:
            return False
    return False


def fetch_daily(start: str, end: str, key: str, endpoint: str = "sto/stk_bydd_trd",
                sleep: float = 0.05) -> None:
    """start~end 영업일의 일별 전종목 단면을 원자료 캐시에 저장."""
    raw_dir = DATA_DIR / "krx_raw" / endpoint.split("/")[-1]
    raw_dir.mkdir(parents=True, exist_ok=True)
    hol_path = raw_dir / "_holidays.json"
    holidays = set(json.loads(hol_path.read_text())) if hol_path.exists() else set()

    days = pd.bdate_range(start, end)
    todo = [d for d in days
            if not (raw_dir / f"{d:%Y%m%d}.parquet").exists() and f"{d:%Y%m%d}" not in holidays]
    print(f"[KRX] {endpoint}: {len(days)} 영업일 중 {len(todo)}일 수집 필요")
    for i, d in enumerate(todo, 1):
        ds = d.strftime("%Y%m%d")
        rows = _get(endpoint, ds, key)
        if not rows:
            holidays.add(ds)
        else:
            df = pd.DataFrame(rows)
            for c in NUM_COLS:
                if c in df:
                    df[c] = pd.to_numeric(df[c].astype(str).str.replace(",", ""), errors="coerce")
            df.to_parquet(raw_dir / f"{ds}.parquet", index=False)
        if i % 50 == 0 or i == len(todo):
            hol_path.write_text(json.dumps(sorted(holidays)))
            print(f"  {i}/{len(todo)} ({ds})", flush=True)
        time.sleep(sleep)
    hol_path.write_text(json.dumps(sorted(holidays)))


def build_panels(endpoint: str = "sto/stk_bydd_trd") -> dict:
    """원자료 캐시 → (date × ticker) 패널 dict."""
    raw_dir = DATA_DIR / "krx_raw" / endpoint.split("/")[-1]
    files = sorted(raw_dir.glob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"{raw_dir} 에 원자료가 없습니다. fetch_daily 를 먼저 실행하세요.")
    frames = []
    for f in files:
        df = pd.read_parquet(f, columns=["BAS_DD", "ISU_CD", "ISU_NM", "TDD_CLSPRC", "FLUC_RT",
                                         "ACC_TRDVAL", "MKTCAP"])
        frames.append(df)
    raw = pd.concat(frames, ignore_index=True)
    raw["date"] = pd.to_datetime(raw["BAS_DD"].astype(str))
    code = raw["ISU_CD"].astype(str)
    # ISIN(KR7005930003) 형태로 오면 단축코드(005930)로 변환
    raw["ISU_CD"] = np.where(code.str.len() == 12, code.str[3:9], code.str.zfill(6))
    # 보통주만: 단축코드 끝자리 0 (우선주는 5/7/9/K 등)
    raw = raw[raw["ISU_CD"].str[-1] == "0"]

    def pv(col):
        return raw.pivot_table(index="date", columns="ISU_CD", values=col, aggfunc="last").sort_index()

    close = pv("TDD_CLSPRC")
    ret = pv("FLUC_RT") / 100.0
    mktcap = pv("MKTCAP")
    trdval = pv("ACC_TRDVAL")
    # 상장 기간 외는 NaN 유지, 상장 중 거래정지(종가 0)는 수익률 0
    ret = ret.where(close.notna())
    names = raw.drop_duplicates("ISU_CD", keep="last").set_index("ISU_CD")["ISU_NM"]
    return {"ret": ret, "close": close, "mktcap": mktcap, "trdval": trdval,
            "names": names.to_frame("name")}


def load_krx(start: str, end: str, key: str) -> dict:
    fetch_daily(start, end, key)
    return build_panels()
