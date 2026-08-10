"""Event-driven intraday backtest for the wick-pattern strategy.

Bars are indexed by START time: a 10:00 bar covers 10:00-10:30, so a
signal on it enters at 10:30 and exit resolution starts at the 10:30
1-minute bar. An entry must leave at least MIN_RUNWAY of session ahead
of it.

Costs: commission $0.005/share, $1.00 minimum, on every fill. Slippage
(a fixed $/share) applies only to stop fills.

Notional sizing: shares = floor(allocation_pct * equity / entry_price)
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

# Session time an entry must have left ahead of it.
MIN_RUNWAY = pd.Timedelta(hours=3)

COMMISSION_PER_SHARE = 0.005
COMMISSION_MIN = 1.00
STOP_SLIPPAGE_PER_SHARE = 0.01


def commission(shares: int) -> float:
    return max(shares * COMMISSION_PER_SHARE, COMMISSION_MIN)


def _stop_fill_price(stop_price: float, direction: str) -> float:
    haircut = STOP_SLIPPAGE_PER_SHARE
    return stop_price - haircut if direction == "long" else stop_price + haircut


@dataclass
class Trade:
    entry_time: pd.Timestamp
    exit_time: pd.Timestamp
    direction: str  # "long" | "short"
    entry_price: float
    exit_price: float
    stop_price: float  # kept so summarize() can size one R: shares * |entry - stop|
    shares: int
    exit_reason: str  # "target" | "stop" | "eod"
    pnl: float
    commission_paid: float


def _resolve_exit(
    direction: str, target: float, stop: float, path_1m: pd.DataFrame
) -> tuple[pd.Timestamp, float | None, str]:
    """Walk 1-min bars after entry to see which level was touched first.

    A single 1-min bar's own high/low range can still span both target and
    stop. When that happens, resolve to the stop (more conservative).
    """
    for ts, bar in path_1m.iterrows():
        stop_touched = (
            bar["low"] <= stop if direction == "long" else bar["high"] >= stop
        )
        target_touched = (
            bar["high"] >= target if direction == "long" else bar["low"] <= target
        )

        if stop_touched:  # checked first
            return ts, _stop_fill_price(stop, direction), "stop"
        if target_touched:
            return ts, target, "target"

    if len(path_1m):
        return path_1m.index[-1], float(path_1m["close"].iloc[-1]), "eod"
    return pd.NaT, None, "eod"  # no 1-min data to resolve against — caller raises


def run_backtest(
    bars_30m: pd.DataFrame,
    bars_1m: pd.DataFrame,
    initial_capital: float,
    allocation_pct: float,
) -> tuple[list[Trade], float]:
    """bars_30m must already carry the long_signal/short_signal/direction/signal_*
    columns that patterns.add_signals adds. The session close is derived per day
    from the last 30-minute bar rather than hardcoded, so early-close days need
    no special case. Raises ValueError if bars_1m cannot resolve a trade.
    """
    equity = initial_capital
    trades: list[Trade] = []
    bars_1m = bars_1m.sort_index()

    for day, day_bars in bars_30m.groupby(bars_30m.index.date):
        day_bars = day_bars.sort_index()
        session_close = day_bars.index[-1] + pd.Timedelta(minutes=30)
        last_entry = session_close - MIN_RUNWAY
        blocked_until: pd.Timestamp | None = None

        for ts, bar in day_bars.iterrows():
            entry_time = ts + pd.Timedelta(minutes=30)  # fill at the signal bar's close
            if blocked_until is not None and entry_time < blocked_until:
                continue  # the earlier trade is still open when this bar closes
            if entry_time > last_entry:
                continue  # too little session left to reach target or stop
            if not (bar["long_signal"] or bar["short_signal"]):
                continue

            direction = bar["direction"]
            entry_price = float(bar["signal_entry"])
            target = float(bar["signal_target"])
            stop = float(bar["signal_stop"])

            shares = int((equity * allocation_pct) // entry_price)
            if shares < 1:
                continue

            path = bars_1m[
                (bars_1m.index >= entry_time) & (bars_1m.index <= session_close)
            ]

            exit_time, exit_price, reason = _resolve_exit(direction, target, stop, path)
            if exit_price is None:
                # MIN_RUNWAY guarantees hours of session after every entry, so an
                # empty path means the 1-minute data itself is incomplete.
                raise ValueError(
                    f"no 1-minute bars to resolve the trade entered at {entry_time} — "
                    f"data/spy_1min.csv has a gap in the {day} session"
                )

            entry_comm = commission(shares)
            exit_comm = commission(shares)
            gross = (
                (exit_price - entry_price) * shares
                if direction == "long"
                else (entry_price - exit_price) * shares
            )
            pnl = gross - entry_comm - exit_comm

            equity += pnl
            trades.append(
                Trade(
                    entry_time,
                    exit_time,
                    direction,
                    entry_price,
                    exit_price,
                    stop,
                    shares,
                    reason,
                    pnl,
                    entry_comm + exit_comm,
                )
            )
            blocked_until = exit_time

    return trades, equity


def summarize(trades: list[Trade], initial_capital: float, trading_days) -> dict:
    """Daily-aggregated performance metrics (fractions, not percentages).

    `trading_days` must be every trading day in the window (e.g.
    `bars_30m.index.date`), not just the days that traded — flat days must
    count as zero returns, or Sharpe, Sortino and CAGR are all inflated.
    """
    if not trades:
        return {
            "num_trades": 0,
            "win_rate": 0.0,
            "sharpe_ratio": 0.0,
            "sortino_ratio": 0.0,
            "cagr": 0.0,
            "total_return": 0.0,
            "max_drawdown": 0.0,
            "final_equity": initial_capital,
            "mean_r": 0.0,
            "mean_r_stderr": 0.0,
            "target_exits": 0,
            "stop_exits": 0,
            "eod_exits": 0,
        }

    df = pd.DataFrame([t.__dict__ for t in trades])
    df["day"] = df["exit_time"].dt.date

    unique_days = sorted(set(trading_days))
    all_days = pd.Series(0.0, index=pd.Index(unique_days, name="day"))
    daily_pnl = all_days.add(df.groupby("day")["pnl"].sum(), fill_value=0.0)
    equity_curve = initial_capital + daily_pnl.cumsum()
    daily_returns = equity_curve.pct_change().fillna(
        daily_pnl.iloc[0] / initial_capital
    )

    std = float(daily_returns.std(ddof=1)) if len(daily_returns) > 1 else 0.0
    sharpe = float(daily_returns.mean() / std * np.sqrt(252)) if std > 0 else 0.0
    downside_dev = float(np.sqrt((daily_returns.clip(upper=0) ** 2).mean()))
    sortino = (
        float(daily_returns.mean() / downside_dev * np.sqrt(252))
        if downside_dev > 0
        else 0.0
    )
    # The pre-trading balance is the start. equity_curve starts after day one's P&L
    peak_curve = np.concatenate([[initial_capital], equity_curve.to_numpy()])
    drawdown = peak_curve / np.maximum.accumulate(peak_curve) - 1.0
    max_dd = float(drawdown.min())
    years = len(unique_days) / 252
    cagr = (
        (equity_curve.iloc[-1] / initial_capital) ** (1 / years) - 1.0
        if years > 0
        else 0.0
    )

    # Expectancy per unit risked: one R is a trade's entry-to-stop distance in
    # dollars, so a stop-out is -1R before costs and mean R reads as cents earned
    # per dollar risked. Unlike other metrics, this does not depend on sizing.
    r_multiples = df["pnl"] / (
        (df["entry_price"] - df["stop_price"]).abs() * df["shares"]
    )
    mean_r = float(r_multiples.mean())
    mean_r_stderr = (
        float(r_multiples.std(ddof=1) / np.sqrt(len(r_multiples)))
        if len(r_multiples) > 1
        else 0.0
    )

    return {
        "num_trades": len(df),
        "win_rate": round(float((df["pnl"] > 0).mean()), 6),
        "sharpe_ratio": round(sharpe, 6),
        "sortino_ratio": round(sortino, 6),
        "cagr": round(cagr, 6),
        "total_return": round(float(equity_curve.iloc[-1] / initial_capital - 1.0), 6),
        "max_drawdown": round(max_dd, 6),
        "final_equity": round(float(equity_curve.iloc[-1]), 2),
        "mean_r": round(mean_r, 6),
        "mean_r_stderr": round(mean_r_stderr, 6),
        "target_exits": int((df["exit_reason"] == "target").sum()),
        "stop_exits": int((df["exit_reason"] == "stop").sum()),
        "eod_exits": int((df["exit_reason"] == "eod").sum()),
    }
