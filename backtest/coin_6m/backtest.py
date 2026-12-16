#!/usr/bin/env python3
"""코인 자동매매 6개월(180일) 1시간봉 백테스트.

데이터: 업비트 공개 API KRW-BTC, KRW-ETH 60분봉 + 바이낸스 BTCUSDT/ETHUSDT 60분봉
  (각각 fetch_binance.py / fetch_data.py 가 최근 180일 창으로 수집)
전략:
  A) 추세추종 눌림목 : 종가 > EMA(200) and RSI(14) <= 35          (참고용 기준선)
  B) 변동성 돌파     : 종가 > 볼린저 상단(20, 2.0) and 거래량 >= 20봉 평균 * 1.5  (참고용)
  G2) GPT 안2        : 종가 > EMA(200) and RSI(14) <= 40, SL 2.5% / TP 4.0% / 트레일링 2.5%
                       → 주력 '모의 감시' 전략. BTC/USDT 전용 (ETH 는 2년 아웃오브샘플 결과 부적합으로 제외)
공통:
  수수료 0.1% + 슬리피지 0.05% (왕복 0.15%, 편도 0.075%)
  A/B 고정 손절 -3% / 익절 +6%, 동시 포지션 1개, 전액 복리
  같은 캔들에서 SL/TP 동시 도달 시 손절 우선(보수적)
  신호 캔들 종가 → 다음 캔들 시가 진입 (룩어헤드 없음)
  트레일링은 직전 캔들까지의 최고가 기준 (룩어헤드 없음)
출력: ../latest_results.json, ../gpt2_watch.json (누적 감시 이력)
"""
import csv
import json
import os
from datetime import datetime, timedelta, timezone

from window import get_window, iso, DAYS, HOURS

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
OUT_DIR = os.path.dirname(HERE)          # 저장소의 backtest/
OUT_JSON = os.path.join(OUT_DIR, "latest_results.json")
WATCH_JSON = os.path.join(OUT_DIR, "gpt2_watch.json")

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

# ---- 주력 모의 감시: GPT 안2 (BTC/USDT 전용) ---------------------------------
G2_NAME = "GPT 안2"
G2_RSI_MAX = 40
G2_SL = 0.025          # 손절 2.5%
G2_TP = 0.04           # 익절 4.0%
G2_TRAIL = 0.025       # 트레일링 스톱 2.5%
G2_RECENT_DAYS = 90    # 경고 판정에 쓰는 최근 구간
G2_WARN_PF = 1.0       # 90일 PF 가 이 값 미만이면 중단 권고 (거래 G2_WARN_MIN_TRADES 회 이상일 때만)
G2_WARN_MDD = 20.0     # 90일 MDD 가 이 값 초과면 즉시 중단 권고
G2_WARN_MIN_TRADES = 10  # 90일 표본 거래가 이 값 미만이면 PF 판정은 '보류' (경고 누적 카운트 제외)
G2_CUM_START = "2025-01-01T00:00:00"   # 누적 성적의 시작 (OOS 검증과 같은 기준)
G2_CUM_CSV = "data/BTCUSDT_60m_cum.csv"
WARMUP_BARS = 300      # 180일 CSV 앞에 붙는 지표 워밍업 봉 수 (fetch_binance 와 동일)
WATCH_MAX_RUNS = 730   # 감시 이력 최대 보관 수 (약 2년)

# 2년 아웃오브샘플(2025-01-01~2026-06-19) · 전체 통합 기준 고정 참고값.
#   출처: work/backtest-2026-12-17/oos_results.md (2026-12-17 작성)
G2_OOS_REF = {
    "source": "oos_results.md (2026-12-17)",
    "btc": {
        "oos_2025_01_01_2026_06_19": {"trades": 60, "win_rate": 40.0, "total_return_pct": 10.89,
                                      "mdd_pct": 18.67, "profit_factor": 1.18},
        "full_2025_01_01_2026_12_16": {"trades": 76, "win_rate": 40.8, "total_return_pct": 13.77,
                                       "mdd_pct": 18.67, "profit_factor": 1.18},
    },
    "eth": {
        "oos_2025_01_01_2026_06_19": {"trades": 87, "win_rate": 26.4, "total_return_pct": -34.82,
                                      "mdd_pct": 35.67, "profit_factor": 0.61},
        "full_2025_01_01_2026_12_16": {"trades": 114, "win_rate": 31.6, "total_return_pct": -28.64,
                                       "mdd_pct": 36.03, "profit_factor": 0.73},
    },
}

