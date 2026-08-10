"""One-time historical pull of SPY 30-min and 1-min bars from Interactive
Brokers, writing directly to the dataset paths the rest of the pipeline
expects.

This script is run once, by hand, before starting the Plutus pipeline.

START and END are fixed, hardcoded dates for reproducible results.

Chunk sizes (1 month per request for 30-min bars, 1 day per request for
1-min bars) and pacing (no more than 60 requests per rolling 10-minute
window) follow IBKR's historical data limitations at
interactivebrokers.github.io/tws-api/historical_limitations.html.

Expect 3.5–4+ hours of wall-clock time.

Requires IB Gateway or TWS.

Usage:
    uv run --with ib_async python scripts/fetch_ibkr_data.py
"""

from __future__ import annotations

import time
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
from ib_async import IB, Stock, util

HOST = "127.0.0.1"
PORT = 4002  # IB Gateway paper default. Different for TWS or live accounts, see IBKR docs.
CLIENT_ID = 13

SYMBOL = "SPY"
ET = ZoneInfo("America/New_York")
END = datetime(2026, 8, 6, 16, 0, 0, tzinfo=ET)
START = datetime(2021, 8, 6, 16, 0, 0, tzinfo=ET)  # ~5 years of data

OUT_DIR = Path(__file__).resolve().parent.parent / "data"

MAX_REQUESTS_PER_WINDOW = 60
WINDOW_SECONDS = 600
SAFETY_MARGIN_SECONDS = 8
PER_REQUEST_PAUSE_SECONDS = 0.5


class Pacer:
    """Keeps requests under 60-per-rolling-10-minutes."""

    def __init__(self, max_requests: int, window_seconds: int):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.timestamps: deque[float] = deque()

    def wait_for_slot(self) -> None:
        now = time.monotonic()
        while self.timestamps and now - self.timestamps[0] > self.window_seconds:
            self.timestamps.popleft()
        if len(self.timestamps) >= self.max_requests:
            sleep_for = self.window_seconds - (now - self.timestamps[0]) + SAFETY_MARGIN_SECONDS
            print(f"    [pacer] hit {self.max_requests}/{self.window_seconds}s cap — sleeping {sleep_for:.0f}s")
            time.sleep(max(sleep_for, 0))
        self.timestamps.append(time.monotonic())


def fetch_chunked(
    ib: IB, contract, bar_size: str, duration: str, end: datetime, start: datetime,
    pacer: Pacer, step: timedelta, skip_weekends: bool = False,
) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    cursor = end
    n = 0
    started = time.monotonic()

    while cursor >= start:
        if skip_weekends and cursor.weekday() >= 5:  # Sat=5, Sun=6 — no API call spent
            cursor -= step
            continue

        pacer.wait_for_slot()
        n += 1
        bars = ib.reqHistoricalData(
            contract, endDateTime=cursor, durationStr=duration, barSizeSetting=bar_size,
            whatToShow="TRADES", useRTH=True, formatDate=1,
        )
        elapsed_min = (time.monotonic() - started) / 60
        if bars:
            frames.append(util.df(bars))
            print(f"    [{n}] end={cursor.date()}  +{len(bars)} rows  ({elapsed_min:.1f} min elapsed)")
        else:
            print(f"    [{n}] end={cursor.date()}  (empty — holiday/weekend)  ({elapsed_min:.1f} min elapsed)")

        cursor -= step
        time.sleep(PER_REQUEST_PAUSE_SECONDS)

    if not frames:
        return pd.DataFrame()

    df = pd.concat(frames, ignore_index=True)
    df["date"] = pd.to_datetime(df["date"], utc=True).dt.tz_convert(ET)
    df = df.drop_duplicates(subset="date").sort_values("date").reset_index(drop=True)
    df = df[(df["date"] >= pd.Timestamp(start)) & (df["date"] <= pd.Timestamp(end))]
    return df


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    ib = IB()
    try:
        ib.connect(HOST, PORT, clientId=CLIENT_ID, timeout=10)
    except Exception as exc:
        raise SystemExit(
            f"Could not connect to {HOST}:{PORT} — is Gateway/TWS running and is "
            f"this the ONLY active session on the account?\nUnderlying error: {exc}"
        )

    print(f"connected: server version {ib.client.serverVersion()}")
    contract = Stock(SYMBOL, "SMART", "USD")
    (qualified,) = ib.qualifyContracts(contract)
    print(f"resolved contract: {qualified}")
    print(f"target window: {START} -> {END}\n")

    pacer = Pacer(MAX_REQUESTS_PER_WINDOW, WINDOW_SECONDS)

    print("=== 30-min bars (monthly chunks, ~60 requests) ===")
    df_30m = fetch_chunked(ib, qualified, "30 mins", "1 M", END, START, pacer, timedelta(days=30))
    out_30m = OUT_DIR / "spy_30min.csv"
    df_30m.to_csv(out_30m, index=False)
    if len(df_30m):
        print(f"  total rows: {len(df_30m)}  range: {df_30m['date'].min()} -> {df_30m['date'].max()}")
    print(f"  wrote: {out_30m}\n")

    print("=== 1-min bars (daily chunks, weekdays only, ~1250 requests) ===")
    df_1m = fetch_chunked(
        ib, qualified, "1 min", "1 D", END, START, pacer, timedelta(days=1), skip_weekends=True
    )
    out_1m = OUT_DIR / "spy_1min.csv"
    df_1m.to_csv(out_1m, index=False)
    if len(df_1m):
        print(f"  total rows: {len(df_1m)}  range: {df_1m['date'].min()} -> {df_1m['date'].max()}")
    print(f"  wrote: {out_1m}")

    ib.disconnect()
    print("\ndone.")


if __name__ == "__main__":
    main()
