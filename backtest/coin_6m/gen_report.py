#!/usr/bin/env python3
"""results JSON -> 보고용 마크다운 요약 (latest_results.md)."""
import json
import os

from window import DAYS

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.dirname(HERE)          # 저장소의 backtest/
IN_JSON = os.path.join(OUT_DIR, "latest_results.json")
OUT_MD = os.path.join(OUT_DIR, "latest_results.md")
NAME = {"A": "A 추세추종 눌림목", "B": "B 변동성 돌파"}


def _rng(vals, fmt="{:.2f}"):
    if not vals:
        return "-"
    lo, hi = min(vals), max(vals)
    return fmt.format(lo) if lo == hi else f"{fmt.format(lo)} ~ {fmt.format(hi)}"


def build_report(d):
    meta = d["meta"]
    lines = []
    A = lines.append

    A("# 코인 자동매매 6개월 백테스트 결과\n")
    A(f"- 생성 시각(UTC): {meta.get('generated_at_utc', '-')}")
    A(f"- 기간(UTC): {meta['window_utc'][0]} ~ {meta['window_utc'][1]} (약 {meta.get('window_days', DAYS)}일)")
    A(f"- 비용: 수수료 {meta['costs']['fee_roundtrip_pct']}% + 슬리피지 {meta['costs']['slippage_roundtrip_pct']}% (왕복) → 편도 {meta['costs']['per_leg_pct']}%")
    A(f"- 리스크: 손절 {meta['risk']['stop_loss_pct']}% / 익절 +{meta['risk']['take_profit_pct']}% / 최대 1포지션 전액 복리 / 한 캔들 동시 도달 시 {meta['risk']['same_candle_sl_tp']}")
    A(f"- 진입 규칙: {meta['entry_rule']} (룩어헤드 없음)")
    A("- 데이터: Binance 공개 시장데이터 미러(data-api.binance.vision) BTC/USDT·ETH/USDT, Upbit 공개 API KRW-BTC·KRW-ETH 교차 검증")
    A("- 실행: GitHub Actions `coin-backtest.yml` — 매일 09:00(KST) 자동 실행 + 수동 실행(workflow_dispatch)\n")

    quality = meta.get("data_quality") or {}
    if quality:
        parts = []
        for venue, markets in quality.items():
            for sym, q in markets.items():
                parts.append(
                    f"{venue} {sym} {q.get('bars', 0):,}봉(결측 {q.get('missing_bars', 0)}·중복 {q.get('duplicates', 0)}·OHLC 오류 {q.get('ohlc_violations', 0)})"
                )
        if parts:
            A("- 데이터 검증: " + " / ".join(parts))

    skipped = meta.get("skipped") or []
    if skipped:
        A("- **제외된 시장**: " + "; ".join(f"{s['venue']} {s['label']} — {s['reason']}" for s in skipped))
    errors = meta.get("fetch_errors") or []
    if errors:
        A("- **수집 오류**: " + "; ".join(errors))
    if quality or skipped or errors:
        A("")

    if not d.get("venues"):
        A("## 결과 없음\n")
        A("이번 실행에서는 백테스트를 돌릴 데이터를 확보하지 못했습니다. 위 오류 메시지를 확인하세요.")
        return "\n".join(lines) + "\n"

    A("## 요약표\n")
    A("| 거래소 | 종목 | 전략 | 거래 횟수 | 승률 | 총 수익률 | MDD | 손익비(PF) | B&H 수익률 | B&H MDD |")
    A("|---|---|---|---:|---:|---:|---:|---:|---:|---:|")
    for venue, v in d["venues"].items():
        for label, m in v["markets"].items():
            b = m["buy_and_hold"]
            for k in ("A", "B"):
                s = m["strategies"][k]
                A(f"| {venue} | {label} | {NAME[k]} | {s['trades']} | {s['win_rate']}% | {s['total_return_pct']}% | "
                  f"{s['mdd_pct']}% | {s['profit_factor']} | {b['total_return_pct']}% | {b['mdd_pct']}% |")
            A(f"| {venue} | {label} | **B&H 단순보유** | 1 | - | **{b['total_return_pct']}%** | **{b['mdd_pct']}%** | - | - | - |")
    A("")

    A("## 상세\n")
    A("| 거래소 | 종목 | 전략 | 봉 수 | 평균 거래수익 | 최고/최저 거래 | 평균 보유 | 시장 노출 | 최종 자산(100만 시작) |")
    A("|---|---|---|---:|---:|---|---:|---:|---:|")
    for venue, v in d["venues"].items():
        for label, m in v["markets"].items():
            for k in ("A", "B"):
                s = m["strategies"][k]
                A(f"| {venue} | {label} | {k} | {m['bars']} | {s['avg_trade_pct']}% | {s['best_trade_pct']}% / {s['worst_trade_pct']}% | "
                  f"{s['avg_hold_hours']}h | {s['exposure_pct']}% | {s['final_equity']:,.0f} |")
            b = m["buy_and_hold"]
            A(f"| {venue} | {label} | B&H | {m['bars']} | - | - | - | 100% | {b['final_equity']:,.0f} |")
    A("")

    A("## 월별 수익률 (월말 평가손익, %)\n")
    for venue, v in d["venues"].items():
        for label, m in v["markets"].items():
            months = sorted(m["strategies"]["A"]["monthly_return_pct"])
            A(f"**{venue} {label}**\n")
            A("| 월 | A | B |")
            A("|---|---:|---:|")
            for mo in months:
                A(f"| {mo} | {m['strategies']['A']['monthly_return_pct'][mo]} | {m['strategies']['B']['monthly_return_pct'][mo]} |")
            A("")

    # 자동 요약 (숫자에서 계산 — 매 실행마다 갱신)
    leg = meta["costs"]["per_leg_pct"] / 100
    sl = meta["risk"]["stop_loss_pct"] / 100
    tp = meta["risk"]["take_profit_pct"] / 100
    sl_net = (1 + sl) / (1 + leg) * (1 - leg) - 1
    tp_net = (1 + tp) / (1 + leg) * (1 - leg) - 1
    be = abs(sl_net) / (abs(sl_net) + tp_net) * 100

    markets = [(venue, label, m) for venue, v in d["venues"].items() for label, m in v["markets"].items()]
    A("## 자동 요약\n")
    A(f"- 비용 반영 실질 손절 {sl_net * 100:.2f}% / 익절 +{tp_net * 100:.2f}% → 손익분기 승률 약 **{be:.1f}%**")
    for k in ("A", "B"):
        ss = [m["strategies"][k] for _, _, m in markets]
        pos = [f"{venue} {label}" for venue, label, m in markets if m["strategies"][k]["total_return_pct"] > 0]
        avg = sum(s["total_return_pct"] for s in ss) / len(ss)
        A(f"- 전략 {NAME[k]}: {len(markets)}개 시장 중 플러스 {len(pos)}개"
          + (f"({', '.join(pos)})" if pos else "")
          + f", 평균 수익률 {avg:+.2f}%, 승률 {_rng([s['win_rate'] for s in ss])}%, MDD {_rng([s['mdd_pct'] for s in ss])}%")
    bh = [m["buy_and_hold"] for _, _, m in markets]
    avg_bh = sum(b["total_return_pct"] for b in bh) / len(bh)
    A(f"- 단순보유(B&H): 평균 수익률 {avg_bh:+.2f}%, MDD {_rng([b['mdd_pct'] for b in bh])}%")
    A("- 위 수치는 해당 180일 구간의 과거 데이터 백테스트이며 미래 수익을 보장하지 않습니다.")
    return "\n".join(lines) + "\n"


def main():
    with open(IN_JSON, encoding="utf-8") as f:
        d = json.load(f)
    md = build_report(d)
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write(md)
    print(md)
    return md


if __name__ == "__main__":
    main()