SKIP_NOTE = {
    "ETH/USDT": {
        "reason": "2년 아웃오브샘플 검증 결과 -28.64%(PF 0.73) — 실거래·모의 추천에서 제외",
        "oos_full": G2_OOS_REF["eth"]["full_2025_01_01_2026_12_16"],
    },
    "ETH/KRW": {
        "reason": "ETH 계열은 2년 아웃오브샘플 검증 결과 부적합 — 모의 추천에서 제외",
        "oos_full": G2_OOS_REF["eth"]["full_2025_01_01_2026_12_16"],
    },
}


def load(path, start, end):
    path = path if os.path.isabs(path) else os.path.join(HERE, path)
    start_s = iso(start) if start is not None else None
    end_s = iso(end) if end is not None else None
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            ts_s = r["ts_utc"]
            if start_s is not None and ts_s < start_s:
                continue
            if end_s is not None and ts_s > end_s:
                continue
            rows.append(
                {
                    "ts": datetime.strptime(ts_s, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc),
                    "open": float(r["open"]),
                    "high": float(r["high"]),
                    "low": float(r["low"]),
                    "close": float(r["close"]),
                    "volume": float(r["volume"]),
                }
            )
    rows.sort(key=lambda x: x["ts"])
    return rows


def load_with_warmup(path, start, end):
    """창 앞의 워밍업 봉까지 포함해 읽고, 창의 첫 봉 인덱스를 함께 돌려준다."""
    rows = load(path, None, end)
    i0 = len(rows)
    for idx, r in enumerate(rows):
        if r["ts"] >= start:
            i0 = idx
            break
    return rows, i0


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
    if kind in ("A", "G2"):
        rsi_max = G2_RSI_MAX if kind == "G2" else 35
        e200 = ema(close, 200)
        r14 = rsi(close, 14)
        for i in range(n):
            if e200[i] is not None and r14[i] is not None:
                if close[i] > e200[i] and r14[i] <= rsi_max:
                    sig[i] = True
    else:
        mid, up = bollinger(close, 20, 2.0)
        vma = vol_ma(vol, 20)
        for i in range(n):
            if up[i] is not None and vma[i] is not None and vma[i] > 0:
                if close[i] > up[i] and vol[i] >= vma[i] * 1.5:
                    sig[i] = True
    return sig


def simulate(rows, sig, sl=SL_PCT, tp=TP_PCT, trail=None, i0=0, kind=""):
    """롱 전용 1포지션 백테스트.

    rows/sig 는 워밍업 봉까지 포함한 전체 배열이고, i0 부터 거래·자산평가를 시작한다.
    (지표는 워밍업 봉으로 미리 데워 두고, 거래는 창 안에서만 한다)
    trail=None 이면 고정 손절. 트레일링은 직전 캔들까지의 최고가 기준.
    """
    sig = list(sig)
    equity = START_EQUITY
    peak = equity
    mdd = 0.0
    trades = []
    curve = []  # (ts, equity)
    pos = None
    n = len(rows)

    for i in range(i0, n):
        r = rows[i]
        # 1) 보유 중이면 이번 캔들에서 청산 판정 (진입 캔들 포함)
        if pos is not None:
            fixed_stop = pos["entry_raw"] * (1 - sl) if sl else None
            stop_lv = fixed_stop
            if trail:
                tr_lv = pos["extreme"] * (1 - trail)
                stop_lv = tr_lv if stop_lv is None else max(stop_lv, tr_lv)
            tp_lv = pos["entry_raw"] * (1 + tp) if tp else None
            hit_sl = stop_lv is not None and r["low"] <= stop_lv
            hit_tp = tp_lv is not None and r["high"] >= tp_lv
            exit_price = None
            reason = None
            if hit_sl:  # 동시 도달 시 손절 우선
                exit_price = stop_lv
                reason = "TR" if (trail and (fixed_stop is None or abs(stop_lv - fixed_stop) > 1e-12)) else "SL"
            elif hit_tp:
                exit_price, reason = tp_lv, "TP"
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
            else:
                # 2) 트레일링 갱신 (청산 판정 후, 이번 캔들 고가 반영)
                if trail:
                    pos["extreme"] = max(pos["extreme"], r["high"])

        # 3) 포지션 없고 신호가 있으면 다음 캔들 시가 진입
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
                "extreme": entry_raw,
            }
            sig[i] = False  # 중복 진입 방지

        # 4) 자산 평가 (평가손익 반영)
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

    bars_counted = max(1, n - i0)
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
        "exposure_pct": round(exposed / bars_counted * 100, 1),
        "bars": bars_counted,
        "first_ts": rows[i0]["ts"].isoformat() if i0 < n else None,
        "last_ts": rows[n - 1]["ts"].isoformat() if n else None,
        "monthly_return_pct": month_ret,
        "trade_list": trades,
    }


