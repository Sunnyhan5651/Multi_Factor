"""프로젝트 전역 설정 및 KRX API 키 로딩."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
RESULTS_DIR = ROOT / "results"

KRX_API_BASE = "https://data-dbg.krx.co.kr/svc/apis"


def load_krx_key() -> Optional[str]:
    """KRX Open API 인증키 탐색 순서: 환경변수 KRX_API_KEY → ./config.json.

    config.json 은 .gitignore 대상이므로 키가 저장소에 올라가지 않는다.
    """
    key = os.environ.get("KRX_API_KEY")
    if key:
        return key.strip()
    cfg = ROOT / "config.json"
    if cfg.exists():
        key = json.loads(cfg.read_text(encoding="utf-8")).get("KRX_API_KEY", "")
        if key and "입력" not in key:
            return key.strip()
    return None


@dataclass
class Params:
    # 데이터 기간 (팩터 lookback 확보를 위해 백테스트 시작보다 1년 이상 앞)
    data_start: str = "2013-01-01"
    data_end: str = "2026-11-27"
    bt_start: str = "2014-01-31"        # 첫 리밸런싱(시그널) 시점
    bt_end: str = "2026-10-30"          # 마지막 리밸런싱 시점 (다음달 수익률이 완결되는 시점)

    # 유니버스
    universe_size: int = 500            # 월말 시가총액 상위 N (KOSPI 보통주)
    min_price: float = 1000.0
    min_history: int = 200              # 최근 252영업일 중 유효 수익률 최소 개수

    # 팩터 lookback (영업일)
    mom_long: int = 252
    mom_skip: int = 21
    ivol_window: int = 126
    beta_window: int = 252
    str_window: int = 21
    turn_window: int = 63

    winsor: float = 0.01
    n_quantile: int = 5

    # 거래비용: 거래금액(Σ|Δw|) 1단위당 bp (수수료+슬리피지+매도 거래세 평균 근사, 대차비용 미포함)
    cost_bps: float = 30.0
    # 부분 리밸런싱 속도: 매월 목표비중 쪽으로 tau 만큼 이동 (1.0 = 완전 리밸런싱)
    # 0.5 는 최적화값이 아닌 관례적 설정 (민감도는 results/practice1/tau_sensitivity.csv)
    tau: float = 0.5

    factors: tuple = ("MOM", "LOWVOL", "STR", "LOWTURN")
