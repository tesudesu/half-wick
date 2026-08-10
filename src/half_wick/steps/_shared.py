"""Shared config and data loading for the pipeline steps.

Single source of truth for the in-sample/out-of-sample boundary and
sizing, used by both `optimization` and `out_of_sample`.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

DATA_30M_PATH = Path("data/spy_30min.csv")
DATA_1M_PATH = Path("data/spy_1min.csv")

# Dataset spans 2021-08-09 -> 2026-08-06 (~5 years), split roughly 3-in/2-out, chronologically.
IN_SAMPLE_END = date(2024, 8, 6)

INITIAL_CAPITAL = 1_000_000.0
ALLOCATION_PCT = 1.0  # 100% of current equity per trade, compounded


def load_bars(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, parse_dates=["date"])
    df["date"] = pd.to_datetime(df["date"], utc=True).dt.tz_convert("America/New_York")
    return df.set_index("date").sort_index()
