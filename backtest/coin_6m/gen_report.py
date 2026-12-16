#!/usr/bin/env python3
"""results JSON -> 보고용 마크다운 요약 (latest_results.md)."""
import json
import os

from window import DAYS

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.dirname(HERE)          # 저장소의 backtest/
IN_JSON = os.path.join(OUT_DIR, "latest_results.json")
OUT_MD = os.path.join(OUT_DIR, "latest_results.md")
NAME = {"A": "A 추세추종 눌림목", "B": "B 변동성 돌파", "G2": "🎯 GPT 안2 (BTC 전용)"}
EXCLUDED_MARKET = {"ETH/USDT", "ETH/KRW"}
STATUS_ICON = {"OK": "✅", "WARN": "⛔", "HOLD": "⏸️", "UNKNOWN": "⚠️"}


def _rng(vals, fmt="{:.2f}"):
    if not vals:
        return "-"
    lo, hi = min(vals), max(vals)
    return fmt.format(lo) if lo == hi else f"{fmt.format(lo)} ~ {fmt.format(hi)}"


def _pct(v):
    if v is None:
        return "-"
    return f"{v:+}%" if isinstance(v, (int, float)) else f"{v}%"


def _g2_block(d, A):
    """맨 앞의 주력 모의 감시 섹션."""
    g = d.get("gpt2")
    if not g:
        return
    status = g.get("status", "UNKNOWN")
    icon = STATUS_ICON.get(status, "•")
    A(f"## {icon} 주력 모의 감시 — GPT 안2 (BTC/USDT 전용)\n")
    A(f"**상태: {g.get('status_text', status)}**  ")
    A(f"경고 기준: {g['warning_rule']['text']}")
    if g.get("reasons"):
        A("")
        reason_label = {"WARN": "**경고 사유**: ", "HOLD": "**판정**: ", "UNKNOWN": "**사유**: "}.get(
            status, "**사유**: ")
        A(reason_label + " · ".join(g["reasons"]))
    p = g["params"]
    A("")
    A(f"- 전략: {p['entry']} / 손절 {abs(p['stop_loss_pct'])}% / 익절 +{p['take_profit_pct']}% / "
      f"트레일링 {p['trailing_stop_pct']}% / 1포지션 전액 복리 · 레버리지 없음")
    A(f"- 시장: {p['market']} (**BTC 전용** — ETH 계열은 아래 '모의 추천 제외' 참고)")
    A(f"- 진입: {p['later_entry']} · 트레일링: {p['trailing_rule']}")

    A("")
    A("### 최신 6개월 · 최근 90일\n")
    A("| 구간 | 거래 | 승률 | 수익률 | MDD | PF | 평균보유 | 시장노출 |")
    A("|---|---:|---:|---:|---:|---:|---:|---:|")
    r180 = g.get("latest_180d")
    if r180:
        A(f"| 최근 180일(6개월) | {r180['trades']} | {r180['win_rate']}% | {_pct(r180['total_return_pct'])} | "
          f"{r180['mdd_pct']}% | {r180['profit_factor']} | {r180['avg_hold_hours']}h | {r180['exposure_pct']}% |")
    r90 = g.get("recent_90d")
    if r90:
        A(f"| 최근 90일 (경고 판정) | {r90['trades']} | {r90['win_rate']}% | {_pct(r90['total_return_pct'])} | "
          f"{r90['mdd_pct']}% | {r90['profit_factor']} | {r90['avg_hold_hours']}h | {r90['exposure_pct']}% |")
    if r180:
        bh = None
        for venue, v in (d.get("venues") or {}).items():
            m = v["markets"].get("BTC/USDT")
            if m:
                bh = m["buy_and_hold"]
        if bh:
            A("")
            A(f"- 같은 180일 구간 단순보유(B&H): {_pct(bh['total_return_pct'])} (MDD {bh['mdd_pct']}%)")

    A("")
    A("### 누적 (실행마다 갱신)\n")
    c = g.get("cumulative")
    win = g.get("cumulative_window_utc")
    if c:
        A(f"- 구간: {win[0]} ~ {win[1]} ({c['bars']:,}봉)")
        A(f"- 거래 {c['trades']}회 · 승률 {c['win_rate']}% · 수익률 **{_pct(c['total_return_pct'])}** · "
          f"MDD {c['mdd_pct']}% · PF {c['profit_factor']} · 평균보유 {c['avg_hold_hours']}h")
    else:
        A(f"- 누적 계산 불가: {g.get('cumulative_error', '데이터 없음')}")
    ref = (g.get("oos_reference") or {}).get("btc", {}).get("full_2025_01_01_2026_12_16")
    if ref:
        A(f"- 2년 아웃오브샘플 검증값(2026-12-17 보고서): {_pct(ref['total_return_pct'])} · "
          f"MDD {ref['mdd_pct']}% · PF {ref['profit_factor']} · {ref['trades']}회 — 위 누적 수치는 같은 규칙을 "
          f"실행일까지 연장한 값")

    w = g.get("watch") or {}
    if w:
        A("")
        A("### 누적 감시 이력 (`backtest/gpt2_watch.json`)\n")
        A(f"- 감시 시작: {w.get('first_run_utc') or '-'} · 기록 {w.get('days_tracked', 0)}일/{w.get('runs_total', 0)}회 · "
          f"경고 {w.get('warn_runs', 0)}회 · 연속 경고 {w.get('warn_streak', 0)}회 · "
          f"판정 보류 {w.get('hold_runs', 0)}회")
        A(f"- 마지막 경고: {w.get('last_warn_utc') or '없음'}")
        runs = w.get("recent_runs") or []
        if runs:
            A("")
            A("| 실행(UTC) | 상태 | 180일 수익률 | 90일 PF | 90일 MDD |")
            A("|---|---|---:|---:|---:|")
            for r in runs:
                A(f"| {r['run_at_utc']} | {STATUS_ICON.get(r['status'], '•')} {r['status']} | "
                  f"{_pct(r.get('d180_return_pct'))} | {r.get('d90_pf', '-')} | {r.get('d90_mdd_pct', '-')}% |")

    A("")
    A("### ⛔ 모의 추천 제외\n")
    for label, note in (g.get("excluded") or {}).items():
        oos = note.get("oos_full") or {}
        A(f"- **{label}**: {note['reason']}"
          + (f" (2년 {_pct(oos.get('total_return_pct'))} · MDD {oos.get('mdd_pct')}% · PF {oos.get('profit_factor')})"
             if oos else ""))
    A("")


