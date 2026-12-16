#!/usr/bin/env python3
"""코인 자동매매 6개월(180일) 1시간봉 백테스트.

데이터: 업비트 공개 API KRW-BTC, KRW-ETH 60분봉 + 바이낸스 BTCUSDT/ETHUSDT 60분봉
  (각각 fetch_binance.py / fetch_data.py 가 최근 180일 창으로 수집)
전략:
  A) 추세추종 눌림목 : 종가 > EMA(200) and RSI(14) <= 35
  B) 변동성 돌파     : 종가 > 볼린저 상단(20, 2.0) and 거래량 >= 20봉 평균 * 1.5
공통:
  수수료 0.1% + 슬리피지 0.05% (왕복 0.15%, 편도 0.075%)
  고정 손절 -3% / 익절 +6%, 동시 포지션 1개, 전액 복리
  같은 캔들에서 SL/TP 동시 도달 시 손절 우선(보수적)
  신호 캔들 종가 → 다음 캔들 시가 진입 (룩어헤드 없음)
출력: ../latest_results.json (저장소의 backtest/latest_results.json)
"""
import csv
import json
import os
from datetime import datetime, timezone

from window import get_window, iso, DAYS, HOURS

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
OUT_DIR = os.path.dirname(HERE)          # 저장소의 backtest/
OUT_JSON = os.path.join(OUT_DIR, "latest_results.json")

DATASETS = [
    # (거래소, 심볼, CSV, 표시이름)
    ("Binance", "BTCUSDT", "data/BTCUSDT_60m.csv", "BTC/USDT"),
    ("Binance", "ETHUSDT", "data/ETHUSDT_60m.csv", "ETH/USDT"),
    ("Upbit", "KRW-BTC", "data/KRW-BTC_60m.csv", "BTC/KRW"),
    ("Upbit", "KRW-ETH", "data/KRW-ETH_60m.csv", "ETH/KRW"),
]

FEE = 0.001       # 수수료 0.1% 왕복
SLIP = 0.0005     # 슬리피지 0.05% 왕복
LEG_COST = (FEE + SLIP) / 2  # 편도 0.075%
SL_PCT = 0.03
TP_PCT = 0.06
START_EQUITY = 1_000_000.0  # 원 (표시용)


def load(path, start, end):
    path = path if os.path.isabs(path) else os.path.join(HERE, path)
    start_s, end_s = iso(start), iso(end)
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if start_s <= r["ts_utc"] <= end_s:
                rows.append(
                    {
                        "ts": datetime.strptime(r["ts_utc"], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc),
                        "open": float(r["open"]),
                        "high": float(r["high"]),
                        "low": float(r["low"]),
                        "close": float(r["close"]),
                        "volume": float(r["volume"]),
                    }
                )
    rows.sort(key=lambda x: x["ts"])
    return rows


def ema(vals, n):
    out = [None] * len(vals)
    if len(vals) < n:
        return out
    seed = sum(vals[:n]) / n
    out[n - 1] = seed
    k = 2 / (n + 1)
    for i in range(n, len(vals)):
        out[i] = vals[i] * k + out[i - 1] * (1 - k)
    return out


def rsi(vals, n=14):
    out = [None] * len(vals)
    if len(vals) <= n:
        return out
    gains = losses = 0.0
    for i in range(1, n + 1):
        d = vals[i] - vals[i - 1]
        gains += max(d, 0.0)
        losses += max(-d, 0.0)
    ag, al = gains / n, losses / n
    out[n] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    for i in range(n + 1, len(vals)):
        d = vals[i] - vals[i - 1]
        g, l = max(d, 0.0), max(-d, 0.0)
        ag = (ag * (n - 1) + g) / n
        al = (al * (n - 1) + l) / n
        out[i] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out


def bollinger(vals, n=20, k=2.0):
    mid = [None] * len(vals)
    up = [None] * len(vals)
    for i in range(n - 1, len(vals)):
        w = vals[i - n + 1: i + 1]
        m = sum(w) / n
        var = sum((x - m) ** 2 for x in w) / n
        sd = var ** 0.5
        mid[i] = m
        up[i] = m + k * sd
    return mid, up


def vol_ma(vals, n=20):
    out = [None] * len(vals)
    for i in range(n - 1, len(vals)):
        out[i] = sum(vals[i - n + 1: i + 1]) / n
    return out


def signals(rows, kind):
    close = [r["close"] for r in rows]
    vol = [r["volume"] for r in rows]
    n = len(rows)
    sig = [False] * n
    if kind == "A":
        e200 = ema(close, 200)
        r14 = rsi(close, 14)
        for i in range(n):
            if e200[i] is not None and r14[i] is not None:
                if close[i] > e200[i] and r14[i] <= 35:
                    sig[i] = True
    else:
        mid, up = bollinger(close, 20, 2.0)
        vma = vol_ma(vol, 20)
        for i in range(n):
            if up[i] is not None and vma[i] is not None and vma[i] > 0:
                if close[i] > up[i] and vol[i] >= vma[i] * 1.5:
                    sig[i] = True
    return sig


