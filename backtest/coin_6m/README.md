# 코인 6개월 백테스트 (자동 실행) — GPT 안2(BTC 전용) 모의 감시

최근 180일 1시간봉 데이터로 **GPT 안2(BTC/USDT 전용) 모의 감시**를 매일 돌리고,
기준선 전략 A·B의 성적과 함께 `backtest/latest_results.md`·`backtest/latest_results.json`으로 갱신한다.

- 실행: 매일 09:00 KST (GitHub Actions `.github/workflows/coin-backtest.yml`, `cron: '0 0 * * *'`) + 수동 실행(workflow_dispatch)
- 데이터: Binance `data-api.binance.vision` BTCUSDT·ETHUSDT, Upbit `api.upbit.com` KRW-BTC·KRW-ETH
- 수집과 백테스트는 매 실행 시 '마지막으로 마감된 UTC 1시간봉' 기준 최근 180일로 창을 다시 계산한다 (`window.py`)
- 표준 라이브러리만 사용 (별도 pip 설치 없음)
- API 키·비밀값 없음 (공개 시세 API만 호출)

## 주력 모의 감시: GPT 안2 (BTC/USDT 전용)

| 항목 | 값 |
|---|---|
| 진입 | 종가 > EMA(200) **그리고** RSI(14) ≤ 40 |
| 손절 | -2.5% (고정) |
| 익절 | +4.0% |
| 트레일링 스톱 | 2.5% — 직전 캔들까지의 최고가 ∓ 2.5%, 손절선은 max(고정손절, 트레일선) |
| 포지션 | 1개 · 전액 복리 · 레버리지 없음 |
| 비용 | 수수료 0.1% + 슬리피지 0.05% (왕복 0.15%) |
| 대상 | **Binance BTC/USDT 단일** — ETH 계열은 2년 아웃오브샘플 검증에서 부적합(−28.64% · PF 0.73)으로 실거래·모의 추천에서 제외 |

- **경고(중단 권고) 기준**: 최근 90일 백테스트에서 `MDD > 20%` → 즉시 `⛔ 중단 권고` · `거래 10회 이상`에서 `PF < 1.0` → `⛔ 중단 권고` · `거래 10회 미만`이면 PF 판정은 `⏸️ 판정 보류 (표본 N회 < 10회)`로 표시하고 경고 누적 카운트(`warn_count`·`warn_runs`)에 넣지 않는다
- **누적 성적**: 매 실행마다 2025-01-01부터 실행일까지 같은 규칙으로 다시 계산해 기록 (2년 아웃오브샘플 보고서 `+13.77% · MDD 18.67% · PF 1.18 · 76회`와 같은 구간·같은 규칙)
- **누적 감시 이력**: 실행 결과를 `backtest/gpt2_watch.json`에 쌓아 감시 일수·경고 횟수·연속 경고·최근 7회 추이를 리포트에 남긴다 (같은 데이터 창을 재실행하면 마지막 기록을 교체)
- 지표 워밍업: 180일 창 앞 300봉(수집된 워밍업 구간)으로 EMA200·RSI를 미리 계산하고, 거래는 창 안에서만 한다. A·B는 기존과 동일하게 워밍업 없이 돌려 과거 수치가 바뀌지 않는다.

## 파일

| 파일 | 설명 |
|---|---|
| `window.py` | 롤링 180일 창 계산 (수집·백테스트 공용) |
| `fetch_binance.py` | Binance 1시간봉 수집 → `data/*.csv` (+ 누적용 BTCUSDT 장기 시계열 `data/BTCUSDT_60m_cum.csv`) |
| `fetch_data.py` | Upbit 1시간봉 수집 → `data/*.csv` |
| `backtest.py` | GPT 안2 + 기준선 A/B, 90일 경고 판정, 감시 이력 갱신 → `backtest/latest_results.json`, `backtest/gpt2_watch.json` |
| `gen_report.py` | 결과 JSON → `backtest/latest_results.md` |
| `run_daily.py` | 수집 → 백테스트 → 리포트 전체 파이프라인 |
| `data/` | 실행 시 생성되는 CSV (gitignore, 커밋 안 됨) |

## 로컬 실행

```bash
python3 backtest/coin_6m/run_daily.py
```

끝 시각을 고정하려면: `BACKTEST_WINDOW_END=2026-12-16T13:00:00 python3 backtest/coin_6m/run_daily.py`

## 전략 조건 (요약)

- 진입 A(기준선): 종가 > EMA(200) 이고 RSI(14) ≤ 35 / B(기준선): 종가 > 볼린저 상단(20, 2.0) 이고 거래량 ≥ 20봉 평균 × 1.5
- A/B 비용: 수수료 0.1% + 슬리피지 0.05% (왕복) / 손절 -3% / 익절 +6% / 1포지션 전액 복리
- 신호 캔들 종가 판정 → 다음 캔들 시가 진입, 같은 캔들에서 손절·익절 동시 도달 시 손절 우선
- 백테스트 결과는 과거 데이터 검증이며 미래 수익을 보장하지 않는다. 실거래 전환은 모의 감시 결과(경고 기준)로 판단한다.
