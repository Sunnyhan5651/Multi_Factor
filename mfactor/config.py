"""프로젝트 전역 설정 및 API 키 로딩."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
RESULTS_DIR = ROOT / "results"

KRX_API_BASE = "https://data-dbg.krx.co.kr/svc/apis"


def load_key(name: str) -> Optional[str]:
    """API 키 탐색: 환경변수 → ./config.json (config.json 은 .gitignore 대상)."""
    key = os.environ.get(name)
    if key:
        return key.strip()
    cfg = ROOT / "config.json"
    if cfg.exists():
        key = json.loads(cfg.read_text(encoding="utf-8")).get(name, "")
        if key and "입력" not in key:
            return key.strip()
    return None


def load_krx_key() -> Optional[str]:
    return load_key("KRX_API_KEY")


@dataclass
class Params:
    # 데이터: 가격은 2013~, DART 재무는 FY2015~ (FY2015 사업보고서 공시 = 2016-03)
    data_start: str = "2013-01-01"
    data_end: str = "2026-11-27"
    bt_start: str = "2016-04-29"        # 첫 리밸런싱: 재무 + 가격 팩터가 모두 준비되는 시점
    bt_end: str = "2026-10-30"          # 마지막 리밸런싱 (다음달 수익률이 완결되는 시점)

    # In-Sample / Out-of-Sample (리밸런싱 날짜 기준)
    #   IS  2016-04 ~ 2021-12 (69개월): 파라미터 추정 — 2018 하락장, 2020 코로나, 2021 랠리 포함
    #   OOS 2022-01 ~ 2026-10 (58개월): 평가 전용 — 2022 하락장, 2024 밸류업, 2025~26 랠리 포함
    is_end: str = "2021-12-31"
    oos_start: str = "2022-01-01"

    # 유니버스: KOSPI 보통주 시가총액 상위 N
    universe_size: int = 500
    min_price: float = 1000.0
    min_history: int = 200

    # JKP 포트폴리오 구성 규칙
    n_quantile: int = 3                 # 3분위 (상위 1/3 롱, 하위 1/3 숏)
    cap_pct: float = 0.80               # 시총 가중치 상한 = 유니버스 시총 80% 분위수 (capped value-weight)

    winsor: float = 0.01
    cost_bps: float = 30.0              # 거래금액(Σ|Δw|) 1단위당 bp (수수료+슬리피지+매도세 근사, 대차비용 미포함)