def run_strategy(rows, kind):
    sig = signals(rows, kind)
    equity = START_EQUITY
    peak = equity
    mdd = 0.0
    trades = []
    curve = []  # (ts, equity)
    pos = None
    n = len(rows)

    for i, r in enumerate(rows):
        # 1) 보유 중이면 이번 캔들에서 청산 판정 (진입 캔들 포함)
        if pos is not None:
            sl_price = pos["entry_raw"] * (1 - SL_PCT)
            tp_price = pos["entry_raw"] * (1 + TP_PCT)
            hit_sl = r["low"] <= sl_price
            hit_tp = r["high"] >= tp_price
            exit_price = None
            reason = None
            if hit_sl:  # 동시 도달 시 손절 우선
                exit_price, reason = sl_price, "SL"
            elif hit_tp:
                exit_price, reason = tp_price, "TP"
            if exit_price is not None:
                proceeds = pos["qty"] * exit_price * (1 - LEG_COST)
                pnl = proceeds - pos["capital"]
                equity = proceeds
                trades.append(
                    {
                        "entry_ts": pos["entry_ts"].isoformat(),
                        "exit_ts": r["ts"].isoformat(),
                        "entry_price": round(pos["entry_raw"], 2),
                        "exit_price": round(exit_price, 2),
                        "return_pct": round((proceeds / pos["capital"] - 1) * 100, 4),
                        "pnl": round(pnl, 2),
                        "reason": reason,
                        "hold_hours": int((r["ts"] - pos["entry_ts"]).total_seconds() // 3600),
                    }
                )
                pos = None

        # 2) 포지션 없고 신호가 있으면 다음 캔들 시가 진입 예약 → 바로 다음 루프에서 진입
        #    (신호는 i 종가, 진입은 i+1 시가)
        if pos is None and sig[i] and i + 1 < n:
            nxt = rows[i + 1]
            entry_raw = nxt["open"]
            qty = equity / (entry_raw * (1 + LEG_COST))
            pos = {
                "entry_ts": nxt["ts"],
                "entry_raw": entry_raw,
                "qty": qty,
                "capital": equity,
                "entry_index": i + 1,
            }
            sig[i] = False  # 중복 진입 방지

        # 3) 자산 평가 (평가손익 반영)
        if pos is not None:
            mtm = pos["qty"] * r["close"] * (1 - LEG_COST)
        else:
            mtm = equity
        curve.append((r["ts"], mtm))
        peak = max(peak, mtm)
        if peak > 0:
            mdd = max(mdd, (peak - mtm) / peak * 100)

    # 기간 종료 시 미청산 포지션은 마지막 종가로 정리
    if pos is not None:
        last = rows[-1]
        exit_price = last["close"]
        proceeds = pos["qty"] * exit_price * (1 - LEG_COST)
        trades.append(
            {
                "entry_ts": pos["entry_ts"].isoformat(),
                "exit_ts": last["ts"].isoformat(),
                "entry_price": round(pos["entry_raw"], 2),
                "exit_price": round(exit_price, 2),
                "return_pct": round((proceeds / pos["capital"] - 1) * 100, 4),
                "pnl": round(proceeds - pos["capital"], 2),
                "reason": "EOD",
                "hold_hours": int((last["ts"] - pos["entry_ts"]).total_seconds() // 3600),
            }
        )
        equity = proceeds

    wins = [t for t in trades if t["pnl"] > 0]
    losses = [t for t in trades if t["pnl"] <= 0]
    gross_win = sum(t["pnl"] for t in wins)
    gross_loss = abs(sum(t["pnl"] for t in losses))
    pf = (gross_win / gross_loss) if gross_loss > 0 else (float("inf") if gross_win > 0 else 0.0)
    exposed = 0
    for t in trades:
        exposed += t["hold_hours"]
    # 월별 자산 변화율 (UTC 월 기준)
    monthly = {}
    for ts, eq in curve:
        monthly.setdefault(ts.strftime("%Y-%m"), [None, eq])
        monthly[ts.strftime("%Y-%m")][1] = eq
    months = sorted(monthly)
    prev = START_EQUITY
    month_ret = {}
    for mo in months:
        end_eq = monthly[mo][1]
        month_ret[mo] = round((end_eq / prev - 1) * 100, 2)
        prev = end_eq
    return {
        "strategy": kind,
        "trades": len(trades),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate": round(len(wins) / len(trades) * 100, 2) if trades else 0.0,
        "total_return_pct": round((equity / START_EQUITY - 1) * 100, 2),
        "mdd_pct": round(mdd, 2),
        "profit_factor": (round(pf, 2) if pf != float("inf") else "inf"),
        "avg_trade_pct": round(sum(t["return_pct"] for t in trades) / len(trades), 3) if trades else 0.0,
        "avg_hold_hours": round(exposed / len(trades), 1) if trades else 0.0,
        "best_trade_pct": round(max([t["return_pct"] for t in trades]), 2) if trades else 0.0,
        "worst_trade_pct": round(min([t["return_pct"] for t in trades]), 2) if trades else 0.0,
        "final_equity": round(equity, 2),
        "exposure_pct": round(exposed / len(rows) * 100, 1),
        "monthly_return_pct": month_ret,
        "trade_list": trades,
    }


def buy_and_hold(rows):
    entry_raw = rows[0]["open"]
    qty = START_EQUITY / (entry_raw * (1 + LEG_COST))
    peak = START_EQUITY
    mdd = 0.0
    for r in rows:
        v = qty * r["close"] * (1 - LEG_COST)
        peak = max(peak, v)
        mdd = max(mdd, (peak - v) / peak * 100)
    final = qty * rows[-1]["close"] * (1 - LEG_COST)
    return {
        "strategy": "B&H",
        "trades": 1,
        "total_return_pct": round((final / START_EQUITY - 1) * 100, 2),
        "mdd_pct": round(mdd, 2),
        "final_equity": round(final, 2),
        "first_price": rows[0]["open"],
        "last_price": rows[-1]["close"],
    }


def build_results(start, end, skipped=None):
    """창(start, end)으로 백테스트를 돌려 결과 dict를 만든다."""
    skipped = list(skipped or [])
    out = {"meta": {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "timeframe": "1h",
        "window_utc": [iso(start), iso(end)],
        "window_days": DAYS,
        "bars_expected": HOURS,
        "sources": {
            "Binance": "https://data-api.binance.vision/api/v3/klines (api.binance.com 은 지역제한 451)",
            "Upbit": "https://api.upbit.com/v1/candles/minutes/60",
        },
        "costs": {"fee_roundtrip_pct": FEE * 100, "slippage_roundtrip_pct": SLIP * 100,
                  "per_leg_pct": LEG_COST * 100},
        "risk": {"stop_loss_pct": -SL_PCT * 100, "take_profit_pct": TP_PCT * 100,
                 "max_positions": 1, "sizing": "전액 복리",
                 "same_candle_sl_tp": "손절 우선(보수적)"},
        "entry_rule": "신호 캔들 종가 판정 → 다음 캔들 시가 진입",
        "start_equity": START_EQUITY,
        "skipped": skipped,
    }, "venues": {}}

    for venue, sym, path, label in DATASETS:
        full = path if os.path.isabs(path) else os.path.join(HERE, path)
        if not os.path.exists(full):
            skipped.append({"venue": venue, "label": label, "reason": "데이터 없음 (수집 실패)"})
            continue
        rows = load(full, start, end)
        if len(rows) < 250:
            skipped.append({"venue": venue, "label": label, "reason": f"데이터 부족 ({len(rows)}봉)"})
            continue
        res = {"label": label, "symbol": sym, "bars": len(rows),
               "first": rows[0]["ts"].isoformat(),
               "last": rows[-1]["ts"].isoformat(),
               "buy_and_hold": buy_and_hold(rows),
               "strategies": {}}
        for kind in ("A", "B"):
            res["strategies"][kind] = run_strategy(rows, kind)
        out["venues"].setdefault(venue, {"markets": {}})["markets"][label] = res
        print(f"== [{venue}] {label} bars={len(rows)} {res['first'][:16]} ~ {res['last'][:16]}")
        print(f"   B&H  return {res['buy_and_hold']['total_return_pct']:>7}%  MDD {res['buy_and_hold']['mdd_pct']:>6}%")
        for kind in ("A", "B"):
            s = res["strategies"][kind]
            print(f"   {kind}  trades {s['trades']:>3}  win {s['win_rate']:>6}%  ret {s['total_return_pct']:>8}%  "
                  f"MDD {s['mdd_pct']:>6}%  PF {s['profit_factor']}")

    out["meta"]["skipped"] = skipped
    return out


def write_results(out, path=OUT_JSON):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"\n-> {path}")
    return path


def main():
    start, end = get_window()
    out = build_results(start, end)
    write_results(out)
    if not out["venues"]:
        raise SystemExit("!! 모든 시장 데이터 수집 실패 — 결과 없음")
    return out


if __name__ == "__main__":
    main()