def run_strategy(rows, kind, i0=0):
    if kind == "G2":
        return simulate(rows, signals(rows, kind), G2_SL, G2_TP, G2_TRAIL, i0, kind=kind)
    return simulate(rows, signals(rows, kind), SL_PCT, TP_PCT, None, i0, kind=kind)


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


# ---------------------------------------------------------------- GPT 안2 모의 감시
def _g2_warning_rule():
    return {
        "window_days": G2_RECENT_DAYS,
        "stop_if_profit_factor_below": G2_WARN_PF,
        "stop_if_mdd_above_pct": G2_WARN_MDD,
        "min_trades_for_pf": G2_WARN_MIN_TRADES,
        "text": (f"최근 {G2_RECENT_DAYS}일 MDD > {G2_WARN_MDD}% → 즉시 중단 권고 · "
                 f"거래 {G2_WARN_MIN_TRADES}회 이상에서 PF < {G2_WARN_PF} → 중단 권고 · "
                 f"거래 {G2_WARN_MIN_TRADES}회 미만이면 PF 판정 보류"),
    }


def _g2_params():
    return {
        "entry": f"종가 > EMA(200) and RSI(14) <= {G2_RSI_MAX}",
        "stop_loss_pct": -G2_SL * 100,
        "take_profit_pct": G2_TP * 100,
        "trailing_stop_pct": G2_TRAIL * 100,
        "max_positions": 1,
        "sizing": "전액 복리",
        "leverage": "없음",
        "market": "Binance BTC/USDT",
        "later_entry": "신호 캔들 종가 판정 → 다음 캔들 시가 진입",
        "trailing_rule": "직전 캔들까지의 최고가 ∓ 트레일% (손절선 = max(고정손절, 트레일선))",
    }


def _g2_summary(res):
    keep = ("trades", "win_rate", "total_return_pct", "mdd_pct", "profit_factor",
            "avg_hold_hours", "exposure_pct", "best_trade_pct", "worst_trade_pct",
            "bars", "first_ts", "last_ts")
    return {k: res.get(k) for k in keep}


