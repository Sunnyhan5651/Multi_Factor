"""데이터 수집: KRX Open API(기본) → 실패 시 FinanceDataReader fallback.

사용법:
  python scripts/00_fetch_data.py                # auto: KRX 키 확인 후 자동 선택
  python scripts/00_fetch_data.py --source krx   # KRX API 강제 (키 오류 시 중단)
  python scripts/00_fetch_data.py --source fallback  # fallback 강제 (FDR 종목리스트 + 네이버 수정주가)
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mfactor.config import Params  # noqa: E402
from mfactor.data import fetch  # noqa: E402
from mfactor.sectors import load_sectors  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="auto", choices=["auto", "krx", "fallback"])
    ap.add_argument("--refresh-sectors", action="store_true")
    a = ap.parse_args()
    p = Params()
    src = fetch(p, a.source)
    load_sectors(refresh=a.refresh_sectors)
    print(f"완료 — source: {src}")
