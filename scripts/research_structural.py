# =============================================================================
# scripts/research_structural.py
# Structural study: holding horizon, stop distance, target, S/R room, RSI.
#
# These are the parameters that decide *whether a trade has room to work*,
# not cosmetic filters.  Metrics are split in-sample / out-of-sample and the
# same fixed split is used for every configuration.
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
OUT_PATH = ROOT / "research_structural_results.csv"


def split_index(df: pd.DataFrame) -> int:
    positions = df.index.searchsorted(SPLIT)
    return int(min(max(positions, 260), len(df) - 260))


def run_one(df, d1, cfg, bt, start, end):
    return simulate(df, d1, cfg, bt, start_index=start, end_index=end)["metrics"]


def main() -> None:
    df = load_candles("GBPUSD", "H1")
    d1 = load_candles("GBPUSD", "D1")
    if df.empty:
        raise SystemExit("No data")
    df, d1 = prepare_frames(df, d1)

    split = split_index(df)
    print(
        f"Data: {len(df)} H1 bars | IS: {df.index[220]} -> {df.index[split]} | "
        f"OOS: {df.index[split]} -> {df.index[-2]}\n",
        flush=True,
    )

    grid = {
        "max_bars": [48, 96, 168],
        "target_rr": [1.5, 2.0, 2.5],
        "min_sr_distance_pips": [0.0, 5.0, 10.0],
        "rsi_long_min": [55.0, 62.0],
        "atr_sl_multiplier": [1.5, 2.0],
    }
    keys = list(grid)
    total = 1
    for values in grid.values():
        total *= len(values)

    rows: list[dict] = []
    for n, combo in enumerate(itertools.product(*(grid[k] for k in keys)), start=1):
        params = dict(zip(keys, combo))
        cfg = StrategyConfig(
            target_rr=params["target_rr"],
            min_rr=min(1.5, params["target_rr"]),
            breakeven_at_r=0.0,
            min_adx=22.0,
            rsi_long_min=params["rsi_long_min"],
            rsi_short_max=100.0 - params["rsi_long_min"],
            min_sr_distance_pips=params["min_sr_distance_pips"],
            require_swing_alignment=False,
            atr_sl_multiplier=params["atr_sl_multiplier"],
            min_score=50.0,
        )
        bt = BacktestConfig(max_bars=params["max_bars"])

        is_m = run_one(df, d1, cfg, bt, 220, split)
        oos_m = run_one(df, d1, cfg, bt, split, len(df) - 2)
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
        if n % 4 == 0 or n == total:
            pd.DataFrame(rows).to_csv(OUT_PATH, index=False)
        if n % 8 == 0 or n == total:
            print(f"  tested {n}/{total}", flush=True)

    frame = pd.DataFrame(rows)
    frame["adequate"] = (frame["is_trades"] >= 25) & (frame["oos_trades"] >= 15)
    frame.to_csv(OUT_PATH, index=False)

    adeq = frame[frame["adequate"]]
    print(f"\nAdequate configs: {len(adeq)}/{len(frame)}")
    print("OOS PF:", adeq["oos_pf"].describe().round(3).to_dict())
    print(f"IS/OOS PF correlation: {adeq['is_pf'].corr(adeq['oos_pf']):.3f}")

    print("\nMain effects on OOS PF (adequate configs):")
    for col in keys:
        g = (
            adeq.groupby(col)
            .agg(n=("oos_pf", "size"), oos_pf=("oos_pf", "mean"),
                 oos_ret=("oos_ret", "mean"), oos_trades=("oos_trades", "mean"))
            .round(3)
        )
        print(f"\n-- {col} --")
        print(g.to_string())

    cols = [*keys, "is_trades", "is_pf", "oos_trades", "oos_pf", "oos_ret", "oos_dd"]
    pd.set_option("display.width", 220)
    pd.set_option("display.max_columns", 30)
    print("\nTop by OOS PF (adequate):")
    print(adeq.sort_values("oos_pf", ascending=False).head(12)[cols].to_string(index=False))
    print(f"\nWrote {OUT_PATH}")


if __name__ == "__main__":
    main()
