"""데이터 수집
  1) 가격: KRX Open API(기본) → 키 인증 실패 시 fallback (FDR 종목리스트 + 네이버 수정주가)
  2) 섹터: 네이버 업종 / KRX 상장폐지 업종 → 11개 대분류
  3) 재무: DART 다중회사 주요계정 API (사업보고서, FY2015~)

사용법:
  python scripts/00_fetch_data.py                    # 가격 캐시가 있으면 재사용
  python scripts/00_fetch_data.py --refresh          # 전부 새로 수집
  python scripts/00_fetch_data.py --source krx       # KRX API 강제
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mfactor import dart  # noqa: E402
from mfactor.config import Params  # noqa: E402
from mfactor.data import PANEL_DIR, fetch, load_panels  # noqa: E402
from mfactor.sectors import load_sectors  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="auto", choices=["auto", "krx", "fallback"])
    ap.add_argument("--refresh", action="store_true")
    a = ap.parse_args()
    p = Params()

    if a.refresh or a.source == "krx" or not (PANEL_DIR / "ret.parquet").exists():
        fetch(p, a.source)
    P = load_panels()
    print(f"[가격] {P['source']}")
    load_sectors(refresh=a.refresh)
    dart.load_fundamentals(tickers=list(P["ret"].columns), refresh=a.refresh)
    print("완료")
