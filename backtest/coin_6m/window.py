#!/usr/bin/env python3
"""롤링 백테스트 창(최근 180일, UTC 1시간봉) 공용 모듈.

데이터 수집과 백테스트가 같은 기간을 쓰도록 한 곳에서 창을 계산한다.
종료 시각은 '마지막으로 완전히 마감된 UTC 1시간봉의 시각'이다.
필요할 때 환경변수 BACKTEST_WINDOW_END (예: 2026-12-16T13:00:00)로 끝 시각을 고정할 수 있다.
"""
import os
from datetime import datetime, timedelta, timezone

DAYS = 180
HOURS = DAYS * 24          # 4,320시간
WARMUP_BARS = 300          # EMA200 등 지표 워밍업용 추가 봉 수
FMT = "%Y-%m-%dT%H:%M:%S"


def parse_utc(s):
    return datetime.strptime(s[:19], FMT).replace(tzinfo=timezone.utc)


def get_window():
    """양끝 포함 최근 180일 창 (start, end)을 UTC datetime으로 반환."""
    override = os.environ.get("BACKTEST_WINDOW_END", "").strip()
    if override:
        end = parse_utc(override)
    else:
        now = datetime.now(timezone.utc)
        end = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
    start = end - timedelta(hours=HOURS - 1)   # 양끝 포함 4,320봉 = 180일
    return start, end


def iso(dt):
    return dt.strftime(FMT)