def build_report(d):
    meta = d["meta"]
    lines = []
    A = lines.append

    A("# 코인 자동매매 6개월 백테스트 결과\n")
    A(f"- 생성 시각(UTC): {meta.get('generated_at_utc', '-')}")
    A(f"- 기간(UTC): {meta['window_utc'][0]} ~ {meta['window_utc'][1]} (약 {meta.get('window_days', DAYS)}일)")
    A(f"- 비용: 수수료 {meta['costs']['fee_roundtrip_pct']}% + 슬리피지 {meta['costs']['slippage_roundtrip_pct']}% (왕복) → 편도 {meta['costs']['per_leg_pct']}%")
    A(f"- A/B 리스크: 손절 {meta['risk']['stop_loss_pct']}% / 익절 +{meta['risk']['take_profit_pct']}% / 최대 1포지션 전액 복리 / 한 캔들 동시 도달 시 {meta['risk']['same_candle_sl_tp']}")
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
    cum_q = meta.get("cumulative_data") or {}
    if cum_q:
        A(f"- 누적 시계열(BTCUSDT): {cum_q.get('bars', 0):,}봉 {str(cum_q.get('first_utc'))[:16]} ~ "
          f"{str(cum_q.get('last_utc'))[:16]}(결측 {cum_q.get('missing_bars', 0)}·중복 {cum_q.get('duplicates', 0)}·"
          f"OHLC 오류 {cum_q.get('ohlc_violations', 0)})")
    elif meta.get("cumulative_error"):
        A(f"- **누적 시계열 수집 실패**: {meta['cumulative_error']}")

    skipped = meta.get("skipped") or []
    if skipped:
        A("- **제외된 시장**: " + "; ".join(f"{s['venue']} {s['label']} — {s['reason']}" for s in skipped))
    errors = meta.get("fetch_errors") or []
    if errors:
        A("- **수집 오류**: " + "; ".join(errors))
    A("")

    _g2_block(d, A)

    if not d.get("venues"):
        A("## 결과 없음\n")
        A("이번 실행에서는 백테스트를 돌릴 데이터를 확보하지 못했습니다. 위 오류 메시지를 확인하세요.")
        return "\n".join(lines) + "\n"

    A("## 참고 전략 요약표 (A·B는 기준선)\n")
    A("| 거래소 | 종목 | 전략 | 거래 횟수 | 승률 | 총 수익률 | MDD | 손익비(PF) | B&H 수익률 | B&H MDD |")
    A("|---|---|---|---:|---:|---:|---:|---:|---:|---:|")
    for venue, v in d["venues"].items():
        for label, m in v["markets"].items():
            b = m["buy_and_hold"]
            mark = " ⚠️제외" if label in EXCLUDED_MARKET else ""
            for k in ("A", "B"):
                s = m["strategies"][k]
                A(f"| {venue} | {label}{mark} | {NAME[k]} | {s['trades']} | {s['win_rate']}% | {s['total_return_pct']}% | "
                  f"{s['mdd_pct']}% | {s['profit_factor']} | {b['total_return_pct']}% | {b['mdd_pct']}% |")
            A(f"| {venue} | {label}{mark} | **B&H 단순보유** | 1 | - | **{b['total_return_pct']}%** | **{b['mdd_pct']}%** | - | - | - |")
    g2 = (d.get("gpt2") or {}).get("latest_180d")
    if g2:
        b = d["venues"].get("Binance", {}).get("markets", {}).get("BTC/USDT", {}).get("buy_and_hold")
        A(f"| Binance | BTC/USDT | **{NAME['G2']}** | {g2['trades']} | {g2['win_rate']}% | "
          f"**{_pct(g2['total_return_pct'])}** | {g2['mdd_pct']}% | {g2['profit_factor']} | "
          f"{b['total_return_pct'] if b else '-'}% | {b['mdd_pct'] if b else '-'}% |")
    A("")

    A("## 상세\n")
    A("| 거래소 | 종목 | 전략 | 봉 수 | 평균 거래수익 | 최고/최저 거래 | 평균 보유 | 시장 노출 | 최종 자산(100만 시작) |")
    A("|---|---|---|---:|---:|---|---:|---:|---:|")
    for venue, v in d["venues"].items():
        for label, m in v["markets"].items():
            mark = " ⚠️제외" if label in EXCLUDED_MARKET else ""
            for k in ("A", "B"):
                s = m["strategies"][k]
                A(f"| {venue} | {label}{mark} | {k} | {m['bars']} | {s['avg_trade_pct']}% | {s['best_trade_pct']}% / {s['worst_trade_pct']}% | "
                  f"{s['avg_hold_hours']}h | {s['exposure_pct']}% | {s['final_equity']:,.0f} |")
            b = m["buy_and_hold"]
            A(f"| {venue} | {label}{mark} | B&H | {m['bars']} | - | - | - | 100% | {b['final_equity']:,.0f} |")
    if g2:
        A(f"| Binance | BTC/USDT | 🎯 GPT 안2 | {g2['bars']} | {g2['avg_trade_pct']}% | {g2['best_trade_pct']}% / {g2['worst_trade_pct']}% | "
          f"{g2['avg_hold_hours']}h | {g2['exposure_pct']}% | {g2['final_equity']:,.0f} |")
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
    A(f"- A 기준 비용 반영 실질 손절 {sl_net * 100:.2f}% / 익절 +{tp_net * 100:.2f}% → 손익분기 승률 약 **{be:.1f}%**")
    if g2:
        A(f"- 🎯 GPT 안2(BTC/USDT 전용): 180일 {_pct(g2['total_return_pct'])} (MDD {g2['mdd_pct']}% · PF {g2['profit_factor']} · "
          f"{g2['trades']}회) → 상태 {STATUS_ICON.get((d.get('gpt2') or {}).get('status'), '•')} "
          f"{(d.get('gpt2') or {}).get('status_text', '-')}")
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
    A("- 위 수치는 해당 구간의 과거 데이터 백테스트이며 미래 수익을 보장하지 않습니다. 실거래 전환은 모의 감시 결과로 판단합니다.")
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
