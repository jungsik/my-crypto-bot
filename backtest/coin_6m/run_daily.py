#!/usr/bin/env python3
"""일일 6개월 백테스트 파이프라인: 수집 → 백테스트 → 결과 저장 → 요약 출력.

GitHub Actions(.github/workflows/coin-backtest.yml)와 로컬에서 같은 방식으로 실행한다.
  python3 backtest/coin_6m/run_daily.py
출력:
  backtest/latest_results.json
  backtest/latest_results.md
"""
import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import fetch_binance  # noqa: E402
import fetch_data  # noqa: E402
import backtest  # noqa: E402
import gen_report  # noqa: E402
from window import get_window, iso, DAYS  # noqa: E402

DATA_DIR = os.path.join(HERE, "data")


def clean_data_dir():
    """이전 실행의 CSV가 남아 있으면 수집 실패 시 낡은 데이터로 돌게 되므로 매번 비운다."""
    os.makedirs(DATA_DIR, exist_ok=True)
    for pattern in ("*.csv", "_fetch_report*.json"):
        for path in glob.glob(os.path.join(DATA_DIR, pattern)):
            os.remove(path)


def main():
    start, end = get_window()
    print(f"[window] {iso(start)} ~ {iso(end)} UTC ({DAYS}일, 1h)", flush=True)
    clean_data_dir()

    bin_rep = fetch_binance.main(start, end)
    up_rep = fetch_data.main(start, end)

    fetch_errors = []
    for venue, rep in (("Binance", bin_rep), ("Upbit", up_rep)):
        for sym, err in rep.get("errors", {}).items():
            fetch_errors.append(f"{venue} {sym}: {err[:200]}")

    results = backtest.build_results(start, end)

    quality = {}
    for venue, rep in (("Binance", bin_rep), ("Upbit", up_rep)):
        src = rep.get("symbols", {}) if venue == "Binance" else rep.get("markets", {})
        if not src:
            continue
        quality[venue] = {
            sym: {k: q[k] for k in ("bars", "first_utc", "last_utc", "duplicates",
                                    "gap_count", "missing_bars", "ohlc_violations") if k in q}
            for sym, q in src.items()
        }
    results["meta"]["data_quality"] = quality
    results["meta"]["fetch_errors"] = fetch_errors
    if bin_rep.get("cumulative"):
        results["meta"]["cumulative_data"] = bin_rep["cumulative"]
    elif bin_rep.get("cumulative_error"):
        results["meta"]["cumulative_error"] = bin_rep["cumulative_error"][:300]

    backtest.write_results(results)
    md = gen_report.build_report(results)
    with open(gen_report.OUT_MD, "w", encoding="utf-8") as f:
        f.write(md)
    print(md)
    print(f"-> {gen_report.OUT_MD}")

    if not results["venues"]:
        print("!! 모든 시장 데이터 수집 실패 — 결과 없음", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