def _g2_warning(recent):
    """최근 90일 성적 → 경고 판정.

    - 90일 MDD > 20%: 표본 수와 무관하게 즉시 중단 권고(WARN)
    - 90일 거래 >= 10회에서 PF < 1.0: 중단 권고(WARN)
    - 90일 거래 < 10회: PF 판정은 보류(HOLD) — 경고 누적 카운트(warn_runs·warn_streak)에 넣지 않는다
    """
    if not recent:
        return "UNKNOWN", ["90일 구간 데이터 없음"]
    trades = recent["trades"]
    pf = recent["profit_factor"]
    reasons = []
    if recent["mdd_pct"] > G2_WARN_MDD:
        reasons.append(f"90일 MDD {recent['mdd_pct']}% > {G2_WARN_MDD}%")
    if trades >= G2_WARN_MIN_TRADES:
        if isinstance(pf, (int, float)) and pf < G2_WARN_PF:
            reasons.append(f"90일 PF {pf} < {G2_WARN_PF}")
        return ("WARN" if reasons else "OK"), reasons
    # 표본 10회 미만: PF 로 중단 권고를 내지 않고 판정 보류로 표시
    pending = f"⏸️ 판정 보류 (표본 {trades}회 < {G2_WARN_MIN_TRADES}회)"
    if trades > 0 and isinstance(pf, (int, float)) and pf < G2_WARN_PF:
        pending += f" — 90일 PF {pf} < {G2_WARN_PF}"
    if reasons:
        reasons.append(pending)
        return "WARN", reasons
    return "HOLD", [pending]


def _load_watch():
    if os.path.exists(WATCH_JSON):
        try:
            with open(WATCH_JSON, encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict) and isinstance(d.get("history"), list):
                return d
        except (OSError, ValueError):
            pass
    return {"scheme": "gpt2-paper-watch-v1", "history": []}


def _save_watch(w):
    with open(WATCH_JSON, "w", encoding="utf-8") as f:
        json.dump(w, f, ensure_ascii=False, indent=2)


def update_watch(block):
    """이번 실행 결과를 누적 감시 이력에 추가하고 감시 현황 통계를 갱신한다."""
    w = _load_watch()
    hist = w["history"]
    run = {
        "run_at_utc": block["run_at_utc"],
        "window_utc": block["window_utc"],
        "d180": _g2_summary(block.get("latest_180d") or {}) if block.get("latest_180d") else None,
        "d90": _g2_summary(block.get("recent_90d") or {}) if block.get("recent_90d") else None,
        "cum": ({k: block["cumulative"].get(k) for k in
                 ("total_return_pct", "mdd_pct", "profit_factor", "trades")}
                if block.get("cumulative") else None),
        "status": block["status"],
        "reasons": block["reasons"],
    }
    # 같은 데이터 창으로 다시 돌린 경우(수동 재실행) 마지막 기록을 교체
    if hist and hist[-1].get("window_utc") == run["window_utc"]:
        hist[-1] = run
    else:
        hist.append(run)
    if len(hist) > WATCH_MAX_RUNS:
        del hist[: len(hist) - WATCH_MAX_RUNS]
    w["strategy"] = f"{G2_NAME} — BTC/USDT 전용 모의 감시"
    w["params"] = _g2_params()
    w["warning_rule"] = _g2_warning_rule()
    w["first_run_utc"] = hist[0]["run_at_utc"] if hist else None
    w["last_run_utc"] = hist[-1]["run_at_utc"] if hist else None
    w["runs_total"] = len(hist)
    w["days_tracked"] = len({h["run_at_utc"][:10] for h in hist})
    w["warn_runs"] = sum(1 for h in hist if h["status"] == "WARN")
    w["hold_runs"] = sum(1 for h in hist if h["status"] == "HOLD")
    w["warn_count"] = sum(1 for h in hist if h["status"] == "WARN")
    streak = 0
    for h in reversed(hist):
        if h["status"] == "WARN":
            streak += 1
        else:
            break
    w["warn_streak"] = streak
    last_warn = next((h["run_at_utc"] for h in reversed(hist) if h["status"] == "WARN"), None)
    w["last_warn_utc"] = last_warn
    w["status"] = hist[-1]["status"] if hist else "UNKNOWN"
    w["recent_runs"] = [
        {"run_at_utc": h["run_at_utc"], "status": h["status"],
         "d180_return_pct": (h.get("d180") or {}).get("total_return_pct"),
         "d90_pf": (h.get("d90") or {}).get("profit_factor"),
         "d90_mdd_pct": (h.get("d90") or {}).get("mdd_pct")}
        for h in hist[-7:]
    ]
    _save_watch(w)
    return {k: v for k, v in w.items() if k not in ("history", "params", "recent_runs")} | {
        "recent_runs": w["recent_runs"],
    }


