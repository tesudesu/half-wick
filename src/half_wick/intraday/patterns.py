"""Wick-ratio candle pattern: the entry signal for the intraday strategy."""

from __future__ import annotations

import numpy as np
import pandas as pd

# The original hypothesis, before any search.
WICK_MIN = 0.40
WICK_MAX = 0.60
OPPOSITE_WICK_MAX = 0.20


def add_signals(
    bars: pd.DataFrame,
    wick_min: float = WICK_MIN,
    wick_max: float = WICK_MAX,
    opposite_wick_max: float = OPPOSITE_WICK_MAX,
) -> pd.DataFrame:
    """Add long_signal/short_signal + the entry/target/stop each implies.

    Uses only each bar's own OHLC; `bars` must have open/high/low/close
    columns. wick_min/wick_max/opposite_wick_max are function arguments 
    so an optimizer can search over them without monkeypatching this module.
    """
    df = bars.copy()
    rng = df["high"] - df["low"]
    valid_range = rng > 0  # guard divide-by-zero on a zero-range bar

    is_green = df["close"] > df["open"]
    is_red = df["close"] < df["open"]

    green_upper_pct = (df["high"] - df["close"]) / rng.where(valid_range)
    green_lower_pct = (df["open"] - df["low"]) / rng.where(valid_range)
    red_upper_pct = (df["high"] - df["open"]) / rng.where(valid_range)
    red_lower_pct = (df["close"] - df["low"]) / rng.where(valid_range)

    df["long_signal"] = (
        valid_range
        & is_green
        & green_upper_pct.between(wick_min, wick_max)
        & (green_lower_pct <= opposite_wick_max)
    )
    df["short_signal"] = (
        valid_range
        & is_red
        & red_lower_pct.between(wick_min, wick_max)
        & (red_upper_pct <= opposite_wick_max)
    )

    df["direction"] = np.select(
        [df["long_signal"], df["short_signal"]], ["long", "short"], default=None
    )
    df["signal_entry"] = df["close"]
    df["signal_target"] = np.where(df["long_signal"], df["high"], df["low"])
    df["signal_stop"] = np.where(df["long_signal"], df["low"], df["high"])

    return df
