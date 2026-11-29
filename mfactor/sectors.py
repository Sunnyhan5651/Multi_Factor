"""섹터 분류 (Sector exposure 통제용).

KRX Open API 일별매매정보에는 KOSPI 업종 정보가 없으므로 섹터는 별도 참조 데이터로 구성한다.
  - 현재 상장 종목 : 네이버 증권 업종(79개, WICS 유사) 구성종목
  - 상장폐지 종목  : KRX 상장폐지 목록의 KRX 업종 (FinanceDataReader 'KRX-DELISTING')
두 분류 체계를 11개 대분류로 매핑한다. (현재 시점 분류를 과거에도 고정 적용 — 근사치)
"""
from __future__ import annotations

import time

import pandas as pd
import requests

from .config import DATA_DIR

SECTOR_MAP = {
    "IT_HW": ["반도체와반도체장비", "전자제품", "전자장비와기기", "디스플레이장비및부품", "디스플레이패널",
              "컴퓨터와주변기기", "핸드셋", "통신장비", "사무용전자제품", "전기·전자"],
    "COMM_SW": ["소프트웨어", "IT서비스", "양방향미디어와서비스", "게임엔터테인먼트", "무선통신서비스",
                "다각화된통신서비스", "광고", "방송과엔터테인먼트", "출판", "IT 서비스", "오락·문화", "통신"],
    "HEALTH": ["생명과학도구및서비스", "생물공학", "제약", "건강관리업체및서비스", "건강관리기술",
               "건강관리장비와용품", "의료·정밀기기"],
    "FIN": ["증권", "생명보험", "손해보험", "카드", "창업투자", "기타금융", "은행", "부동산", "보험"],
    "ENERGY_CHEM": ["화학", "석유와가스", "에너지장비및서비스"],
    "MATERIALS": ["철강", "비철금속", "금속", "비금속", "건축자재", "종이와목재", "포장재", "종이·목재"],
    "INDUSTRIALS": ["기계", "전기장비", "우주항공과국방", "조선", "복합기업", "건설", "건축제품",
                    "상업서비스와공급품", "기계·장비", "무역회사와판매업체", "전기제품", "항공사",
                    "항공화물운송과물류", "해운사", "도로와철도운송", "운송인프라", "운송·창고", "일반서비스"],
    "AUTO": ["자동차", "자동차부품", "운송장비·부품"],
    "CONS_DISC": ["레저용장비와제품", "다각화된소비자서비스", "인터넷과카탈로그소매", "호텔,레스토랑,레저",
                  "교육서비스", "전문소매", "가구", "섬유,의류,신발,호화품", "가정용기기와용품", "화장품",
                  "백화점과일반상점", "문구류", "섬유·의류", "유통", "판매업체"],
    "STAPLES": ["식품과기본식료품소매", "식품", "음료", "담배", "음식료·담배", "가정용품"],
    "UTIL": ["전기유틸리티", "가스유틸리티", "복합유틸리티", "전기·가스"],
}
_LOOKUP = {name: sec for sec, names in SECTOR_MAP.items() for name in names}


def to_sector(industry) -> str:
    if not isinstance(industry, str):
        return "OTHER"
    return _LOOKUP.get(industry.strip(), "OTHER")


def _naver_industries() -> pd.DataFrame:
    H = {"User-Agent": "Mozilla/5.0"}
    base = "https://m.stock.naver.com/api/stocks/industry"
    groups = requests.get(f"{base}?page=1&pageSize=100", headers=H, timeout=20).json()["groups"]
    rows = []
    for g in groups:
        page = 1
        while True:
            j = requests.get(f"{base}/{g['no']}?page={page}&pageSize=100", headers=H, timeout=20).json()
            stocks = j.get("stocks", [])
            rows += [(s["itemCode"], g["name"]) for s in stocks]
            if len(stocks) < 100:
                break
            page += 1
        time.sleep(0.1)
    return pd.DataFrame(rows, columns=["code", "industry"]).drop_duplicates("code")


def _delisted_industries() -> pd.DataFrame:
    import FinanceDataReader as fdr
    dl = fdr.StockListing("KRX-DELISTING")
    dl = dl[dl["Market"] == "KOSPI"]
    return dl.rename(columns={"Symbol": "code", "Industry": "industry"})[["code", "industry"]]


def load_sectors(refresh: bool = False) -> pd.Series:
    """ticker → 대분류 섹터 Series (캐시: data/sectors.parquet)."""
    path = DATA_DIR / "sectors.parquet"
    if path.exists() and not refresh:
        return pd.read_parquet(path)["sector"]
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    cur = _naver_industries()
    try:
        old = _delisted_industries()
        old = old[~old["code"].isin(cur["code"])]
        ind = pd.concat([cur, old], ignore_index=True)
    except Exception as e:  # FDR 미설치 등
        print(f"[sector] 상장폐지 종목 업종 로딩 실패({e}) → 현재 상장 종목만 사용")
        ind = cur
    ind = ind.drop_duplicates("code").set_index("code")
    out = pd.DataFrame({"industry": ind["industry"], "sector": ind["industry"].map(to_sector)})
    out.to_parquet(path)
    print(f"[sector] {len(out)}개 종목 분류 저장 → {path}")
    print(out["sector"].value_counts().to_string())
    return out["sector"]