def build_gpt2(start, end, skipped):
    """GPT 안2(BTC/USDT 전용)의 최신 180일·최근 90일·누적 성적과 경고 판정."""
    block = {
        "name": G2_NAME,
        "market": "Binance BTC/USDT",
        "params": _g2_params(),
        "warning_rule": _g2_warning_rule(),
        "run_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "window_utc": [iso(start), iso(end)],
        "latest_180d": None,
        "recent_90d": None,
        "cumulative": None,
        "cumulative_window_utc": None,
        "status": "UNKNOWN",
        "reasons": [],
        "excluded": SKIP_NOTE,
        "oos_reference": G2_OOS_REF,
    }

    path = os.path.join(HERE, "data/BTCUSDT_60m.csv")
    if os.path.exists(path):
        rows, i0 = load_with_warmup(path, start, end)
        if i0 < len(rows):
            sig = signals(rows, "G2")
            block["latest_180d"] = run_strategy(rows, "G2", i0=i0)
            r90_start = max(start, end - timedelta(hours=G2_RECENT_DAYS * 24 - 1))
            i90 = next((k for k, r in enumerate(rows) if r["ts"] >= r90_start), len(rows))
            block["recent_90d"] = simulate(rows, sig, G2_SL, G2_TP, G2_TRAIL, i90, kind="G2")
            block["recent_90d"]["window_utc"] = [iso(r90_start), iso(end)]
            print(f"== [GPT 안2] BTC/USDT 180일 trades {block['latest_180d']['trades']} "
                  f"ret {block['latest_180d']['total_return_pct']}% "
                  f"MDD {block['latest_180d']['mdd_pct']}% PF {block['latest_180d']['profit_factor']}")
            print(f"   [GPT 안2] BTC/USDT 90일  trades {block['recent_90d']['trades']} "
                  f"ret {block['recent_90d']['total_return_pct']}% "
                  f"MDD {block['recent_90d']['mdd_pct']}% PF {block['recent_90d']['profit_factor']}")
        else:
            skipped.append({"venue": "Binance", "label": "BTC/USDT", "reason": "GPT 안2: 창 안 데이터 없음"})
    else:
        skipped.append({"venue": "Binance", "label": "BTC/USDT", "reason": "GPT 안2: 데이터 없음 (수집 실패)"})

    cum_path = os.path.join(HERE, G2_CUM_CSV)
    if os.path.exists(cum_path):
        cum_start = datetime.strptime(G2_CUM_START, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
        rows_c, i0c = load_with_warmup(cum_path, cum_start, end)
        if i0c < len(rows_c):
            block["cumulative"] = run_strategy(rows_c, "G2", i0=i0c)
            block["cumulative_window_utc"] = [iso(rows_c[i0c]["ts"]), iso(rows_c[-1]["ts"])]
            c = block["cumulative"]
            print(f"== [GPT 안2] 누적 {block['cumulative_window_utc'][0][:10]}~{block['cumulative_window_utc'][1][:10]} "
                  f"trades {c['trades']} ret {c['total_return_pct']}% MDD {c['mdd_pct']}% PF {c['profit_factor']}")
        else:
            block["cumulative_error"] = "누적 구간 데이터 없음"
    else:
        block["cumulative_error"] = "누적 데이터 파일 없음 (수집 실패 또는 미실행)"

    status, reasons = _g2_warning(block["recent_90d"])
    block["status"] = status
    block["status_text"] = {
        "OK": "정상 — 계속 모의 감시",
        "WARN": "중단 권고 — 90일 기준 초과",
        "HOLD": "판정 보류 — 90일 표본 부족",
        "UNKNOWN": "판정 불가 — 데이터 부족",
    }.get(status, status)
    if status == "HOLD" and block.get("recent_90d"):
        block["status_text"] = (f"판정 보류 — 90일 표본 {block['recent_90d']['trades']}회 "
                                f"(< {G2_WARN_MIN_TRADES}회)")
    block["reasons"] = reasons
    block["watch"] = update_watch(block)
    return block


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

    out["gpt2"] = build_gpt2(start, end, skipped)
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
