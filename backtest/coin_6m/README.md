# 코인 6개월 백테스트 (자동 실행)

최근 180일 1시간봉 데이터로 두 전략(A 추세추종 눌림목 / B 변동성 돌파)을 백테스트하고
결과를 `backtest/latest_results.md`·`backtest/latest_results.json`으로 갱신한다.

- 실행: 매일 09:00 KST (GitHub Actions `.github/workflows/coin-backtest.yml`, `cron: '0 0 * * *'`) + 수동 실행(workflow_dispatch)
- 데이터: Binance `data-api.binance.vision` BTCUSDT·ETHUSDT, Upbit `api.upbit.com` KRW-BTC·KRW-ETH
- 수집과 백테스트는 매 실행 시 '마지막으로 마감된 UTC 1시간봉' 기준 최근 180일로 창을 다시 계산한다 (`window.py`)
- 표준 라이브러리만 사용 (별도 pip 설치 없음)
- API 키·비밀값 없음 (공개 시세 API만 호출)

## 파일

| 파일 | 설명 |
|---|---|
| `window.py` | 롤링 180일 창 계산 (수집·백테스트 공용) |
| `fetch_binance.py` | Binance 1시간봉 수집 → `data/*.csv` |
| `fetch_data.py` | Upbit 1시간봉 수집 → `data/*.csv` |
| `backtest.py` | 전략 A/B 및 단순보유 백테스트 → `backtest/latest_results.json` |
| `gen_report.py` | 결과 JSON → `backtest/latest_results.md` |
| `run_daily.py` | 수집 → 백테스트 → 리포트 전체 파이프라인 |
| `data/` | 실행 시 생성되는 CSV (gitignore, 커밋 안 됨) |

## 로컬 실행

```bash
python3 backtest/coin_6m/run_daily.py
```

끝 시각을 고정하려면: `BACKTEST_WINDOW_END=2026-12-16T13:00:00 python3 backtest/coin_6m/run_daily.py`

## 전략 조건 (요약)

- 진입 A: 종가 > EMA(200) 이고 RSI(14) ≤ 35 / B: 종가 > 볼린저 상단(20, 2.0) 이고 거래량 ≥ 20봉 평균 × 1.5
- 비용: 수수료 0.1% + 슬리피지 0.05% (왕복) / 손절 -3% / 익절 +6% / 1포지션 전액 복리
- 신호 캔들 종가 판정 → 다음 캔들 시가 진입, 같은 캔들에서 손절·익절 동시 도달 시 손절 우선
