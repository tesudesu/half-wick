"""Reproduces images/results_in_sample.png and
images/results_out_of_sample.png embedded in the README.

Not a pipeline step. Uses parameter/optimized_params.json so must be
run after the pipeline.

Usage:
    uv run python scripts/make_figures.py
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # no display needed; write straight to PNG
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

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
IMAGES_DIR = Path("images")

BASELINE_COLOR = "#4a4a4a"
TUNED_COLOR = "#2b6cb0"


def equity_and_drawdown(trades, trading_days) -> tuple[pd.Series, pd.Series]:
    """Daily equity curve and drawdown, matching backtest.summarize exactly."""
    days = sorted(set(trading_days))
    pnl_by_day = pd.DataFrame([{"day": t.exit_time.date(), "pnl": t.pnl} for t in trades])
    daily_pnl = pd.Series(0.0, index=pd.Index(days)).add(
        pnl_by_day.groupby("day")["pnl"].sum(), fill_value=0.0
    )
    equity = INITIAL_CAPITAL + daily_pnl.cumsum()

    # Prepend INITIAL_CAPITAL to accurately measure next day's drawdown.
    peaks = np.maximum.accumulate(np.concatenate([[INITIAL_CAPITAL], equity.to_numpy()]))
    drawdown = pd.Series(equity.to_numpy() / peaks[1:] - 1.0, index=equity.index)
    return equity, drawdown


def money_formatter(lo: float, hi: float):
    """Pick a tick format that cannot render two different ticks identically.

    Narrow ranges are labelled in thousands, wide ranges in millions with 2 decimals.
    """
    if hi - lo >= 100_000:
        return lambda x, _pos: f"${x / 1e6:.2f}M" if abs(x) >= 1e6 else f"${x / 1e3:.0f}K"
    return lambda x, _pos: f"${x / 1e3:,.0f}K"


def draw(series: list[tuple[str, str, pd.Series, pd.Series]], title: str, out: Path) -> None:
    fig, (ax_eq, ax_dd) = plt.subplots(
        2, 1, figsize=(10.9, 6.9), dpi=200, sharex=True,
        gridspec_kw={"height_ratios": [2.4, 1], "hspace": 0.08},
    )
    fig.suptitle(title, fontsize=17, fontweight="bold", y=0.96)

    for label, color, equity, drawdown in series:
        x = [pd.Timestamp(d) for d in equity.index]
        ax_eq.plot(x, equity.to_numpy(), color=color, linewidth=1.4, label=label)
        ax_dd.plot(x, drawdown.to_numpy() * 100, color=color, linewidth=1.1)
        ax_dd.fill_between(x, drawdown.to_numpy() * 100, 0, color=color, alpha=0.22)

    ax_eq.axhline(INITIAL_CAPITAL, color="#888888", linestyle=":", linewidth=0.9, zorder=0)
    ax_eq.set_ylabel("Equity ($)", fontsize=12)
    ax_eq.legend(loc="upper left", frameon=False, fontsize=12)

    # Headroom so the legend doesn't overlap the curve
    lo, hi = ax_eq.get_ylim()
    hi = lo + (hi - lo) * (1.10 + 0.09 * len(series))
    ax_eq.set_ylim(lo, hi)
    ax_eq.yaxis.set_major_formatter(plt.FuncFormatter(money_formatter(lo, hi)))

    ax_dd.set_ylabel("Drawdown (%)", fontsize=12)
    ax_dd.xaxis.set_major_locator(mdates.MonthLocator(interval=4))
    ax_dd.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))

    for ax in (ax_eq, ax_dd):
        ax.grid(axis="y", color="#e6e6e6", linewidth=0.7)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
        ax.tick_params(labelsize=11)
    plt.setp(ax_dd.get_xticklabels(), rotation=45, ha="right")

    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"wrote {out}")


def main() -> None:
    if not PARAMS_PATH.exists():
        raise FileNotFoundError(
            f"{PARAMS_PATH} is missing — run `python -m half_wick.steps.optimization` "
            f"first; these figures plot its winning parameters."
        )
    tuned = json.loads(PARAMS_PATH.read_text())

    bars_30m = load_bars(DATA_30M_PATH)
    bars_1m = load_bars(DATA_1M_PATH)

    def curves(w30, w1, params):
        signaled = patterns.add_signals(w30, **params)
        trades, _ = backtest.run_backtest(
            signaled, w1, initial_capital=INITIAL_CAPITAL, allocation_pct=ALLOCATION_PCT
        )
        return (*equity_and_drawdown(trades, w30.index.date), len(trades))

    is_30m = bars_30m[bars_30m.index.date <= IN_SAMPLE_END]
    is_1m = bars_1m[bars_1m.index.date <= IN_SAMPLE_END]
    base_eq, base_dd, base_n = curves(is_30m, is_1m, {})
    tuned_eq, tuned_dd, tuned_n = curves(is_30m, is_1m, tuned)
    draw(
        [
            (f"Original hypothesis (n={base_n})", BASELINE_COLOR, base_eq, base_dd),
            (f"Optimized params (n={tuned_n})", TUNED_COLOR, tuned_eq, tuned_dd),
        ],
        f"In-sample — {is_30m.index.min().date()} to {is_30m.index.max().date()}",
        IMAGES_DIR / "results_in_sample.png",
    )

    oos_30m = bars_30m[bars_30m.index.date > IN_SAMPLE_END]
    oos_1m = bars_1m[bars_1m.index.date > IN_SAMPLE_END]
    oos_eq, oos_dd, oos_n = curves(oos_30m, oos_1m, tuned)
    draw(
        [(f"Optimized params (n={oos_n})", TUNED_COLOR, oos_eq, oos_dd)],
        f"Out-of-sample — {oos_30m.index.min().date()} to {oos_30m.index.max().date()}",
        IMAGES_DIR / "results_out_of_sample.png",
    )


if __name__ == "__main__":
    main()
