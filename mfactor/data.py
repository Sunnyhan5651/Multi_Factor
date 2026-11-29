"""데이터 소스 선택 + 패널 캐시 + 월말 유니버스 구성."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from .config import DATA_DIR, Params, load_krx_key

PANEL_DIR = DATA_DIR / "panel"
PANELS = ["ret", "close", "mktcap", "trdval", "names"]


def fetch(params: Params, source: str = "auto") -> str:
    """원자료 수집 후 data/panel/ 에 표준 패널 저장. 사용한 소스명을 반환."""
    if source in ("auto", "krx"):
        from . import krx_api
        key = load_krx_key()
        ok = bool(key) and krx_api.check_key(key)
        if ok:
            panels = krx_api.load_krx(params.data_start, params.data_end, key)
            return _save(panels, "KRX Open API (sto/stk_bydd_trd)")
        msg = ("KRX API 키가 없거나 인증 실패(401 Unauthorized Key). "
               "openapi.krx.co.kr 에서 키 유효기간/서비스 승인 상태를 확인하세요.")
        if source == "krx":
            raise RuntimeError(msg)
        print(f"[경고] {msg}\n       → fallback(FDR 종목리스트 + 네이버 수정주가)으로 진행합니다.")
    from .fallback import load_fallback
    panels = load_fallback(params.data_start, params.data_end)
    return _save(panels, "Fallback: FDR listing + Naver 수정주가 (KRX 키 인증 실패)")


def clean_returns(ret: pd.DataFrame) -> pd.DataFrame:
    """KOSPI 가격제한폭(2015-06-15 이전 ±15%, 이후 ±30%)을 넘는 일별 수익률은 데이터 오류로 보고 결측 처리.

    (상장 첫날·거래재개일 등 일부 정상 이벤트도 제거되지만 월간 팩터 연구에 미치는 영향은 미미)
    """
    lim = pd.Series(np.where(ret.index < "2015-06-15", 0.151, 0.301), index=ret.index)
    bad = ret.abs().gt(lim, axis=0)
    print(f"[clean] 가격제한폭 초과 일별 수익률 {int(bad.sum().sum())}건 결측 처리")
    return ret.mask(bad)


def _save(panels: dict, source: str) -> str:
    PANEL_DIR.mkdir(parents=True, exist_ok=True)
    panels["ret"] = clean_returns(panels["ret"])
    for k in PANELS:
        panels[k].to_parquet(PANEL_DIR / f"{k}.parquet")
    (PANEL_DIR / "source.json").write_text(json.dumps({"source": source}, ensure_ascii=False))
    r = panels["ret"]
    print(f"[data] 저장 완료: {r.shape[0]}일 × {r.shape[1]}종목, {r.index[0].date()}~{r.index[-1].date()} | {source}")
    return source


def load_panels() -> dict:
    if not (PANEL_DIR / "ret.parquet").exists():
        raise FileNotFoundError("data/panel 이 없습니다. `python scripts/00_fetch_data.py` 를 먼저 실행하세요.")
    out = {k: pd.read_parquet(PANEL_DIR / f"{k}.parquet") for k in PANELS}
    out["source"] = json.loads((PANEL_DIR / "source.json").read_text())["source"]
    return out


def month_ends(index: pd.DatetimeIndex, start: str, end: str) -> pd.DatetimeIndex:
    """거래일 인덱스에서 각 월의 마지막 거래일."""
    s = pd.Series(index, index=index)
    me = s.groupby([index.year, index.month]).last()
    me = pd.DatetimeIndex(me.values)
    return me[(me >= start) & (me <= end)]


def forward_returns(ret: pd.DataFrame, dates: pd.DatetimeIndex) -> pd.DataFrame:
    """리밸런싱일 t → 다음 리밸런싱일까지의 누적 수익률 (t+1 ~ t').

    상장폐지 등으로 기간 중 데이터가 끊기면 마지막 가격에서 청산(이후 0% 가정).
    """
    idx = ret.index
    pos = idx.get_indexer(dates)
    all_me = month_ends(idx, str(idx[0].date()), str(idx[-1].date()))
    nxt_pos = idx.get_indexer(all_me)
    out = {}
    for d, p in zip(dates, pos):
        later = nxt_pos[nxt_pos > p]
        if len(later) == 0:
            continue
        q = later[0]
        block = ret.iloc[p + 1:q + 1].fillna(0.0)
        out[d] = (1 + block).prod() - 1
    return pd.DataFrame(out).T


def universe(panels: dict, dates: pd.DatetimeIndex, p: Params) -> pd.DataFrame:
    """월말 유니버스 마스크 (date × ticker, bool).

    조건: KOSPI 보통주, 당일 거래, 종가 ≥ min_price, 최근 252일 중 유효수익률 ≥ min_history,
         시가총액 상위 universe_size.
    """
    ret, close, cap, val = panels["ret"], panels["close"], panels["mktcap"], panels["trdval"]
    nobs = ret.notna().rolling(252, min_periods=1).sum()
    mask = {}
    for d in dates:
        ok = (close.loc[d] >= p.min_price) & (val.loc[d] > 0) & (nobs.loc[d] >= p.min_history) \
             & cap.loc[d].notna()
        c = cap.loc[d].where(ok).dropna()
        top = c.sort_values(ascending=False).index[:p.universe_size]
        mask[d] = pd.Series(True, index=top)
    return pd.DataFrame(mask).T.reindex(columns=ret.columns).fillna(False).astype(bool)
