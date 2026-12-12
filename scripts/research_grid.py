# =============================================================================
# scripts/research_grid.py
# Controlled parameter study with an in-sample / out-of-sample split.
#
# The goal is robustness, not the best in-sample number.  A configuration is
# only interesting if it survives both halves of the data and multiple pairs.
# =============================================================================

from __future__ import annotations

import itertools
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd

from core.backtest import BacktestConfig, simulate
from core.data import load_candles
from core.strategy import StrategyConfig, prepare_frames


SPLIT = pd.Timestamp("2025-07-01")


def split_index(df: pd.DataFrame) -> int:
    positions = df.index.searchsorted(SPLIT)
    return int(min(max(positions, 260), len(df) - 260))


def run_one(df, d1, cfg, start, end):
    result = simulate(df, d1, cfg, BacktestConfig(), start_index=start, end_index=end)
    return result["metrics"]


def main() -> None:
    symbol = "GBPUSD"
    df = load_candles(symbol, "H1")
    d1 = load_candles(symbol, "D1")
    if df.empty:
        raise SystemExit("No data")

    # Indicators are causal, so compute them once for the whole history instead
    # of recomputing them for all 144 configurations.  simulate() is idempotent.
    df, d1 = prepare_frames(df, d1)

    split = split_index(df)
    print(f"Data: {len(df)} H1 bars | IS: {df.index[220]} -> {df.index[split]} | "
          f"OOS: {df.index[split]} -> {df.index[-2]}\n", flush=True)

    grid = {
        "target_rr": [1.5, 2.0, 2.5],
        "breakeven_at_r": [0.0, 1.0],
        "min_adx": [22.0, 25.0, 28.0],
        "rsi_long_min": [55.0, 62.0],
        "min_sr_distance_pips": [0.0, 10.0],
        "require_swing_alignment": [False, True],
    }

    keys = list(grid)
    rows = []
    total = 1
    for values in grid.values():
        total *= len(values)

    out_path = ROOT / "research_grid_results.csv"

    for n, combo in enumerate(itertools.product(*(grid[k] for k in keys)), start=1):
        params = dict(zip(keys, combo))
        cfg = StrategyConfig(
            target_rr=params["target_rr"],
            min_rr=1.5,
            breakeven_at_r=params["breakeven_at_r"],
            min_adx=params["min_adx"],
            rsi_long_min=params["rsi_long_min"],
            rsi_short_max=100.0 - params["rsi_long_min"],
            min_sr_distance_pips=params["min_sr_distance_pips"],
            require_swing_alignment=params["require_swing_alignment"],
            min_score=50.0,
        )
        is_m = run_one(df, d1, cfg, 220, split)
        oos_m = run_one(df, d1, cfg, split, len(df) - 2)
        rows.append(
            {
                **params,
                "is_trades": is_m["total_trades"],
                "is_pf": is_m["profit_factor"],
                "is_ret": is_m["total_return_pct"],
                "is_dd": is_m["max_drawdown_pct"],
                "oos_trades": oos_m["total_trades"],
                "oos_pf": oos_m["profit_factor"],
                "oos_ret": oos_m["total_return_pct"],
                "oos_dd": oos_m["max_drawdown_pct"],
            }
        )
        # Persist after every config so a timeout never loses all the work.
        if n % 4 == 0 or n == total:
            pd.DataFrame(rows).to_csv(out_path, index=False)
        if n % 8 == 0 or n == total:
            print(f"  tested {n}/{total}", flush=True)

    frame = pd.DataFrame(rows)
    frame["adequate"] = (frame["is_trades"] >= 30) & (frame["oos_trades"] >= 20)
    frame["score"] = (
        frame["is_pf"].clip(upper=3) + frame["oos_pf"].clip(upper=3)
        + frame["oos_ret"].clip(-20, 20) / 10
    )
    frame.loc[~frame["adequate"], "score"] = -99.0
    frame = frame.sort_values("score", ascending=False)

    pd.set_option("display.width", 200)
    pd.set_option("display.max_columns", 30)
    print("\nTop configs by combined IS+OOS score:")
    print(frame.head(15).to_string(index=False))

    frame.to_csv(out_path, index=False)
    print(f"\nWrote {out_path}")


if __name__ == "__main__":
    main()
