#!/usr/bin/env python3
"""6개월 1시간봉 OHLCV 수집 - 바이낸스 공개 데이터 엔드포인트.

api.binance.com 은 지역 제한(HTTP 451)으로 막혀 있어, 바이낸스가 공식 제공하는
공개 시장데이터 미러 data-api.binance.vision 을 사용한다 (키 불필요, 동일 데이터).
결과: data/BTCUSDT_60m.csv, data/ETHUSDT_60m.csv
"""
import csv
import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from window import get_window, iso, WARMUP_BARS, parse_utc

BASE = "https://data-api.binance.vision/api/v3/klines"
SYMBOLS = ["BTCUSDT", "ETHUSDT"]
HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "data")
HOUR_MS = 3600_000


def get(params, retries=5):
    url = BASE + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (backtest-script)"})
    last = None
    for i in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode())
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"{url} -> {last}")


def fetch_symbol(sym, start, end):
    start_ms = int(start.timestamp() * 1000) - WARMUP_BARS * HOUR_MS
    end_ms = int(end.timestamp() * 1000)
    rows = {}
    cur = start_ms
    while cur <= end_ms:
        batch = get({"symbol": sym, "interval": "1h", "startTime": cur, "endTime": end_ms, "limit": 1000})
        if not batch:
            break
        for k in batch:
            ts = datetime.fromtimestamp(k[0] / 1000, tz=timezone.utc)
            rows[k[0]] = {
                "ts": ts,
                "open": float(k[1]), "high": float(k[2]), "low": float(k[3]),
                "close": float(k[4]), "volume": float(k[5]), "value": float(k[7]),
            }
        cur = batch[-1][0] + HOUR_MS
        time.sleep(0.35)
    series = [rows[k] for k in sorted(rows)]
    if not series:
        raise RuntimeError(f"{sym}: no candles returned")
    path = os.path.join(OUT_DIR, f"{sym}_60m.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["ts_utc", "ts_kst", "open", "high", "low", "close", "volume", "value"])
        for r in series:
            # ts_kst 는 backtest 에서 UTC로 통일 사용
            w.writerow([r["ts"].strftime("%Y-%m-%dT%H:%M:%S"), r["ts"].strftime("%Y-%m-%dT%H:%M:%S"),
                        r["open"], r["high"], r["low"], r["close"], r["volume"], r["value"]])
    # 연속성 검증
    ts = [r["ts"] for r in series]
    missing = []
    for a, b in zip(ts, ts[1:]):
        d = int((b - a).total_seconds())
        if d != 3600:
            missing.append({"after": a.isoformat(), "delta_sec": d, "missing_bars": d // 3600 - 1})
    bad = sum(1 for r in series if not (r["low"] <= min(r["open"], r["close"]) <= max(r["open"], r["close"]) <= r["high"]))
    return {
        "symbol": sym, "bars": len(series),
        "first_utc": ts[0].isoformat(), "last_utc": ts[-1].isoformat(),
        "duplicates": len(ts) - len(set(ts)),
        "gap_count": len(missing), "missing_bars": sum(m["missing_bars"] for m in missing),
        "gaps": missing[:10], "ohlc_violations": bad, "csv": path,
    }


def main(start=None, end=None):
    """창(start, end)의 바이낸스 데이터를 받아 CSV로 저장하고 리포트를 반환."""
    if start is None or end is None:
        start, end = get_window()
    os.makedirs(OUT_DIR, exist_ok=True)
    report = {"source": BASE, "window_utc": [iso(start), iso(end)], "symbols": {}, "errors": {}}
    for sym in SYMBOLS:
        try:
            rep = fetch_symbol(sym, start, end)
            report["symbols"][sym] = rep
            print(json.dumps({k: rep[k] for k in ("symbol", "bars", "first_utc", "last_utc",
                                                    "gap_count", "missing_bars", "ohlc_violations")},
                             ensure_ascii=False))
        except Exception as e:  # noqa: BLE001
            report["errors"][sym] = str(e)
            print(f"!! Binance {sym} 수집 실패: {e}", flush=True)
    with open(os.path.join(OUT_DIR, "_fetch_report_binance.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    return report


if __name__ == "__main__":
    main()
