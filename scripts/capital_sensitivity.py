"""Regenerate the README's Capital Sensitivity table.

Runs the winning parameters over the full five-year period (in-sample and
out-of-sample combined) at a range of starting balances, and bisects for the
balance at which total return crosses zero.

Side-analysis; not part of the pipeline.

Prints a markdown table.

Usage:
    uv run python scripts/capital_sensitivity.py
"""

from __future__ import annotations

import json
from pathlib import Path

from half_wick.intraday import backtest, patterns
from half_wick.steps._shared import (
    ALLOCATION_PCT,
    DATA_1M_PATH,
    DATA_30M_PATH,
    INITIAL_CAPITAL,
    load_bars,
)

PARAMS_PATH = Path("parameter/optimized_params.json")

CAPITAL_LEVELS = [5_000_000, 2_000_000, 1_000_000, 500_000, 100_000, 25_000]
FLOOR_LEVEL = 5_000
BISECTION_ITERATIONS = 45


def main() -> None:
    if not PARAMS_PATH.exists():
        raise FileNotFoundError(
            f"{PARAMS_PATH} is missing — run `python -m half_wick.steps.optimization` "
            f"first; this table evaluates its winning parameters."
        )
    params = json.loads(PARAMS_PATH.read_text())

    bars_30m = load_bars(DATA_30M_PATH)
    bars_1m = load_bars(DATA_1M_PATH)
    signaled = patterns.add_signals(bars_30m, **params)

    def metrics(capital: float) -> dict:
        trades, _ = backtest.run_backtest(
            signaled, bars_1m, initial_capital=capital, allocation_pct=ALLOCATION_PCT
        )
        return backtest.summarize(trades, capital, bars_30m.index.date)

    # Finds break-even point
    lo, hi = 1_000.0, 100_000.0
    for _ in range(BISECTION_ITERATIONS):
        mid = (lo + hi) / 2
        if metrics(mid)["total_return"] < 0:
            lo = mid
        else:
            hi = mid
    crossover = round(lo, -2)

    span = f"{bars_30m.index.min().date()} → {bars_30m.index.max().date()}"
    band = f"{params['wick_min']:.0%}–{params['wick_max']:.0%}"
    print(f"parameters: band {band}, opposite wick ≤{params['opposite_wick_max']:.0%}")
    print(f"period:     {span} (full sample)")
    print(f"total return crosses zero near ${crossover:,.0f}")
    print(f"pipeline default is ${INITIAL_CAPITAL:,.0f}\n")

    print("| Initial capital | Sharpe | Sortino | CAGR | Total return over 5 years | Max DD |")
    print("|---:|---:|---:|---:|---:|---:|")
    for capital in [*CAPITAL_LEVELS, crossover, FLOOR_LEVEL]:
        s = metrics(capital)
        cells = (
            f"{s['sharpe_ratio']:.4f} | {s['sortino_ratio']:.4f} | "
            f"{s['cagr'] * 100:.2f}% | {s['total_return'] * 100:.2f}% | "
            f"{s['max_drawdown'] * 100:.2f}%"
        )
        if capital == crossover:
            bolded = " | ".join(f"**{c.strip()}**" for c in cells.split("|"))
            print(f"| **${capital:,.0f} (total-return crossover zone)** | {bolded} |")
        else:
            print(f"| ${capital:,.0f} | {cells} |")


if __name__ == "__main__":
    main()
