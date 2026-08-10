"""Step 5 — optimization. Run: python -m half_wick.steps.optimization

Exhaustive search (Optuna's BruteForceSampler, fixed seed) over the
wick-ratio pattern's three parameters, on the in-sample period only.

Search space stays inside [WICK_FLOOR, WICK_CEILING] for the dominant wick 
and [0, OPPOSITE_CEILING] for the opposite wick cap, all from the original
hypothesis, with a minimum band width of MIN_BAND_WIDTH.
"""

from __future__ import annotations

import json
from pathlib import Path

import optuna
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

OUT_PATH = Path("parameter/optimized_params.json")

# Combinations under MIN_TRADES are penalized regardless of Sharpe to keep the strategy usable
MIN_TRADES = 100
SEED = 42


WICK_FLOOR = 40
WICK_CEILING = 60
MIN_BAND_WIDTH = 10
OPPOSITE_CEILING = 20


def main() -> None:
    bars_30m = load_bars(DATA_30M_PATH)
    bars_1m = load_bars(DATA_1M_PATH)
    is_30m = bars_30m[bars_30m.index.date <= IN_SAMPLE_END]
    is_1m = bars_1m[bars_1m.index.date <= IN_SAMPLE_END]

    def objective(trial: optuna.Trial) -> float:
        # Searched as whole percents, divided down after
        wick_min_pct = trial.suggest_int(
            "wick_min_pct", WICK_FLOOR, WICK_CEILING - MIN_BAND_WIDTH, step=5
        )
        wick_max_pct = trial.suggest_int(
            "wick_max_pct", wick_min_pct + MIN_BAND_WIDTH, WICK_CEILING, step=5
        )
        opposite_max_pct = trial.suggest_int(
            "opposite_wick_max_pct", 0, OPPOSITE_CEILING, step=5
        )

        signaled = patterns.add_signals(
            is_30m,
            wick_min=wick_min_pct / 100,
            wick_max=wick_max_pct / 100,
            opposite_wick_max=opposite_max_pct / 100,
        )
        trades, _ = backtest.run_backtest(
            signaled, is_1m, initial_capital=INITIAL_CAPITAL, allocation_pct=ALLOCATION_PCT
        )
        summary = backtest.summarize(
            trades, initial_capital=INITIAL_CAPITAL, trading_days=is_30m.index.date
        )

        trial.set_user_attr("num_trades", summary["num_trades"])
        trial.set_user_attr("win_rate", summary["win_rate"])
        trial.set_user_attr("sortino_ratio", summary["sortino_ratio"])
        trial.set_user_attr("total_return", summary["total_return"])
        trial.set_user_attr("cagr", summary["cagr"])
        trial.set_user_attr("max_drawdown", summary["max_drawdown"])
        trial.set_user_attr("mean_r", summary["mean_r"])
        trial.set_user_attr("mean_r_stderr", summary["mean_r_stderr"])
        trial.set_user_attr("target_exits", summary["target_exits"])
        trial.set_user_attr("stop_exits", summary["stop_exits"])
        trial.set_user_attr("eod_exits", summary["eod_exits"])
        if summary["num_trades"] < MIN_TRADES:
            return -10.0
        return summary["sharpe_ratio"]

    study = optuna.create_study(
        direction="maximize",
        sampler=optuna.samplers.BruteForceSampler(seed=SEED, avoid_premature_stop=True),
    )
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    study.optimize(objective)  # no n_trials: runs until the grid is exhausted, then stops

    trials_df = study.trials_dataframe()
    n_trials = len(trials_df)
    penalized = int((trials_df["value"] <= -10.0).sum())

    best_params = {
        "wick_min": study.best_params["wick_min_pct"] / 100,
        "wick_max": study.best_params["wick_max_pct"] / 100,
        "opposite_wick_max": study.best_params["opposite_wick_max_pct"] / 100,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(best_params, indent=2, sort_keys=True) + "\n")

    with pv.step("optimization") as r:
        r.metric("combinations_evaluated", float(n_trials), unit="count")
        r.metric("combinations_penalized", float(penalized), unit="count")
        r.metric("best_in_sample_sharpe", float(study.best_value), unit="ratio")
        r.metric("best_wick_min", float(best_params["wick_min"]), unit="fraction")
        r.metric("best_wick_max", float(best_params["wick_max"]), unit="fraction")
        r.metric("best_opposite_wick_max", float(best_params["opposite_wick_max"]), unit="fraction")
        r.metric("best_trade_count", float(study.best_trial.user_attrs["num_trades"]), unit="count")
        r.metric("best_win_rate", float(study.best_trial.user_attrs["win_rate"]), unit="fraction")
        r.metric("best_sortino_ratio", float(study.best_trial.user_attrs["sortino_ratio"]), unit="ratio")
        r.metric("best_total_return", float(study.best_trial.user_attrs["total_return"]), unit="fraction")
        r.metric("best_cagr", float(study.best_trial.user_attrs["cagr"]), unit="fraction")
        r.metric("best_max_drawdown", float(study.best_trial.user_attrs["max_drawdown"]), unit="fraction")
        r.metric("best_mean_r", float(study.best_trial.user_attrs["mean_r"]), unit="ratio")
        r.metric("best_mean_r_stderr", float(study.best_trial.user_attrs["mean_r_stderr"]), unit="ratio")
        r.metric("best_target_exits", float(study.best_trial.user_attrs["target_exits"]), unit="count")
        r.metric("best_stop_exits", float(study.best_trial.user_attrs["stop_exits"]), unit="count")
        r.metric("best_eod_exits", float(study.best_trial.user_attrs["eod_exits"]), unit="count")
        r.artifact("optimized_params", str(OUT_PATH), kind="json")
        r.metadata(
            sampler="BruteForceSampler (exhaustive)", seed=SEED, min_trades_floor=MIN_TRADES,
            allocation_pct=ALLOCATION_PCT, initial_capital=INITIAL_CAPITAL,
            in_sample_period=[str(is_30m.index.min()), str(is_30m.index.max())],
        )

    print(
        f"best params: {best_params}  sharpe={study.best_value:.4f}  "
        f"trades={study.best_trial.user_attrs['num_trades']}  "
        f"win_rate={study.best_trial.user_attrs['win_rate']:.4f}"
    )


if __name__ == "__main__":
    main()
