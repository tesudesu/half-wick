"""Step 6 — out-of-sample backtest. Run: python -m half_wick.steps.out_of_sample

Evaluates optimization's winning parameters on the out-of-sample data.
"""

from __future__ import annotations

import json
from pathlib import Path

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

PARAMS_PATH = Path("parameter/optimized_params.json")


def main() -> None:
    if not PARAMS_PATH.exists():
        raise FileNotFoundError(
            f"{PARAMS_PATH} is missing — run `python -m half_wick.steps.optimization` "
            f"first; out_of_sample evaluates its output, it doesn't produce its own params."
        )
    params = json.loads(PARAMS_PATH.read_text())

    bars_30m = load_bars(DATA_30M_PATH)
    bars_1m = load_bars(DATA_1M_PATH)
    oos_30m = bars_30m[bars_30m.index.date > IN_SAMPLE_END]
    oos_1m = bars_1m[bars_1m.index.date > IN_SAMPLE_END]

    signaled = patterns.add_signals(oos_30m, **params)
    trades, _ = backtest.run_backtest(
        signaled, oos_1m, initial_capital=INITIAL_CAPITAL, allocation_pct=ALLOCATION_PCT
    )
    summary = backtest.summarize(
        trades, initial_capital=INITIAL_CAPITAL, trading_days=oos_30m.index.date
    )

    with pv.step("out_of_sample") as r:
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
            params_used=params,
            allocation_pct=ALLOCATION_PCT,
            initial_capital=INITIAL_CAPITAL,
            out_of_sample_period=[str(oos_30m.index.min()), str(oos_30m.index.max())],
        )

    print(
        f"out-of-sample: sharpe={summary['sharpe_ratio']:.4f}  "
        f"win_rate={summary['win_rate']:.4f}  trades={summary['num_trades']}  "
        f"total_return={summary['total_return']*100:+.3f}%"
    )


if __name__ == "__main__":
    main()
