"""Step 2 — data preparation. Run: python -m half_wick.steps.data_preparation

Validates the local, frozen dataset — SPY 30-min and 1-min bars,
2021-08-09 through 2026-08-06, pulled once via scripts/fetch_ibkr_data.py.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import plutus_verify as pv

BARS_30M_PATH = Path("data/spy_30min.csv")
BARS_1M_PATH = Path("data/spy_1min.csv")


def load(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(
            f"{path} is missing. This is gitignored Tier-1 data, produced once by "
            f"scripts/fetch_ibkr_data.py and never re-fetched inside the pipeline — "
            f"see that script's docstring. Run it to generate the file locally."
        )
    df = pd.read_csv(path, parse_dates=["date"])
    return df.sort_values("date").reset_index(drop=True)


def main() -> None:
    bars_30m = load(BARS_30M_PATH)
    bars_1m = load(BARS_1M_PATH)

    with pv.step("data_preparation") as r:
        r.metric("rows_30min", float(len(bars_30m)), unit="count")
        r.metric("rows_1min", float(len(bars_1m)), unit="count")
        r.artifact("bars_30min", str(BARS_30M_PATH), kind="csv")
        r.artifact("bars_1min", str(BARS_1M_PATH), kind="csv")
        r.metadata(
            symbol="SPY",
            source="Interactive Brokers (scripts/fetch_ibkr_data.py, one-time pull)",
            period_30min=[str(bars_30m["date"].min()), str(bars_30m["date"].max())],
            period_1min=[str(bars_1m["date"].min()), str(bars_1m["date"].max())],
        )

    print(f"30-min bars: {len(bars_30m)}  1-min bars: {len(bars_1m)}")


if __name__ == "__main__":
    main()
