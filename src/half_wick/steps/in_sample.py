"""Step 4 — in-sample backtest. Run: python -m half_wick.steps.in_sample

Baseline run of the original hypothesis (patterns.py's defaults) on the
in-sample period, before optimization.
"""

from __future__ import annotations

import plutus_verify as pv

from half_wick.intraday import backtest, patterns
from half_wick.steps._shared import (
    ALLOCATION_PCT,
    DATA_1M_PATH,
    DATA_30M_PATH,
    IN_SAMPLE_END,
    INITIAL_CAPITAL,
    load_bars,
)


def main() -> None:
    bars_30m = load_bars(DATA_30M_PATH)
    bars_1m = load_bars(DATA_1M_PATH)
    is_30m = bars_30m[bars_30m.index.date <= IN_SAMPLE_END]
    is_1m = bars_1m[bars_1m.index.date <= IN_SAMPLE_END]

    signaled = patterns.add_signals(is_30m)  # no overrides -- the original, un-tuned hypothesis
    trades, _ = backtest.run_backtest(
        signaled, is_1m, initial_capital=INITIAL_CAPITAL, allocation_pct=ALLOCATION_PCT
    )
    summary = backtest.summarize(
        trades, initial_capital=INITIAL_CAPITAL, trading_days=is_30m.index.date
    )

    with pv.step("in_sample") as r:
        r.metric("sharpe_ratio", float(summary["sharpe_ratio"]), unit="ratio")
        r.metric("sortino_ratio", float(summary["sortino_ratio"]), unit="ratio")
        r.metric("win_rate", float(summary["win_rate"]), unit="fraction")
        r.metric("total_return", float(summary["total_return"]), unit="fraction")
        r.metric("cagr", float(summary["cagr"]), unit="fraction")
        r.metric("max_drawdown", float(summary["max_drawdown"]), unit="fraction")
        r.metric("mean_r", float(summary["mean_r"]), unit="ratio")
        r.metric("mean_r_stderr", float(summary["mean_r_stderr"]), unit="ratio")
        r.metric("num_trades", float(summary["num_trades"]), unit="count")
        r.metric("target_exits", float(summary["target_exits"]), unit="count")
        r.metric("stop_exits", float(summary["stop_exits"]), unit="count")
        r.metric("eod_exits", float(summary["eod_exits"]), unit="count")
        r.metadata(
            wick_min=patterns.WICK_MIN,
            wick_max=patterns.WICK_MAX,
            opposite_wick_max=patterns.OPPOSITE_WICK_MAX,
            allocation_pct=ALLOCATION_PCT,
            initial_capital=INITIAL_CAPITAL,
            in_sample_period=[str(is_30m.index.min()), str(is_30m.index.max())],
        )

    print(
        f"in-sample (default params): sharpe={summary['sharpe_ratio']:.4f}  "
        f"win_rate={summary['win_rate']:.4f}  trades={summary['num_trades']}  "
        f"total_return={summary['total_return']*100:+.3f}%"
    )


if __name__ == "__main__":
    main()
