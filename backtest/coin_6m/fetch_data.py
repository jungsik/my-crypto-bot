#!/usr/bin/env python3
"""6개월(180일) 1시간봉 OHLCV 수집 - 업비트 공개 API.

사용: python3 fetch_data.py  (또는 run_daily.py에서 호출)
결과: data/<market>_60m.csv, data/_fetch_report.json
"""
import json
import os
import time
import urllib.request
import urllib.parse
from datetime import datetime, timedelta, timezone

from window import get_window, iso, WARMUP_BARS, parse_utc, FMT

BASE = "https://api.upbit.com/v1/candles/minutes/60"
MARKETS = ["KRW-BTC", "KRW-ETH"]
HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "data")


def get(url, params, retries=5):
    q = urllib.parse.urlencode(params)
    req = urllib.request.Request(
        url + "?" + q,
        headers={"User-Agent": "Mozilla/5.0 (backtest-script)", "Accept": "application/json"},
    )
    last = None
    for i in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode())
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"request failed: {url} {params} -> {last}")


def fetch_market(market, need_start, end):
    """need_start ~ end 구간을 뒤로 거슬러 올라가며 페이지 단위로 수집."""
    rows = {}
    to = None
    end_s = iso(end)
    need_s = iso(need_start)
    for _ in range(60):  # 안전 상한 (200봉 * 60 = 12,000봉)
        params = {"market": market, "count": 200}
        if to:
            params["to"] = to
        batch = get(BASE, params)
        if not batch:
            break
        for c in batch:
            ts = c["candle_date_time_utc"]
            if ts < need_s or ts > end_s:
                continue  # 워밍업 이전·창 이후(진행 중 캔들 포함)는 제외
            rows[ts] = {
                "ts_utc": ts,
                "ts_kst": c["candle_date_time_kst"],
                "open": float(c["opening_price"]),
                "high": float(c["high_price"]),
                "low": float(c["low_price"]),
                "close": float(c["trade_price"]),
                "volume": float(c["candle_acc_trade_volume"]),
                "value": float(c["candle_acc_trade_price"]),
            }
        oldest = min(c["candle_date_time_utc"] for c in batch)
        to = oldest
        time.sleep(0.16)  # 업비트 초당 요청 제한 (10/sec) 여유
        if len(batch) < 200 or parse_utc(oldest) <= need_start:
            break
    return [rows[k] for k in sorted(rows)]


def validate(series, label):
    """타임스탬프 연속성·결측치·중복 검증."""
    ts = [datetime.strptime(r["ts_utc"], FMT).replace(tzinfo=timezone.utc) for r in series]
    dup = len(ts) - len(set(ts))
    gaps = []
    for a, b in zip(ts, ts[1:]):
        d = int((b - a).total_seconds())
        if d != 3600:
            gaps.append({"after": a.isoformat(), "delta_sec": d, "missing_bars": d // 3600 - 1})
    missing = sum(max(0, g["missing_bars"]) for g in gaps)
    bad = 0
    for r in series:
        if not (r["low"] <= min(r["open"], r["close"]) <= max(r["open"], r["close"]) <= r["high"]):
            bad += 1
        if r["volume"] < 0:
            bad += 1
    return {
        "market": label,
        "bars": len(series),
        "first_utc": series[0]["ts_utc"],
        "last_utc": series[-1]["ts_utc"],
        "duplicates": dup,
        "gap_count": len(gaps),
        "missing_bars": missing,
        "gaps": gaps[:20],
        "ohlc_violations": bad,
    }


def fetch_one(market, start, end):
    need_start = start - timedelta(hours=WARMUP_BARS)
    series = fetch_market(market, need_start, end)
    if not series:
        raise RuntimeError(f"{market}: no candles returned")
    v = validate(series, market)
    path = os.path.join(OUT_DIR, f"{market}_60m.csv")
    with open(path, "w", encoding="utf-8") as f:
        f.write("ts_utc,ts_kst,open,high,low,close,volume,value\n")
        for r in series:
            f.write(
                f"{r['ts_utc']},{r['ts_kst']},{r['open']:.8f},{r['high']:.8f},"
                f"{r['low']:.8f},{r['close']:.8f},{r['volume']:.8f},{r['value']:.2f}\n"
            )
    v["csv"] = path
    return v


def main(start=None, end=None):
    """창(start, end)의 업비트 데이터를 받아 CSV로 저장하고 리포트를 반환."""
    if start is None or end is None:
        start, end = get_window()
    os.makedirs(OUT_DIR, exist_ok=True)
    report = {"source": "Upbit public REST /v1/candles/minutes/60",
              "window_utc": [iso(start), iso(end)], "markets": {}, "errors": {}}
    for m in MARKETS:
        try:
            v = fetch_one(m, start, end)
            report["markets"][m] = v
            print(json.dumps({k: v[k] for k in ("market", "bars", "first_utc", "last_utc",
                                                  "gap_count", "missing_bars", "ohlc_violations")},
                             ensure_ascii=False))
        except Exception as e:  # noqa: BLE001
            report["errors"][m] = str(e)
            print(f"!! Upbit {m} 수집 실패: {e}", flush=True)
    with open(os.path.join(OUT_DIR, "_fetch_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    return report


if __name__ == "__main__":
    main()
